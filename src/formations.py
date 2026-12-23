"""Formation positions and routes for call specifications."""

import math
from dataclasses import dataclass, replace

from src import config
from src.models import Position


def _line_x_positions(setup_type: str, formation: str) -> dict:
    """
    Return {role: x} for every slot in the line, spaced between the 5m and
    15m markers. `formation` perturbs the even spacing:
      - "spread":  even spacing across the full 5m-15m width (default)
      - "split":   jumpers pulled together toward the centre, lifters held
                   wide near the bookend markers
      - "squeeze": whole line compressed toward the 5m end
    """
    roles = config.LINE_SLOTS[setup_type]
    n = len(roles)
    x_start = config.FIVE_M_LINE + config.LINE_BOOKEND_INSET
    x_end = config.FIFTEEN_M_LINE - config.LINE_BOOKEND_INSET

    def grouped_positions(group_sizes: list[int], intra_spacings: list[float] | None = None) -> list[float]:
        # Keep tight intra-group spacing while distributing remaining width
        # across gaps between groups.
        if intra_spacings is None:
            intra_spacings = [config.FORMATION_GROUP_INTRA_SPACING] * len(group_sizes)
        if len(intra_spacings) != len(group_sizes):
            raise ValueError("intra_spacings must match group_sizes length")

        width = x_end - x_start
        fixed_width = sum((size - 1) * spacing for size, spacing in zip(group_sizes, intra_spacings))
        gap_count = max(len(group_sizes) - 1, 1)
        inter_gap = max((width - fixed_width) / gap_count, config.FORMATION_GROUP_MIN_INTER_GAP)

        xs_out = []
        x = x_start
        for gi, (size, spacing) in enumerate(zip(group_sizes, intra_spacings)):
            for _ in range(size):
                xs_out.append(x)
                x += spacing
            if gi < len(group_sizes) - 1:
                x += inter_gap - spacing
        return xs_out

    if formation == "squeeze" and setup_type == "5man":
        xs = grouped_positions(
            [1, 3, 1],
            [
                config.FORMATION_GROUP_INTRA_SPACING,
                config.FORMATION_POD_SPACING,
                config.FORMATION_GROUP_INTRA_SPACING,
            ],
        )
    elif formation == "split" and setup_type == "5man":
        xs = grouped_positions([3, 2])
    elif formation == "squeeze" and setup_type == "7man":
        xs = grouped_positions([2, 3, 2])
    elif formation == "split" and setup_type == "7man":
        xs = grouped_positions([3, 1, 3])
    else:
        xs = [x_start + (x_end - x_start) * i / (n - 1) for i in range(n)]

    return dict(zip(roles, xs))


def slot_positions(setup_cfg: dict) -> dict:
    """Final in-line target position for every line role (Position objects)."""
    setup_type = setup_cfg["type"]
    formation = setup_cfg.get("formation", "spread")
    roles = config.LINE_SLOTS[setup_type]
    xs = _line_x_positions(setup_type, formation)
    facings = (
        config.SLOT_FACING_DEG
        .get(setup_type, {})
        .get(formation, [0.0] * len(roles))
    )
    return {
        role: Position(x=xs[role], y=config.ATTACK_LINE_Y, facing_deg=facing)
        for role, facing in zip(roles, facings)
    }


def call_spec_positions(formation: str, receiver_role: str = "R") -> dict[str, Position]:
    """Positions once the line has formed, before the call's movement."""
    if formation == "7-man-squeeze":
        if receiver_role not in {"R", "9"}:
            raise ValueError(f"Unsupported receiver role: {receiver_role!r}")
        positions = slot_positions({"type": "5man", "formation": "squeeze"})
        positions["L1"] = replace(positions["L1"], x=config.SPEC_7MAN_SQUEEZE_FRONT_X)
        positions["L2"] = replace(positions["L2"], x=config.SPEC_7MAN_SQUEEZE_BACK_X)
        positions["9"] = Position(config.FIVE_M_LINE + config.LINE_BOOKEND_INSET, config.ATTACK_LINE_Y, 180.0)
        positions["F"] = Position(config.FIFTEEN_M_LINE - config.LINE_BOOKEND_INSET, config.ATTACK_LINE_Y, 180.0)
        positions["hooker"] = Position(*config.HOOKER_THROW_POS, 0.0)
        positions["R"] = Position(*config.RECEIVER_FORMATION_POS, config.RECEIVER_FACING_DEG)
        return positions
    if formation not in {"5-man-split", "5-man-squeeze"}:
        raise ValueError(f"Unsupported call-spec formation: {formation!r}")
    positions = slot_positions({"type": "5man", "formation": formation.rsplit("-", 1)[-1]})
    hx, hy = config.HOOKER_THROW_POS
    rx, ry = config.RECEIVER_FORMATION_POS
    positions["hooker"] = Position(hx, hy, 0.0)
    if receiver_role == "9":
        x = config.SPEC_HOT_SQUEEZE_RECEIVER_X if formation == "5-man-squeeze" else positions["J1"].x
        positions["9"] = Position(x, config.ATTACK_LINE_Y - config.SPEC_HOT_RECEIVER_DEPTH_M, 90.0)
    elif receiver_role == "R":
        if formation == "5-man-split":
            rx = config.SPEC_SPLIT_RECEIVER_FORMATION_X
        positions["R"] = Position(rx, ry, config.RECEIVER_FACING_DEG)
    else:
        raise ValueError(f"Unsupported receiver role: {receiver_role!r}")
    return positions


def call_spec_adjusted_positions(
    formation: str, receiver_role: str, offsets: tuple[tuple[str, float], ...],
    facings: tuple[tuple[str, float], ...] = (),
) -> dict[str, Position]:
    positions = call_spec_positions(formation, receiver_role)
    for role, offset in offsets:
        if role not in positions or role in {"hooker", "R"} or not math.isclose(
            positions[role].y, config.ATTACK_LINE_Y, abs_tol=1e-8
        ):
            raise ValueError(f"Formation offset requires a lineout player: {role!r}")
        x = positions[role].x + offset
        if not config.FIVE_M_LINE <= x <= config.FIFTEEN_M_LINE:
            raise ValueError(f"Formation offset places {role} outside the lineout")
        positions[role] = replace(positions[role], x=x)
    for role, facing in facings:
        if role not in positions or role in {"hooker", "R"} or not math.isclose(
            positions[role].y, config.ATTACK_LINE_Y, abs_tol=1e-8
        ):
            raise ValueError(f"Formation facing requires a lineout player: {role!r}")
        positions[role] = replace(positions[role], facing_deg=90.0 - facing)
    on_line = sorted(
        (pos.x, role) for role, pos in positions.items()
        if role != "hooker" and math.isclose(pos.y, config.ATTACK_LINE_Y, abs_tol=1e-8)
    )
    if any(b[0] - a[0] < config.SPEC_MIN_SEPARATION_M - 1e-9 for a, b in zip(on_line, on_line[1:])):
        raise ValueError("Formation offsets do not leave enough player clearance")
    return positions


def call_spec_defenders(formation: str) -> dict[str, Position]:
    call_spec_positions(formation)
    if formation == "7-man-squeeze":
        xs = [
            config.FIVE_M_LINE + config.LINE_BOOKEND_INSET
            + i * (config.FIFTEEN_M_LINE - config.FIVE_M_LINE - 2 * config.LINE_BOOKEND_INSET) / 6
            for i in range(7)
        ]
        facings = (0.0, 270.0, 270.0, 270.0, 270.0, 270.0, 180.0)
        return {
            f"D{i + 1}": Position(x, config.DEFENCE_LINE_Y, facing)
            for i, (x, facing) in enumerate(zip(xs, facings))
        }
    positions = slot_positions({"type": "5man", "formation": "spread"})
    facings = (0.0, 270.0, 270.0, 270.0, 180.0)
    return {
        f"D{i}": Position(positions[role].x, config.DEFENCE_LINE_Y, facing)
        for i, (role, facing) in enumerate(zip(config.LINE_SLOTS["5man"], facings), start=1)
    }


def call_spec_spread_pod(
    formation: str, target_x: float,
) -> tuple[tuple[str, Position], tuple[str, Position], tuple[str, Position]]:
    defenders = call_spec_defenders(formation)
    roles = list(defenders)
    index = min(range(1, len(roles) - 1), key=lambda i: abs(defenders[roles[i]].x - target_x))
    spacing = config.SPEC_POD_PRE_JUMP_HALF_SPACING
    return (
        (roles[index - 1], Position(target_x - spacing, config.DEFENCE_LINE_Y, 0.0)),
        (roles[index], Position(target_x, config.DEFENCE_LINE_Y, 180.0)),
        (roles[index + 1], Position(target_x + spacing, config.DEFENCE_LINE_Y, 180.0)),
    )


@dataclass(frozen=True)
class HingeRoles:
    front_lifter: str
    front_jumper: str
    hinge: str
    middle_jumper: str
    back_lifter: str


def call_spec_hinge_roles(formation: str) -> HingeRoles:
    call_spec_positions(formation)
    if formation == "7-man-squeeze":
        return HingeRoles("D2", "D3", "D4", "D5", "D6")
    return HingeRoles("D1", "D2", "D3", "D4", "D5")


def call_spec_hinge_defenders(formation: str) -> dict[str, Position]:
    roles = call_spec_hinge_roles(formation)
    front = call_spec_jump_x("1", formation)
    middle = call_spec_jump_x("2", formation)
    spacing = config.SPEC_POD_PRE_JUMP_HALF_SPACING
    defenders = {
        roles.front_lifter: Position(front - spacing, config.DEFENCE_LINE_Y, 0.0),
        roles.front_jumper: Position(front, config.DEFENCE_LINE_Y, 180.0),
        roles.hinge: Position((front + middle) / 2, config.DEFENCE_LINE_Y, 270.0),
        roles.middle_jumper: Position(middle, config.DEFENCE_LINE_Y, 180.0),
        roles.back_lifter: Position(middle + spacing, config.DEFENCE_LINE_Y, 180.0),
    }
    if formation == "7-man-squeeze":
        defenders["D1"] = Position(config.FIVE_M_LINE + config.LINE_BOOKEND_INSET, config.DEFENCE_LINE_Y, 270.0)
        defenders["D7"] = Position(config.FIFTEEN_M_LINE - config.LINE_BOOKEND_INSET, config.DEFENCE_LINE_Y, 270.0)
    return defenders


def call_spec_defence_backs() -> dict[str, Position]:
    if (not math.isfinite(config.SPEC_DEFENCE_BACK_DEPTH_M) or config.SPEC_DEFENCE_BACK_DEPTH_M <= 0
            or not math.isfinite(config.SPEC_DEFENCE_NINE_INSET_M)
            or not 0 <= config.SPEC_DEFENCE_NINE_INSET_M < config.FIFTEEN_M_LINE - config.FIVE_M_LINE):
        raise ValueError("Defensive back depth and scrum-half inset are invalid")
    y = config.DEFENCE_LINE_Y + config.SPEC_DEFENCE_BACK_DEPTH_M
    return {
        "D_hooker": Position((config.TOUCHLINE_X + config.FIVE_M_LINE) / 2, y, 270.0),
        "D_scrum_half": Position(config.FIFTEEN_M_LINE - config.SPEC_DEFENCE_NINE_INSET_M, y, 270.0),
    }


def call_spec_target(name: str, formation: str) -> Position:
    if name == "hot_receiver":
        return call_spec_positions(formation, "9")["9"]
    if name == "front_bailout":
        return call_spec_positions(formation)["J1"]
    if name == "five_m_bailout":
        return Position(config.FIVE_M_LINE, config.ATTACK_LINE_Y, 180.0)
    if name == "five_m_bailout_back":
        return Position(config.FIVE_M_LINE + config.SPEC_POD_PRE_JUMP_HALF_SPACING, config.ATTACK_LINE_Y, 180.0)
    token, separator, part = name.partition(".")
    if not separator or token not in config.CALL_TOKEN_X:
        raise ValueError(f"Unknown position target: {name!r}")
    x = call_spec_jump_x(token, formation)
    if part == "receiver":
        return Position(x, config.ATTACK_LINE_Y - config.SPEC_HOT_RECEIVER_DEPTH_M, 90.0)
    if part in {"maul_left", "maul_right", "maul_outer_left", "maul_outer_right"}:
        side = -1 if part.endswith("left") else 1
        spacing = config.SPEC_MAUL_SUPPORT_SPACING_M * (2 if "outer" in part else 1)
        return Position(x + side * spacing,
                        config.ATTACK_LINE_Y - config.MAUL_RECEIVER_DISTANCE_M, 90.0)
    offsets = {
        "front_lifter": -config.SPEC_POD_PRE_JUMP_HALF_SPACING,
        "jumper": 0.0,
        "back_lifter": config.SPEC_POD_PRE_JUMP_HALF_SPACING,
        "back_lift": config.SPEC_POD_LIFT_HALF_SPACING,
        "trailing_lifter": config.SPEC_POD_PRE_JUMP_HALF_SPACING + config.SPEC_PLAYER_CLEARANCE_M,
    }
    if part not in offsets:
        raise ValueError(f"Unknown position target: {name!r}")
    facing = 0.0 if part == "front_lifter" else 180.0
    return Position(x + offsets[part], config.ATTACK_LINE_Y, facing)


def call_spec_jump_x(target: str, formation: str = "") -> float:
    if target not in config.CALL_TOKEN_X:
        raise ValueError(f"Unknown jump target: {target!r}")
    if formation == "7-man-squeeze" and target == "1":
        return config.SPEC_7MAN_FRONT_JUMP_X
    return config.CALL_TOKEN_X[target]


def call_spec_route(
    start: Position, target: Position, via: str | None, align_start: bool = False
) -> list[Position]:
    if via is None or via == "direct":
        return [target]
    if via == "line_exit":
        depth = config.SPEC_LINE_EXIT_DEPTH_M
        if (depth <= 0 or not math.isclose(start.y, config.ATTACK_LINE_Y, abs_tol=1e-8)
                or not math.isclose(target.y, start.y - depth, abs_tol=1e-8) or target.x >= start.x - depth):
            raise ValueError("Line exit requires an infield starting point and a target at the exit depth")
        return [Position(start.x - depth, start.y - depth), target]
    if via == "sidestep":
        return [Position(start.x, target.y), target]
    if via == "dummy_exit":
        if not start.x > target.x or not start.y > target.y:
            raise ValueError("Dummy exit requires a frontward approach and an attacking-side target")
        return [
            Position(target.x + 2 * config.SPEC_MAUL_SUPPORT_SPACING_M, start.y),
            Position(target.x + config.SPEC_MAUL_SUPPORT_SPACING_M, target.y),
            target,
        ]
    if via == "arrival":
        return call_spec_arrival_route(start, target)
    if via == "direct_arrival":
        facing = math.degrees(math.atan2(target.y - start.y, target.x - start.x))
        return call_spec_arrival_route(replace(start, facing_deg=facing), target)
    if via == "line_bypass":
        facing = math.radians(target.facing_deg)
        return [
            Position((start.x + target.x) / 2, min(
                start.y, config.ATTACK_LINE_Y - 2 * config.ATTACK_SIDE_ROUTE_DISTANCE_M,
            )),
            Position(target.x - math.cos(facing) * config.SPEC_APPROACH_TANGENT_M,
                     target.y - math.sin(facing) * config.SPEC_APPROACH_TANGENT_M),
            target,
        ]
    if via == "attack_side":
        lane_y = config.ATTACK_LINE_Y - 2 * config.ATTACK_SIDE_ROUTE_DISTANCE_M
        facing = math.radians(target.facing_deg)
        starting_facing = math.radians(start.facing_deg)
        first = (
            Position(start.x + math.cos(starting_facing) * config.SPEC_APPROACH_TANGENT_M,
                     start.y + math.sin(starting_facing) * config.SPEC_APPROACH_TANGENT_M)
            if align_start else Position(start.x, lane_y)
        )
        return [
            first,
            Position(target.x - math.cos(facing) * config.SPEC_APPROACH_TANGENT_M,
                     target.y - math.sin(facing) * config.SPEC_APPROACH_TANGENT_M),
            target,
        ]
    if via == "attack_side_wide":
        direction = 1 if target.x >= start.x else -1
        facing = math.radians(target.facing_deg)
        starting_facing = math.radians(start.facing_deg)
        first = (
            Position(start.x + math.cos(starting_facing) * config.SPEC_APPROACH_TANGENT_M,
                     start.y + math.sin(starting_facing) * config.SPEC_APPROACH_TANGENT_M)
            if align_start else Position(start.x + direction * config.WIDE_ATTACK_SIDE_OVERSHOOT_M,
                                         start.y - config.WIDE_ATTACK_SIDE_ROUTE_DISTANCE_M)
        )
        return [
            first,
            Position(target.x - math.cos(facing) * config.WIDE_ATTACK_SIDE_ROUTE_DISTANCE_M,
                     target.y - math.sin(facing) * config.WIDE_ATTACK_SIDE_ROUTE_DISTANCE_M),
            target,
        ]
    if via in {"maul_wrap", "maul_wrap_wide"}:
        direction = 1 if target.x >= start.x else -1
        depth = config.MAUL_WRAP_DEPTH_M * (2 if via == "maul_wrap_wide" else 1)
        infield = config.MAUL_WRAP_INFIELD_M
        if not all(math.isfinite(value) and value > 0 for value in (depth, infield)):
            raise ValueError("Maul wrap depth and infield distance must be positive")
        return [
            Position(start.x + direction * infield, start.y - 2 * depth),
            Position(target.x, target.y - depth),
            target,
        ]
    raise ValueError(f"Unknown route: {via!r}")


def call_spec_continuing_route(
    start: Position, route: list[Position], velocity: tuple[float, float], acceleration: float,
) -> list[Position]:
    target = route[-1]
    speed = math.hypot(*velocity)
    if len(route) == 3:
        second = route[1]
    else:
        control = route[0] if len(route) > 1 else Position((start.x + target.x) / 2, (start.y + target.y) / 2)
        second = Position((target.x + 2 * control.x) / 3, (target.y + 2 * control.y) / 3)
    direction = (velocity[0] / speed, velocity[1] / speed)
    normal = abs(direction[0] * (second.y - start.y) - direction[1] * (second.x - start.x))
    tangent = max(config.SPEC_JUMPER_JOIN_TANGENT_M,
                  math.sqrt(2 * speed ** 2 * normal / (3 * acceleration * 0.8)),
                  speed ** 2 / (2 * acceleration))
    return [Position(start.x + direction[0] * tangent, start.y + direction[1] * tangent), second, target]


def call_spec_timed_route(
    start: Position, target: Position, initial_velocity: tuple[float, float],
    final_velocity: tuple[float, float], duration: float,
) -> list[Position]:
    return [
        Position(start.x + initial_velocity[0] * duration / 3, start.y + initial_velocity[1] * duration / 3),
        Position(target.x - final_velocity[0] * duration / 3, target.y - final_velocity[1] * duration / 3),
        target,
    ]


def call_spec_arrival_route(
    start: Position, target: Position, tangent: float | None = None,
) -> list[Position]:
    tangent = config.SPEC_APPROACH_TANGENT_M if tangent is None else tangent
    if not math.isfinite(tangent) or tangent <= 0:
        raise ValueError("Arrival tangent must be positive")
    facing = math.radians(target.facing_deg)
    starting_facing = math.radians(start.facing_deg)
    return [
        Position(start.x + math.cos(starting_facing) * tangent,
                 start.y + math.sin(starting_facing) * tangent),
        Position(target.x - math.cos(facing) * tangent,
                 target.y - math.sin(facing) * tangent),
        target,
    ]


def call_spec_maul_receiver_route(start: Position, target: Position) -> list[Position]:
    if math.isclose(start.y, config.ATTACK_LINE_Y, abs_tol=1e-8):
        return [
            Position(start.x, target.y),
            Position(target.x, target.y - config.SPEC_JUMPER_JOIN_TANGENT_M),
            target,
        ]
    if start.x < target.x and start.y < target.y:
        angle = math.radians(start.facing_deg)
        return [
            Position(start.x + math.cos(angle) * config.SPEC_MAUL_RECEIVER_START_TANGENT_M,
                     start.y + math.sin(angle) * config.SPEC_MAUL_RECEIVER_START_TANGENT_M),
            Position(target.x, target.y - config.SPEC_MAUL_RECEIVER_APPROACH_DEPTH_M),
            target,
        ]
    return call_spec_arrival_route(start, target)


def call_spec_trigger_standby(formation: str, role: str) -> Position:
    if role in ("J1", "J2", "J3"):
        position = call_spec_jumper_standby(formation, role)
        return Position(config.SPEC_TRIGGER_START_X[formation], position.y, position.facing_deg)
    positions = call_spec_positions(formation)
    if role not in config.LINE_SLOTS["5man"] or role not in positions:
        raise ValueError(f"Trigger must be a lineout player: {role!r}")
    if formation not in config.SPEC_TRIGGER_START_X:
        raise ValueError(f"No trigger standby position for formation: {formation!r}")
    target = positions[role]
    x = config.SPEC_TRIGGER_START_X[formation]
    y = config.ATTACK_LINE_Y + config.CALLER_STANDBY_OFFSET_Y
    facing = math.degrees(math.atan2(target.y - y, target.x - x))
    return Position(x, y, facing)


def call_spec_huddle_positions(roles: tuple[str, ...], radius: float) -> dict[str, Position]:
    angles = config.SPEC_7MAN_HUDDLE_ANGLES_DEG if "F" in roles else config.SPEC_HUDDLE_ANGLES_DEG
    forwards = set(angles)
    if radius <= 0 or config.SPEC_HUDDLE_DISTANCE_M <= 0 or set(roles) not in (forwards, forwards - {"R"}):
        raise ValueError("Unsupported huddle roles, radius or distance")
    center_x = config.HUDDLE_POS[0]
    center_y = config.ATTACK_LINE_Y - config.SPEC_HUDDLE_DISTANCE_M
    positions = {}
    for role in roles:
        angle = math.radians(angles[role])
        positions[role] = Position(
            center_x + radius * math.cos(angle),
            center_y + radius * math.sin(angle),
            (angles[role] + 180.0) % 360.0,
        )
    return positions


def call_spec_hot_run_route(
    start: Position, target: str, stationary_players: tuple[Position, ...] = (), from_pass: bool = False,
) -> list[Position]:
    if target not in config.CALL_TOKEN_X:
        raise ValueError(f"Unknown jump target: {target!r}")
    if stationary_players and config.SPEC_HOT_CLEARANCE_RUN_ON_M <= 0:
        raise ValueError("Hot receiver clearance run-on must be positive")
    end_x = max([
        config.CALL_TOKEN_X[target] + config.SPEC_HOT_RUN_INFIELD_M,
        *(player.x + config.SPEC_HOT_CLEARANCE_RUN_ON_M for player in stationary_players),
    ])
    end_y = start.y + config.SPEC_HOT_RUN_FORWARD_M
    facing = math.radians(config.SPEC_HOT_ARC_END_FACING_DEG)
    first = (
        Position(start.x + config.SPEC_APPROACH_TANGENT_M, start.y)
        if from_pass else Position(max(config.CALL_TOKEN_X[target], start.x), start.y - config.SPEC_HOT_ARC_DEPTH_M)
    )
    return [
        first,
        Position(end_x - math.cos(facing) * config.SPEC_APPROACH_TANGENT_M,
                 end_y - math.sin(facing) * config.SPEC_APPROACH_TANGENT_M),
        Position(end_x, end_y, config.SPEC_HOT_ARC_END_FACING_DEG),
    ]


def call_spec_hot_straight_target(bend_end: Position) -> Position:
    facing = math.radians(bend_end.facing_deg)
    return Position(bend_end.x + math.cos(facing) * config.SPEC_HOT_STRAIGHT_RUN_M,
                    bend_end.y + math.sin(facing) * config.SPEC_HOT_STRAIGHT_RUN_M,
                    bend_end.facing_deg)


def call_spec_hot_follower_route(start: Position, receiver_start: Position, receiver_end: Position, index: int) -> list[Position]:
    spacing = config.SPEC_HOT_FOLLOWER_SPACING_M
    target = Position(receiver_end.x + config.SPEC_HOT_FOLLOWER_RUN_ON_M - (index + 2) * spacing,
                      receiver_start.y - (index + 1) * spacing, 0.0)
    return [
        Position(start.x, target.y),
        Position((start.x + target.x) / 2, target.y),
        target,
    ]


def call_spec_hot_receiver_start() -> Position:
    return Position(config.SPEC_HOT_RECEIVER_START_X, config.ATTACK_LINE_Y - config.SPEC_HUDDLE_DISTANCE_M, 0.0)


def call_spec_hot_receiver_standby() -> Position:
    return Position(config.SPEC_HOT_RECEIVER_STANDBY_X, config.ATTACK_LINE_Y - config.SPEC_HOT_RECEIVER_DEPTH_M, 90.0)


def call_spec_receiver_standby() -> Position:
    return Position(config.SPEC_JUMPER_STANDBY_CENTER_X, config.RECEIVER_FORMATION_POS[1], config.RECEIVER_FACING_DEG)


def call_spec_hot_hooker_route(start: Position) -> list[Position]:
    depth = config.ATTACK_LINE_Y - config.SPEC_HOT_HOOKER_ROUTE_DEPTH_M
    target = Position(config.SPEC_HOT_HOOKER_TARGET_X, depth, 0.0)
    return [
        Position(start.x, depth),
        Position(target.x - config.SPEC_APPROACH_TANGENT_M, depth),
        target,
    ]


def call_spec_hot_offscreen_target(start: Position) -> Position:
    return Position(config.PITCH_X_MAX + config.SPEC_HOT_OFFSCREEN_MARGIN_M, start.y, 0.0)


def _flyby_recessed_lead(lead_start: Position) -> bool:
    return lead_start.y < config.ATTACK_LINE_Y - config.SPEC_FLYBY_RECESSED_LEAD_THRESHOLD_M


def call_spec_flyby_link_speed(lead_start: Position, formation: str, finish: str) -> float:
    if finish == "jump-relative":
        finish = config.SPEC_FLYBY_RELATIVE_FINISH_PROFILE[formation]
    if _flyby_recessed_lead(lead_start):
        speed = config.SPEC_FLYBY_RECESSED_LINK_SPEED_MPS
    else:
        speed = config.SPEC_FLYBY_LINK_SPEED_BY_FORMATION_MPS.get(formation, config.SPEC_FLYBY_LINK_SPEED_MPS)
    return config.SPEC_FLYBY_FINISH_ROUTE_OVERRIDES.get(finish, {}).get("link_speed_mps", speed)


def call_spec_flyby_routes(
    lead_start: Position, link_start: Position, formation: str, finish: str,
    end_x: float | None = None,
) -> tuple[list[Position], list[Position]]:
    end_x = config.SPEC_FLYBY_FINISH_X[finish] if end_x is None else end_x
    if finish == "jump-relative":
        finish = config.SPEC_FLYBY_RELATIVE_FINISH_PROFILE[formation]
    overrides = config.SPEC_FLYBY_FINISH_ROUTE_OVERRIDES.get(finish, {})
    end_y = config.ATTACK_LINE_Y + overrides.get("forward_m", config.SPEC_FLYBY_FINISH_FORWARD_M)
    lead_depth = config.SPEC_FLYBY_LEAD_ARC_DEPTH_BY_FINISH_M.get(
        finish, config.SPEC_FLYBY_LEAD_ARC_DEPTH_BY_FORMATION_M.get(formation, config.SPEC_FLYBY_LEAD_ARC_DEPTH_M)
    )
    link_depth = config.SPEC_FLYBY_LINK_ARC_DEPTH_M
    if _flyby_recessed_lead(lead_start):
        lead_depth = config.SPEC_FLYBY_RECESSED_LEAD_ARC_DEPTH_M
        link_depth = config.SPEC_FLYBY_RECESSED_LINK_ARC_DEPTH_M
    lead_depth = overrides.get("lead_arc_depth_m", lead_depth)
    link_depth = overrides.get("link_arc_depth_m", link_depth)
    lead_initial_run = overrides.get("lead_initial_run_m", config.SPEC_FLYBY_LEAD_INITIAL_RUN_M)
    lead_lane = config.ATTACK_LINE_Y - lead_depth
    link_lane = config.ATTACK_LINE_Y - link_depth
    link_offset = overrides.get("link_finish_x_offset_m", config.SPEC_FLYBY_POD_SPACING_M)
    link_end_y = end_y - overrides.get("link_finish_depth_m", 0.0)
    if link_start.x > lead_start.x:
        if not all(math.isfinite(value) and value > 0 for value in (
            config.SPEC_FLYBY_OUTSIDE_LINK_APPROACH_M, config.SPEC_FLYBY_OUTSIDE_LINK_DEPARTURE_GAP_M,
        )):
            raise ValueError("Flyby outside link settings must be positive and finite")
        link_x = end_x + link_offset - config.SPEC_FLYBY_OUTSIDE_LINK_FINISH_INSET_M
        approach = min(config.SPEC_FLYBY_OUTSIDE_LINK_APPROACH_M, max(
            config.SPEC_APPROACH_TANGENT_M,
            link_start.x - lead_start.x - 2 * config.SPEC_FLYBY_OUTSIDE_LINK_DEPARTURE_GAP_M,
        ))
        return (
            [Position(lead_start.x + lead_initial_run, lead_lane),
             Position(end_x, lead_lane), Position(end_x, end_y)],
            [Position(link_start.x - approach,
                      config.ATTACK_LINE_Y - config.SPEC_FLYBY_OUTSIDE_LINK_DEPTH_M),
             Position(link_x, link_end_y - config.SPEC_FLYBY_OUTSIDE_LINK_FINISH_DEPTH_M),
             Position(link_x, link_end_y)],
        )
    return (
        [Position(lead_start.x + lead_initial_run, lead_lane),
         Position(end_x, lead_lane), Position(end_x, end_y)],
        [Position(link_start.x + config.SPEC_FLYBY_LINK_INITIAL_INFIELD_M,
                  config.ATTACK_LINE_Y - config.SPEC_FLYBY_LINK_INITIAL_DEPTH_M),
         Position(end_x + link_offset, link_lane),
         Position(end_x + link_offset, link_end_y)],
    )


def call_spec_flyby_finish_x(finish: str, jump_x: float) -> float:
    if finish != "jump-relative":
        return config.SPEC_FLYBY_FINISH_X[finish]
    distance = config.SPEC_FLYBY_CARRY_FROM_JUMP_M
    if not math.isfinite(distance) or distance <= 0:
        raise ValueError("Flyby carry distance from the jump must be positive and finite")
    return jump_x + distance


def call_spec_flyby_link_retreat(start: Position, lead_finish: Position) -> Position:
    depth = config.SPEC_FLYBY_LINK_RETREAT_DEPTH_M
    infield = config.SPEC_FLYBY_LINK_RETREAT_INFIELD_M
    if not all(math.isfinite(value) and value > 0 for value in (depth, infield)):
        raise ValueError("Flyby link retreat settings must be positive and finite")
    return Position(
        min(start.x + infield, lead_finish.x),
        config.ATTACK_LINE_Y - depth, 90.0,
    )


def call_spec_flyby_link_forward_route(start: Position, finish: Position) -> list[Position]:
    return [
        Position(start.x, (start.y + finish.y) / 2),
        Position(finish.x, (start.y + finish.y) / 2),
        finish,
    ]


def call_spec_flyby_link_retreat_route(start: Position, retreat: Position) -> list[Position]:
    middle_y = (start.y + retreat.y) / 2
    return [Position(start.x, middle_y), Position(retreat.x, middle_y), retreat]


def call_spec_flyby_link_run_on(end: Position) -> Position:
    return Position(end.x, end.y + config.SPEC_FLYBY_LINK_FINISH_RUN_ON_M, end.facing_deg)


def call_spec_curve_remainder(start: Position, route: list[Position], x: float) -> list[Position]:
    if len(route) not in (1, 2, 3):
        raise ValueError("Curve remainder requires a quadratic or cubic route")
    points = [start, *route] if len(route) > 1 else [start, Position((start.x + route[0].x) / 2,
                                                                   (start.y + route[0].y) / 2), route[0]]
    if not start.x < x < points[-1].x:
        raise ValueError("Curve remainder requires an interior infield position")

    def split(q: float) -> list[Position]:
        levels = [points]
        while len(levels[-1]) > 1:
            levels.append([
                Position((1 - q) * a.x + q * b.x, (1 - q) * a.y + q * b.y)
                for a, b in zip(levels[-1], levels[-1][1:])
            ])
        remainder = [level[-1] for level in reversed(levels)][1:]
        remainder[-1] = points[-1]
        return remainder

    def x_at(q: float) -> float:
        values = [point.x for point in points]
        while len(values) > 1:
            values = [(1 - q) * a + q * b for a, b in zip(values, values[1:])]
        return values[0]

    low, high = 0.0, 1.0
    for _ in range(64):
        q = (low + high) / 2
        if x_at(q) < x:
            low = q
        else:
            high = q
    return split((low + high) / 2)


def call_spec_flyby_pull_route(start: Position, lead_end: Position, clear_infield_side: bool = False) -> list[Position]:
    target = Position(lead_end.x - config.SPEC_FLYBY_PULL_TRAIL_X_M, lead_end.y - config.SPEC_FLYBY_PULL_DEPTH_M)
    control = (
        Position(start.x, config.ATTACK_LINE_Y - config.SPEC_FLYBY_PULL_EXIT_DEPTH_M)
        if clear_infield_side else Position((start.x + target.x) / 2, start.y)
    )
    return [
        control,
        Position(target.x, target.y - config.SPEC_APPROACH_TANGENT_M),
        target,
    ]


def call_spec_flyby_follower_route(start: Position, lead_end: Position, role: str) -> list[Position]:
    if role == "cleaner":
        target = Position(lead_end.x - config.SPEC_FLYBY_CLEANER_TRAIL_X_M,
                          lead_end.y - config.SPEC_FLYBY_CLEANER_DEPTH_M)
        arc_depth = config.SPEC_FLYBY_CLEANER_ARC_DEPTH_M
        setback = 0.0
    elif role == "pull":
        target = Position(lead_end.x, lead_end.y - config.SPEC_FLYBY_EXTRA_PULL_DEPTH_M)
        arc_depth = config.SPEC_FLYBY_EXTRA_PULL_ARC_DEPTH_M
        setback = config.SPEC_FLYBY_EXTRA_PULL_INITIAL_SETBACK_M
    else:
        raise ValueError(f"Unknown flyby follower position: {role!r}")
    return [
        Position(start.x - setback, config.ATTACK_LINE_Y - arc_depth),
        Position(target.x, target.y - config.SPEC_APPROACH_TANGENT_M),
        target,
    ]


def call_spec_flyby_detach_position(receiver: Position) -> Position:
    angle = math.radians(receiver.facing_deg)
    return Position(receiver.x - config.SPEC_FLYBY_DETACH_DISTANCE_M * math.cos(angle),
                    receiver.y - config.SPEC_FLYBY_DETACH_DISTANCE_M * math.sin(angle), receiver.facing_deg)


def call_spec_ball_in_front(receiver: Position) -> Position:
    angle = math.radians(receiver.facing_deg)
    return Position(receiver.x + config.SPEC_BALL_PRESENT_OFFSET_M * math.cos(angle),
                    receiver.y + config.SPEC_BALL_PRESENT_OFFSET_M * math.sin(angle), receiver.facing_deg)


def call_spec_flyby_pass_target(origin: Position) -> Position:
    return Position(origin.x, origin.y - config.SPEC_FLYBY_PASS_DISTANCE_M, origin.facing_deg)


def call_spec_scattered_positions(roles: tuple[str, ...]) -> dict[str, Position]:
    forwards = set(config.SPEC_SCATTER_OFFSETS)
    if set(roles) not in (forwards, forwards - {"R"}) or config.SPEC_SCATTER_DISTANCE_M <= 0:
        raise ValueError("Unsupported scattered roles or distance")
    return {
        role: Position(
            config.SPEC_SCATTER_CENTER_X + config.SPEC_SCATTER_OFFSETS[role][0],
            config.ATTACK_LINE_Y - config.SPEC_SCATTER_DISTANCE_M + config.SPEC_SCATTER_OFFSETS[role][1],
            config.SPEC_SCATTER_FACING_DEG,
        )
        for role in roles
    }


def call_spec_huddle_exit_route(role: str, start: Position, target: Position) -> list[Position]:
    facing = math.degrees(math.atan2(target.y - start.y, target.x - start.x))
    route = call_spec_arrival_route(Position(start.x, start.y, facing), target)
    if not role.startswith("J") and start.x > config.HUDDLE_POS[0] and target.x > start.x:
        route[0] = Position(start.x + config.SPEC_HUDDLE_EXIT_OFFSET_M, start.y)
    return route


def call_spec_seven_man_nine_assembly_route(start: Position, target: Position) -> list[Position]:
    first, second = config.SPEC_7MAN_NINE_ASSEMBLY_CONTROL_OFFSETS
    return [
        Position(start.x + first[0], start.y + first[1]),
        Position(target.x + second[0], target.y + second[1]),
        target,
    ]


def call_spec_jumper_standby(formation: str, role: str) -> Position:
    if formation not in config.SPEC_TRIGGER_START_X:
        raise ValueError(f"No jumper standby positions for formation: {formation!r}")
    roles = ("J1", "J2", "J3")
    if role not in roles:
        raise ValueError(f"Unknown jumper: {role!r}")
    if config.SPEC_JUMPER_STANDBY_SPACING_M <= 0:
        raise ValueError("Jumper standby spacing must be positive")
    x = config.SPEC_JUMPER_STANDBY_CENTER_X + (roles.index(role) - 1) * config.SPEC_JUMPER_STANDBY_SPACING_M
    return Position(x, config.ATTACK_LINE_Y + config.CALLER_STANDBY_OFFSET_Y, config.SPEC_JUMPER_STANDBY_FACING_DEG)


def call_spec_jumper_join_route(start: Position, target: Position) -> list[Position]:
    route = call_spec_arrival_route(start, target)
    facing = math.radians(target.facing_deg)
    route[-2] = Position(
        target.x - math.cos(facing) * config.SPEC_JUMPER_JOIN_TANGENT_M,
        target.y - math.sin(facing) * config.SPEC_JUMPER_JOIN_TANGENT_M,
    )
    return route


def call_spec_lift_positions(target: str, formation: str = "") -> tuple[Position, Position, Position]:
    x = call_spec_jump_x(target, formation)
    y = config.ATTACK_LINE_Y
    spacing = config.SPEC_POD_LIFT_HALF_SPACING
    return Position(x - spacing, y, 0.0), Position(x, y, 180.0), Position(x + spacing, y, 180.0)


def call_spec_dummy_exit_positions(jumper: Position, lifter: Position) -> tuple[Position, Position]:
    direction = 1 if lifter.x > jumper.x else -1
    step = config.SPEC_POD_PRE_JUMP_HALF_SPACING - config.SPEC_POD_LIFT_HALF_SPACING
    return (
        replace(jumper, y=jumper.y + config.DUMMY_JUMP_OFFSET_Y),
        replace(lifter, x=lifter.x - direction * step, y=lifter.y + config.DUMMY_JUMP_OFFSET_Y),
    )


def call_spec_grounded_feint_positions(jumper: Position, supporter: Position, step: float) -> tuple[Position, Position]:
    if not math.isfinite(step) or step <= 0:
        raise ValueError("Grounded feint step must be positive")
    direction = 1 if supporter.x < jumper.x else -1
    return replace(jumper, y=jumper.y + step), replace(supporter, x=supporter.x + direction * step)


def call_spec_catch_position(target: str, formation: str = "") -> Position:
    return Position(call_spec_jump_x(target, formation), config.HOOKER_THROW_POS[1], 0.0)


def call_spec_inside_shoulder(jumper: Position) -> Position:
    return Position(jumper.x, 2 * jumper.y - config.HOOKER_THROW_POS[1], 0.0)


def call_spec_throw_position() -> Position:
    return Position(config.HOOKER_THROW_POS[0] + config.SPEC_BALL_THROW_OFFSET_M, config.HOOKER_THROW_POS[1], 0.0)


def call_spec_ball_pickup_position() -> Position:
    if config.SPEC_BALL_PICKUP_X >= config.TOUCHLINE_X:
        raise ValueError("Ball pickup must be outside the touchline")
    return Position(
        config.SPEC_BALL_PICKUP_X,
        config.HOOKER_THROW_POS[1] + config.SPEC_BALL_PICKUP_Y_OFFSET,
        config.SPEC_BALL_PICKUP_FACING_DEG,
    )


def call_spec_hooker_pickup_position() -> Position:
    ball = call_spec_ball_pickup_position()
    return Position(ball.x - config.SPEC_BALL_THROW_OFFSET_M, ball.y, 0.0)


def call_spec_presented_ball_position(receiver: Position) -> Position:
    return Position(receiver.x, receiver.y - config.SPEC_BALL_PRESENT_OFFSET_M, 0.0)


def call_spec_receiver_position(jumper: Position) -> Position:
    return Position(jumper.x, jumper.y - config.MAUL_RECEIVER_DISTANCE_M, 90.0)


def call_spec_maul_positions(
    jumper: Position, support_roles: list[str], receiver_role: str = "R",
    support_start_positions: dict[str, Position] | None = None,
) -> dict[str, Position]:
    receiver = call_spec_receiver_position(jumper)
    positions = {receiver_role: receiver}
    for i, role in enumerate(support_roles):
        if len(support_roles) == 1:
            if support_start_positions is None or role not in support_start_positions:
                raise ValueError("A single maul support needs a starting position")
            side = -1 if support_start_positions[role].x <= jumper.x else 1
            x = jumper.x + side * config.SPEC_MAUL_SUPPORT_SPACING_M
        else:
            x = jumper.x + (i - (len(support_roles) - 1) / 2) * 2 * config.SPEC_MAUL_SUPPORT_SPACING_M
        positions[role] = Position(x, receiver.y, 90.0)
    return positions


def call_spec_maul_rear_position(receiver: Position) -> Position:
    return Position(receiver.x, receiver.y - config.SPEC_MAUL_REAR_DISTANCE_M, 90.0)


def call_spec_maul_late_position(rear: Position, position: str) -> Position:
    if position == "rear_right":
        return Position(rear.x + config.SPEC_MAUL_SUPPORT_SPACING_M, rear.y, 90.0)
    if position == "behind_rear":
        return Position(rear.x, rear.y - config.SPEC_MAUL_REAR_DISTANCE_M, 90.0)
    raise ValueError(f"Unknown late maul position: {position!r}")


def call_spec_maul_late_route(start: Position, target: Position, position: str) -> list[Position]:
    clearance = config.SPEC_MAUL_LATE_ROUTE_CLEARANCE_M
    if position == "behind_rear":
        return [
            Position(start.x - clearance, start.y - clearance),
            Position(target.x - clearance, target.y - clearance),
            target,
        ]
    if position == "rear_right":
        dx, dy = target.x - start.x, target.y - start.y
        length_squared = dx * dx + dy * dy
        if length_squared:
            support = Position(target.x, target.y + config.SPEC_MAUL_REAR_DISTANCE_M)
            along = max(0.0, min(1.0, ((support.x - start.x) * dx + (support.y - start.y) * dy) / length_squared))
            nearest = (start.x + along * dx, start.y + along * dy)
            if math.dist(nearest, support.as_tuple()) < config.SPEC_MIN_SEPARATION_M:
                return call_spec_route(start, target, "sidestep")
        return [target]
    raise ValueError(f"Unknown late maul position: {position!r}")


def call_spec_maul_facings(jumper: Position, receiver: Position) -> tuple[float, float, float, float]:
    jumper_facing = math.degrees(math.atan2(receiver.y - jumper.y, receiver.x - jumper.x))
    front_lifter = config.SPEC_MAUL_LIFTER_TURN_DEG
    back_lifter = 180.0 - config.SPEC_MAUL_LIFTER_TURN_DEG
    return jumper_facing, front_lifter, back_lifter, 90.0
