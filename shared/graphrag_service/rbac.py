"""Role-Based Access Control (RBAC) for the GraphRAG API.

Roles:
    ADMIN      — full access including settings and ontology management
    ANALYST    — read + RCA queries (default user role)
    PLANNER    — read + RCA + can apply intervention recommendations
    READ_ONLY  — read-only graph and dashboard access
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, status

from .auth import TokenData, get_current_user

ROLE_HIERARCHY: dict[str, int] = {
    "READ_ONLY": 0,
    "ANALYST": 1,
    "PLANNER": 2,
    "ADMIN": 3,
}


def _user_has_role(user: TokenData, required_role: str) -> bool:
    user_level = ROLE_HIERARCHY.get(user.role.upper(), 0)
    required_level = ROLE_HIERARCHY.get(required_role.upper(), 99)
    return user_level >= required_level


def require_role(required_role: str):
    """FastAPI dependency factory — gates a route to users with the required role or above."""

    async def _check(current_user: TokenData = Depends(get_current_user)) -> TokenData:
        if not _user_has_role(current_user, required_role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{required_role}' or above required. Your role: {current_user.role}",
            )
        return current_user

    return _check


# Convenience dependencies
require_analyst = require_role("ANALYST")
require_planner = require_role("PLANNER")
require_admin = require_role("ADMIN")
