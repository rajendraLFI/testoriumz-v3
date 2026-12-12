"""Role -> capabilities. The current product's matrix, as the starting design
(decision 0004, A8; decision 0001, V-C).

Capabilities, not a role rank: a BA edits requirements but must not execute against live
systems; a tester executes but must not manage integrations. Routes name the capability
they need, never a role.
"""

from __future__ import annotations

from typing import Literal

CAPABILITIES: tuple[str, ...] = (
    "view",
    "manage_requirements",
    "generate_plan",
    "explore",
    "execute",
    "edit_cases",
    "manage_projects",
    "manage_members",
    "manage_credentials",
    "manage_integrations",
    "manage_users",
)
ROLES: tuple[str, ...] = ("admin", "BA", "tester", "user")
# The same four, as a type for request bodies. A test keeps the two in step.
Role = Literal["admin", "BA", "tester", "user"]

_MATRIX: dict[str, frozenset[str]] = {
    "admin": frozenset(CAPABILITIES),
    "BA": frozenset(
        {"view", "manage_requirements", "generate_plan", "edit_cases", "manage_members"}
    ),
    "tester": frozenset(
        {"view", "generate_plan", "explore", "execute", "edit_cases", "manage_credentials"}
    ),
    "user": frozenset({"view"}),
}


def capabilities_for(role: str) -> frozenset[str]:
    """The capabilities of a role. An unknown role has none."""
    return _MATRIX.get(role, frozenset())


def bypasses_membership(role: str) -> bool:
    """Admins reach every project; everyone else needs a `project_members` row."""
    return role == "admin"
