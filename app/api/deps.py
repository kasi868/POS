"""FastAPI dependencies for auth and RBAC."""
from dataclasses import dataclass
from typing import Iterable, Optional

from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.roles import Role
from app.core.security import decode_token
from app.core.token_store import is_token_revoked
from app.db.session import get_db
from app.models.org import Staff
from app.permissions.rules import Permission, has_permission

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_PREFIX}/auth/login", auto_error=False
)


@dataclass
class CurrentUser:
    id: int
    role: Role
    business_profile_id: int
    outlet_id: Optional[int]
    staff: Staff


async def get_current_user(
    token: Optional[str] = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> CurrentUser:
    if not token:
        raise UnauthorizedError("Missing bearer token")
    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        raise UnauthorizedError("Invalid or expired token")
    if is_token_revoked(payload.get("jti")):
        raise UnauthorizedError("Token has been revoked")
    staff_id = int(payload["sub"])
    staff = await db.get(Staff, staff_id)
    if not staff or not staff.is_active:
        raise UnauthorizedError("Account not found or inactive")
    return CurrentUser(
        id=staff.id,
        role=Role(staff.role),
        business_profile_id=staff.business_profile_id,
        outlet_id=staff.outlet_id,
        staff=staff,
    )


def require_roles(*allowed: Role):
    """Dependency factory guarding an endpoint to specific roles."""

    allowed_set: Iterable[Role] = set(allowed)

    async def guard(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in allowed_set:
            raise ForbiddenError(
                f"Role '{user.role.value}' may not perform this action"
            )
        return user

    return guard


def require_permissions(*required: Permission):
    """Dependency factory guarding an endpoint by permissions."""

    async def guard(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        missing = [
            permission.value
            for permission in required
            if not has_permission(user.role, permission)
        ]
        if missing:
            raise ForbiddenError(
                f"Missing required permission(s): {', '.join(missing)}"
            )
        return user

    return guard
