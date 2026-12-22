"""
Core data model: the minimal vocabulary that every other module shares.

These objects deliberately know nothing about rugby rules, YAML, or
matplotlib. `Player` is just "a colored, oriented, labeled dot with a
current position and scale". Keeping it dumb is what lets formations,
choreography and rendering evolve independently.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Literal


class Team(str, Enum):
    ATTACK_JUMPER = "ATTACK_JUMPER"
    ATTACK_LIFTER = "ATTACK_LIFTER"
    DEFENCE = "DEFENCE"


@dataclass
class Position:
    x: float
    y: float
    facing_deg: float = 90.0   # 0 = facing +X (toward 15m line), 90 = facing +Y

    def as_tuple(self):
        return (self.x, self.y)


@dataclass
class Player:
    id: str                  # stable internal reference (unique within a lineup)
    role: str                # slot role: "J2", "L1", "hooker", "receiver"/"scrum_half", ...
    team: Team
    pos: Position
    label: str = ""          # text drawn on the icon; defaults to id
    is_caller: bool = False
    scale: float = 1.0

    def __post_init__(self):
        if not self.label:
            self.label = self.id


@dataclass
class Keyframe:
    """A single (time, position, scale) sample for one player."""
    t: float
    pos: Position
    scale: float = 1.0
    ease: str = "linear"     # "linear" | "ease_in_out"


@dataclass(frozen=True)
class BannerHighlight:
    section: Literal["formation", "call", "play"]
    start: float
    end: float
    text_start: int = 0
    text_end: int | None = None
