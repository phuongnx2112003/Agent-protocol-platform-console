from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import func, select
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
    CreateUserRequest,
    Principal,
    Role,
    TokenResponse,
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
    def _user_response(user: UserRecord) -> UserResponse:
        return UserResponse(
            id=user.id,
            username=user.username,
            email=user.email,
            display_name=user.display_name,
            role=Role(user.role),
            is_active=user.is_active,
            permissions=sorted(ROLE_PERMISSIONS[Role(user.role)], key=str),
            created_at=user.created_at,
            updated_at=user.updated_at,
        )

    @staticmethod
    def _principal(user: UserRecord) -> Principal:
        role = Role(user.role)
        return Principal(
            user_id=user.id,
            username=user.username,
            display_name=user.display_name,
            role=role,
            permissions=ROLE_PERMISSIONS[role],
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
        await self.create_user(
            CreateUserRequest(
                username=username,
                password=password,
                email=email,
                display_name=display_name,
                role=Role.ADMIN,
            ),
            actor=AuditActor(username="bootstrap", role="system"),
        )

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
        principal = self._principal(user)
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
                user=self._user_response(user),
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
            record = await session.get(AuthSessionRecord, session_id)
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
                    expires_at=datetime.now(UTC)
                    + timedelta(seconds=self._tokens.refresh_seconds),
                    revoked_at=None,
                    created_at=datetime.now(UTC),
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
            )
            await session.commit()
        principal = self._principal(user)
        return (
            TokenResponse(
                access_token=self._tokens.create_access_token(principal),
                expires_in=self._tokens.access_seconds,
                user=self._user_response(user),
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

    async def list_users(self) -> list[UserResponse]:
        async with self._sessions() as session:
            users = (await session.scalars(select(UserRecord).order_by(UserRecord.username))).all()
        return [self._user_response(item) for item in users]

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
            role=request.role.value,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        try:
            async with self._sessions() as session:
                existing = await session.scalar(
                    select(UserRecord).where(
                        (UserRecord.username == request.username)
                        | (
                            UserRecord.email == str(request.email)
                            if request.email
                            else False
                        )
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
        response = self._user_response(user)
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
            before = self._user_response(user).model_dump(mode="json")
            if request.role is not None:
                if user.role == Role.ADMIN.value and request.role != Role.ADMIN:
                    await self._assert_not_last_admin(session, excluding_user_id=user.id)
                user.role = request.role.value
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
            user.updated_at = datetime.now(UTC)
            await session.commit()
        response = self._user_response(user)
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
