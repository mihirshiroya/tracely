"""Cumulative project role permissions shared by authenticated API routes."""

roles = ("viewer", "reviewer", "engineer", "admin")


def permits(role, minimum):
    return (
        role in roles and minimum in roles and roles.index(role) >= roles.index(minimum)
    )
