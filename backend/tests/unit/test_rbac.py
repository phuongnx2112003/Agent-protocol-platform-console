from agent_platform.security.models import ROLE_PERMISSIONS, Permission, Role


def test_viewer_cannot_modify_agent_definitions() -> None:
    permissions = ROLE_PERMISSIONS[Role.VIEWER]
    assert Permission.AGENTS_READ in permissions
    assert Permission.AGENTS_WRITE not in permissions
    assert Permission.AGENTS_DELETE not in permissions


def test_editor_cannot_delete_agents_or_manage_users() -> None:
    permissions = ROLE_PERMISSIONS[Role.EDITOR]
    assert Permission.AGENTS_WRITE in permissions
    assert Permission.AGENTS_DELETE not in permissions
    assert Permission.USERS_WRITE not in permissions


def test_admin_has_all_permissions() -> None:
    assert ROLE_PERMISSIONS[Role.ADMIN] == frozenset(Permission)


def test_only_admin_can_manage_database_roles_by_default() -> None:
    assert Permission.ROLES_READ not in ROLE_PERMISSIONS[Role.EDITOR]
    assert Permission.ROLES_WRITE not in ROLE_PERMISSIONS[Role.EDITOR]
    assert Permission.ROLES_READ in ROLE_PERMISSIONS[Role.ADMIN]
    assert Permission.ROLES_WRITE in ROLE_PERMISSIONS[Role.ADMIN]
