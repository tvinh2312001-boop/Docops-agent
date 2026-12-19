"""Role normalization and ACL validation helpers."""

from __future__ import annotations

import re

VALID_ROLES: frozenset[str] = frozenset(
    {"legal", "procurement", "finance", "hr", "it", "operations", "admin"}
)
_ROLE_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{1,31}$")


def validate_user_role(role: str) -> str:
    """Validate and normalize a single caller role; rejects unknown or empty roles."""
    normalized = role.strip().lower()
    if normalized not in VALID_ROLES:
        allowed = ", ".join(sorted(VALID_ROLES))
        raise ValueError(f"Invalid role '{role}'. Allowed roles: {allowed}")
    return normalized


def normalize_roles(roles: list[str] | tuple[str, ...]) -> list[str]:
    """Validate, deduplicate, and sort a non-empty list of ACL roles."""
    cleaned: set[str] = set()
    for raw in roles:
        item = raw.strip().lower()
        if not item:
            continue
        if not _ROLE_PATTERN.match(item) or item not in VALID_ROLES:
            allowed = ", ".join(sorted(VALID_ROLES))
            raise ValueError(f"Invalid ACL role '{raw}'. Allowed roles: {allowed}")
        cleaned.add(item)
    if not cleaned:
        raise ValueError("allowed_roles must contain at least one valid role")
    return sorted(cleaned)


def normalize_department(department: str) -> str:
    """Validate and normalize a department identifier."""
    dept = department.strip().lower()
    if not _ROLE_PATTERN.match(dept):
        raise ValueError(f"Invalid department '{department}'")
    return dept
