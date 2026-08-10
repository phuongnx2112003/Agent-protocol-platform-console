from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from agent_platform.core.errors import (
    AuthenticationError,
    ErrorCode,
    ResourceConflictError,
    ResourceNotFoundError,
)
from agent_platform.observability.metrics import AUTH_OPERATIONS
from agent_platform.security.audit import AuditService
from agent_platform.security.models import (
    ROLE_PERMISSIONS,
    AuditActor,
    AuthSessionRecord,
    CreateRoleRequest,
    CreateUserRequest,
    Permission,
    Principal,
    Role,
    RoleRecord,
    RoleResponse,
    TokenResponse,
    UpdateRoleRequest,
    UpdateUserRequest,
    UserRecord,
    UserResponse,
)
from agent_platform.security.passwords import PasswordService
from agent_platform.security.tokens import TokenService


class IdentityService:
    def __init__(
        self,
        *,
        sessions: async_sessionmaker,
        passwords: PasswordService,
        tokens: TokenService,
        audit: AuditService,
    ) -> None:
        self._sessions = sessions
        self._passwords = passwords
        self._tokens = tokens
        self._audit = audit

    @staticmethod
    def _permissions(role: RoleRecord) -> frozenset:
        return frozenset(Permission(value) for value in role.permissions)

    async def ensure_system_roles(self) -> None:
        definitions = {
            Role.VIEWER: ("Viewer", "Read-only platform access."),
            Role.EDITOR: (
                "Editor",
                "Build and operate agents without identity administration.",
            ),
            Role.ADMIN: ("Administrator", "Unrestricted platform administration."),
        }
        async with self._sessions() as session:
            now = datetime.now(UTC)
            for role, (name, description) in definitions.items():
                record = await session.get(RoleRecord, role.value)
                permissions = sorted(item.value for item in ROLE_PERMISSIONS[role])
                if record is None:
                    session.add(
                        RoleRecord(
                            slug=role.value,
                            name=name,
                            description=description,
                            permissions=permissions,
                            is_system=True,
                            created_at=now,
                            updated_at=now,
                        )
                    )
                elif role == Role.ADMIN and record.permissions != permissions:
                    record.permissions = permissions
                    record.updated_at = now
            await session.commit()

    @classmethod
    def _user_response(cls, user: UserRecord, role: RoleRecord) -> UserResponse:
        return UserResponse(
            id=user.id,
            username=user.username,
            email=user.email,
            display_name=user.display_name,
            role=user.role,
            is_active=user.is_active,
            permissions=sorted(cls._permissions(role), key=str),
            created_at=user.created_at,
            updated_at=user.updated_at,
        )

    @classmethod
    def _principal(cls, user: UserRecord, role: RoleRecord) -> Principal:
        return Principal(
            user_id=user.id,
            username=user.username,
            display_name=user.display_name,
            role=role.slug,
            permissions=cls._permissions(role),
            tenant_id=None,
        )

    async def bootstrap_admin(
        self,
        *,
        username: str | None,
        password: str | None,
        email: str | None,
        display_name: str,
    ) -> None:
        async with self._sessions() as session:
            count = await session.scalar(select(func.count()).select_from(UserRecord))
        if count:
            return
        if not username or not password:
            raise RuntimeError(
                "No platform users exist. Configure BOOTSTRAP_ADMIN_USERNAME and "
                "BOOTSTRAP_ADMIN_PASSWORD for the first startup."
            )
        try:
            await self.create_user(
                CreateUserRequest(
                    username=username,
                    password=password,
                    email=email,
                    display_name=display_name,
                    role=Role.ADMIN.value,
                ),
                actor=AuditActor(username="bootstrap", role="system"),
            )
        except ResourceConflictError:
            # Another API replica can win the first-start bootstrap race.  The
            # losing replica has nothing left to initialize once a user exists.
            async with self._sessions() as session:
                if await session.scalar(select(func.count()).select_from(UserRecord)):
                    return
            raise

    async def authenticate(
        self,
        *,
        username: str,
        password: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> tuple[TokenResponse, str]:
        async with self._sessions() as session:
            user = await session.scalar(select(UserRecord).where(UserRecord.username == username))
            role = await session.get(RoleRecord, user.role) if user else None
        if user is None or not self._passwords.verify(password, user.password_hash):
            await self._audit.record(
                actor=AuditActor(
                    username=username or "unknown",
                    ip_address=ip_address,
                    user_agent=user_agent,
                ),
                action="auth.login",
                resource_type="auth_session",
                resource_id=username,
                outcome="failure",
                error_code=ErrorCode.AUTH_INVALID_CREDENTIALS.value,
                error_message="Invalid username or password",
            )
            AUTH_OPERATIONS.labels(operation="login", outcome="failure").inc()
            raise AuthenticationError("Invalid username or password")
        if not user.is_active:
            raise AuthenticationError(
                "User account is inactive",
                code=ErrorCode.AUTH_INACTIVE_USER,
            )
        if role is None:
            raise AuthenticationError("User role is unavailable")
        principal = self._principal(user, role)
        session_id = str(uuid4())
        refresh_token = self._tokens.create_refresh_token(user_id=user.id, session_id=session_id)
        now = datetime.now(UTC)
        record = AuthSessionRecord(
            id=session_id,
            user_id=user.id,
            refresh_token_hash=self._token_hash(refresh_token),
            expires_at=now + timedelta(seconds=self._tokens.refresh_seconds),
            revoked_at=None,
            created_at=now,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        async with self._sessions() as session:
            session.add(record)
            await session.commit()
        await self._audit.record(
            actor=AuditActor(
                user_id=user.id,
                username=user.username,
                role=user.role,
                ip_address=ip_address,
                user_agent=user_agent,
            ),
            action="auth.login",
            resource_type="auth_session",
            resource_id=session_id,
            outcome="success",
        )
        AUTH_OPERATIONS.labels(operation="login", outcome="success").inc()
        return (
            TokenResponse(
                access_token=self._tokens.create_access_token(principal),
                expires_in=self._tokens.access_seconds,
                user=self._user_response(user, role),
            ),
            refresh_token,
        )

    async def refresh(
        self,
        refresh_token: str,
        *,
        ip_address: str | None,
        user_agent: str | None,
    ) -> tuple[TokenResponse, str]:
        payload = self._tokens.decode(refresh_token, expected_type="refresh")
        session_id = str(payload.get("sid") or "")
        user_id = str(payload.get("sub") or "")
        async with self._sessions() as session:
            record = await session.scalar(
                select(AuthSessionRecord)
                .where(AuthSessionRecord.id == session_id)
                .with_for_update()
            )
            user = await session.get(UserRecord, user_id)
            if (
                record is None
                or record.user_id != user_id
                or record.revoked_at is not None
                or record.expires_at <= datetime.now(UTC)
                or record.refresh_token_hash != self._token_hash(refresh_token)
            ):
                raise AuthenticationError(
                    "Refresh token is revoked or expired",
                    code=ErrorCode.AUTH_REFRESH_REVOKED,
                )
            if user is None or not user.is_active:
                raise AuthenticationError(
                    "User account is inactive",
                    code=ErrorCode.AUTH_INACTIVE_USER,
                )
            role = await session.get(RoleRecord, user.role)
            if role is None:
                raise AuthenticationError("User role is unavailable")
            record.revoked_at = datetime.now(UTC)
            new_session_id = str(uuid4())
            new_refresh = self._tokens.create_refresh_token(
                user_id=user.id,
                session_id=new_session_id,
            )
            session.add(
                AuthSessionRecord(
                    id=new_session_id,
                    user_id=user.id,
                    refresh_token_hash=self._token_hash(new_refresh),
                    expires_at=datetime.now(UTC) + timedelta(seconds=self._tokens.refresh_seconds),
                    revoked_at=None,
                    created_at=datetime.now(UTC),
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
            )
            await session.commit()
        principal = self._principal(user, role)
        return (
            TokenResponse(
                access_token=self._tokens.create_access_token(principal),
                expires_in=self._tokens.access_seconds,
                user=self._user_response(user, role),
            ),
            new_refresh,
        )

    async def logout(self, refresh_token: str | None) -> None:
        if not refresh_token:
            return
        try:
            payload = self._tokens.decode(refresh_token, expected_type="refresh")
        except AuthenticationError:
            return
        session_id = str(payload.get("sid") or "")
        async with self._sessions() as session:
            record = await session.get(AuthSessionRecord, session_id)
            if record is not None and record.revoked_at is None:
                record.revoked_at = datetime.now(UTC)
                await session.commit()

    async def get_active_user(self, user_id: str) -> UserRecord:
        async with self._sessions() as session:
            user = await session.get(UserRecord, user_id)
        if user is None:
            raise ResourceNotFoundError(
                "User does not exist",
                code=ErrorCode.USER_NOT_FOUND,
            )
        if not user.is_active:
            raise AuthenticationError(
                "User account is inactive",
                code=ErrorCode.AUTH_INACTIVE_USER,
            )
        return user

    async def principal_for_user(self, user_id: str) -> Principal:
        async with self._sessions() as session:
            user = await session.get(UserRecord, user_id)
            if user is None or not user.is_active:
                raise AuthenticationError(
                    "User account is inactive or unavailable",
                    code=ErrorCode.AUTH_INACTIVE_USER,
                )
            role = await session.get(RoleRecord, user.role)
        if role is None:
            raise AuthenticationError("User role is unavailable")
        return self._principal(user, role)

    async def permissions_for_role(self, slug: str) -> frozenset[Permission]:
        async with self._sessions() as session:
            role = await session.get(RoleRecord, slug)
        if role is None:
            raise ResourceNotFoundError("Role does not exist")
        return self._permissions(role)

    async def user_response(self, user_id: str) -> UserResponse:
        async with self._sessions() as session:
            user = await session.get(UserRecord, user_id)
            if user is None:
                raise ResourceNotFoundError("User does not exist", code=ErrorCode.USER_NOT_FOUND)
            role = await session.get(RoleRecord, user.role)
        if role is None:
            raise ResourceNotFoundError("User role does not exist")
        return self._user_response(user, role)

    async def list_users(self) -> list[UserResponse]:
        async with self._sessions() as session:
            users = (await session.scalars(select(UserRecord).order_by(UserRecord.username))).all()
            roles = {item.slug: item for item in (await session.scalars(select(RoleRecord))).all()}
        return [self._user_response(item, roles[item.role]) for item in users]

    async def create_user(
        self,
        request: CreateUserRequest,
        *,
        actor: AuditActor,
    ) -> UserResponse:
        now = datetime.now(UTC)
        user = UserRecord(
            id=str(uuid4()),
            username=request.username,
            email=str(request.email) if request.email else None,
            display_name=request.display_name,
            password_hash=self._passwords.hash(request.password),
            role=request.role,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        try:
            async with self._sessions() as session:
                role = await session.get(RoleRecord, request.role)
                if role is None:
                    raise ResourceNotFoundError("Role does not exist")
                existing = await session.scalar(
                    select(UserRecord).where(
                        (UserRecord.username == request.username)
                        | (UserRecord.email == str(request.email) if request.email else False)
                    )
                )
                if existing is not None:
                    raise ResourceConflictError(
                        "Username or email already exists",
                        code=ErrorCode.USER_ALREADY_EXISTS,
                    )
                session.add(user)
                await session.commit()
        except Exception as exc:
            await self._audit.record(
                actor=actor,
                action="user.create",
                resource_type="user",
                resource_id=request.username,
                outcome="failure",
                after=request.model_dump(mode="json", exclude={"password"}),
                error_code=getattr(getattr(exc, "code", None), "value", None),
                error_message=str(exc),
            )
            raise
        response = self._user_response(user, role)
        await self._audit.record(
            actor=actor,
            action="user.create",
            resource_type="user",
            resource_id=user.id,
            outcome="success",
            after=response.model_dump(mode="json"),
        )
        return response

    async def update_user(
        self,
        user_id: str,
        request: UpdateUserRequest,
        *,
        actor: AuditActor,
    ) -> UserResponse:
        async with self._sessions() as session:
            user = await session.get(UserRecord, user_id)
            if user is None:
                raise ResourceNotFoundError(
                    "User does not exist",
                    code=ErrorCode.USER_NOT_FOUND,
                )
            current_role = await session.get(RoleRecord, user.role)
            if current_role is None:
                raise ResourceNotFoundError("Current role does not exist")
            before = self._user_response(user, current_role).model_dump(mode="json")
            if request.role is not None:
                next_role = await session.get(RoleRecord, request.role)
                if next_role is None:
                    raise ResourceNotFoundError("Role does not exist")
                if user.role == Role.ADMIN.value and request.role != Role.ADMIN.value:
                    await self._assert_not_last_admin(session, excluding_user_id=user.id)
                user.role = request.role
                current_role = next_role
            if request.is_active is not None:
                if user.role == Role.ADMIN.value and not request.is_active:
                    await self._assert_not_last_admin(session, excluding_user_id=user.id)
                user.is_active = request.is_active
            if request.email is not None:
                user.email = str(request.email)
            if request.display_name is not None:
                user.display_name = request.display_name
            if request.password is not None:
                user.password_hash = self._passwords.hash(request.password)
                await session.execute(
                    update(AuthSessionRecord)
                    .where(
                        AuthSessionRecord.user_id == user.id,
                        AuthSessionRecord.revoked_at.is_(None),
                    )
                    .values(revoked_at=datetime.now(UTC))
                )
            user.updated_at = datetime.now(UTC)
            await session.commit()
        response = self._user_response(user, current_role)
        await self._audit.record(
            actor=actor,
            action="user.update",
            resource_type="user",
            resource_id=user.id,
            outcome="success",
            before=before,
            after=response.model_dump(mode="json"),
        )
        return response

    async def list_roles(self) -> list[RoleResponse]:
        async with self._sessions() as session:
            roles = list(
                (
                    await session.scalars(
                        select(RoleRecord).order_by(RoleRecord.is_system.desc(), RoleRecord.name)
                    )
                ).all()
            )
            counts = dict(
                (
                    await session.execute(
                        select(UserRecord.role, func.count(UserRecord.id)).group_by(UserRecord.role)
                    )
                ).all()
            )
        return [self._role_response(role, counts.get(role.slug, 0)) for role in roles]

    async def create_role(self, request: CreateRoleRequest, *, actor: AuditActor) -> RoleResponse:
        now = datetime.now(UTC)
        record = RoleRecord(
            slug=request.slug,
            name=request.name,
            description=request.description,
            permissions=sorted({item.value for item in request.permissions}),
            is_system=False,
            created_at=now,
            updated_at=now,
        )
        async with self._sessions() as session:
            existing = await session.scalar(
                select(RoleRecord).where(
                    (RoleRecord.slug == request.slug) | (RoleRecord.name == request.name)
                )
            )
            if existing is not None:
                raise ResourceConflictError("Role slug or name already exists")
            session.add(record)
            await session.commit()
        response = self._role_response(record, 0)
        await self._audit.record(
            actor=actor,
            action="role.create",
            resource_type="role",
            resource_id=record.slug,
            outcome="success",
            after=response.model_dump(mode="json"),
        )
        return response

    async def update_role(
        self, slug: str, request: UpdateRoleRequest, *, actor: AuditActor
    ) -> RoleResponse:
        if slug == Role.ADMIN.value:
            raise ResourceConflictError("The administrator role is immutable")
        async with self._sessions() as session:
            record = await session.get(RoleRecord, slug)
            if record is None:
                raise ResourceNotFoundError("Role does not exist")
            before = self._role_response(
                record,
                await session.scalar(
                    select(func.count()).select_from(UserRecord).where(UserRecord.role == slug)
                )
                or 0,
            ).model_dump(mode="json")
            duplicate = await session.scalar(
                select(RoleRecord).where(RoleRecord.name == request.name, RoleRecord.slug != slug)
            )
            if duplicate is not None:
                raise ResourceConflictError("Role name already exists")
            record.name = request.name
            record.description = request.description
            record.permissions = sorted({item.value for item in request.permissions})
            record.updated_at = datetime.now(UTC)
            await session.commit()
            user_count = (
                await session.scalar(
                    select(func.count()).select_from(UserRecord).where(UserRecord.role == slug)
                )
                or 0
            )
        response = self._role_response(record, user_count)
        await self._audit.record(
            actor=actor,
            action="role.update",
            resource_type="role",
            resource_id=slug,
            outcome="success",
            before=before,
            after=response.model_dump(mode="json"),
        )
        return response

    async def delete_role(self, slug: str, *, actor: AuditActor) -> None:
        async with self._sessions() as session:
            record = await session.get(RoleRecord, slug)
            if record is None:
                raise ResourceNotFoundError("Role does not exist")
            if record.is_system:
                raise ResourceConflictError("System roles cannot be deleted")
            user_count = (
                await session.scalar(
                    select(func.count()).select_from(UserRecord).where(UserRecord.role == slug)
                )
                or 0
            )
            if user_count:
                raise ResourceConflictError("Role is still assigned to users")
            before = self._role_response(record, 0).model_dump(mode="json")
            await session.execute(delete(RoleRecord).where(RoleRecord.slug == slug))
            await session.commit()
        await self._audit.record(
            actor=actor,
            action="role.delete",
            resource_type="role",
            resource_id=slug,
            outcome="success",
            before=before,
        )

    @classmethod
    def _role_response(cls, role: RoleRecord, user_count: int) -> RoleResponse:
        return RoleResponse(
            slug=role.slug,
            name=role.name,
            description=role.description,
            permissions=sorted(cls._permissions(role), key=str),
            is_system=role.is_system,
            user_count=user_count,
            created_at=role.created_at,
            updated_at=role.updated_at,
        )

    async def _assert_not_last_admin(self, session, *, excluding_user_id: str) -> None:
        count = await session.scalar(
            select(func.count())
            .select_from(UserRecord)
            .where(
                UserRecord.role == Role.ADMIN.value,
                UserRecord.is_active.is_(True),
                UserRecord.id != excluding_user_id,
            )
        )
        if not count:
            raise ResourceConflictError(
                "At least one active administrator must remain",
                code=ErrorCode.USER_LAST_ADMIN,
            )

    @staticmethod
    def _token_hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()
