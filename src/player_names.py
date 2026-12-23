"""Load and validate optional attacking-player labels."""

from pathlib import Path

import yaml


DEFAULT_PLAYER_NAMES = Path("player_names.yaml")
PLAYER_ROLES = frozenset({"hooker", "L1", "L2", "J1", "J2", "J3", "R", "9", "F"})


def load_player_names(path: str | Path) -> dict[str, str]:
    path = Path(path)
    with path.open(encoding="utf-8") as file:
        names = yaml.safe_load(file)
    if not isinstance(names, dict):
        raise ValueError(f"{path}: player names must be a mapping of roles to names")
    for role, name in names.items():
        if not isinstance(role, str) or role not in PLAYER_ROLES:
            raise ValueError(f"{path}: unknown role {role!r} (quote the role '9' in YAML)")
        if not isinstance(name, str) or not name.strip() or "\n" in name or "\r" in name:
            raise ValueError(f"{path}: name for {role} must be a non-empty single-line string")
    return {role: name.strip() for role, name in names.items()}


def validate_player_names(names: dict[str, str], roles: tuple[str, ...] | list[str]) -> None:
    missing = sorted(set(roles) - names.keys())
    if missing:
        raise ValueError(f"Missing player names for roles: {', '.join(missing)}")
