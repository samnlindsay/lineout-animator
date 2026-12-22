"""Load the proposed call format without coupling it to animation or rendering."""

from __future__ import annotations

import math
from collections.abc import Set
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml

from src import config


@dataclass(frozen=True)
class Move:
    actor: str
    target: str
    via: str | None = None
    after_movement: str | None = None
    turn_while_moving: bool = False
    speed: float | None = None
    avoid: tuple[str, ...] = ()
    start_delay: float = 0.0
    overlap_next: bool = False
    backwards: bool = False
    constant_speed: bool = False
    smooth_turn: bool = False
    dummy_jump: bool = False


@dataclass(frozen=True)
class LiftAndJump:
    jumper: str
    lifters: tuple[str, str]
    target: str


@dataclass(frozen=True)
class GroundCatch:
    catcher: str
    binders: tuple[str, str]
    target: str


@dataclass(frozen=True)
class GroundedFeint:
    jumper: str
    supporter: str
    target: str
    overlap_next: bool = False


@dataclass(frozen=True)
class DummyJump:
    jumper: str
    lifter: str
    target: str
    overlap_next: bool = False


@dataclass(frozen=True)
class Throw:
    thrower: str
    receiver: str
    arrive_at: str
    after_staging: bool = False
    after_players: tuple[str, ...] = ()
    speed: float | None = None
    on_trigger_arrival: bool = False


@dataclass(frozen=True)
class ColdMaul:
    carrier: str
    receiver: str
    support_start: str = "after_catch"
    support_routes: tuple[tuple[str, str], ...] = ()
    rear: str | None = None
    preserve_order: bool = False
    support: tuple[str, ...] | None = None
    support_turn_while_moving: bool = False
    receiver_start_with: str | None = None
    support_speed: float | None = None
    late_support: tuple[tuple[str, str], ...] = ()
    support_targets: tuple[tuple[str, str], ...] = ()
    rear_after_support: bool = False
    rear_speed: float | None = None
    support_order: str = "position"
    support_speeds: tuple[tuple[str, float], ...] = ()


@dataclass(frozen=True)
class HotPass:
    carrier: str
    receiver: str
    followers: tuple[str, ...]
    hooker: str


@dataclass(frozen=True)
class FlybyPod:
    receiver: str
    lead: str
    link: str
    finish: str = "15m"
    cleaner: str | None = None
    pull: str | None = None
    lead_start: str = "ball_passes"
    link_approach: str = "curve"


Action = Move | LiftAndJump | GroundCatch | GroundedFeint | DummyJump | Throw | ColdMaul | HotPass | FlybyPod


@dataclass(frozen=True)
class Cue:
    speaker: str
    text: str


@dataclass(frozen=True)
class WalkIn:
    cue: Cue
    cue_fraction: float
    target: str
    speed: float
    prepare: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Phase:
    actions: tuple[Action, ...]
    cue: Cue | None = None


@dataclass(frozen=True)
class CallSpec:
    formation: str
    call: str
    play: str
    roles: tuple[str, ...]
    phases: tuple[Phase, ...]
    trigger: str | None = None
    huddle_call: str | None = None
    shorthand: bool = False
    receiver_join: str = "auto"
    formation_offsets: tuple[tuple[str, float], ...] = ()
    fit_players_at_end: bool | None = None
    trigger_walk_fraction: float = 1.0
    formation_facings: tuple[tuple[str, float], ...] = ()
    walk_in: WalkIn | None = None
    bang: bool = False


def _mapping(value: Any, path: str, required: set[str], optional: Set[str] = frozenset()) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected a mapping")
    missing = required - value.keys()
    extra = value.keys() - required - optional
    if missing:
        raise ValueError(f"{path}: missing fields: {', '.join(sorted(missing))}")
    if extra:
        raise ValueError(f"{path}: unknown fields: {', '.join(sorted(map(str, extra)))}")
    return value


def _text(value: Any, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{path}: expected a non-empty string")
    return value


def _list(value: Any, path: str) -> list:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{path}: expected a non-empty list")
    return value


def _role(value: Any, path: str, roles: set[str]) -> str:
    role = _text(value, path)
    if role not in roles:
        raise ValueError(f"{path}: unknown role {role!r}")
    return role


def _action(value: Any, path: str, roles: set[str]) -> Action:
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected a mapping")
    kind = _text(value.get("action"), f"{path}.action")
    if kind == "move":
        data = _mapping(
            value, path, {"action", "actor", "to"},
            {"via", "after_movement", "turn_while_moving", "speed", "avoid", "start_delay", "overlap_next",
             "backwards", "constant_speed", "smooth_turn", "dummy_jump"},
        )
        actor = _role(data["actor"], f"{path}.actor", roles)
        after = _role(data["after_movement"], f"{path}.after_movement", roles) if "after_movement" in data else None
        if after == actor:
            raise ValueError(f"{path}.after_movement: actor cannot depend on their own movement")
        turn_while_moving = data.get("turn_while_moving", False)
        if not isinstance(turn_while_moving, bool):
            raise ValueError(f"{path}.turn_while_moving: expected a boolean")
        backwards = data.get("backwards", False)
        if not isinstance(backwards, bool):
            raise ValueError(f"{path}.backwards: expected a boolean")
        if backwards and "via" in data:
            raise ValueError(f"{path}.backwards: curved routes are not supported")
        constant_speed = data.get("constant_speed", False)
        if not isinstance(constant_speed, bool):
            raise ValueError(f"{path}.constant_speed: expected a boolean")
        if backwards and constant_speed:
            raise ValueError(f"{path}.backwards: constant_speed conflicts with acceleration")
        smooth_turn = data.get("smooth_turn", False)
        if not isinstance(smooth_turn, bool) or (smooth_turn and not turn_while_moving):
            raise ValueError(f"{path}.smooth_turn: expected a boolean and requires turn_while_moving")
        dummy_jump = data.get("dummy_jump", False)
        if not isinstance(dummy_jump, bool):
            raise ValueError(f"{path}.dummy_jump: expected a boolean")
        if dummy_jump and data.get("via") not in {"dummy_exit", "sidestep"}:
            raise ValueError(f"{path}.dummy_jump: requires the dummy_exit or sidestep route")
        speed = data.get("speed")
        max_speed = config.SPEC_HOT_RECEIVER_SPEED_MPS if actor == "9" else config.PLAYER_MAX_SPEED_MPS
        if speed is not None and (isinstance(speed, bool) or not isinstance(speed, (int, float))
                                  or not 0 < speed <= max_speed):
            raise ValueError(f"{path}.speed: expected a positive speed no greater than the player maximum")
        delay = data.get("start_delay", 0.0)
        if isinstance(delay, bool) or not isinstance(delay, (int, float)) or not 0 <= delay < float("inf"):
            raise ValueError(f"{path}.start_delay: expected a non-negative finite duration")
        overlap_next = data.get("overlap_next", False)
        if not isinstance(overlap_next, bool):
            raise ValueError(f"{path}.overlap_next: expected a boolean")
        avoid = tuple(
            _role(role, f"{path}.avoid[{i}]", roles)
            for i, role in enumerate(_list(data["avoid"], f"{path}.avoid"))
        ) if "avoid" in data else ()
        if avoid and (not after or actor in avoid or after in avoid or len(set(avoid)) != len(avoid)):
            raise ValueError(f"{path}.avoid: expected distinct additional roles and after_movement")
        return Move(
            actor=actor,
            target=_text(data["to"], f"{path}.to"),
            via=_text(data["via"], f"{path}.via") if "via" in data else None,
            after_movement=after,
            turn_while_moving=turn_while_moving,
            speed=float(speed) if speed is not None else None,
            avoid=avoid,
            start_delay=float(delay),
            overlap_next=overlap_next,
            backwards=backwards,
            constant_speed=constant_speed,
            smooth_turn=smooth_turn,
            dummy_jump=dummy_jump,
        )
    if kind in {"lift_and_jump", "ground_catch"}:
        person = "jumper" if kind == "lift_and_jump" else "catcher"
        supporters = "lifters" if kind == "lift_and_jump" else "binders"
        data = _mapping(value, path, {"action", person, supporters, "target"})
        jumper = _role(data[person], f"{path}.{person}", roles)
        lifters = tuple(
            _role(item, f"{path}.{supporters}[{i}]", roles)
            for i, item in enumerate(_list(data[supporters], f"{path}.{supporters}"))
        )
        if len(lifters) != 2 or len({jumper, *lifters}) != 3:
            if kind == "lift_and_jump":
                raise ValueError(f"{path}: a jump needs two distinct lifters and a different jumper")
            raise ValueError(f"{path}: the catcher and two supporting players must be distinct")
        target = _text(data["target"], f"{path}.target")
        if kind == "ground_catch":
            return GroundCatch(jumper, (lifters[0], lifters[1]), target)
        return LiftAndJump(jumper, (lifters[0], lifters[1]), target)
    if kind == "grounded_feint":
        data = _mapping(value, path, {"action", "jumper", "supporter", "target"}, {"overlap_next"})
        jumper = _role(data["jumper"], f"{path}.jumper", roles)
        supporter = _role(data["supporter"], f"{path}.supporter", roles)
        if jumper == supporter:
            raise ValueError(f"{path}: feint jumper and supporter must differ")
        overlap_next = data.get("overlap_next", False)
        if not isinstance(overlap_next, bool):
            raise ValueError(f"{path}.overlap_next: expected a boolean")
        return GroundedFeint(jumper, supporter, _text(data["target"], f"{path}.target"), overlap_next)
    if kind == "dummy_jump":
        data = _mapping(value, path, {"action", "jumper", "lifter", "target"}, {"overlap_next"})
        jumper = _role(data["jumper"], f"{path}.jumper", roles)
        lifter = _role(data["lifter"], f"{path}.lifter", roles)
        if jumper == lifter:
            raise ValueError(f"{path}: dummy jumper and lifter must differ")
        overlap_next = data.get("overlap_next", False)
        if not isinstance(overlap_next, bool):
            raise ValueError(f"{path}.overlap_next: expected a boolean")
        return DummyJump(jumper, lifter, _text(data["target"], f"{path}.target"), overlap_next)
    if kind == "throw":
        data = _mapping(value, path, {"action", "from", "to", "arrive_at"}, {"after_staging", "after_players", "speed", "on_trigger_arrival"})
        thrower = _role(data["from"], f"{path}.from", roles)
        receiver = _role(data["to"], f"{path}.to", roles)
        if thrower == receiver:
            raise ValueError(f"{path}: thrower and receiver must differ")
        arrive_at = _text(data["arrive_at"], f"{path}.arrive_at")
        if arrive_at not in {"jump_peak", "ground_catch"}:
            raise ValueError(f"{path}.arrive_at: expected 'jump_peak' or 'ground_catch'")
        after_staging = data.get("after_staging", False)
        if not isinstance(after_staging, bool):
            raise ValueError(f"{path}.after_staging: expected a boolean")
        after_players = tuple(
            _role(role, f"{path}.after_players[{i}]", roles)
            for i, role in enumerate(_list(data["after_players"], f"{path}.after_players"))
        ) if "after_players" in data else ()
        if len(set(after_players)) != len(after_players) or thrower in after_players or receiver in after_players:
            raise ValueError(f"{path}.after_players: expected distinct non-throwing players outside the jumping role")
        speed = data.get("speed")
        if speed is not None and (isinstance(speed, bool) or not isinstance(speed, (int, float))
                                  or not config.BALL_MIN_SPEED_MPS <= speed <= config.BALL_MAX_SPEED_MPS):
            raise ValueError(f"{path}.speed: expected a speed within the configured ball speed bounds")
        on_trigger_arrival = data.get("on_trigger_arrival", False)
        if not isinstance(on_trigger_arrival, bool):
            raise ValueError(f"{path}.on_trigger_arrival: expected a boolean")
        if on_trigger_arrival and (arrive_at != "jump_peak" or after_staging or after_players or speed is not None):
            raise ValueError(f"{path}.on_trigger_arrival: requires a jump_peak throw without other timing options")
        return Throw(thrower, receiver, arrive_at, after_staging, after_players,
                     float(speed) if speed is not None else None, on_trigger_arrival)
    if kind == "cold_maul":
        data = _mapping(
            value, path, {"action", "carrier", "receiver"},
            {"support_start", "support_routes", "rear", "preserve_order", "support", "support_turn_while_moving",
             "receiver_start_with", "support_speed", "late_support", "support_targets", "rear_after_support",
             "rear_speed", "support_order", "support_speeds"},
        )
        carrier = _role(data["carrier"], f"{path}.carrier", roles)
        receiver = _role(data["receiver"], f"{path}.receiver", roles)
        if carrier == receiver:
            raise ValueError(f"{path}: carrier and receiver must differ")
        rear = _role(data["rear"], f"{path}.rear", roles) if "rear" in data else None
        if rear in {carrier, receiver}:
            raise ValueError(f"{path}: rear player must differ from carrier and receiver")
        rear_after_support = data.get("rear_after_support", False)
        if not isinstance(rear_after_support, bool) or (rear_after_support and rear is None):
            raise ValueError(f"{path}.rear_after_support: expected a boolean and a rear player")
        rear_speed = data.get("rear_speed")
        max_rear_speed = config.SPEC_HOOKER_MAUL_SPEED_MPS if rear == "hooker" else config.PLAYER_MAX_SPEED_MPS
        if rear_speed is not None and (
            rear is None or isinstance(rear_speed, bool) or not isinstance(rear_speed, (int, float))
            or not 0 < rear_speed <= max_rear_speed
        ):
            raise ValueError(f"{path}.rear_speed: expected a rear player and a positive speed within the player maximum")
        support_start = _text(data.get("support_start", "after_catch"), f"{path}.support_start")
        if support_start not in {"after_catch", "after_rip", "throw_release", "ball_passes", "movement"}:
            raise ValueError(f"{path}.support_start: expected 'after_catch', 'after_rip', 'throw_release', 'ball_passes' or 'movement'")
        routes = data.get("support_routes", {})
        if not isinstance(routes, dict):
            raise ValueError(f"{path}.support_routes: expected a mapping")
        support_routes = tuple(
            (_role(role, f"{path}.support_routes", roles), _text(route, f"{path}.support_routes.{role}"))
            for role, route in routes.items()
        )
        preserve_order = data.get("preserve_order", False)
        if not isinstance(preserve_order, bool):
            raise ValueError(f"{path}.preserve_order: expected a boolean")
        if "support" in data and not isinstance(data["support"], list):
            raise ValueError(f"{path}.support: expected a list")
        support = tuple(
            _role(role, f"{path}.support[{i}]", roles)
            for i, role in enumerate(data["support"])
        ) if "support" in data else None
        if support is not None and (len(set(support)) != len(support) or {carrier, receiver, rear} & set(support)):
            raise ValueError(f"{path}.support: support players must be distinct from each other and the maul participants")
        if support is not None and preserve_order:
            raise ValueError(f"{path}: explicit support cannot be combined with preserve_order")
        support_order = _text(data.get("support_order", "position"), f"{path}.support_order")
        if support_order not in {"position", "listed"} or (support_order == "listed" and support is None):
            raise ValueError(f"{path}.support_order: expected 'position' or 'listed' with explicit support")
        targets = data.get("support_targets", {})
        if not isinstance(targets, dict):
            raise ValueError(f"{path}.support_targets: expected a mapping")
        support_targets = tuple(
            (_role(role, f"{path}.support_targets", roles), _text(target, f"{path}.support_targets.{role}"))
            for role, target in targets.items()
        )
        if support is not None and set(targets) - set(support):
            raise ValueError(f"{path}.support_targets: targets must name support players")
        turn_while_moving = data.get("support_turn_while_moving", False)
        if not isinstance(turn_while_moving, bool):
            raise ValueError(f"{path}.support_turn_while_moving: expected a boolean")
        receiver_start_with = (
            _role(data["receiver_start_with"], f"{path}.receiver_start_with", roles)
            if "receiver_start_with" in data else None
        )
        if receiver_start_with == receiver:
            raise ValueError(f"{path}.receiver_start_with: expected a different player")
        support_speed = data.get("support_speed")
        if support_speed is not None and (
            isinstance(support_speed, bool) or not isinstance(support_speed, (int, float))
            or not 0 < support_speed <= config.PLAYER_MAX_SPEED_MPS
        ):
            raise ValueError(f"{path}.support_speed: expected a positive speed within the player maximum")
        speeds = data.get("support_speeds", {})
        if not isinstance(speeds, dict):
            raise ValueError(f"{path}.support_speeds: expected a mapping")
        support_speeds = []
        for role, speed in speeds.items():
            role = _role(role, f"{path}.support_speeds", roles)
            if support is not None and role not in support:
                raise ValueError(f"{path}.support_speeds: speeds must name support players")
            if (isinstance(speed, bool) or not isinstance(speed, (int, float))
                    or not 0 < speed <= config.PLAYER_MAX_SPEED_MPS):
                raise ValueError(f"{path}.support_speeds.{role}: expected a positive speed within the player maximum")
            support_speeds.append((role, float(speed)))
        late = data.get("late_support", {})
        if not isinstance(late, dict):
            raise ValueError(f"{path}.late_support: expected a mapping")
        late_support = tuple(
            (_role(role, f"{path}.late_support", roles), _text(position, f"{path}.late_support.{role}"))
            for role, position in late.items()
        )
        if late_support and (not rear or {carrier, receiver, rear, *(support or ())} & set(late)):
            raise ValueError(f"{path}.late_support: requires a rear player and distinct support roles")
        if any(position not in {"rear_right", "behind_rear"} for _, position in late_support):
            raise ValueError(f"{path}.late_support: expected rear_right or behind_rear")
        if len({position for _, position in late_support}) != len(late_support):
            raise ValueError(f"{path}.late_support: positions must be distinct")
        if rear_after_support and late_support:
            raise ValueError(f"{path}: rear_after_support cannot be combined with late_support")
        return ColdMaul(carrier, receiver, support_start, support_routes, rear, preserve_order, support,
                        turn_while_moving, receiver_start_with, support_speed, late_support, support_targets,
                        rear_after_support, float(rear_speed) if rear_speed is not None else None,
                        support_order, tuple(support_speeds))
    if kind == "hot_pass":
        data = _mapping(value, path, {"action", "carrier", "receiver", "followers", "hooker"})
        carrier = _role(data["carrier"], f"{path}.carrier", roles)
        receiver = _role(data["receiver"], f"{path}.receiver", roles)
        hooker = _role(data["hooker"], f"{path}.hooker", roles)
        if not isinstance(data["followers"], list):
            raise ValueError(f"{path}.followers: expected a list")
        followers = tuple(
            _role(role, f"{path}.followers[{i}]", roles)
            for i, role in enumerate(data["followers"])
        )
        participants = (carrier, receiver, hooker, *followers)
        if len(set(participants)) != len(participants):
            raise ValueError(f"{path}: hot pass participants must be distinct")
        return HotPass(carrier, receiver, followers, hooker)
    if kind == "flyby_pod":
        data = _mapping(value, path, {"action", "receiver", "lead", "link"},
                        {"finish", "cleaner", "pull", "lead_start", "link_approach"})
        receiver = _role(data["receiver"], f"{path}.receiver", roles)
        lead = _role(data["lead"], f"{path}.lead", roles)
        link = _role(data["link"], f"{path}.link", roles)
        cleaner = _role(data["cleaner"], f"{path}.cleaner", roles) if "cleaner" in data else None
        pull = _role(data["pull"], f"{path}.pull", roles) if "pull" in data else None
        participants = (receiver, lead, link, *(role for role in (cleaner, pull) if role is not None))
        if len(set(participants)) != len(participants):
            raise ValueError(f"{path}: flyby pod players must be distinct")
        finish = _text(data.get("finish", "15m"), f"{path}.finish")
        if finish not in config.SPEC_FLYBY_FINISH_X and finish != "jump-relative":
            raise ValueError(f"{path}.finish: unknown flyby finish {finish!r}")
        lead_start = _text(data.get("lead_start", "ball_passes"), f"{path}.lead_start")
        if lead_start not in {"ball_passes", "throw_release"}:
            raise ValueError(f"{path}.lead_start: expected 'ball_passes' or 'throw_release'")
        link_approach = _text(data.get("link_approach", "curve"), f"{path}.link_approach")
        if link_approach not in {"curve", "retreat"}:
            raise ValueError(f"{path}.link_approach: expected 'curve' or 'retreat'")
        return FlybyPod(receiver, lead, link, finish, cleaner, pull, lead_start, link_approach)
    raise ValueError(f"{path}.action: unsupported action {kind!r}")


def _participants(action: Action) -> tuple[str, ...]:
    if isinstance(action, Move):
        return (action.actor,)
    if isinstance(action, LiftAndJump):
        return (action.jumper, *action.lifters)
    if isinstance(action, GroundCatch):
        return (action.catcher, *action.binders)
    if isinstance(action, GroundedFeint):
        return (action.jumper, action.supporter)
    if isinstance(action, DummyJump):
        return (action.jumper, action.lifter)
    if isinstance(action, Throw):
        return (action.thrower,)
    if isinstance(action, HotPass):
        return (action.carrier, action.receiver, action.hooker, *action.followers)
    if isinstance(action, FlybyPod):
        return (action.receiver, action.lead, action.link, *(role for role in (action.cleaner, action.pull) if role))
    return (action.carrier, action.receiver, action.rear) if action.rear else (action.carrier, action.receiver)


def parse_call_spec(value: Any) -> CallSpec:
    data = _mapping(
        value, "call", {"formation", "play", "roles", "sequence"},
        {"call", "trigger", "huddle_call", "shorthand", "receiver_join", "formation_offsets",
         "fit_players_at_end", "trigger_walk_fraction", "formation_facings", "walk_in"},
    )
    fit_players_at_end = data.get("fit_players_at_end")
    if "fit_players_at_end" in data and not isinstance(fit_players_at_end, bool):
        raise ValueError("fit_players_at_end: expected a boolean")
    walk_fraction = data.get("trigger_walk_fraction", 1.0)
    if (isinstance(walk_fraction, bool) or not isinstance(walk_fraction, (int, float))
            or not math.isfinite(walk_fraction) or not 0 < walk_fraction <= 1):
        raise ValueError("trigger_walk_fraction: expected a number greater than zero and at most one")
    formation = _text(data["formation"], "formation")
    shorthand = data.get("shorthand", False)
    if not isinstance(shorthand, bool):
        raise ValueError("shorthand: expected a boolean")
    if shorthand:
        if formation not in config.DEFAULT_FORMATION_CALLS:
            raise ValueError(f"shorthand: no default call for formation {formation!r}")
        call = config.DEFAULT_FORMATION_CALLS[formation]
        if "call" in data and _text(data["call"], "call.call") != call:
            raise ValueError(f"shorthand: {formation} defaults to call {call}")
    elif "call" in data:
        call = _text(data["call"], "call.call")
    else:
        raise ValueError("call: missing fields: call")
    play = _text(data["play"], "play")
    if play not in {"hot", "cold", "flyby"}:
        raise ValueError(f"play: unsupported play {play!r}")

    roles = tuple(_text(role, f"roles[{i}]") for i, role in enumerate(_list(data["roles"], "roles")))
    if len(set(roles)) != len(roles):
        raise ValueError("roles: duplicate role")
    role_set = set(roles)
    offsets_data = data.get("formation_offsets", {})
    if not isinstance(offsets_data, dict):
        raise ValueError("formation_offsets: expected a mapping")
    offsets = []
    for role, offset in offsets_data.items():
        role = _role(role, "formation_offsets", role_set)
        if isinstance(offset, bool) or not isinstance(offset, (int, float)) or not math.isfinite(offset):
            raise ValueError(f"formation_offsets.{role}: expected a finite number")
        offsets.append((role, float(offset)))
    facings_data = data.get("formation_facings", {})
    if not isinstance(facings_data, dict):
        raise ValueError("formation_facings: expected a mapping")
    facings = []
    for role, facing in facings_data.items():
        role = _role(role, "formation_facings", role_set)
        if isinstance(facing, bool) or not isinstance(facing, (int, float)) or not math.isfinite(facing):
            raise ValueError(f"formation_facings.{role}: expected a finite number")
        facings.append((role, float(facing)))
    trigger = _role(data["trigger"], "trigger", role_set) if "trigger" in data else None
    if walk_fraction < 1 and not trigger:
        raise ValueError("trigger_walk_fraction: requires a trigger")
    walk_in = None
    if "walk_in" in data:
        if not trigger or walk_fraction != 1:
            raise ValueError("walk_in requires a complete trigger walk")
        walk_data = _mapping(data["walk_in"], "walk_in", {"cue", "cue_fraction", "target", "speed", "prepare"})
        cue_data = _mapping(walk_data["cue"], "walk_in.cue", {"speaker", "text"})
        cue = Cue(_role(cue_data["speaker"], "walk_in.cue.speaker", role_set),
                  _text(cue_data["text"], "walk_in.cue.text"))
        fraction = walk_data["cue_fraction"]
        if (isinstance(fraction, bool) or not isinstance(fraction, (int, float))
                or not math.isfinite(fraction) or not 0 < fraction < 1):
            raise ValueError("walk_in.cue_fraction: expected a number between zero and one")
        speed = walk_data["speed"]
        if (isinstance(speed, bool) or not isinstance(speed, (int, float))
                or not math.isfinite(speed) or not 0 < speed <= config.PLAYER_MAX_SPEED_MPS):
            raise ValueError("walk_in.speed: expected a positive speed within the player maximum")
        preparations = walk_data["prepare"]
        if not isinstance(preparations, dict):
            raise ValueError("walk_in.prepare: expected a mapping")
        prepare = tuple(
            (_role(role, "walk_in.prepare", role_set), _text(target, f"walk_in.prepare.{role}"))
            for role, target in preparations.items()
        )
        if any(role == trigger for role, _ in prepare):
            raise ValueError("walk_in.prepare cannot move the trigger")
        walk_in = WalkIn(cue, float(fraction), _text(walk_data["target"], "walk_in.target"), float(speed), prepare)
    huddle_call = _text(data["huddle_call"], "huddle_call") if "huddle_call" in data else None
    if huddle_call and not trigger:
        raise ValueError("huddle_call requires a trigger")
    if shorthand and (not trigger or huddle_call):
        raise ValueError("shorthand requires a trigger and cannot include huddle_call")
    if not shorthand and config.DEFAULT_FORMATION_CALLS.get(formation) == call:
        raise ValueError(f"{formation} {call} must use shorthand")
    receiver_join = _text(data.get("receiver_join", "auto"), "receiver_join")
    if receiver_join not in {"auto", "manual"}:
        raise ValueError("receiver_join: expected 'auto' or 'manual'")
    if receiver_join == "manual" and ("9" not in role_set or not (huddle_call or shorthand)):
        raise ValueError("receiver_join: manual requires a 9 and a huddle or shorthand opening")
    phases = []
    for i, raw in enumerate(_list(data["sequence"], "sequence")):
        path = f"sequence[{i}]"
        phase = _mapping(raw, path, {"parallel"}, {"cue"})
        cue = None
        if "cue" in phase:
            cue_data = _mapping(phase["cue"], f"{path}.cue", {"speaker", "text"})
            cue = Cue(
                _role(cue_data["speaker"], f"{path}.cue.speaker", role_set),
                _text(cue_data["text"], f"{path}.cue.text"),
            )
        actions = tuple(
            _action(item, f"{path}.parallel[{j}]", role_set)
            for j, item in enumerate(_list(phase["parallel"], f"{path}.parallel"))
        )
        participants = [role for action in actions for role in _participants(action)]
        if len(set(participants)) != len(participants):
            raise ValueError(f"{path}: a role cannot perform two actions in parallel")
        moving_roles = {action.actor for action in actions if isinstance(action, Move)}
        for action in actions:
            if isinstance(action, Move) and action.after_movement and action.after_movement not in moving_roles:
                raise ValueError(f"{path}: after_movement must reference a move in the same phase")
            if isinstance(action, Move) and set(action.avoid) - moving_roles:
                raise ValueError(f"{path}: avoid must reference moves in the same phase")
            if isinstance(action, Throw):
                if action.on_trigger_arrival and not walk_in:
                    raise ValueError(f"{path}: on_trigger_arrival requires walk_in")
                matched = any(
                    (action.arrive_at == "jump_peak" and isinstance(other, LiftAndJump)
                     and other.jumper == action.receiver)
                    or (action.arrive_at == "ground_catch" and isinstance(other, GroundCatch)
                        and other.catcher == action.receiver)
                    for other in actions
                )
                if not matched:
                    if action.arrive_at == "jump_peak":
                        raise ValueError(f"{path}: jump_peak throw must target a jumper in the same phase")
                    raise ValueError(f"{path}: ground_catch throw must target a catcher in the same phase")
            if isinstance(action, ColdMaul) and play not in {"cold", "flyby"}:
                raise ValueError(f"{path}: cold_maul requires the cold play or flyby play")
            if isinstance(action, HotPass) and play != "hot":
                raise ValueError(f"{path}: hot_pass requires the hot play")
            if isinstance(action, FlybyPod) and play != "flyby":
                raise ValueError(f"{path}: flyby_pod requires the flyby play")
        phases.append(Phase(actions, cue))
    if shorthand:
        jumps = [action for phase in phases for action in phase.actions if isinstance(action, LiftAndJump)]
        if len(jumps) != 1 or jumps[0].target != call:
            raise ValueError(f"shorthand: sequence must contain one jump at default call {call}")
    if receiver_join == "manual" and not any(
        isinstance(action, Move) and action.actor == "9" for phase in phases for action in phase.actions
    ):
        raise ValueError("receiver_join: manual requires a move for 9")
    return CallSpec(formation, call, play, roles, tuple(phases), trigger, huddle_call, shorthand,
                    receiver_join, tuple(offsets), fit_players_at_end, float(walk_fraction), tuple(facings), walk_in)


def load_call_spec(path: str | Path) -> CallSpec:
    with open(path, encoding="utf-8") as file:
        return parse_call_spec(yaml.safe_load(file))


def with_bang(spec: CallSpec) -> CallSpec:
    supported = {
        ("5-man-split", "cold"), ("5-man-split", "hot"), ("5-man-split", "flyby"),
        ("5-man-squeeze", "cold"), ("5-man-squeeze", "hot"), ("5-man-squeeze", "flyby"),
        ("7-man-squeeze", "cold"), ("7-man-squeeze", "flyby"),
    }
    if (spec.formation, spec.play) not in supported or spec.trigger != "J2":
        raise ValueError("Bang is not supported for this formation, play and trigger")
    path = Path(__file__).resolve().parent.parent / "bang_specs" / f"{spec.formation}-{spec.play}.yaml"
    override = load_call_spec(path)
    if (override.formation != spec.formation or override.play != spec.play
            or override.trigger != spec.trigger or override.walk_in is None):
        raise ValueError("Bang specification does not match the selected formation, play and trigger")
    if set(spec.roles) != set(override.roles):
        raise ValueError("Bang requires the standard formation roles for the selected play")
    return replace(spec, phases=override.phases, walk_in=override.walk_in, trigger_walk_fraction=1.0, bang=True)
