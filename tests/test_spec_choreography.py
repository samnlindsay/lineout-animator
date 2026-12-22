import math
from itertools import combinations
from dataclasses import replace
from pathlib import Path

import pytest

from src import config, formations, interpolate
from src.call_spec import ColdMaul, FlybyPod, GroundedFeint, Move, Phase, load_call_spec, with_bang
from src.models import Keyframe, Position
from src.spec_choreography import _curve_move, _move, _player_max_speed, _velocity_at, build_call_timeline


SPEC_PATH = Path(__file__).resolve().parents[1] / "call_specs" / "5man-split-2-cold.yaml"
SQUEEZE_PATH = SPEC_PATH.with_name("5man-squeeze-cold-shorthand.yaml")
SQUEEZE_2_PLUS_PATH = SPEC_PATH.with_name("5man-squeeze-2plus-cold.yaml")
SQUEEZE_2_PLUS_HOT_PATH = SPEC_PATH.with_name("5man-squeeze-2plus-hot.yaml")
SQUEEZE_2_PLUS_FLYBY_PATH = SPEC_PATH.with_name("5man-squeeze-2plus-flyby.yaml")
SQUEEZE_3_HOT_PATH = SPEC_PATH.with_name("5man-squeeze-3-hot.yaml")
SQUEEZE_3_FLYBY_PATH = SPEC_PATH.with_name("5man-squeeze-3-flyby.yaml")
SQUEEZE_11_PATH = SPEC_PATH.with_name("5man-squeeze-11-cold.yaml")
SQUEEZE_12_PATH = SPEC_PATH.with_name("5man-squeeze-12-cold.yaml")
SQUEEZE_12_HOT_PATH = SPEC_PATH.with_name("5man-squeeze-12-hot.yaml")
SQUEEZE_12_FLYBY_PATH = SPEC_PATH.with_name("5man-squeeze-12-flyby.yaml")
HOT_PATH = SPEC_PATH.with_name("5man-split-2-hot.yaml")
SQUEEZE_HOT_PATH = SPEC_PATH.with_name("5man-squeeze-1-hot.yaml")
FLYBY_PATH = SPEC_PATH.with_name("5man-split-2-flyby.yaml")
SPLIT_3_HOT_PATH = SPEC_PATH.with_name("5man-split-3-hot.yaml")
SPLIT_3_FLYBY_PATH = SPEC_PATH.with_name("5man-split-3-flyby.yaml")
SPLIT_20_PATH = SPEC_PATH.with_name("5man-split-20-cold.yaml")
SPLIT_21_PATH = SPEC_PATH.with_name("5man-split-21-cold.yaml")
SEVEN_SQUEEZE_PATH = SPEC_PATH.with_name("7man-squeeze-1-cold.yaml")
SEVEN_SQUEEZE_2_PLUS_PATH = SPEC_PATH.with_name("7man-squeeze-2plus-cold.yaml")
SEVEN_SQUEEZE_2_PLUS_FLYBY_PATH = SPEC_PATH.with_name("7man-squeeze-2plus-flyby.yaml")
SEVEN_SQUEEZE_11_PATH = SPEC_PATH.with_name("7man-squeeze-11-cold.yaml")
SEVEN_SQUEEZE_11_FLYBY_PATH = SPEC_PATH.with_name("7man-squeeze-11-flyby.yaml")
SEVEN_SQUEEZE_12_PATH = SPEC_PATH.with_name("7man-squeeze-12-cold.yaml")
SEVEN_SQUEEZE_12_FLYBY_PATH = SPEC_PATH.with_name("7man-squeeze-12-flyby.yaml")


def _assert_motion_limits(timeline):
    step = 0.001
    for role, frames in timeline["players"].items():
        position = interpolate.sample(frames, 0)[0].as_tuple()
        velocity = (0.0, 0.0)
        for index in range(1, math.floor(timeline["duration"] / step) + 1):
            time = index * step
            following = interpolate.sample(frames, time)[0].as_tuple()
            next_velocity = tuple((b - a) / step for a, b in zip(position, following))
            assert math.hypot(*next_velocity) <= _player_max_speed(role) + 0.001, (role, time)
            assert math.dist(velocity, next_velocity) / step <= config.PLAYER_ACCELERATION_MPS2 + 0.001, (role, time)
            position, velocity = following, next_velocity


def test_curved_continuation_brakes_to_a_lower_cruise_speed_without_a_velocity_jump():
    frames = [Keyframe(0, Position(0, 0))]
    boundary = _curve_move(
        frames, 0, [Position(1, 1), Position(3, 0), Position(5, 1)], speed=4,
        turn_while_moving=True, coast_at_end=True,
        acceleration=config.PLAYER_ACCELERATION_MPS2, motion_profile=True,
    )
    incoming = _velocity_at(frames, boundary)
    assert math.hypot(*incoming) > 0.8
    end = _curve_move(
        frames, boundary, [Position(10, 3.5)], speed=0.8,
        turn_while_moving=True, coast_at_end=True,
        acceleration=config.PLAYER_ACCELERATION_MPS2, motion_profile=True,
        initial_velocity=incoming,
    )
    positions = [interpolate.sample(frames, boundary + offset)[0].as_tuple()
                 for offset in (-0.001, 0, 0.001)]
    velocities = [tuple((b - a) / 0.001 for a, b in zip(before, after))
                  for before, after in zip(positions, positions[1:])]
    assert math.dist(*velocities) / 0.001 <= config.PLAYER_ACCELERATION_MPS2 + 0.001
    assert math.hypot(*_velocity_at(frames, end)) <= 0.801
    _assert_motion_limits({"duration": end, "players": {"J1": frames}})


@pytest.mark.parametrize("setting", [
    "SPEC_FLYBY_OUTSIDE_LINK_APPROACH_M", "SPEC_FLYBY_OUTSIDE_LINK_DEPARTURE_GAP_M",
])
@pytest.mark.parametrize("value", [0, math.nan])
def test_outside_flyby_link_rejects_invalid_motion_settings(monkeypatch, setting, value):
    monkeypatch.setattr(config, setting, value)
    with pytest.raises(ValueError, match="Flyby outside link settings must be positive and finite"):
        formations.call_spec_flyby_routes(Position(0, 0), Position(14, -0.7), "7-man-squeeze", "15m")


def test_backward_movement_keeps_its_facing_while_a_dummy_overlaps():
    spec = load_call_spec(SQUEEZE_12_PATH)
    phase = spec.phases[2]
    action = phase.actions[0]
    assert isinstance(action, Move) and action.actor == "L1"
    changed = replace(phase, actions=(replace(action, backwards=True), *phase.actions[1:]))
    spec = replace(spec, phases=(*spec.phases[:2], changed, *spec.phases[3:]))
    timeline = build_call_timeline(spec)
    dummy = next(event["time"] for event in timeline["events"] if event["type"] == "dummy_jump_start")
    target = formations.call_spec_target(action.target, spec.formation)
    frames = timeline["players"]["L1"]
    arrival = next(frame.t for frame in frames
                   if frame.t > dummy and math.dist(frame.pos.as_tuple(), target.as_tuple()) < 1e-12)
    before, _ = interpolate.sample(frames, arrival - 0.1)
    assert before.facing_deg % 360 == pytest.approx(180)
    _assert_motion_limits(timeline)


@pytest.mark.parametrize("setting", ["SPEC_HOT_OFF_TOP_DELAY_S", "SPEC_HOT_CARRY_S"])
def test_hot_rejects_nonfinite_timing_before_coordinating_the_arc(monkeypatch, setting):
    monkeypatch.setattr(config, setting, math.nan)
    with pytest.raises(ValueError, match="Hot pass timing must be positive and finite"):
        build_call_timeline(load_call_spec(HOT_PATH))


@pytest.mark.parametrize(("role", "backwards", "limit"), [
    ("L1", False, 4.0), ("J1", False, 5.0), ("F", False, 5.0),
    ("9", False, 6.0), ("L2", True, 2.4), ("J2", True, 3.0),
])
def test_accelerated_straight_movement_respects_role_and_direction_limits(role, backwards, limit):
    frames = [Keyframe(0, Position(0, 0, 180 if backwards else 0))]
    end = _move(frames, 0, Position(30, 0), speed=_player_max_speed(role, backwards),
                backwards=backwards, acceleration=config.PLAYER_ACCELERATION_MPS2)
    step = 0.01
    xs = [interpolate.sample(frames, min(i * step, end))[0].x
          for i in range(math.ceil(end / step) + 1)]
    speeds = [(b - a) / step for a, b in zip(xs, xs[1:])]
    assert max(speeds) <= limit + 1e-4
    assert max(speeds) == pytest.approx(limit, abs=0.01)
    assert max(abs(b - a) / step for a, b in zip(speeds, speeds[1:])) <= 3.01
    assert speeds[0] < speeds[len(speeds) // 2]


@pytest.mark.parametrize("route", [
    [Position(1, 4), Position(4, 0)],
    [Position(1, 4), Position(2, -4), Position(3, 0)],
])
def test_accelerated_curve_limits_directional_acceleration(route):
    frames = [Keyframe(0, Position(0, 0))]
    end = _curve_move(frames, 0, route, speed=4, turn_while_moving=True,
                      acceleration=config.PLAYER_ACCELERATION_MPS2)
    step = 0.01
    positions = [interpolate.sample(frames, i * step)[0].as_tuple()
                 for i in range(-1, math.ceil(end / step) + 2)]
    velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                  for a, b in zip(positions, positions[1:])]
    speeds = [math.hypot(*velocity) for velocity in velocities]
    assert 0 < max(speeds) <= 4.0001
    assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01
    assert positions[-1] == pytest.approx(route[-1].as_tuple())


@pytest.mark.parametrize("path", [SPLIT_20_PATH, SEVEN_SQUEEZE_PATH])
def test_huddle_gather_accelerates_and_slows_within_limit(path):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    end = next(event["time"] for event in timeline["events"] if event["type"] == "huddle_gathered")
    step = 0.01
    for role in spec.roles:
        if role == "9":
            continue
        frames = timeline["players"][role]
        positions = [interpolate.sample(frames, min(i * step, end))[0].as_tuple()
                     for i in range(math.ceil(end / step) + 1)]
        velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                      for a, b in zip(positions, positions[1:])]
        assert max(math.hypot(*velocity) for velocity in velocities) <= _player_max_speed(role) + 1e-4
        assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01


@pytest.mark.parametrize(("path", "role"), [
    (SPEC_PATH, "J1"), (SPEC_PATH, "R"), (SPEC_PATH, "hooker"),
    (SPLIT_20_PATH, "L2"), (SEVEN_SQUEEZE_PATH, "9"), (SEVEN_SQUEEZE_PATH, "F"),
])
def test_assembly_curve_respects_speed_and_directional_acceleration(path, role):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    start = timeline["speech"][0]["t"]
    if role == "hooker":
        target = formations.call_spec_hooker_pickup_position()
    elif role.startswith("J"):
        target = formations.call_spec_jumper_standby(spec.formation, role)
    elif role == "R" and spec.formation == "5-man-split":
        target = formations.call_spec_receiver_standby()
    else:
        target = formations.call_spec_positions(spec.formation)[role]
    frames = timeline["players"][role]
    end = next(frame.t for frame in frames
               if frame.t > start and math.dist(frame.pos.as_tuple(), target.as_tuple()) < 1e-8)
    step = 0.01
    positions = [interpolate.sample(frames, start + i * step)[0].as_tuple()
                 for i in range(math.floor((end - start) / step) + 1)]
    velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                  for a, b in zip(positions, positions[1:])]
    speeds = [math.hypot(*velocity) for velocity in velocities]
    assert speeds[0] < max(speeds) <= _player_max_speed(role) + 1e-4
    assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01


@pytest.mark.parametrize("path", [SPEC_PATH, SPLIT_20_PATH, SEVEN_SQUEEZE_PATH])
def test_accelerated_assembly_preserves_player_clearance(path):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    start = timeline["speech"][0]["t"]
    end = next(event["time"] for event in timeline["events"] if event["type"] == "assembly_ready")
    for i in range(math.ceil((end - start) / config.SPEC_CLEARANCE_SAMPLE_S) + 1):
        time = min(start + i * config.SPEC_CLEARANCE_SAMPLE_S, end)
        positions = {role: interpolate.sample(timeline["players"][role], time)[0].as_tuple()
                     for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left], positions[right]) >= config.SPEC_MIN_SEPARATION_M - 1e-6


@pytest.mark.parametrize("path", [SPEC_PATH, SPLIT_20_PATH, SEVEN_SQUEEZE_PATH])
def test_jumpers_accelerate_into_formation_before_trigger_walk(path):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    start = next(event["time"] for event in timeline["events"] if event["type"] == "assembly_ready")
    end = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_walk_start")
    step = 0.01
    for role in ("J1", "J3"):
        positions = [interpolate.sample(timeline["players"][role], start + i * step)[0].as_tuple()
                     for i in range(math.floor((end - start) / step) + 1)]
        velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                      for a, b in zip(positions, positions[1:])]
        speeds = [math.hypot(*velocity) for velocity in velocities]
        assert speeds[0] < max(speeds) <= _player_max_speed(role) + 1e-4
        assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01
        at_walk, _ = interpolate.sample(timeline["players"][role], end)
        expected = formations.call_spec_positions(spec.formation)[role]
        assert at_walk.as_tuple() == pytest.approx(expected.as_tuple())


def test_hooker_accelerates_after_collecting_ball():
    timeline = build_call_timeline(load_call_spec(SPLIT_20_PATH))
    start = next(event["time"] for event in timeline["events"] if event["type"] == "ball_collected")
    end = next(event["time"] for event in timeline["events"] if event["type"] == "hooker_ready")
    frames = timeline["players"]["hooker"]
    step = 0.01
    positions = [interpolate.sample(frames, start + i * step)[0].as_tuple()
                 for i in range(math.floor((end - start) / step) + 1)]
    velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                  for a, b in zip(positions, positions[1:])]
    speeds = [math.hypot(*velocity) for velocity in velocities]
    assert speeds[0] < max(speeds) <= _player_max_speed("hooker") + 1e-4
    assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01


@pytest.mark.parametrize("path", [SPEC_PATH, SPLIT_20_PATH, SEVEN_SQUEEZE_PATH])
def test_hooker_takes_a_direct_prompt_route_to_the_ball(path):
    timeline = build_call_timeline(load_call_spec(path))
    start = timeline["speech"][0]["t"]
    pickup = next(event["time"] for event in timeline["events"] if event["type"] == "ball_collected")
    ready = next(event["time"] for event in timeline["events"] if event["type"] == "hooker_ready")
    frames = timeline["players"]["hooker"]
    points = [interpolate.sample(frames, start + (pickup - start) * i / 500)[0].as_tuple()
              for i in range(501)]
    distance = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
    assert distance <= math.dist(points[0], points[-1]) + 1e-6
    assert pickup - start < 7.0
    assert ready - pickup < 1.8


@pytest.mark.parametrize("path", [SPEC_PATH, SPLIT_20_PATH, SPLIT_21_PATH])
def test_hooker_maul_approach_respects_front_row_speed_limit(path):
    timeline = build_call_timeline(load_call_spec(path))
    start = next(time for time, holder in timeline["ball_holder_changes"] if time > 1 and holder is None)
    end = next(event["time"] for event in timeline["events"] if event["type"] == "rear_bind")
    step = 0.01
    points = [interpolate.sample(timeline["players"]["hooker"], start + i * step)[0].as_tuple()
              for i in range(math.floor((end - start) / step) + 1)]
    assert max(math.dist(a, b) / step for a, b in zip(points, points[1:])) <= _player_max_speed("hooker") + 1e-4


@pytest.mark.parametrize("path", [SPEC_PATH, SQUEEZE_PATH, SPLIT_20_PATH, SPLIT_21_PATH, SEVEN_SQUEEZE_12_PATH])
@pytest.mark.parametrize("bang", [False, True])
def test_hooker_maul_approach_accelerates_and_slows(path, bang):
    spec = load_call_spec(path)
    timeline = build_call_timeline(with_bang(spec) if bang else spec)
    start = next(time for time, holder in timeline["ball_holder_changes"] if time > 1 and holder is None)
    end = next(event["time"] for event in timeline["events"] if event["type"] == "rear_bind")
    step = 0.005
    points = [interpolate.sample(timeline["players"]["hooker"], start + i * step)[0].as_tuple()
              for i in range(math.floor((end - start) / step) + 1)]
    velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                  for a, b in zip(points, points[1:])]
    speeds = [math.hypot(*velocity) for velocity in velocities]
    assert speeds[0] < max(speeds) and speeds[-1] < max(speeds)
    assert max(speeds) <= _player_max_speed("hooker") + 1e-4
    assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01


@pytest.mark.parametrize("path", [HOT_PATH, SQUEEZE_HOT_PATH, SQUEEZE_12_HOT_PATH])
def test_hot_hooker_support_accelerates_and_slows(path):
    timeline = build_call_timeline(load_call_spec(path))
    start = next(time for time, holder in timeline["ball_holder_changes"] if time > 1 and holder is None)
    frames = timeline["players"]["hooker"]
    step = 0.005
    points = [interpolate.sample(frames, start + i * step)[0].as_tuple()
              for i in range(math.floor((frames[-1].t - start) / step) + 1)]
    velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                  for a, b in zip(points, points[1:])]
    speeds = [math.hypot(*velocity) for velocity in velocities]
    assert speeds[0] < max(speeds) and speeds[-1] < max(speeds)
    assert max(speeds) <= config.SPEC_HOT_HOOKER_SPEED_MPS + 1e-4
    assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01


def test_hot_hooker_support_respects_role_limit_when_configured_faster(monkeypatch):
    monkeypatch.setattr(config, "SPEC_HOT_HOOKER_SPEED_MPS", 6.0)
    timeline = build_call_timeline(load_call_spec(HOT_PATH))
    start = next(time for time, holder in timeline["ball_holder_changes"] if time > 1 and holder is None)
    frames = timeline["players"]["hooker"]
    step = 0.01
    points = [interpolate.sample(frames, start + i * step)[0].as_tuple()
              for i in range(math.floor((frames[-1].t - start) / step) + 1)]
    assert max(math.dist(a, b) / step for a, b in zip(points, points[1:])) <= _player_max_speed("hooker") + 1e-4


@pytest.mark.parametrize("path", [SEVEN_SQUEEZE_PATH, SEVEN_SQUEEZE_2_PLUS_PATH, SEVEN_SQUEEZE_11_PATH])
def test_stationary_late_maul_support_accelerates_and_slows(path):
    timeline = build_call_timeline(load_call_spec(path))
    start = next(event["time"] for event in timeline["events"] if event["type"] == "jump_peak")
    end = next(event["time"] for event in timeline["events"]
               if event["type"] == "late_maul_support" and event["role"] == "9")
    step = 0.01
    points = [interpolate.sample(timeline["players"]["9"], start + i * step)[0].as_tuple()
              for i in range(math.floor((end - start) / step) + 1)]
    velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                  for a, b in zip(points, points[1:])]
    speeds = [math.hypot(*velocity) for velocity in velocities]
    assert speeds[0] < max(speeds) and speeds[-1] < max(speeds)
    assert max(speeds) <= _player_max_speed("9") + 1e-4
    assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01


@pytest.mark.parametrize(("path", "roles"), [
    (SPEC_PATH, ("J2", "L1")),
    (SPLIT_20_PATH, ("J1", "J3")),
    (SPLIT_21_PATH, ("J1", "J3")),
    (SQUEEZE_12_PATH, ("J1", "R")),
    (SEVEN_SQUEEZE_12_PATH, ("J1", "R")),
])
def test_staged_maul_support_respects_role_speed_and_vector_acceleration(path, roles):
    timeline = build_call_timeline(load_call_spec(path))
    start = next(time for time, holder in timeline["ball_holder_changes"] if time > 1 and holder is None)
    step = 0.001
    for role in roles:
        frames = timeline["players"][role]
        points = [interpolate.sample(frames, start + i * step)[0].as_tuple()
                  for i in range(math.floor((frames[-1].t - start) / step) + 1)]
        velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                      for a, b in zip(points, points[1:])]
        assert max(math.hypot(*v) for v in velocities) <= _player_max_speed(role) + 1e-4
        assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= config.PLAYER_ACCELERATION_MPS2 + 0.001


@pytest.mark.parametrize("path", [SQUEEZE_PATH, SEVEN_SQUEEZE_PATH])
def test_straight_trigger_walk_accelerates_and_slows(path):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    start = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_walk_start")
    end = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_arrival")
    frames = timeline["players"][spec.trigger]
    step = 0.01
    positions = [interpolate.sample(frames, start + i * step)[0].as_tuple()
                 for i in range(math.floor((end - start) / step) + 1)]
    velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                  for a, b in zip(positions, positions[1:])]
    speeds = [math.hypot(*velocity) for velocity in velocities]
    assert speeds[0] < max(speeds) and speeds[-1] < max(speeds)
    assert max(speeds) <= _player_max_speed(spec.trigger) + 1e-4
    assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01


@pytest.mark.parametrize("path", [SPLIT_20_PATH, SPLIT_21_PATH])
def test_split_trigger_walk_is_prompt_and_respects_motion_limits(path):
    timeline = build_call_timeline(load_call_spec(path))
    start = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_walk_start")
    end = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_arrival")
    assert end - start < 1.8
    step = 0.01
    positions = [interpolate.sample(timeline["players"]["J2"], start + i * step)[0].as_tuple()
                 for i in range(math.floor((end - start) / step) + 1)]
    velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                  for a, b in zip(positions, positions[1:])]
    assert max(math.hypot(*velocity) for velocity in velocities) <= _player_max_speed("J2") + 1e-4
    assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01


@pytest.mark.parametrize(("path", "role", "start_event", "end_event"), [
    (SPEC_PATH, "J2", "assembly_ready", "trigger_reposition_end"),
    (SPEC_PATH, "J2", "trigger_walk_start", "trigger_arrival"),
    (HOT_PATH, "9", "assembly_ready", "trigger_walk_start"),
])
def test_curved_formation_routes_respect_motion_limits(path, role, start_event, end_event):
    timeline = build_call_timeline(load_call_spec(path))
    start = next(event["time"] for event in timeline["events"] if event["type"] == start_event)
    end = next(event["time"] for event in timeline["events"] if event["type"] == end_event)
    step = 0.01
    positions = [interpolate.sample(timeline["players"][role], start + i * step)[0].as_tuple()
                 for i in range(math.floor((end - start) / step) + 1)]
    velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                  for a, b in zip(positions, positions[1:])]
    speeds = [math.hypot(*velocity) for velocity in velocities]
    assert speeds[0] < max(speeds) <= _player_max_speed(role) + 1e-4
    assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01


@pytest.mark.parametrize(("path", "role", "target", "boundary", "delay"), [
    (SQUEEZE_2_PLUS_PATH, "J1", "2+.front_lifter", "trigger_arrival", 0.0),
    (SEVEN_SQUEEZE_2_PLUS_PATH, "J1", "2+.front_lifter", "trigger_arrival", 0.0),
    (SQUEEZE_3_HOT_PATH, "J3", "3.jumper", "trigger_departure", 0.5),
    (SQUEEZE_3_HOT_PATH, "L2", "3.back_lifter", "trigger_departure", 0.5),
])
def test_call_backward_moves_accelerate_and_respect_role_speed(path, role, target, boundary, delay):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    start = next(event["time"] for event in timeline["events"] if event["type"] == boundary) + delay
    frames = timeline["players"][role]
    target_pos = formations.call_spec_target(target, spec.formation)
    end = next(frame.t for frame in frames
               if frame.t > start and math.dist(frame.pos.as_tuple(), target_pos.as_tuple()) < 1e-8)
    step = 0.02
    positions = [interpolate.sample(frames, start + i * step)[0].as_tuple()
                 for i in range(math.floor((end - start) / step) + 1)]
    velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                  for a, b in zip(positions, positions[1:])]
    speeds = [math.hypot(*velocity) for velocity in velocities]
    assert max(speeds) <= _player_max_speed(role, backwards=True) + 1e-4
    assert speeds[0] < max(speeds)
    assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01


@pytest.mark.parametrize("role", ["J3", "L2"])
def test_isolated_forward_pod_move_accelerates_within_role_limit(role):
    timeline = build_call_timeline(load_call_spec(SPEC_PATH))
    start = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_arrival")
    end = next(event["time"] for event in timeline["events"] if event["type"] == "movement_phase_end")
    step = 0.01
    positions = [interpolate.sample(timeline["players"][role], start + i * step)[0].as_tuple()
                 for i in range(math.floor((end - start) / step) + 1)]
    velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                  for a, b in zip(positions, positions[1:])]
    speeds = [math.hypot(*velocity) for velocity in velocities]
    assert speeds[0] < max(speeds) <= _player_max_speed(role) + 1e-4
    assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01


@pytest.mark.parametrize("path", [SQUEEZE_3_HOT_PATH, SQUEEZE_3_FLYBY_PATH])
def test_squeeze_3_front_lifter_accelerates_with_backwards_jumper(path):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    start = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_departure") + 0.5
    frames = timeline["players"]["J1"]
    target = formations.call_spec_target("3.front_lifter", spec.formation)
    end = next(frame.t for frame in frames
               if frame.t > start and math.dist(frame.pos.as_tuple(), target.as_tuple()) < 1e-8)
    step = 0.02
    positions = [interpolate.sample(frames, start + i * step)[0].as_tuple()
                 for i in range(math.floor((end - start) / step) + 1)]
    velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                  for a, b in zip(positions, positions[1:])]
    speeds = [math.hypot(*velocity) for velocity in velocities]
    assert speeds[0] < max(speeds)
    assert max(speeds) <= _player_max_speed("J1") + 1e-4
    assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01


@pytest.mark.parametrize("path", sorted(SPEC_PATH.parent.glob("*.yaml")), ids=lambda path: path.stem)
def test_each_call_spec_builds_a_well_formed_timeline(path):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    assert timeline["duration"] > 0
    assert timeline["players"].keys() == timeline["roster"].keys()
    assert timeline["ball"]
    for frames in [*timeline["players"].values(), timeline["ball"]]:
        assert frames
        assert all(0 <= frame.t <= timeline["duration"] for frame in frames)
        assert all(a.t <= b.t for a, b in zip(frames, frames[1:]))
    assert all(holder is None or holder in timeline["roster"]
               for _, holder in timeline["ball_holder_changes"])
    assert all(speech["role"] in timeline["roster"] for speech in timeline["speech"])
    _assert_motion_limits(timeline)
    for index in range(math.floor(timeline["duration"] / config.SPEC_CLEARANCE_SAMPLE_S) + 1):
        time = index * config.SPEC_CLEARANCE_SAMPLE_S
        positions = {role: interpolate.sample(timeline["players"][role], time)[0].as_tuple() for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left], positions[right]) >= config.SPEC_MIN_SEPARATION_M - 1e-6


@pytest.mark.parametrize("path", sorted(SPEC_PATH.parent.glob("*.yaml")), ids=lambda path: path.stem)
def test_bang_overrides_each_call_at_trigger_arrival(path):
    original = load_call_spec(path)
    spec = with_bang(original)
    timeline = build_call_timeline(spec)
    _assert_motion_limits(timeline)
    events = {event["type"]: event for event in timeline["events"]}
    start = events["trigger_walk_start"]["time"]
    arrival = events["trigger_arrival"]["time"]
    peak = events["jump_peak"]["time"]
    jumper = "J1" if spec.formation == "5-man-split" else "J2"
    cue = next(item for item in timeline["speech"] if item["text"] == "Bang")
    release = next(time for time, holder in timeline["ball_holder_changes"] if time >= start and holder is None)

    assert spec.play == original.play
    assert spec.huddle_call == original.huddle_call
    assert spec.formation_offsets == original.formation_offsets
    assert spec.formation_facings == original.formation_facings
    assert cue["role"] == "J2"
    assert start < cue["t"] < arrival
    assert release == pytest.approx(arrival)
    assert events["jump_peak"]["role"] == jumper
    assert peak - config.SPEC_JUMP_RISE_S >= release - 1e-8
    assert (peak, jumper) in timeline["ball_holder_changes"]
    assert interpolate.sample(timeline["players"][jumper], release)[1] == pytest.approx(1.0)
    if spec.play == "cold":
        assert any(event["type"] == "rip_start" for event in timeline["events"])
    elif spec.play == "hot":
        assert any(event["type"] == "hot_catch" for event in timeline["events"])
    else:
        assert any(event["type"] == "flyby_catch" for event in timeline["events"])

    for i in range(math.ceil((timeline["duration"] - start) / config.SPEC_CLEARANCE_SAMPLE_S) + 1):
        time = min(start + i * config.SPEC_CLEARANCE_SAMPLE_S, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            distance = math.dist(positions[left].as_tuple(), positions[right].as_tuple())
            assert distance >= config.SPEC_MIN_SEPARATION_M - 1e-6, (path.name, left, right, time, distance)


@pytest.mark.parametrize("path", [SPEC_PATH, HOT_PATH, FLYBY_PATH])
def test_split_bang_preparing_jumper_does_not_spin(path):
    timeline = build_call_timeline(with_bang(load_call_spec(path)))
    events = {event["type"]: event["time"] for event in timeline["events"]}
    start, end = events["trigger_walk_start"], events["trigger_arrival"]
    facings = [
        interpolate.sample(timeline["players"]["J1"], start + (end - start) * i / 100)[0].facing_deg
        for i in range(101)
    ]
    assert sum(abs(b - a) for a, b in zip(facings, facings[1:])) < 45


@pytest.mark.parametrize("path", [FLYBY_PATH, SQUEEZE_12_FLYBY_PATH, SEVEN_SQUEEZE_12_FLYBY_PATH])
def test_bang_flyby_finish_tracks_the_jump_instead_of_the_touchline(path):
    spec = with_bang(load_call_spec(path))
    timeline = build_call_timeline(spec)
    catch = next(event for event in timeline["events"] if event["type"] == "jump_peak")
    jumper, _ = interpolate.sample(timeline["players"][catch["role"]], catch["time"])
    pod = spec.phases[-1].actions[0]
    assert isinstance(pod, FlybyPod)
    assert timeline["players"][pod.lead][-1].pos.x == pytest.approx(
        jumper.x + config.SPEC_FLYBY_CARRY_FROM_JUMP_M
    )
    if spec.formation == "5-man-split":
        normal = build_call_timeline(load_call_spec(path))
        normal_catch = next(event for event in normal["events"] if event["type"] == "jump_peak")
        normal_jumper, _ = interpolate.sample(
            normal["players"][normal_catch["role"]], normal_catch["time"],
        )
        normal_pod = load_call_spec(path).phases[-1].actions[0]
        assert isinstance(normal_pod, FlybyPod)
        assert normal["players"][normal_pod.lead][-1].pos.x - timeline["players"][pod.lead][-1].pos.x == pytest.approx(
            normal_jumper.x - jumper.x
        )
        assert pod.link == "L2"
        finish = next(event["time"] for event in timeline["events"] if event["type"] == "flyby_pod_finish")
        lead_end, _ = interpolate.sample(timeline["players"][pod.lead], finish)
        link_end, _ = interpolate.sample(timeline["players"][pod.link], finish)
        assert lead_end.y - link_end.y == pytest.approx(config.SPEC_FLYBY_LINK_PASS_SETBACK_M)
        release = next(time for time, holder in timeline["ball_holder_changes"]
                       if time >= next(event["time"] for event in timeline["events"]
                                       if event["type"] == "trigger_arrival") and holder is None)
        j3_start, _ = interpolate.sample(timeline["players"]["J3"], release)
        j3_end = timeline["players"]["J3"][-1].pos
        assert j3_end.x < j3_start.x - 5
        assert j3_end.y < config.ATTACK_LINE_Y


@pytest.mark.parametrize("value", [0, -1, float("inf"), float("nan")])
def test_relative_flyby_finish_rejects_invalid_carry_distance(monkeypatch, value):
    monkeypatch.setattr(config, "SPEC_FLYBY_CARRY_FROM_JUMP_M", value)
    with pytest.raises(ValueError, match="carry distance"):
        formations.call_spec_flyby_finish_x("jump-relative", 6.1)


def test_bang_waits_to_lift_if_the_maximum_throw_speed_requires_it(monkeypatch):
    monkeypatch.setattr(config, "BALL_MAX_SPEED_MPS", 8.0)
    timeline = build_call_timeline(with_bang(load_call_spec(SQUEEZE_2_PLUS_PATH)))
    events = {event["type"]: event["time"] for event in timeline["events"]}
    assert events["jump_peak"] - config.SPEC_JUMP_RISE_S > events["trigger_arrival"]
    assert (events["trigger_arrival"], None) in timeline["ball_holder_changes"]


@pytest.mark.parametrize(
    ("path", "bang", "initial_target", "committed_target"),
    [
        (SPEC_PATH, False, "front", "front"),
        (SPLIT_3_HOT_PATH, False, "front", "middle"),
        (SPLIT_20_PATH, True, "front", "front"),
        (SQUEEZE_2_PLUS_PATH, False, "middle", "front"),
        (SQUEEZE_3_FLYBY_PATH, False, "middle", "front"),
        (SQUEEZE_2_PLUS_PATH, True, "middle", "middle"),
        (SEVEN_SQUEEZE_11_PATH, False, "middle", "front"),
        (SEVEN_SQUEEZE_11_PATH, True, "middle", "middle"),
    ],
)
def test_hinge_prepares_then_commits_to_first_trigger_movement(path, bang, initial_target, committed_target):
    spec = load_call_spec(path)
    if bang:
        spec = with_bang(spec)
    timeline = build_call_timeline(spec)
    events = timeline["events"]
    prepare = next(event for event in events if event["type"] == "hinge_prepare")
    commits = [event for event in events if event["type"] == "hinge_commit"]
    assert len(commits) == 1
    commit = commits[0]
    boundary = next(event["time"] for event in events
                    if event["type"] in {"trigger_arrival", "trigger_departure"})
    assert prepare["target"] == initial_target
    assert commit["target"] == committed_target
    assert commit["observed_at"] > boundary
    assert commit["time"] >= commit["observed_at"] + config.SPEC_DEFENCE_REACTION_DELAY_S - 1e-8

    formation = formations.call_spec_adjusted_positions(
        spec.formation, "9" if "9" in spec.roles and "R" not in spec.roles else "R",
        spec.formation_offsets, spec.formation_facings,
    )
    for role in ("J1", "J3"):
        position, _ = interpolate.sample(timeline["players"][role], prepare["time"])
        assert position.as_tuple() == pytest.approx(formation[role].as_tuple())

    roles = formations.call_spec_hinge_roles(spec.formation)
    frames = timeline["players"][roles.hinge]
    before, _ = interpolate.sample(frames, prepare["time"])
    walk_start = next(event["time"] for event in events if event["type"] == "trigger_walk_start")
    move_start = next(event["time"] for event in events if event["type"] == "hinge_move_start")
    assert move_start == pytest.approx(walk_start)
    direction = -1 if initial_target == "front" else 1
    at_walk_start, _ = interpolate.sample(frames, walk_start)
    during_walk, _ = interpolate.sample(frames, (walk_start + boundary) / 2)
    assert at_walk_start.x == pytest.approx(before.x)
    assert direction * (during_walk.x - at_walk_start.x) > 0
    ready = min(move_start + config.SPEC_HINGE_PREPARE_DURATION_S, commit["time"])
    prepared, _ = interpolate.sample(frames, ready)
    assert 0 < direction * (prepared.x - before.x) <= config.SPEC_HINGE_PREPARE_DISTANCE_M
    turned, _ = interpolate.sample(frames, prepare["time"] + config.TURN_STEP_DEFAULT_DURATION_S)
    assert turned.facing_deg % 360 == pytest.approx(270 + direction * 45)
    for role in (roles.front_jumper, roles.middle_jumper):
        jumper, _ = interpolate.sample(timeline["players"][role], commit["time"])
        assert jumper.facing_deg % 360 == pytest.approx(180)
    commit_pos, _ = interpolate.sample(frames, commit["time"])
    approaching, _ = interpolate.sample(frames, commit["time"] + 0.75)
    if committed_target == "front":
        assert approaching.x < commit_pos.x
    else:
        assert approaching.x > commit_pos.x

    jump = next(event for event in events if event["type"] == "defence_jump_start")
    release = next(time for time, holder in timeline["ball_holder_changes"] if time >= boundary and holder is None)
    assert jump["time"] >= release
    assert jump["role"] == (roles.front_jumper if committed_target == "front" else roles.middle_jumper)
    assert interpolate.sample(timeline["players"][jump["role"]], jump["time"])[1] == pytest.approx(1.0)
    assert interpolate.sample(timeline["players"][jump["role"]], jump["time"] + 0.2)[1] > 1.0


@pytest.mark.parametrize("path", [SPEC_PATH, SQUEEZE_3_HOT_PATH, SEVEN_SQUEEZE_2_PLUS_PATH])
def test_hinge_acceleration_is_bounded_even_when_it_reverses_during_preparation(path):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    start = next(event["time"] for event in timeline["events"] if event["type"] == "hinge_move_start")
    role = formations.call_spec_hinge_roles(spec.formation).hinge
    step = 0.01
    positions = [interpolate.sample(timeline["players"][role], start + i * step)[0].as_tuple()
                 for i in range(math.floor((timeline["duration"] - start) / step) + 1)]
    velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                  for a, b in zip(positions, positions[1:])]
    assert max(math.hypot(*velocity) for velocity in velocities) <= _player_max_speed(role) + 1e-4
    assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01


@pytest.mark.parametrize("path", [SPLIT_20_PATH, SPLIT_21_PATH])
def test_split_front_hooker_reaches_maul_sooner_without_arriving_before_support(path):
    spec = load_call_spec(path)
    action = spec.phases[-1].actions[0]
    assert isinstance(action, ColdMaul)
    previous_phase = replace(spec.phases[-1], actions=(replace(action, rear_speed=2.0),))
    previous = build_call_timeline(replace(spec, phases=(*spec.phases[:-1], previous_phase)))
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    old_events = {event["type"]: event["time"] for event in previous["events"]}
    release = next(time for time, holder in timeline["ball_holder_changes"]
                   if time > events["trigger_arrival"] and holder is None)
    assert events["rear_bind"] <= old_events["rear_bind"]
    def maximum_running_speed(result):
        frames = result["players"]["hooker"]
        return max(math.dist(a.pos.as_tuple(), b.pos.as_tuple()) / (b.t - a.t)
                   for a, b in zip(frames, frames[1:]) if a.t >= release and b.t > a.t)
    assert maximum_running_speed(timeline) >= 1.1 * maximum_running_speed(previous)
    assert events["rear_bind"] >= max(timeline["players"][role][-1].t for role in ("J1", "J3"))


@pytest.mark.parametrize("path", [SPEC_PATH, SQUEEZE_2_PLUS_PATH, SEVEN_SQUEEZE_11_PATH])
@pytest.mark.parametrize("bang", [False, True])
def test_defenders_maintain_clearance_and_extra_backs_stay_in_position(path, bang):
    spec = load_call_spec(path)
    if bang:
        spec = with_bang(spec)
    timeline = build_call_timeline(spec)
    for role, expected_x in (("D_hooker", 2.5), ("D_scrum_half", 14.5)):
        player = timeline["roster"][role]
        assert player.label.strip() == ""
        assert player.pos.x == pytest.approx(expected_x)
        assert player.pos.y == pytest.approx(config.DEFENCE_LINE_Y + 2.0)
        assert len(timeline["players"][role]) == 1

    defenders = [role for role in timeline["roster"] if role.startswith("D")]
    for i in range(math.ceil(timeline["duration"] / config.SPEC_CLEARANCE_SAMPLE_S) + 1):
        time = min(i * config.SPEC_CLEARANCE_SAMPLE_S, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in defenders}
        for left, right in combinations(defenders, 2):
            distance = math.dist(positions[left].as_tuple(), positions[right].as_tuple())
            assert distance >= config.SPEC_MIN_SEPARATION_M - 1e-6, (left, right, time, distance)


@pytest.mark.parametrize("path", sorted(SPEC_PATH.parent.glob("*.yaml")), ids=lambda path: path.stem)
@pytest.mark.parametrize("bang", [False, True], ids=["normal", "bang"])
def test_hinge_commits_at_most_once_for_every_call(path, bang):
    spec = load_call_spec(path)
    if bang:
        spec = with_bang(spec)
    timeline = build_call_timeline(spec)
    commits = [event for event in timeline["events"] if event["type"] == "hinge_commit"]
    assert len(commits) == 1
    boundary = next(event["time"] for event in timeline["events"]
                    if event["type"] in {"trigger_arrival", "trigger_departure"})
    assert commits[0]["observed_at"] > boundary
    walk_start = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_walk_start")
    roles = formations.call_spec_hinge_roles(spec.formation)
    hinge = timeline["players"][roles.hinge]
    before, _ = interpolate.sample(hinge, walk_start)
    during, _ = interpolate.sample(hinge, (walk_start + boundary) / 2)
    direction = -1 if spec.formation.endswith("-split") else 1
    assert direction * (during.x - before.x) > 0
    for role in (roles.front_jumper, roles.middle_jumper):
        assert all(frame.pos.facing_deg % 360 == pytest.approx(180) for frame in timeline["players"][role])
    assert all(0 <= event["time"] <= timeline["duration"] for event in timeline["events"])


def test_hinge_does_not_change_the_attack_or_ball_timeline():
    spec = load_call_spec(SPEC_PATH)
    hinge = build_call_timeline(spec)
    stationary = build_call_timeline(spec, defence="stationary")
    assert hinge["duration"] == stationary["duration"]
    assert hinge["ball"] == stationary["ball"]
    assert hinge["ball_holder_changes"] == stationary["ball_holder_changes"]
    assert hinge["speech"] == stationary["speech"]
    assert all(hinge["players"][role] == stationary["players"][role] for role in spec.roles)
    assert not any(event["type"].startswith("hinge_") for event in stationary["events"])
    assert "D_hooker" in stationary["roster"] and "D_scrum_half" in stationary["roster"]


@pytest.mark.parametrize("path", sorted(SPEC_PATH.parent.glob("*.yaml")), ids=lambda path: path.stem)
@pytest.mark.parametrize("bang", [False, True], ids=["normal", "bang"])
def test_spread_reacts_once_and_cannot_outjump_the_first_attacking_pod(path, bang):
    spec = load_call_spec(path)
    if bang:
        spec = with_bang(spec)
    timeline = build_call_timeline(spec, defence="spread")
    stationary = build_call_timeline(spec, defence="stationary")
    assert timeline["duration"] == stationary["duration"]
    assert timeline["ball"] == stationary["ball"]
    assert timeline["ball_holder_changes"] == stationary["ball_holder_changes"]
    assert all(timeline["players"][role] == stationary["players"][role] for role in spec.roles)
    assert all(timeline["roster"][role].pos == stationary["roster"][role].pos
               for role in stationary["roster"])
    commits = [event for event in timeline["events"] if event["type"] == "spread_commit"]
    jumps = [event for event in timeline["events"] if event["type"] == "defence_jump_start"]
    if path == SPLIT_20_PATH and not bang:
        assert not commits and not jumps
        assert timeline["players"] == stationary["players"]
        return
    assert len(commits) == len(jumps) == 1
    commit, jump = commits[0], jumps[0]
    assert commit["time"] >= commit["observed_at"] + config.SPEC_DEFENCE_REACTION_DELAY_S - 1e-8
    assert commit["observed_at"] == pytest.approx(commit["attack_lift_start"])
    assert commit["pod_ready_at"] <= commit["attack_lift_start"]
    assert jump["time"] >= commit["attack_lift_start"] + 0.2 - 1e-8
    assert jump["role"] == commit["role"]
    attack_peaks = [event for event in timeline["events"]
                    if event["type"] == "jump_peak" and event["role"] == commit["attacking_jumper"]]
    if attack_peaks:
        assert jump["time"] + config.SPEC_JUMP_RISE_S >= attack_peaks[0]["time"] + 0.2 - 1e-8
    assert all(0 <= frame.t <= timeline["duration"] for frames in timeline["players"].values() for frame in frames)


@pytest.mark.parametrize("path", [SQUEEZE_12_PATH, SEVEN_SQUEEZE_12_PATH])
def test_spread_commits_to_dummy_without_reselecting_the_real_pod(path):
    timeline = build_call_timeline(load_call_spec(path), defence="spread")
    events = timeline["events"]
    dummy = next(event for event in events if event["type"] == "dummy_jump_start")
    commit = next(event for event in events if event["type"] == "spread_commit")
    real = next(event for event in events if event["type"] == "jump_peak")
    assert commit["attacking_jumper"] == dummy["role"] == "J1"
    assert commit["attack_lift_start"] == pytest.approx(dummy["time"])
    assert commit["pod_ready_at"] <= dummy["time"]
    assert real["role"] == "J3"
    assert commit["target_x"] == pytest.approx(formations.call_spec_jump_x("1", load_call_spec(path).formation))


def test_spread_lift_stays_at_least_point_two_seconds_behind_even_when_it_can_assemble_faster(monkeypatch):
    monkeypatch.setattr(config, "SPEC_DEFENCE_REACTION_DELAY_S", 0.0)
    monkeypatch.setattr(config, "TURN_STEP_DEFAULT_DURATION_S", 0.01)
    monkeypatch.setattr(config, "PLAYER_MAX_SPEED_MPS", 100.0)
    monkeypatch.setattr(config, "LOOSE_FORWARD_MAX_SPEED_MPS", 100.0)
    monkeypatch.setattr(config, "PLAYER_ACCELERATION_MPS2", 1_000_000.0)
    spec = load_call_spec(SEVEN_SQUEEZE_PATH)
    timeline = build_call_timeline(replace(spec, phases=spec.phases[:-1]), defence="spread")
    commit = next(event for event in timeline["events"] if event["type"] == "spread_commit")
    jump = next(event for event in timeline["events"] if event["type"] == "defence_jump_start")
    assert jump["time"] == pytest.approx(commit["attack_lift_start"] + 0.2)


@pytest.mark.parametrize("path", [SPEC_PATH, SQUEEZE_12_PATH, SEVEN_SQUEEZE_2_PLUS_PATH])
def test_spread_pod_accelerates_and_stops_within_limits(path):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec, defence="spread")
    commit = next(event for event in timeline["events"] if event["type"] == "spread_commit")
    jump = next(event for event in timeline["events"] if event["type"] == "defence_jump_start")
    step = 0.01
    for role, _ in formations.call_spec_spread_pod(spec.formation, commit["target_x"]):
        frames = timeline["players"][role]
        start = commit["time"] - step
        end = jump["time"] + step
        positions = [interpolate.sample(frames, start + i * step)[0].as_tuple()
                     for i in range(math.floor((end - start) / step) + 1)]
        velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                      for a, b in zip(positions, positions[1:])]
        assert max(math.hypot(*velocity) for velocity in velocities) <= _player_max_speed(role) + 1e-4
        assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01


@pytest.mark.parametrize("path", [SPEC_PATH, SPLIT_3_HOT_PATH, SQUEEZE_12_PATH, SEVEN_SQUEEZE_2_PLUS_PATH])
def test_spread_pod_assembles_without_defensive_collisions(path):
    timeline = build_call_timeline(load_call_spec(path), defence="spread")
    commit = next(event for event in timeline["events"] if event["type"] == "spread_commit")
    jump = next(event for event in timeline["events"] if event["type"] == "defence_jump_start")
    pod = formations.call_spec_spread_pod(load_call_spec(path).formation, commit["target_x"])
    for role, expected in pod:
        position, _ = interpolate.sample(timeline["players"][role], jump["time"])
        assert position.as_tuple() == pytest.approx(expected.as_tuple())
        assert position.facing_deg % 360 == pytest.approx(expected.facing_deg)
    defenders = [role for role in timeline["roster"] if role.startswith("D")]
    for i in range(math.ceil(timeline["duration"] / config.SPEC_CLEARANCE_SAMPLE_S) + 1):
        time = min(i * config.SPEC_CLEARANCE_SAMPLE_S, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in defenders}
        for left, right in combinations(defenders, 2):
            distance = math.dist(positions[left].as_tuple(), positions[right].as_tuple())
            assert distance >= config.SPEC_MIN_SEPARATION_M - 1e-6, (left, right, time, distance)


@pytest.mark.parametrize(("path", "line_size"), [
    (SPEC_PATH, 5), (SQUEEZE_12_PATH, 5), (SEVEN_SQUEEZE_11_PATH, 7),
])
@pytest.mark.parametrize("defence", ["spread", "stationary"])
def test_spread_inside_defenders_face_attack_until_reaction(path, line_size, defence):
    timeline = build_call_timeline(load_call_spec(path), defence=defence)
    commit = next((event["time"] for event in timeline["events"] if event["type"] == "spread_commit"),
                  timeline["duration"])
    for index in range(2, line_size):
        frames = timeline["players"][f"D{index}"]
        for time in (0, commit / 2, commit):
            position, _ = interpolate.sample(frames, time)
            assert position.facing_deg % 360 == pytest.approx(270)
    assert timeline["players"]["D1"][0].pos.facing_deg == pytest.approx(0)
    assert timeline["players"][f"D{line_size}"][0].pos.facing_deg == pytest.approx(180)


def test_hinge_does_not_commit_without_trigger_movement():
    spec = replace(load_walk_in_spec(), phases=())
    timeline = build_call_timeline(spec)
    assert not any(event["type"] in {"hinge_commit", "defence_jump_start"} for event in timeline["events"])


def test_unknown_defence_is_rejected():
    with pytest.raises(ValueError, match="Unsupported defence"):
        build_call_timeline(load_call_spec(SPEC_PATH), defence="unknown")


def load_walk_in_spec():
    return replace(load_call_spec(SPEC_PATH), shorthand=False, huddle_call=None)


def test_quick_grounded_feint_respects_acceleration():
    spec = load_call_spec(SPLIT_20_PATH)
    feint = Phase((GroundedFeint("J3", "J1", "2", overlap_next=True),))
    spec = replace(spec, phases=spec.phases[:1] + (feint,) + spec.phases[1:])
    timeline = build_call_timeline(spec)
    start = next(event["time"] for event in timeline["events"] if event["type"] == "grounded_feint_start")
    end = next(event["time"] for event in timeline["events"] if event["type"] == "grounded_feint_end")
    assert end - start <= 0.3
    step = 0.005
    for role in ("J1", "J3"):
        frames = timeline["players"][role]
        positions = [interpolate.sample(frames, start + i * step)[0].as_tuple()
                     for i in range(math.floor((end - start) / step) + 1)]
        velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step)
                      for a, b in zip(positions, positions[1:])]
        assert 0.005 < max(math.dist(positions[0], position) for position in positions) < 0.01
        assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01


@pytest.mark.parametrize("path", [SPLIT_20_PATH, SPLIT_21_PATH])
def test_split_front_maul_j3_overtakes_on_the_run(path):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    release = next(time for time, holder in timeline["ball_holder_changes"]
                   if time > events["trigger_arrival"] and holder is None)
    j1, j3 = timeline["players"]["J1"], timeline["players"]["J3"]
    j3_start = next(
        a.t for a, b in zip(j3, j3[1:])
        if a.t >= release - 1e-8 and math.dist(a.pos.as_tuple(), b.pos.as_tuple()) > 1e-8
    )
    assert j3_start <= release + 0.1
    assert j3_start < events["rip_start"]
    j1_target = formations.call_spec_target("1.maul_right", spec.formation)
    j3_target = formations.call_spec_target("1.maul_left", spec.formation)
    assert interpolate.sample(j3, timeline["duration"])[0].as_tuple() == pytest.approx(j3_target.as_tuple())
    crossing = next(
        time for i in range(math.ceil((timeline["duration"] - release) * 100) + 1)
        if (time := min(release + i / 100, timeline["duration"]))
        and interpolate.sample(j3, time)[0].x < interpolate.sample(j1, time)[0].x
    )
    j1_at_crossing, _ = interpolate.sample(j1, crossing)
    assert math.dist(j1_at_crossing.as_tuple(), j1_target.as_tuple()) > 0.1


@pytest.mark.parametrize(("path", "lifted"), [(SPLIT_20_PATH, False), (SPLIT_21_PATH, True)])
def test_split_front_maul_stages_dummy_before_throw_and_maul_approaches(path, lifted):
    timeline = build_call_timeline(load_call_spec(path))
    players = timeline["players"]
    events = {event["type"]: event["time"] for event in timeline["events"]}
    arrival = events["trigger_arrival"]
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > arrival and holder is None)
    staging_times = [
        next(frame.t for frame in players[role] if frame.t >= arrival and
             math.dist(frame.pos.as_tuple(), formations.call_spec_target(target, "5-man-split").as_tuple()) < 1e-8)
        for role, target in (("J1", "2.front_lifter"), ("J3", "2.jumper"))
    ]
    assert max(staging_times) <= release + 1e-8
    assert not any(event["type"].startswith(("grounded_feint", "dummy_jump")) for event in timeline["events"])
    receiver_at_release, _ = interpolate.sample(players["L2"], release)
    receiver_after_release, _ = interpolate.sample(players["L2"], release + 0.2)
    assert receiver_after_release.x < receiver_at_release.x
    assert events["rip_start"] >= players["L2"][-1].t - 1e-8
    assert events["rip_start"] >= events["jump_landing" if lifted else "ground_catch"]
    for role in ("J1", "J3"):
        start = next(
            a.t for a, b in zip(players[role], players[role][1:])
            if a.t >= release - 1e-8 and math.dist(a.pos.as_tuple(), b.pos.as_tuple()) > 1e-8
        )
        assert start < events["rip_start"]
        if role == "J3":
            assert start == pytest.approx(release)
        else:
            first, _ = interpolate.sample(players["J3"], start)
            following, _ = interpolate.sample(players["J1"], start)
            assert math.dist(first.as_tuple(), following.as_tuple()) >= config.SPEC_MIN_SEPARATION_M
    hooker_start = next(
        a.t for a, b in zip(players["hooker"], players["hooker"][1:])
        if a.t >= release - 1e-8 and math.dist(a.pos.as_tuple(), b.pos.as_tuple()) > 1e-8
    )
    assert hooker_start == pytest.approx(release)


@pytest.mark.parametrize(("path", "lifted"), [(SPLIT_20_PATH, False), (SPLIT_21_PATH, True)])
def test_split_front_maul_receiver_and_insert_turn_during_their_approaches(path, lifted):
    timeline = build_call_timeline(load_call_spec(path))
    players = timeline["players"]
    events = {event["type"]: event["time"] for event in timeline["events"]}
    release = next(time for time, holder in timeline["ball_holder_changes"]
                   if time > events["trigger_arrival"] and holder is None)
    target = formations.call_spec_target("1.back_lifter", "5-man-split")
    insert_arrival = next(
        frame.t for frame in players["R"]
        if frame.t > events["trigger_arrival"] and math.dist(frame.pos.as_tuple(), target.as_tuple()) < 1e-8
    )
    at_arrival, _ = interpolate.sample(players["R"], insert_arrival)
    before_arrival, _ = interpolate.sample(players["R"], insert_arrival - 0.2)
    assert at_arrival.facing_deg % 360 == pytest.approx(target.facing_deg)
    assert math.dist(before_arrival.as_tuple(), at_arrival.as_tuple()) > 1e-5
    assert before_arrival.facing_deg % 360 != pytest.approx(at_arrival.facing_deg % 360)
    assert insert_arrival <= release + 1e-8

    start, _ = interpolate.sample(players["L2"], release)
    during, _ = interpolate.sample(players["L2"], release + 0.6)
    destination = formations.call_spec_receiver_position(
        formations.call_spec_target("1.jumper", "5-man-split")
    )
    assert during.x < start.x
    assert during.y > start.y
    assert math.dist(during.as_tuple(), destination.as_tuple()) < math.dist(start.as_tuple(), destination.as_tuple())


@pytest.mark.parametrize(("path", "lifted"), [(SPLIT_20_PATH, False), (SPLIT_21_PATH, True)])
def test_split_insert_exchange_and_front_maul(path, lifted):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    players = timeline["players"]
    events = {event["type"]: event["time"] for event in timeline["events"]}
    arrival = events["trigger_arrival"]
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > arrival and holder is None)
    catch = events["jump_peak" if lifted else "ground_catch"]
    assert not any(event["type"].startswith("dummy_jump") for event in timeline["events"])
    assert "jump_peak" in events if lifted else "jump_peak" not in events
    assert not any(event["type"].startswith("grounded_feint") for event in timeline["events"])

    start = formations.call_spec_positions(spec.formation)
    exit_corner = (start["L2"].x - config.SPEC_LINE_EXIT_DEPTH_M,
                   config.ATTACK_LINE_Y - config.SPEC_LINE_EXIT_DEPTH_M)
    diagonal_end = next(frame.t for frame in players["L2"]
                        if frame.t > arrival and math.dist(frame.pos.as_tuple(), exit_corner) < 1e-12)
    diagonal_time = diagonal_end - arrival
    for fraction in (0.25, 0.5, 1.0):
        pos, _ = interpolate.sample(players["L2"], arrival + fraction * diagonal_time)
        progress = (1 - math.cos(math.pi * fraction)) / 2
        assert pos.x == pytest.approx(start["L2"].x - progress * config.SPEC_LINE_EXIT_DEPTH_M)
        assert pos.y == pytest.approx(config.ATTACK_LINE_Y - progress * config.SPEC_LINE_EXIT_DEPTH_M)
    halfway, _ = interpolate.sample(players["L2"], arrival + diagonal_time + 0.5)
    assert halfway.y == pytest.approx(config.ATTACK_LINE_Y - config.SPEC_LINE_EXIT_DEPTH_M)
    assert halfway.x < start["L2"].x - config.SPEC_LINE_EXIT_DEPTH_M

    insert_start = next(
        a.t for a, b in zip(players["R"], players["R"][1:])
        if a.t >= arrival and math.dist(a.pos.as_tuple(), b.pos.as_tuple()) > 1e-8
    )
    leaving, _ = interpolate.sample(players["L2"], insert_start)
    assert arrival < insert_start < release
    inserting, _ = interpolate.sample(players["R"], insert_start)
    assert math.dist(leaving.as_tuple(), inserting.as_tuple()) >= config.SPEC_MIN_SEPARATION_M
    for role, target in (("L1", "1.front_lifter"), ("J2", "1.jumper"), ("R", "1.back_lifter")):
        position, _ = interpolate.sample(players[role], release)
        assert position.as_tuple() == pytest.approx(formations.call_spec_target(target, spec.formation).as_tuple())
    for role, target in (("J1", "2.front_lifter"), ("J3", "2.jumper")):
        position, _ = interpolate.sample(players[role], release)
        assert position.as_tuple() == pytest.approx(formations.call_spec_target(target, spec.formation).as_tuple())

    assert [holder for time, holder in timeline["ball_holder_changes"] if time >= release] == [
        None, "J2", "L2", "hooker"
    ]
    assert next(event["role"] for event in timeline["events"] if event["type"] == "rip_start") == "L2"
    assert interpolate.sample(players["J2"], catch)[1] == pytest.approx(config.JUMP_SCALE if lifted else 1.0)
    assert all(frame.scale == pytest.approx(1.0) for role in ("J1", "J3") for frame in players[role])
    if lifted:
        assert release <= catch - config.SPEC_JUMP_RISE_S
    else:
        assert all(frame.scale == pytest.approx(1.0) for frame in players["J2"])

    hooker_move = next(
        a.t for a, b in zip(players["hooker"], players["hooker"][1:])
        if a.t >= release and math.dist(a.pos.as_tuple(), b.pos.as_tuple()) > 1e-8
    )
    assert hooker_move < max(players[role][-1].t for role in ("J1", "J3"))
    assert events["rear_bind"] >= max(players[role][-1].t for role in ("J1", "J3")) - 1e-8
    assert events["rear_bind"] == pytest.approx(timeline["ball_holder_changes"][-1][0])
    for role, target in (("J1", "1.maul_right"), ("J3", "1.maul_left")):
        position, _ = interpolate.sample(players[role], timeline["duration"])
        assert position.as_tuple() == pytest.approx(formations.call_spec_target(target, spec.formation).as_tuple())

    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(players[role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


def test_seven_man_squeeze_front_cold_call():
    spec = load_call_spec(SEVEN_SQUEEZE_PATH)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    peak = events["jump_peak"]
    formed = formations.call_spec_positions(spec.formation)
    assert [formed[role].x for role in ("9", "L1", "J1", "J2", "J3", "L2", "F")] == pytest.approx(
        [5.25, 6.15, 9.2, 10.0, 10.8, 14.0, 14.75]
    )
    assert timeline["roster"]["F"].label.strip() == ""
    assert len([role for role in timeline["roster"] if role.startswith("D")]) == 9
    for role, x in (("L1", 6.32), ("J1", 7.0), ("J2", 7.68)):
        position, _ = interpolate.sample(timeline["players"][role], peak)
        assert position.x == pytest.approx(x)
    ball, _ = interpolate.sample(timeline["ball"], peak)
    assert ball.x == pytest.approx(7.0)
    assert (peak, "J1") in timeline["ball_holder_changes"]
    assert next(event["role"] for event in timeline["events"] if event["type"] == "rip_start") == "J3"
    extra_at_catch, _ = interpolate.sample(timeline["players"]["F"], peak)
    assert extra_at_catch.x < formed["F"].x - 0.3
    assert extra_at_catch.y == pytest.approx(config.ATTACK_LINE_Y)
    final = {role: interpolate.sample(timeline["players"][role], timeline["duration"])[0]
             for role in ("hooker", "9", "F")}
    assert final["F"].x - final["hooker"].x == pytest.approx(config.SPEC_MAUL_SUPPORT_SPACING_M)
    assert final["F"].y == pytest.approx(final["hooker"].y)
    assert final["9"].x == pytest.approx(final["hooker"].x)
    assert final["hooker"].y - final["9"].y == pytest.approx(config.SPEC_MAUL_REAR_DISTANCE_M)
    assert timeline["ball_holder_changes"][-1][1] == "hooker"
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


def test_five_man_squeeze_2_plus_cold():
    spec = load_call_spec(SQUEEZE_2_PLUS_PATH)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    arrival, peak = events["trigger_arrival"], events["jump_peak"]
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > arrival and holder is None)
    start = {role: interpolate.sample(timeline["players"][role], arrival)[0] for role in ("J1", "J2", "J3")}
    assert start["J2"].x - start["J1"].x == pytest.approx(1.25)
    for role in ("J1", "J2", "J3"):
        shortly_after, _ = interpolate.sample(timeline["players"][role], arrival + 0.1)
        assert shortly_after.x < start[role].x
    j1_facing, _ = interpolate.sample(timeline["players"]["J1"], arrival + 0.1)
    assert j1_facing.facing_deg % 360 < 90
    bailout, _ = interpolate.sample(timeline["players"]["L1"], release - 0.1)
    at_release, _ = interpolate.sample(timeline["players"]["L1"], release)
    after_release, _ = interpolate.sample(timeline["players"]["L1"], release + 0.2)
    assert bailout.as_tuple() == pytest.approx((config.FIVE_M_LINE, config.ATTACK_LINE_Y))
    assert bailout.facing_deg % 360 == pytest.approx(180)
    assert at_release.as_tuple() == pytest.approx(bailout.as_tuple())
    assert after_release.x > at_release.x
    for role, expected_x in (("J1", config.CALL_TOKEN_X["2+"] - config.SPEC_POD_LIFT_HALF_SPACING),
                             ("J2", config.CALL_TOKEN_X["2+"]),
                             ("J3", config.CALL_TOKEN_X["2+"] + config.SPEC_POD_LIFT_HALF_SPACING)):
        position, scale = interpolate.sample(timeline["players"][role], peak)
        assert position.x == pytest.approx(expected_x)
        if role == "J2":
            assert scale == pytest.approx(config.JUMP_SCALE)
    ball, _ = interpolate.sample(timeline["ball"], peak)
    assert ball.x == pytest.approx(config.CALL_TOKEN_X["2+"])
    assert (peak, "J2") in timeline["ball_holder_changes"]
    assert next(event["role"] for event in timeline["events"] if event["type"] == "rip_start") == "R"
    assert [holder for time, holder in timeline["ball_holder_changes"] if time > peak] == ["R", "hooker"]
    final = {role: interpolate.sample(timeline["players"][role], timeline["duration"])[0]
             for role in ("L1", "R", "L2", "hooker")}
    for role, target in (("L1", "2+.maul_left"), ("L2", "2+.maul_right")):
        assert final[role].as_tuple() == pytest.approx(formations.call_spec_target(target, spec.formation).as_tuple())
    assert final["R"].x == pytest.approx(config.CALL_TOKEN_X["2+"])
    assert final["hooker"].x == pytest.approx(final["R"].x)
    assert final["hooker"].y == pytest.approx(final["R"].y - config.SPEC_MAUL_REAR_DISTANCE_M)
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


@pytest.mark.parametrize(
    ("path", "jumper", "lifters", "bailout", "ripper", "lead"),
    [
        (SQUEEZE_2_PLUS_FLYBY_PATH, "J2", ("J1", "J3"), "L1", "R", "L1"),
        (SQUEEZE_12_FLYBY_PATH, "J3", ("L1", "L2"), "J1", "J2", "J1"),
    ],
)
def test_five_man_squeeze_flyby_roles_and_clearance(path, jumper, lifters, bailout, ripper, lead):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    peak, rip, caught = (events[name] for name in ("jump_peak", "rip_start", "flyby_catch"))
    arrival = events["trigger_arrival"]
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > arrival and holder is None)
    bailout_pos, _ = interpolate.sample(timeline["players"][bailout], release)
    assert bailout_pos.as_tuple() == pytest.approx((config.FIVE_M_LINE, config.ATTACK_LINE_Y))
    assert bailout_pos.facing_deg % 360 == pytest.approx(180)
    assert (peak, jumper) in timeline["ball_holder_changes"]
    assert (rip, ripper) in timeline["ball_holder_changes"]
    assert (caught, lead) in timeline["ball_holder_changes"]
    assert interpolate.sample(timeline["players"][jumper], peak)[1] == pytest.approx(config.JUMP_SCALE)
    jump_x = interpolate.sample(timeline["players"][jumper], peak)[0].x
    assert [interpolate.sample(timeline["players"][role], peak)[0].x for role in lifters] == pytest.approx(
        [jump_x - config.SPEC_POD_LIFT_HALF_SPACING, jump_x + config.SPEC_POD_LIFT_HALF_SPACING]
    )
    if path == SQUEEZE_2_PLUS_FLYBY_PATH:
        before, _ = interpolate.sample(timeline["players"]["L2"], release)
        final, _ = interpolate.sample(timeline["players"]["L2"], timeline["duration"])
        assert final.as_tuple() == pytest.approx(before.as_tuple())
    else:
        final, _ = interpolate.sample(timeline["players"]["R"], timeline["duration"])
        assert final.as_tuple() == pytest.approx(formations.call_spec_target("2.maul_right", spec.formation).as_tuple())
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


@pytest.mark.parametrize("path", [SQUEEZE_11_PATH, SQUEEZE_12_HOT_PATH])
def test_five_man_squeeze_dummy_calls_and_clearance(path):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    peak = events["jump_peak"]
    arrival = events["trigger_arrival"]
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > arrival and holder is None)
    if path == SQUEEZE_11_PATH:
        front = formations.call_spec_jump_x("1", spec.formation)
        dummy = events["dummy_jump_peak"]
        dummy_position, dummy_scale = interpolate.sample(timeline["players"]["J1"], dummy)
        assert abs(dummy_position.x - front) < 0.6
        assert dummy_scale == pytest.approx(config.DUMMY_JUMP_SCALE, abs=0.001)
        assert interpolate.sample(timeline["players"]["J2"], peak)[0].x == pytest.approx(front)
        assert all(interpolate.sample(timeline["players"]["L2"], arrival + (release - arrival) * i / 50)[0].y
                   == pytest.approx(config.ATTACK_LINE_Y) for i in range(51))
        assert timeline["ball_holder_changes"][-1][1] == "hooker"
    else:
        assert events["dummy_jump_peak"] < release < peak < events["hot_catch"]
        assert interpolate.sample(timeline["players"]["J1"], release)[0].x == pytest.approx(config.FIVE_M_LINE)
        assert (peak, "J3") in timeline["ball_holder_changes"]
        assert (events["hot_catch"], "9") in timeline["ball_holder_changes"]
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


@pytest.mark.parametrize("path", [SQUEEZE_11_PATH, SEVEN_SQUEEZE_11_PATH, SEVEN_SQUEEZE_11_FLYBY_PATH])
def test_squeeze_11_dummy_starts_in_line_and_sidesteps_without_turning(path):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec, defence="spread")
    events = {event["type"]: event for event in timeline["events"]}
    start = events["dummy_jump_start"]["time"]
    peak = events["dummy_jump_peak"]["time"]
    end = events["dummy_jump_end"]["time"]
    frames = timeline["players"]["J1"]
    initial, _ = interpolate.sample(frames, start)
    middle, scale = interpolate.sample(frames, peak)
    final, _ = interpolate.sample(frames, end)
    target = formations.call_spec_target("1.jumper", spec.formation)
    assert initial.as_tuple() == pytest.approx(target.as_tuple())
    assert initial.x > middle.x > final.x
    assert initial.y > middle.y > final.y
    assert scale == pytest.approx(config.DUMMY_JUMP_SCALE, abs=0.001)
    assert math.hypot(*_velocity_at(frames, peak)) > 0.3
    assert all(interpolate.sample(frames, start + (end - start) * i / 10)[0].facing_deg
               == pytest.approx(initial.facing_deg) for i in range(11))
    assert events["spread_commit"]["attacking_jumper"] == "J1"
    assert events["spread_commit"]["attack_lift_start"] == pytest.approx(start)


@pytest.mark.parametrize("path", [SPLIT_3_HOT_PATH, SPLIT_3_FLYBY_PATH])
def test_five_man_split_3_back_throw_while_front_lifter_moves(path):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    arrival, peak = events["trigger_arrival"], events["jump_peak"]
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > arrival and holder is None)
    trigger, _ = interpolate.sample(timeline["players"]["J2"], arrival)
    assert trigger.x == pytest.approx(7.5)
    assert trigger.y == pytest.approx(config.ATTACK_LINE_Y)
    assert trigger.facing_deg % 360 == pytest.approx(180)
    turning, _ = interpolate.sample(timeline["players"]["J2"], arrival + 0.2)
    assert turning.x > trigger.x
    assert 0 < turning.facing_deg % 360 < 180
    run_start, _ = interpolate.sample(timeline["players"]["J2"], arrival + 0.5)
    run_middle, _ = interpolate.sample(timeline["players"]["J2"], arrival + 1.0)
    run_end, _ = interpolate.sample(timeline["players"]["J2"], arrival + 1.5)
    assert 0 < run_middle.x - run_start.x < run_end.x - run_middle.x
    assert run_end.x - run_start.x <= config.PLAYER_MAX_SPEED_MPS
    back_lifter = timeline["players"]["L2"]
    for i in range(math.ceil((peak - config.SPEC_JUMP_RISE_S - arrival) * 10) + 1):
        time = min(arrival + i / 10, peak - config.SPEC_JUMP_RISE_S)
        position, _ = interpolate.sample(back_lifter, time)
        assert position.x == pytest.approx(formations.call_spec_target("3.back_lifter", spec.formation).x)
        assert position.facing_deg % 360 == pytest.approx(180)
    staged = next(frame.t for frame in timeline["players"]["J2"]
                  if frame.t > arrival and math.isclose(
                      frame.pos.x, formations.call_spec_target("3.front_lifter", spec.formation).x,
                      abs_tol=1e-12, rel_tol=0,
                  ))
    assert release <= staged - 1.0
    assert peak - config.SPEC_JUMP_RISE_S == pytest.approx(staged)
    lifter_at_release, _ = interpolate.sample(timeline["players"]["J2"], release)
    lifter_after_release, _ = interpolate.sample(timeline["players"]["J2"], release + 0.1)
    assert lifter_at_release.x < lifter_after_release.x < config.CALL_TOKEN_X["3"]
    bailout, _ = interpolate.sample(timeline["players"]["J1"], release)
    assert bailout.as_tuple() == pytest.approx(formations.call_spec_positions(spec.formation)["J1"].as_tuple())
    assert (peak, "J3") in timeline["ball_holder_changes"]
    for role, offset in (("J2", -config.SPEC_POD_LIFT_HALF_SPACING), ("L2", config.SPEC_POD_LIFT_HALF_SPACING)):
        assert interpolate.sample(timeline["players"][role], peak)[0].x == pytest.approx(config.CALL_TOKEN_X["3"] + offset)
    if path == SPLIT_3_HOT_PATH:
        assert (events["hot_catch"], "9") in timeline["ball_holder_changes"]
    else:
        assert (events["rip_start"], "R") in timeline["ball_holder_changes"]
        assert (events["flyby_catch"], "J1") in timeline["ball_holder_changes"]
        finish = events["flyby_pod_finish"]
        lead, _ = interpolate.sample(timeline["players"]["J1"], finish)
        assert 16.0 <= lead.x <= 17.0
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


@pytest.mark.parametrize("path", sorted(SPEC_PATH.parent.glob("*squeeze*.yaml")), ids=lambda path: path.stem)
def test_squeeze_formation_jumper_spacing(path):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    walk = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_walk_start")
    positions = {role: interpolate.sample(timeline["players"][role], walk)[0] for role in ("J1", "J2", "J3")}
    formed = formations.call_spec_positions(spec.formation)
    assert positions["J2"].x == pytest.approx(formed["J2"].x)
    assert positions["J3"].x == pytest.approx(formed["J3"].x)
    if spec.call == "2+":
        assert positions["J1"].x < formed["J1"].x
    else:
        assert positions["J1"].x == pytest.approx(formed["J1"].x)
        assert positions["J2"].x - positions["J1"].x == pytest.approx(positions["J3"].x - positions["J2"].x)


@pytest.mark.parametrize("path", [SQUEEZE_3_HOT_PATH, SQUEEZE_3_FLYBY_PATH])
def test_five_man_squeeze_3_decoy_and_back_pod(path):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    walk, departure, peak = (events[name] for name in ("trigger_walk_start", "trigger_departure", "jump_peak"))
    assert "trigger_arrival" not in events
    standby, _ = interpolate.sample(timeline["players"]["J2"], walk)
    decoy, _ = interpolate.sample(timeline["players"]["J2"], departure)
    decoy_frames = timeline["players"]["J2"]
    turn_start = next(a.t for a, b in zip(decoy_frames, decoy_frames[1:])
                      if a.t >= departure and b.pos.x < a.pos.x - 1e-10)
    forward, _ = interpolate.sample(decoy_frames, turn_start + 0.3)
    assert standby.y < decoy.y < config.ATTACK_LINE_Y
    assert decoy.y > standby.y + 0.15
    assert decoy.y < config.ATTACK_LINE_Y - config.SPEC_MIN_SEPARATION_M
    assert decoy.facing_deg % 360 == pytest.approx(90)
    assert 0 < decoy.x - forward.x <= config.PLAYER_ACCELERATION_MPS2 * 0.3 ** 2 / 2
    turning, _ = interpolate.sample(timeline["players"]["J2"], departure + 0.05)
    assert abs((turning.facing_deg - decoy.facing_deg + 180) % 360 - 180) < 45
    front, _ = interpolate.sample(timeline["players"]["J1"], departure)
    assert front.facing_deg % 360 == pytest.approx(0)
    back, _ = interpolate.sample(timeline["players"]["J3"], departure)
    target = formations.call_spec_target("1.jumper", spec.formation)
    arrival = next(frame.t for frame in timeline["players"]["J2"]
                   if frame.t > departure and math.dist(frame.pos.as_tuple(), target.as_tuple()) < 1e-8)
    starts = {}
    for role, start in (("J1", front), ("J3", back)):
        frames = timeline["players"][role]
        starts[role] = next(a.t for a, b in zip(frames, frames[1:])
                            if a.t >= departure and a.pos.x == pytest.approx(start.x) and b.pos.x > start.x + 1e-8)
    assert starts["J1"] == pytest.approx(starts["J3"])
    pod_start = starts["J1"]
    assert pod_start < arrival - 0.3
    before_pass, _ = interpolate.sample(timeline["players"]["J2"], pod_start - 0.01)
    after_pass, _ = interpolate.sample(timeline["players"]["J2"], pod_start)
    assert before_pass.x < front.x
    assert after_pass.x < front.x
    front_moving, _ = interpolate.sample(timeline["players"]["J1"], pod_start + 0.1)
    back_moving, _ = interpolate.sample(timeline["players"]["J3"], pod_start + 0.1)
    assert 0 < front_moving.x - front.x <= config.PLAYER_ACCELERATION_MPS2 * 0.1 ** 2 / 2
    assert 0 < back_moving.x - back.x < 0.016
    front_crossing, _ = interpolate.sample(timeline["players"]["J1"], pod_start)
    decoy_crossing, _ = interpolate.sample(timeline["players"]["J2"], pod_start)
    assert decoy_crossing.x < front_crossing.x
    assert decoy_crossing.y < front_crossing.y
    retreating, _ = interpolate.sample(timeline["players"]["J3"], pod_start + 0.5)
    assert retreating.x > back.x
    assert retreating.facing_deg % 360 == pytest.approx(180)
    decoy_later, _ = interpolate.sample(timeline["players"]["J2"], turn_start + 0.8)
    decoy_speed = math.dist(forward.as_tuple(), decoy_later.as_tuple()) / 0.5
    retreat_speed = math.dist(back.as_tuple(), retreating.as_tuple()) / 0.5
    assert 0 < decoy_speed <= config.PLAYER_MAX_SPEED_MPS + 1e-6
    assert 0 < retreat_speed < 0.76
    assert decoy_speed > retreat_speed
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > departure and holder is None)
    assert release >= arrival
    for i in range(math.ceil((release - departure) * 100) + 1):
        time = min(departure + i / 100, release)
        position, _ = interpolate.sample(timeline["players"]["J2"], time)
        if position.x >= front.x:
            assert position.y < config.ATTACK_LINE_Y - 0.5
    bailout, _ = interpolate.sample(timeline["players"]["J2"], release)
    assert bailout.as_tuple() == pytest.approx(formations.call_spec_target("1.jumper", spec.formation).as_tuple())
    assert bailout.facing_deg % 360 == pytest.approx(180)
    assert (peak, "J3") in timeline["ball_holder_changes"]
    for role, offset in (("J1", -config.SPEC_POD_LIFT_HALF_SPACING), ("L2", config.SPEC_POD_LIFT_HALF_SPACING)):
        assert interpolate.sample(timeline["players"][role], peak)[0].x == pytest.approx(config.CALL_TOKEN_X["3"] + offset)
    if path == SQUEEZE_3_HOT_PATH:
        assert (events["hot_catch"], "9") in timeline["ball_holder_changes"]
    else:
        assert (events["rip_start"], "R") in timeline["ball_holder_changes"]
        assert (events["flyby_catch"], "J2") in timeline["ball_holder_changes"]
        turning_back, _ = interpolate.sample(timeline["players"]["J2"], release + 0.05)
        assert 0 < math.dist(turning_back.as_tuple(), bailout.as_tuple()) <= config.PLAYER_ACCELERATION_MPS2 * 0.05 ** 2 / 2
        assert turning_back.facing_deg % 360 != pytest.approx(bailout.facing_deg % 360)
        assert 16 <= interpolate.sample(timeline["players"]["J2"], timeline["duration"])[0].x <= 17
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


def test_flyby_lead_waits_for_ball_by_default():
    spec = load_call_spec(SQUEEZE_3_FLYBY_PATH)
    phase = spec.phases[-1]
    assert isinstance(phase.actions[0], FlybyPod)
    action = replace(phase.actions[0], lead_start="ball_passes")
    spec = replace(spec, phases=(*spec.phases[:-1], replace(phase, actions=(action,))))
    timeline = build_call_timeline(spec)
    departure = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_departure")
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > departure and holder is None)
    start, _ = interpolate.sample(timeline["players"]["J2"], release)
    before_ball, _ = interpolate.sample(timeline["players"]["J2"], release + 0.05)
    ball_passes = next(a.t + (start.x - a.pos.x) * (b.t - a.t) / (b.pos.x - a.pos.x)
                       for a, b in zip(timeline["ball"], timeline["ball"][1:])
                       if a.t >= release and a.pos.x < start.x <= b.pos.x)
    after_ball, _ = interpolate.sample(timeline["players"]["J2"], ball_passes + 0.3)
    assert before_ball.as_tuple() == pytest.approx(start.as_tuple())
    assert 0 < math.dist(after_ball.as_tuple(), start.as_tuple()) <= config.PLAYER_ACCELERATION_MPS2 * 0.3 ** 2 / 2


def test_five_man_squeeze_2_plus_hot():
    spec = load_call_spec(SQUEEZE_2_PLUS_HOT_PATH)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    arrival = events["trigger_arrival"]
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > arrival and holder is None)
    peak, off_top, catch, passed = (events[name] for name in
                                    ("jump_peak", "hot_pass_start", "hot_catch", "hot_final_pass"))
    assert release < peak < off_top < catch
    assert off_top < events["jump_landing"]
    assert catch < passed
    for role, expected_x in (("J1", config.CALL_TOKEN_X["2+"] - config.SPEC_POD_LIFT_HALF_SPACING),
                             ("J2", config.CALL_TOKEN_X["2+"]),
                             ("J3", config.CALL_TOKEN_X["2+"] + config.SPEC_POD_LIFT_HALF_SPACING)):
        position, scale = interpolate.sample(timeline["players"][role], peak)
        assert position.x == pytest.approx(expected_x)
        if role == "J2":
            assert scale == pytest.approx(config.JUMP_SCALE)
    bailout, _ = interpolate.sample(timeline["players"]["L1"], release - 0.1)
    assert bailout.as_tuple() == pytest.approx((config.FIVE_M_LINE, config.ATTACK_LINE_Y))
    assert bailout.facing_deg % 360 == pytest.approx(180)
    for role in ("L1", "L2"):
        start, _ = interpolate.sample(timeline["players"][role], release)
        final, _ = interpolate.sample(timeline["players"][role], timeline["duration"])
        assert final.as_tuple() == pytest.approx(start.as_tuple())
    assert timeline["ball_holder_changes"][-4:] == [(peak, "J2"), (off_top, None), (catch, "9"), (passed, None)]
    for time in (catch, (catch + passed) / 2, passed):
        receiver, _ = interpolate.sample(timeline["players"]["9"], time)
        ball, _ = interpolate.sample(timeline["ball"], time)
        assert ball.as_tuple() == pytest.approx(receiver.as_tuple())
    receiver_at_catch, _ = interpolate.sample(timeline["players"]["9"], catch)
    receiver_at_pass, _ = interpolate.sample(timeline["players"]["9"], passed)
    assert receiver_at_pass.x > receiver_at_catch.x
    assert timeline["ball"][-1].pos.x > config.PREVIEW_PITCH_X_MAX
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


def test_seven_man_squeeze_2_plus_cold():
    spec = load_call_spec(SEVEN_SQUEEZE_2_PLUS_PATH)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    arrival, peak = events["trigger_arrival"], events["jump_peak"]
    start = {role: interpolate.sample(timeline["players"][role], arrival)[0]
             for role in ("J1", "J2", "J3")}
    staged = {role: formations.call_spec_target(f"2+.{part}", spec.formation)
              for role, part in (("J1", "front_lifter"), ("J2", "jumper"), ("J3", "back_lifter"))}
    assert start["J2"].x - start["J1"].x == pytest.approx(1.25)
    assert 0 < start["J1"].x - staged["J1"].x < 1.0
    assert start["J2"].x - staged["J2"].x > 1.0
    for role in ("J1", "J2", "J3"):
        shortly_after, _ = interpolate.sample(timeline["players"][role], arrival + 0.1)
        assert shortly_after.x < start[role].x
    j1_facing, _ = interpolate.sample(timeline["players"]["J1"], arrival + 0.1)
    assert j1_facing.facing_deg % 360 < 90
    jumper, scale = interpolate.sample(timeline["players"]["J2"], peak)
    ball, _ = interpolate.sample(timeline["ball"], peak)
    assert peak - config.SPEC_JUMP_RISE_S == pytest.approx(events["movement_phase_end"])
    assert jumper.x == pytest.approx(config.CALL_TOKEN_X["2+"])
    assert scale == pytest.approx(config.JUMP_SCALE)
    assert ball.x == pytest.approx(jumper.x)
    for role, expected_x in (("J1", jumper.x - config.SPEC_POD_LIFT_HALF_SPACING),
                             ("J3", jumper.x + config.SPEC_POD_LIFT_HALF_SPACING)):
        lifter, _ = interpolate.sample(timeline["players"][role], peak)
        assert lifter.x == pytest.approx(expected_x)
    assert (peak, "J2") in timeline["ball_holder_changes"]
    assert timeline["ball_holder_changes"][-1][1] == "hooker"
    front_nine, _ = interpolate.sample(timeline["players"]["9"], peak)
    assert front_nine.x == pytest.approx(config.FIVE_M_LINE + config.LINE_BOOKEND_INSET)
    final = {role: interpolate.sample(timeline["players"][role], timeline["duration"])[0]
             for role in ("hooker", "9", "F")}
    assert final["F"].x - final["hooker"].x == pytest.approx(config.SPEC_MAUL_SUPPORT_SPACING_M)
    assert final["F"].y == pytest.approx(final["hooker"].y)
    assert final["9"].x == pytest.approx(final["hooker"].x)
    assert final["hooker"].y - final["9"].y == pytest.approx(config.SPEC_MAUL_REAR_DISTANCE_M)
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


def test_seven_man_squeeze_11_cold():
    spec = load_call_spec(SEVEN_SQUEEZE_11_PATH)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    arrival, peak = events["trigger_arrival"], events["jump_peak"]
    front_x = formations.call_spec_jump_x("1", spec.formation)
    dummy_x = front_x + config.SPEC_POD_LIFT_HALF_SPACING
    j2_frames = timeline["players"]["J2"]
    dummy_time = next(frame.t for frame in j2_frames
                      if frame.t > arrival and frame.pos.x == pytest.approx(dummy_x))
    dummy_j1, _ = interpolate.sample(timeline["players"]["J1"], dummy_time)
    assert dummy_j1.as_tuple() == pytest.approx((front_x, config.ATTACK_LINE_Y))
    assert arrival < dummy_time < peak - config.SPEC_JUMP_RISE_S
    j1_maul = formations.call_spec_target("1.maul_left", spec.formation)
    j1_positions = [interpolate.sample(timeline["players"]["J1"], dummy_time + (peak - dummy_time) * i / 100)[0]
                    for i in range(101)]
    assert all(a.y >= b.y - 1e-8 for a, b in zip(j1_positions, j1_positions[1:]))
    assert j1_positions[-1].as_tuple() == pytest.approx(j1_maul.as_tuple())
    jumper, scale = interpolate.sample(j2_frames, peak)
    assert jumper.x == pytest.approx(front_x)
    assert jumper.x < dummy_x
    assert scale == pytest.approx(config.JUMP_SCALE)
    for role, x in (("L1", front_x - config.SPEC_POD_LIFT_HALF_SPACING),
                    ("J3", front_x + config.SPEC_POD_LIFT_HALF_SPACING)):
        lifter, _ = interpolate.sample(timeline["players"][role], peak)
        assert lifter.x == pytest.approx(x)
    ball, _ = interpolate.sample(timeline["ball"], peak)
    assert ball.x == pytest.approx(jumper.x)
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > arrival and holder is None)
    assert dummy_time < release < peak
    assert (peak, "J2") in timeline["ball_holder_changes"]
    assert timeline["ball_holder_changes"][-1][1] == "hooker"
    extra_at_dummy, _ = interpolate.sample(timeline["players"]["F"], dummy_time)
    extra_before_catch, _ = interpolate.sample(timeline["players"]["F"], peak - 0.1)
    extra_at_catch, _ = interpolate.sample(timeline["players"]["F"], peak)
    assert extra_at_catch.x < extra_before_catch.x < extra_at_dummy.x
    front_nine, _ = interpolate.sample(timeline["players"]["9"], peak)
    assert front_nine.x == pytest.approx(config.FIVE_M_LINE + config.LINE_BOOKEND_INSET)
    final = {role: interpolate.sample(timeline["players"][role], timeline["duration"])[0]
             for role in ("hooker", "9", "F")}
    assert final["F"].x - final["hooker"].x == pytest.approx(config.SPEC_MAUL_SUPPORT_SPACING_M)
    assert final["F"].y == pytest.approx(final["hooker"].y)
    assert final["9"].x == pytest.approx(final["hooker"].x)
    assert final["hooker"].y - final["9"].y == pytest.approx(config.SPEC_MAUL_REAR_DISTANCE_M)
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


def test_seven_man_squeeze_11_delays_back_jumper():
    timeline = build_call_timeline(load_call_spec(SEVEN_SQUEEZE_11_PATH))
    arrival = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_arrival")
    frames = timeline["players"]["J3"]
    initial, _ = interpolate.sample(frames, arrival)
    delayed, _ = interpolate.sample(frames, arrival + 0.4)
    following, _ = interpolate.sample(frames, arrival + 0.9)
    assert delayed.as_tuple() == pytest.approx(initial.as_tuple())
    assert following.x < initial.x - 0.2


def test_seven_man_squeeze_11_back_lifter_approaches_maul_without_stopping():
    timeline = build_call_timeline(load_call_spec(SEVEN_SQUEEZE_11_PATH))
    events = {event["type"]: event["time"] for event in timeline["events"]}
    arrival, peak = events["trigger_arrival"], events["jump_peak"]
    frames = timeline["players"]["L2"]
    times = [arrival + 0.6 + (peak - arrival - 0.6) * i / 12 for i in range(13)]
    positions = [interpolate.sample(frames, time)[0] for time in times]
    assert all(a.x - b.x > 0.05 for a, b in zip(positions, positions[1:]))
    assert positions[-1].x < positions[0].x - 4.0
    final, _ = interpolate.sample(frames, timeline["duration"])
    assert final.x == pytest.approx(config.SPEC_7MAN_FRONT_JUMP_X + config.SPEC_MAUL_SUPPORT_SPACING_M)
    assert final.y == pytest.approx(config.ATTACK_LINE_Y - config.MAUL_RECEIVER_DISTANCE_M)


def test_seven_man_squeeze_11_back_lifter_stays_in_line_until_throw():
    timeline = build_call_timeline(load_call_spec(SEVEN_SQUEEZE_11_PATH))
    arrival = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_arrival")
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > arrival and holder is None)
    frames = timeline["players"]["L2"]
    before_throw = [interpolate.sample(frames, arrival + (release - arrival) * i / 100)[0]
                    for i in range(101)]
    assert all(position.y == pytest.approx(config.ATTACK_LINE_Y) for position in before_throw)
    before, _ = interpolate.sample(frames, release - 0.1)
    at_throw, _ = interpolate.sample(frames, release)
    after, _ = interpolate.sample(frames, release + 0.1)
    assert before.x > at_throw.x > after.x
    descending, _ = interpolate.sample(frames, release + 1.0)
    assert descending.y < at_throw.y
    assert math.dist(at_throw.as_tuple(), after.as_tuple()) >= math.dist(before.as_tuple(), at_throw.as_tuple()) * 0.5


def test_seven_man_squeeze_12_cold():
    spec = load_call_spec(SEVEN_SQUEEZE_12_PATH)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    dummy_start, dummy_peak, dummy_end = (events[name] for name in
                                          ("dummy_jump_start", "dummy_jump_peak", "dummy_jump_end"))
    peak = events["jump_peak"]
    front, scale = interpolate.sample(timeline["players"]["J1"], dummy_peak)
    assert front.x == pytest.approx(formations.call_spec_jump_x("1", spec.formation))
    assert scale == pytest.approx(config.DUMMY_JUMP_SCALE)
    for role in ("J1", "J2"):
        off_line, _ = interpolate.sample(timeline["players"][role], dummy_end)
        assert off_line.y == pytest.approx(config.ATTACK_LINE_Y + config.DUMMY_JUMP_OFFSET_Y)
    l1_start, _ = interpolate.sample(timeline["players"]["L1"], dummy_start)
    l1_during, _ = interpolate.sample(timeline["players"]["L1"], dummy_end)
    assert l1_during.x > l1_start.x
    for role in ("J1", "J2"):
        start, _ = interpolate.sample(timeline["players"][role], dummy_end)
        returning = next(a.t for a, b in zip(timeline["players"][role], timeline["players"][role][1:])
                         if a.t >= dummy_end and b.pos.y > a.pos.y + 1e-10)
        following, _ = interpolate.sample(timeline["players"][role], returning + 0.1)
        assert following.y > start.y
    jumper, scale = interpolate.sample(timeline["players"]["J3"], peak)
    assert jumper.x == pytest.approx(config.CALL_TOKEN_X["2"])
    assert scale == pytest.approx(config.JUMP_SCALE)
    for role, x in (("L1", jumper.x - config.SPEC_POD_LIFT_HALF_SPACING),
                    ("L2", jumper.x + config.SPEC_POD_LIFT_HALF_SPACING)):
        lifter, _ = interpolate.sample(timeline["players"][role], peak)
        assert lifter.x == pytest.approx(x)
    ball, _ = interpolate.sample(timeline["ball"], peak)
    assert ball.x == pytest.approx(jumper.x)
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > dummy_start and holder is None)
    assert dummy_end <= release < peak
    for role in ("J1", "J2"):
        rejoined, _ = interpolate.sample(timeline["players"][role], release)
        assert rejoined.y == pytest.approx(config.ATTACK_LINE_Y)
    assert (peak, "J3") in timeline["ball_holder_changes"]
    assert next(event["role"] for event in timeline["events"] if event["type"] == "rip_start") == "J2"
    assert [holder for time, holder in timeline["ball_holder_changes"] if time > peak][:2] == ["J2", "hooker"]
    assert timeline["ball_holder_changes"][-1][1] == "hooker"
    nine, _ = interpolate.sample(timeline["players"]["9"], peak)
    assert nine.x == pytest.approx(config.FIVE_M_LINE + config.LINE_BOOKEND_INSET)
    back_before, _ = interpolate.sample(timeline["players"]["F"], peak - 0.1)
    back_at_peak, _ = interpolate.sample(timeline["players"]["F"], peak)
    assert back_at_peak.x < back_before.x
    assert back_at_peak.y == pytest.approx(config.ATTACK_LINE_Y)
    back_arrival = next(event["time"] for event in timeline["events"]
                        if event["type"] == "late_maul_support" and event["role"] == "F")
    back_path = [interpolate.sample(timeline["players"]["F"], peak + (back_arrival - peak) * i / 100)[0]
                 for i in range(101)]
    distance = sum(math.dist(a.as_tuple(), b.as_tuple()) for a, b in zip(back_path, back_path[1:]))
    assert distance <= 1.2 * math.dist(back_path[0].as_tuple(), back_path[-1].as_tuple())
    final = {role: interpolate.sample(timeline["players"][role], timeline["duration"])[0]
             for role in ("hooker", "9", "F", "J1", "J2", "R")}
    assert final["J1"].x == pytest.approx(jumper.x - config.SPEC_MAUL_SUPPORT_SPACING_M)
    assert final["J2"].x == pytest.approx(jumper.x)
    assert final["R"].x == pytest.approx(jumper.x + config.SPEC_MAUL_SUPPORT_SPACING_M)
    assert final["J1"].y == pytest.approx(final["J2"].y)
    assert final["J2"].y == pytest.approx(final["R"].y)
    assert final["F"].x - final["hooker"].x == pytest.approx(config.SPEC_MAUL_SUPPORT_SPACING_M)
    assert final["F"].y == pytest.approx(final["hooker"].y)
    assert final["9"].x == pytest.approx(final["hooker"].x)
    assert final["hooker"].y - final["9"].y == pytest.approx(config.SPEC_MAUL_REAR_DISTANCE_M)
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


def test_seven_man_extra_forward_walks_until_catch():
    timeline = build_call_timeline(load_call_spec(SEVEN_SQUEEZE_PATH))
    events = {event["type"]: event["time"] for event in timeline["events"]}
    start, catch = events["trigger_arrival"], events["jump_peak"]
    frames = timeline["players"]["F"]
    positions = [interpolate.sample(frames, start + (catch - start) * i / 100)[0] for i in range(101)]
    assert all(a.x >= b.x for a, b in zip(positions, positions[1:]))
    assert all(pos.y == pytest.approx(config.ATTACK_LINE_Y) for pos in positions)
    assert positions[-1].x < 13.4
    assert positions[-1].x < positions[-2].x
    speeds = [math.dist(a.as_tuple(), b.as_tuple()) / ((catch - start) / 100)
              for a, b in zip(positions, positions[1:])]
    assert 1.1 < max(speeds) <= 1.3 + 1e-6
    after_catch, _ = interpolate.sample(frames, catch + 0.05)
    assert abs(after_catch.facing_deg - positions[-1].facing_deg) < 15


def test_seven_man_extra_forward_takes_direct_route_to_maul():
    timeline = build_call_timeline(load_call_spec(SEVEN_SQUEEZE_PATH))
    catch = next(event["time"] for event in timeline["events"] if event["type"] == "jump_peak")
    arrival = next(event["time"] for event in timeline["events"]
                   if event["type"] == "late_maul_support" and event["role"] == "F")
    frames = timeline["players"]["F"]
    positions = [interpolate.sample(frames, catch + (arrival - catch) * i / 200)[0] for i in range(201)]
    distance = sum(math.dist(a.as_tuple(), b.as_tuple()) for a, b in zip(positions, positions[1:]))
    direct_distance = math.dist(positions[0].as_tuple(), positions[-1].as_tuple())
    assert distance <= direct_distance * 1.02
    after_catch, _ = interpolate.sample(frames, catch + 0.1)
    assert after_catch.x < positions[0].x - 0.02


def test_seven_man_nine_assembles_promptly_and_faces_hooker():
    spec = load_call_spec(SEVEN_SQUEEZE_PATH)
    timeline = build_call_timeline(spec)
    call_time = timeline["speech"][0]["t"]
    formed = formations.call_spec_positions(spec.formation)["9"]
    frames = timeline["players"]["9"]
    first_move = next(
        a.t for a, b in zip(frames, frames[1:])
        if math.dist(a.pos.as_tuple(), b.pos.as_tuple()) > 1e-6
    )
    arrival = next(
        frame for frame in frames
        if frame.t >= call_time and math.dist(frame.pos.as_tuple(), formed.as_tuple()) < 1e-12
    )
    other_arrival = next(
        frame.t for frame in timeline["players"]["F"]
        if frame.t >= call_time and frame.pos.as_tuple() == pytest.approx(
            formations.call_spec_positions(spec.formation)["F"].as_tuple()
        )
    )
    assert first_move == pytest.approx(call_time, abs=0.05)
    assert arrival.t <= other_arrival + 1.0
    assert arrival.pos.facing_deg % 360 == pytest.approx(180)


@pytest.mark.parametrize("path", [SEVEN_SQUEEZE_PATH, SQUEEZE_PATH, SQUEEZE_HOT_PATH])
def test_jumper_does_not_spin_while_rising(path):
    timeline = build_call_timeline(load_call_spec(path))
    peak = next(event["time"] for event in timeline["events"] if event["type"] == "jump_peak")
    start = peak - config.SPEC_JUMP_RISE_S
    before, _ = interpolate.sample(timeline["players"]["J1"], start)
    at_peak, _ = interpolate.sample(timeline["players"]["J1"], peak)
    assert abs(at_peak.facing_deg - before.facing_deg) < 1e-6


def test_seven_man_squeeze_rejects_unimplemented_play():
    spec = replace(load_call_spec(SEVEN_SQUEEZE_PATH), play="hot")
    with pytest.raises(ValueError, match="Only cold and flyby plays"):
        build_call_timeline(spec)


def test_seven_man_squeeze_2_plus_flyby():
    spec = load_call_spec(SEVEN_SQUEEZE_2_PLUS_FLYBY_PATH)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    arrival, peak = events["trigger_arrival"], events["jump_peak"]
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > arrival and holder is None)
    rip, passed, caught, pod_end = (events[name] for name in
                                    ("rip_start", "flyby_pass", "flyby_catch", "flyby_pod_at_15m"))
    assert release < peak < rip < passed < caught < pod_end
    assert timeline["duration"] == pytest.approx(pod_end)
    assert timeline["ball_holder_changes"][-4:] == [(peak, "J2"), (rip, "R"), (passed, None), (caught, "L1")]
    for role, expected_x in (("J1", config.CALL_TOKEN_X["2+"] - config.SPEC_POD_LIFT_HALF_SPACING),
                             ("J2", config.CALL_TOKEN_X["2+"]),
                             ("J3", config.CALL_TOKEN_X["2+"] + config.SPEC_POD_LIFT_HALF_SPACING)):
        position, scale = interpolate.sample(timeline["players"][role], peak)
        assert position.x == pytest.approx(expected_x)
        if role == "J2":
            assert scale == pytest.approx(config.JUMP_SCALE)
    nine_at_release, _ = interpolate.sample(timeline["players"]["9"], release)
    nine_at_peak, _ = interpolate.sample(timeline["players"]["9"], peak)
    assert nine_at_release.x == pytest.approx(config.FIVE_M_LINE + config.LINE_BOOKEND_INSET)
    assert nine_at_peak.as_tuple() == pytest.approx(nine_at_release.as_tuple())
    for role in ("L2", "F"):
        before, _ = interpolate.sample(timeline["players"][role], peak - 0.1)
        at_peak, _ = interpolate.sample(timeline["players"][role], peak)
        assert at_peak.x < before.x
        assert at_peak.y == pytest.approx(config.ATTACK_LINE_Y)
    lead, _ = interpolate.sample(timeline["players"]["L1"], caught)
    ball, _ = interpolate.sample(timeline["ball"], caught)
    assert ball.as_tuple() == pytest.approx(lead.as_tuple())
    final = {role: interpolate.sample(timeline["players"][role], pod_end)[0]
             for role in ("L1", "hooker", "R")}
    assert final["hooker"].x > final["L1"].x > final["R"].x >= config.FIFTEEN_M_LINE - 1e-8
    assert math.dist(final["hooker"].as_tuple(), final["L1"].as_tuple()) == pytest.approx(
        config.SPEC_FLYBY_POD_SPACING_M, abs=config.SPEC_FLYBY_POD_SPACING_TOLERANCE_M
    )
    for role, position in final.items():
        before, _ = interpolate.sample(timeline["players"][role], pod_end - 0.1)
        assert math.dist(before.as_tuple(), position.as_tuple()) > 0
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


def test_seven_man_squeeze_11_flyby():
    spec = load_call_spec(SEVEN_SQUEEZE_11_FLYBY_PATH)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    arrival, peak = events["trigger_arrival"], events["jump_peak"]
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > arrival and holder is None)
    rip, passed, caught, pod_end = (events[name] for name in
                                    ("rip_start", "flyby_pass", "flyby_catch", "flyby_pod_finish"))
    dummy_x = formations.call_spec_jump_x("1", spec.formation) + config.SPEC_POD_LIFT_HALF_SPACING
    dummy_time = next(frame.t for frame in timeline["players"]["J2"]
                      if frame.t > arrival and frame.pos.x == pytest.approx(dummy_x))
    front_x = formations.call_spec_jump_x("1", spec.formation)
    front, _ = interpolate.sample(timeline["players"]["J1"], dummy_time)
    assert front.as_tuple() == pytest.approx((front_x, config.ATTACK_LINE_Y))
    assert arrival < dummy_time < release < peak < rip < passed < caught < pod_end
    j3_initial, _ = interpolate.sample(timeline["players"]["J3"], arrival)
    j3_delayed, _ = interpolate.sample(timeline["players"]["J3"], arrival + 0.4)
    j3_following, _ = interpolate.sample(timeline["players"]["J3"], arrival + 0.9)
    assert j3_delayed.as_tuple() == pytest.approx(j3_initial.as_tuple())
    assert j3_following.x < j3_initial.x - 0.2
    for role, expected_x in (("L1", front_x - config.SPEC_POD_LIFT_HALF_SPACING),
                             ("J2", front_x),
                             ("J3", front_x + config.SPEC_POD_LIFT_HALF_SPACING)):
        position, scale = interpolate.sample(timeline["players"][role], peak)
        assert position.x == pytest.approx(expected_x)
        if role == "J2":
            assert scale == pytest.approx(config.JUMP_SCALE)
    assert timeline["ball_holder_changes"][-4:] == [(peak, "J2"), (rip, "R"), (passed, None), (caught, "hooker")]
    before_throw = [interpolate.sample(timeline["players"]["L2"], arrival + (release - arrival) * i / 100)[0]
                    for i in range(101)]
    assert all(position.y == pytest.approx(config.ATTACK_LINE_Y) for position in before_throw)
    l2_at_release = before_throw[-1]
    l2_after, _ = interpolate.sample(timeline["players"]["L2"], release + 0.2)
    assert l2_after.x < l2_at_release.x
    l2_descending, _ = interpolate.sample(timeline["players"]["L2"], release + 1.0)
    assert l2_descending.y < l2_at_release.y
    l2_before, _ = interpolate.sample(timeline["players"]["L2"], release - 0.2)
    assert math.dist(l2_at_release.as_tuple(), l2_after.as_tuple()) >= math.dist(
        l2_before.as_tuple(), l2_at_release.as_tuple()
    ) * 0.5
    l2_final, _ = interpolate.sample(timeline["players"]["L2"], pod_end)
    assert l2_final.as_tuple() == pytest.approx(formations.call_spec_target("1.maul_right", spec.formation).as_tuple())
    j1_final, _ = interpolate.sample(timeline["players"]["J1"], pod_end)
    assert j1_final.as_tuple() == pytest.approx(formations.call_spec_target("1.maul_left", spec.formation).as_tuple())
    back_before, _ = interpolate.sample(timeline["players"]["F"], release)
    back_earlier, _ = interpolate.sample(timeline["players"]["F"], release - 0.2)
    back_at_peak, _ = interpolate.sample(timeline["players"]["F"], peak)
    assert back_before.x < back_earlier.x
    assert back_before.y == pytest.approx(config.ATTACK_LINE_Y)
    assert back_at_peak.y < back_before.y - 1
    prepared, _ = interpolate.sample(timeline["players"]["F"], events["flyby_link_prepared"])
    furthest_front = min(
        interpolate.sample(timeline["players"]["F"], release + (events["flyby_link_prepared"] - release) * i / 100)[0].x
        for i in range(101)
    )
    assert prepared.x > furthest_front + 0.04
    assert prepared.y == pytest.approx(config.ATTACK_LINE_Y - config.SPEC_FLYBY_LINK_RETREAT_DEPTH_M)
    assert prepared.facing_deg % 360 == pytest.approx(90)
    assert pod_end - caught < 3.5
    running = [
        interpolate.sample(timeline["players"]["F"], caught + (pod_end - caught) * i / 100)[0]
        for i in range(101)
    ]
    assert all(after.x >= before.x - 1e-8 and after.y >= before.y - 1e-8
               for before, after in zip(running, running[1:]))
    nine, _ = interpolate.sample(timeline["players"]["9"], peak)
    assert nine.x == pytest.approx(config.FIVE_M_LINE + config.LINE_BOOKEND_INSET)
    nine_end, _ = interpolate.sample(timeline["players"]["9"], pod_end)
    assert nine_end.as_tuple() == pytest.approx(nine.as_tuple())
    lead, _ = interpolate.sample(timeline["players"]["hooker"], caught)
    hooker_at_release, _ = interpolate.sample(timeline["players"]["hooker"], release)
    hooker_after_release, _ = interpolate.sample(timeline["players"]["hooker"], release + 0.2)
    assert hooker_at_release.x == pytest.approx(config.HOOKER_THROW_POS[0])
    assert hooker_after_release.x > hooker_at_release.x
    ball, _ = interpolate.sample(timeline["ball"], caught)
    assert ball.as_tuple() == pytest.approx(lead.as_tuple())
    link, _ = interpolate.sample(timeline["players"]["F"], caught)
    assert lead.x < link.x
    for i in range(math.ceil((pod_end - caught) * 100) + 1):
        time = min(caught + i / 100, pod_end)
        lead_pos, _ = interpolate.sample(timeline["players"]["hooker"], time)
        link_pos, _ = interpolate.sample(timeline["players"]["F"], time)
        assert link_pos.x > lead_pos.x
        assert link_pos.x <= 14
        assert link_pos.y < lead_pos.y - 0.2
    final = {role: interpolate.sample(timeline["players"][role], pod_end)[0]
             for role in ("hooker", "F", "R")}
    assert timeline["duration"] == pytest.approx(pod_end)
    assert 11 <= final["R"].x < final["hooker"].x < final["F"].x <= 14
    assert "flyby_pod_at_15m" not in events
    assert math.dist(final["F"].as_tuple(), final["hooker"].as_tuple()) == pytest.approx(
        config.SPEC_FLYBY_POD_SPACING_M, abs=config.SPEC_FLYBY_POD_SPACING_TOLERANCE_M
    )
    assert final["hooker"].y - final["F"].y == pytest.approx(config.SPEC_FLYBY_LINK_PASS_SETBACK_M)
    for role, position in final.items():
        assert position.facing_deg % 360 == pytest.approx(90)
        before, _ = interpolate.sample(timeline["players"][role], pod_end - 0.1)
        assert math.dist(before.as_tuple(), position.as_tuple()) > 0
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


def test_seven_man_squeeze_12_flyby():
    spec = load_call_spec(SEVEN_SQUEEZE_12_FLYBY_PATH)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    dummy_start, dummy_peak, dummy_end = (events[name] for name in
                                          ("dummy_jump_start", "dummy_jump_peak", "dummy_jump_end"))
    peak, rip, passed, caught, end = (events[name] for name in
                                     ("jump_peak", "rip_start", "flyby_pass", "flyby_catch", "flyby_pod_finish"))
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > dummy_start and holder is None)
    assert dummy_start < dummy_peak < dummy_end < release < peak < rip < passed < caught < end
    front, scale = interpolate.sample(timeline["players"]["J1"], dummy_peak)
    assert front.x == pytest.approx(formations.call_spec_jump_x("1", spec.formation))
    assert scale == pytest.approx(config.DUMMY_JUMP_SCALE)
    for role in ("J1", "J2"):
        off_line, _ = interpolate.sample(timeline["players"][role], dummy_end)
        returning = next(a.t for a, b in zip(timeline["players"][role], timeline["players"][role][1:])
                         if a.t >= dummy_end and b.pos.y > a.pos.y + 1e-10)
        following, _ = interpolate.sample(timeline["players"][role], returning + 0.1)
        rejoined, _ = interpolate.sample(timeline["players"][role], release)
        assert following.y > off_line.y
        assert rejoined.y == pytest.approx(config.ATTACK_LINE_Y)
    for role, x in (("L1", config.CALL_TOKEN_X["2"] - config.SPEC_POD_LIFT_HALF_SPACING),
                    ("J3", config.CALL_TOKEN_X["2"]),
                    ("L2", config.CALL_TOKEN_X["2"] + config.SPEC_POD_LIFT_HALF_SPACING)):
        position, scale = interpolate.sample(timeline["players"][role], peak)
        assert position.x == pytest.approx(x)
        if role == "J3":
            assert scale == pytest.approx(config.JUMP_SCALE)
    assert timeline["ball_holder_changes"][-4:] == [(peak, "J3"), (rip, "J2"), (passed, None), (caught, "J1")]
    assert next(event["role"] for event in timeline["events"] if event["type"] == "rip_start") == "J2"
    nine, _ = interpolate.sample(timeline["players"]["9"], release)
    assert nine.x == pytest.approx(config.FIVE_M_LINE + config.LINE_BOOKEND_INSET)
    assert nine.y == pytest.approx(config.ATTACK_LINE_Y)
    jumper_target = formations.call_spec_target("2.jumper", spec.formation)
    for role, target in (("J2", formations.call_spec_receiver_position(jumper_target)),
                         ("R", formations.call_spec_target("2.maul_right", spec.formation))):
        position, _ = interpolate.sample(timeline["players"][role], end)
        assert position.as_tuple() == pytest.approx(target.as_tuple())
        assert position.facing_deg % 360 == pytest.approx(90)
    ball, _ = interpolate.sample(timeline["ball"], caught)
    lead, _ = interpolate.sample(timeline["players"]["J1"], caught)
    assert ball.as_tuple() == pytest.approx(lead.as_tuple())
    for i in range(101):
        time = caught + (end - caught) * i / 100
        lead, _ = interpolate.sample(timeline["players"]["J1"], time)
        pull, _ = interpolate.sample(timeline["players"]["9"], time)
        cleaner, _ = interpolate.sample(timeline["players"]["hooker"], time)
        link, _ = interpolate.sample(timeline["players"]["F"], time)
        assert abs(pull.x - lead.x) < 0.6
        assert pull.y < lead.y - config.SPEC_MIN_SEPARATION_M
        assert cleaner.x < lead.x < link.x
    final = {role: interpolate.sample(timeline["players"][role], end)[0]
             for role in ("J1", "F", "hooker", "9")}
    assert final["J1"].x >= config.FIFTEEN_M_LINE
    assert math.dist(final["J1"].as_tuple(), final["F"].as_tuple()) == pytest.approx(
        config.SPEC_FLYBY_POD_SPACING_M, abs=config.SPEC_FLYBY_POD_SPACING_TOLERANCE_M
    )
    for role, position in final.items():
        before, _ = interpolate.sample(timeline["players"][role], end - 0.1)
        assert math.dist(before.as_tuple(), position.as_tuple()) > 0
        assert position.facing_deg % 360 == pytest.approx(90)
    for i in range(math.ceil(end * 100) + 1):
        time = min(i / 100, end)
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


def test_maul_support_target_must_be_a_known_position():
    spec = load_call_spec(SEVEN_SQUEEZE_11_FLYBY_PATH)
    phases = list(spec.phases)
    phase = phases[-2]
    action = phase.actions[0]
    assert isinstance(action, ColdMaul)
    phases[-2] = replace(phase, actions=(replace(action, support_targets=(("L2", "unknown"),)),))
    with pytest.raises(ValueError, match="Unknown position target"):
        build_call_timeline(replace(spec, phases=tuple(phases)))


@pytest.mark.parametrize(("field", "role"), [("cleaner", "L1"), ("pull", "J3")])
def test_flyby_followers_cannot_be_in_the_lifting_pod(field, role):
    spec = load_call_spec(SEVEN_SQUEEZE_12_FLYBY_PATH)
    phases = list(spec.phases)
    phase = phases[-1]
    phases[-1] = replace(phase, actions=(replace(phase.actions[0], **{field: role}),))
    with pytest.raises(ValueError, match="Flyby runners must be outside the lifting pod"):
        build_call_timeline(replace(spec, phases=tuple(phases)))


def test_flyby_follower_cannot_also_be_maul_support():
    spec = load_call_spec(SEVEN_SQUEEZE_12_FLYBY_PATH)
    phases = list(spec.phases)
    phase = phases[-1]
    phases[-1] = replace(phase, actions=(replace(phase.actions[0], cleaner="R"),))
    with pytest.raises(ValueError, match="Flyby cleaner must be available at the throw"):
        build_call_timeline(replace(spec, phases=tuple(phases)))


def test_flyby_rip_detach_pass_and_moving_pod():
    spec = load_call_spec(FLYBY_PATH)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > events["hooker_ready"] and holder is None)
    rip, turn, passed, caught, turn_end, end = (events[name] for name in (
        "flyby_detach", "flyby_turn_start", "flyby_pass", "flyby_catch", "flyby_turn_end", "flyby_pod_at_15m",
    ))
    assert release < events["jump_peak"] < rip == turn == events["rip_start"] == events["shoulder_transfer_end"]
    assert rip < passed < caught < turn_end < end
    assert timeline["ball_holder_changes"][-3:] == [(rip, "R"), (passed, None), (caught, "L1")]
    hooker_start, _ = interpolate.sample(timeline["players"]["hooker"], release)
    hooker_moving, _ = interpolate.sample(timeline["players"]["hooker"], release + 0.2)
    assert math.dist(hooker_start.as_tuple(), hooker_moving.as_tuple()) > 0
    receiver = timeline["players"]["R"]
    before, _ = interpolate.sample(receiver, rip)
    jumper, _ = interpolate.sample(timeline["players"]["J3"], rip)
    catch_ball, _ = interpolate.sample(timeline["ball"], events["jump_peak"])
    presented_ball, _ = interpolate.sample(timeline["ball"], rip)
    assert catch_ball.y > jumper.y > presented_ball.y > before.y
    detached, _ = interpolate.sample(receiver, turn_end)
    assert before.facing_deg == pytest.approx(90)
    assert detached.facing_deg == pytest.approx(before.facing_deg + 180)
    assert detached.x == pytest.approx(before.x)
    assert detached.y == pytest.approx(before.y - 0.3)
    turn_positions = [
        interpolate.sample(receiver, rip + (turn_end - rip) * i / 10)[0]
        for i in range(11)
    ]
    assert all(a.y > b.y and a.facing_deg < b.facing_deg for a, b in zip(turn_positions, turn_positions[1:]))
    for i in range(21):
        moment = rip + (passed - rip) * i / 20
        carrier, _ = interpolate.sample(receiver, moment)
        ball, _ = interpolate.sample(timeline["ball"], moment)
        angle = math.radians(carrier.facing_deg)
        front = (carrier.x + config.SPEC_BALL_PRESENT_OFFSET_M * math.cos(angle),
                 carrier.y + config.SPEC_BALL_PRESENT_OFFSET_M * math.sin(angle))
        assert ball.as_tuple() == pytest.approx(front, abs=3e-4)
        assert ball.facing_deg == pytest.approx(carrier.facing_deg)
    at_pass, _ = interpolate.sample(receiver, passed)
    after_pass, _ = interpolate.sample(receiver, (passed + caught) / 2)
    assert before.y > at_pass.y > detached.y
    assert before.facing_deg < at_pass.facing_deg < detached.facing_deg
    assert after_pass.y < at_pass.y
    assert after_pass.facing_deg > at_pass.facing_deg
    origin, _ = interpolate.sample(timeline["ball"], passed)
    lead, _ = interpolate.sample(timeline["players"]["L1"], caught)
    assert lead.x == pytest.approx(origin.x)
    assert lead.y == pytest.approx(origin.y - 1.0)
    assert caught - passed == pytest.approx(1.0 / config.SPEC_THROW_SPEED_MPS)
    final = {role: interpolate.sample(timeline["players"][role], end)[0] for role in ("L1", "hooker", "R", "J2")}
    assert all(final[role].x >= config.FIFTEEN_M_LINE - 1e-8 for role in ("L1", "hooker", "R"))
    assert final["hooker"].x > final["L1"].x > final["R"].x
    assert math.dist(final["hooker"].as_tuple(), final["L1"].as_tuple()) == pytest.approx(2.0, abs=0.1)
    assert abs(final["hooker"].y - final["L1"].y) <= 0.1
    assert final["L1"].x - final["R"].x <= 1.0
    assert final["R"].y < final["L1"].y
    assert final["J2"].x < final["L1"].x
    for role in ("L1", "hooker", "R"):
        assert final[role].facing_deg % 360 == pytest.approx(90)
    for role in ("L1", "hooker", "R"):
        earlier, _ = interpolate.sample(timeline["players"][role], end - 0.1)
        assert math.dist(earlier.as_tuple(), final[role].as_tuple()) > 0
    for role in ("L1", "hooker"):
        before, _ = interpolate.sample(timeline["players"][role], caught + 0.1)
        after, _ = interpolate.sample(timeline["players"][role], caught + 0.3)
        assert 0 < math.dist(before.as_tuple(), after.as_tuple()) / 0.2 <= _player_max_speed(role)
    lead_early, _ = interpolate.sample(timeline["players"]["L1"], release + 0.9)
    lead_later, _ = interpolate.sample(timeline["players"]["L1"], release + 1.1)
    approach_speed = math.dist(lead_early.as_tuple(), lead_later.as_tuple()) / 0.2
    assert 0 < approach_speed < config.SPEC_FLYBY_LEAD_RUN_SPEED_MPS
    for moment in (release + config.SPEC_FLYBY_LINK_ACCELERATION_S + 0.1, caught + 0.1, end - 0.2):
        first, _ = interpolate.sample(timeline["players"]["hooker"], moment)
        second, _ = interpolate.sample(timeline["players"]["hooker"], moment + 0.1)
        assert 0 < math.dist(first.as_tuple(), second.as_tuple()) / 0.1 <= _player_max_speed("hooker")
    lead_frames = timeline["players"]["L1"]
    lead_at_15 = next(
        a.t + (15 - a.pos.x) * (b.t - a.t) / (b.pos.x - a.pos.x)
        for a, b in zip(lead_frames, lead_frames[1:]) if a.t >= release and a.pos.x < 15 <= b.pos.x
    )
    at_15, _ = interpolate.sample(lead_frames, lead_at_15)
    link_at_15, _ = interpolate.sample(timeline["players"]["hooker"], lead_at_15)
    assert math.dist(at_15.as_tuple(), link_at_15.as_tuple()) == pytest.approx(2.0, abs=0.3)
    hooker_frames = timeline["players"]["hooker"]
    maul_x = interpolate.sample(timeline["players"]["J3"], events["jump_peak"])[0].x
    hooker_at_maul = next(
        a.t + (maul_x - a.pos.x) * (b.t - a.t) / (b.pos.x - a.pos.x)
        for a, b in zip(hooker_frames, hooker_frames[1:]) if a.t >= release and a.pos.x < maul_x <= b.pos.x
    )
    link_at_maul, _ = interpolate.sample(hooker_frames, hooker_at_maul)
    receiver_at_maul, _ = interpolate.sample(timeline["players"]["R"], hooker_at_maul)
    assert 0.68 <= receiver_at_maul.y - link_at_maul.y <= 2.0
    assert min(frame.pos.y for frame in timeline["players"]["L1"] if release <= frame.t <= end) >= config.ATTACK_LINE_Y - 2.5
    for moment in (caught, (caught + end) / 2, end):
        lead_pos, _ = interpolate.sample(timeline["players"]["L1"], moment)
        ball_pos, _ = interpolate.sample(timeline["ball"], moment)
        assert ball_pos.as_tuple() == pytest.approx(lead_pos.as_tuple())
    for i in range(math.ceil(end * 100) + 1):
        time = min(i / 100, end)
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


@pytest.mark.parametrize("setting", ["SPEC_FLYBY_TURN_DURATION_S", "SPEC_FLYBY_PASS_DISTANCE_M",
                                     "SPEC_FLYBY_DETACH_DISTANCE_M"])
def test_flyby_rejects_invalid_turn_settings(monkeypatch, setting):
    monkeypatch.setattr(config, setting, 0)
    with pytest.raises(ValueError, match="Flyby turn, retreat and pass settings"):
        build_call_timeline(load_call_spec(FLYBY_PATH))


def test_flyby_reports_incompatible_pod_spacing(monkeypatch):
    monkeypatch.setattr(config, "SPEC_FLYBY_POD_SPACING_TOLERANCE_M", 0.001)
    with pytest.raises(ValueError, match="Cannot coordinate Flyby runners"):
        build_call_timeline(load_call_spec(FLYBY_PATH))


def test_flyby_receiver_and_support_wait_for_throw():
    timeline = build_call_timeline(load_call_spec(FLYBY_PATH))
    events = {event["type"]: event["time"] for event in timeline["events"]}
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > events["hooker_ready"] and holder is None)

    def movement_start(role, after):
        return next(
            a.t for a, b in zip(timeline["players"][role], timeline["players"][role][1:])
            if a.t >= after - 1e-8 and math.dist(a.pos.as_tuple(), b.pos.as_tuple()) > 1e-9
        )

    receiver_at_release, _ = interpolate.sample(timeline["players"]["R"], release)
    assert receiver_at_release.x == pytest.approx(7.5)
    assert movement_start("R", events["trigger_arrival"]) == pytest.approx(release)
    for role in ("J2", "L1"):
        start = movement_start(role, release)
        assert start > release
        at_release, _ = interpolate.sample(timeline["players"][role], release)
        before, _ = interpolate.sample(timeline["players"][role], start - 0.01)
        ball, _ = interpolate.sample(timeline["ball"], start)
        assert before.as_tuple() == pytest.approx(at_release.as_tuple())
        assert ball.x == pytest.approx(at_release.x)
    j2_frames = timeline["players"]["J2"]
    assert all(
        math.dist(a.pos.as_tuple(), b.pos.as_tuple()) / (b.t - a.t) <= 2.4 + 1e-6
        for a, b in zip(j2_frames, j2_frames[1:]) if a.t >= release and b.t > a.t
    )


def test_hot_receiver_catches_and_passes_while_running():
    timeline = build_call_timeline(replace(
        load_call_spec(HOT_PATH), shorthand=False, huddle_call="5-man Split 2 Hot",
    ))
    events = {event["type"]: event["time"] for event in timeline["events"]}
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > events["hooker_ready"] and holder is None)
    peak, off_top, catch, passed = (events[name] for name in ("jump_peak", "hot_pass_start", "hot_catch", "hot_final_pass"))
    assert release < peak < off_top < catch < passed
    assert off_top < events["jump_landing"]
    receiver = timeline["players"]["9"]
    initial, _ = interpolate.sample(receiver, 0)
    huddle, _ = interpolate.sample(receiver, events["huddle_gathered"])
    standby, _ = interpolate.sample(receiver, events["ball_collected"])
    joining, _ = interpolate.sample(receiver, events["ball_collected"] + 0.2)
    assert initial.as_tuple() == pytest.approx((16, config.ATTACK_LINE_Y - config.SPEC_HUDDLE_DISTANCE_M))
    assert initial.facing_deg == pytest.approx(0)
    assert huddle.as_tuple() == pytest.approx(initial.as_tuple())
    breaking, _ = interpolate.sample(receiver, timeline["speech"][0]["t"] + 0.2)
    assert breaking.x < initial.x
    assert standby.as_tuple() == pytest.approx((10, config.ATTACK_LINE_Y - 2))
    assert math.dist(joining.as_tuple(), standby.as_tuple()) > 0
    start, _ = interpolate.sample(receiver, release)
    j1_start = formations.call_spec_positions("5-man-split")["J1"]
    assert start.x == pytest.approx(j1_start.x)
    assert start.y < j1_start.y
    assert start.facing_deg == pytest.approx(90)
    before, _ = interpolate.sample(receiver, release - 0.1)
    after, _ = interpolate.sample(receiver, release + 0.2)
    assert before.as_tuple() == pytest.approx(start.as_tuple())
    assert after.x > start.x
    catch_pos, _ = interpolate.sample(receiver, catch)
    pass_pos, _ = interpolate.sample(receiver, passed)
    assert pass_pos.x > catch_pos.x and pass_pos.y > catch_pos.y
    assert pass_pos.facing_deg > catch_pos.facing_deg
    assert 0 < catch_pos.facing_deg < pass_pos.facing_deg < 90
    for moment in (catch, (catch + passed) / 2, passed):
        player, _ = interpolate.sample(receiver, moment)
        ball, _ = interpolate.sample(timeline["ball"], moment)
        assert ball.as_tuple() == pytest.approx(player.as_tuple())
        before, _ = interpolate.sample(receiver, moment - 0.01)
        after, _ = interpolate.sample(receiver, moment + 0.01)
        assert math.dist(before.as_tuple(), after.as_tuple()) > 0
    assert timeline["ball"][-1].pos.x > config.PREVIEW_PITCH_X_MAX
    assert timeline["ball_holder_changes"][-3:] == [(off_top, None), (catch, "9"), (passed, None)]
    speeds = []
    for i in range(math.ceil((passed - release) * 100)):
        t = release + i / 100
        a, _ = interpolate.sample(receiver, t)
        b, _ = interpolate.sample(receiver, t + 0.01)
        speeds.append(math.dist(a.as_tuple(), b.as_tuple()) / 0.01)
    assert config.PLAYER_MAX_SPEED_MPS < max(speeds) <= config.SPEC_HOT_RECEIVER_SPEED_MPS + 1e-6


def test_hot_support_moves_without_collisions():
    spec = load_call_spec(HOT_PATH)
    timeline = build_call_timeline(spec)
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > 8 and holder is None)
    for role in ("J2", "L1", "hooker"):
        start, _ = interpolate.sample(timeline["players"][role], release)
        final, _ = interpolate.sample(timeline["players"][role], timeline["duration"])
        assert final.x > start.x
    assert interpolate.sample(timeline["players"]["hooker"], timeline["duration"])[0].x == pytest.approx(10)
    hooker, _ = interpolate.sample(timeline["players"]["hooker"], release + 2.0)
    assert hooker.y < config.ATTACK_LINE_Y
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


@pytest.mark.parametrize("opening", ["shorthand", "huddle"])
def test_squeeze_hot_front_pod_pass_and_unaccompanied_run(opening):
    spec = load_call_spec(SQUEEZE_HOT_PATH)
    if opening == "huddle":
        spec = replace(spec, shorthand=False, huddle_call="5-man Squeeze 1 Hot")
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > events["hooker_ready"] and holder is None)
    peak, off_top, catch, passed = (
        events[name] for name in ("jump_peak", "hot_pass_start", "hot_catch", "hot_final_pass")
    )
    assert release < peak < off_top < catch < passed
    assert next(event["role"] for event in timeline["events"] if event["type"] == "jump_peak") == "J1"
    jumper, _ = interpolate.sample(timeline["players"]["J1"], peak)
    front, _ = interpolate.sample(timeline["players"]["L1"], peak)
    back, _ = interpolate.sample(timeline["players"]["J2"], peak)
    assert jumper.x == pytest.approx(config.CALL_TOKEN_X["1"])
    assert front.x < jumper.x < back.x
    j1_frames = timeline["players"]["J1"]
    arrival = next(
        frame.t for frame in j1_frames
        if frame.t >= events["trigger_arrival"] and math.isclose(frame.pos.x, config.CALL_TOKEN_X["1"], abs_tol=1e-12, rel_tol=0)
    )
    jump_start = peak - config.SPEC_JUMP_RISE_S
    assert jump_start == pytest.approx(arrival, abs=1e-6)
    assert release < jump_start
    thrown, _ = interpolate.sample(timeline["ball"], release)
    caught_at_peak, _ = interpolate.sample(timeline["ball"], peak)
    assert caught_at_peak.as_tuple() == pytest.approx(formations.call_spec_catch_position("1").as_tuple())
    assert math.dist(thrown.as_tuple(), caught_at_peak.as_tuple()) / (peak - release) == pytest.approx(5.0)
    receiver = timeline["players"]["9"]
    def movement_start(role):
        return next(
            a.t for a, b in zip(timeline["players"][role], timeline["players"][role][1:])
            if a.t >= events["trigger_arrival"] - 1e-8 and math.dist(a.pos.as_tuple(), b.pos.as_tuple()) > 1e-8
        )

    front_start = movement_start("J1")
    receiver_start = movement_start("9")
    assert receiver_start > front_start
    initial = receiver[0].pos
    assert initial.x == pytest.approx(16)
    if opening == "huddle":
        assert interpolate.sample(receiver, events["huddle_gathered"])[0] == initial
    standby = formations.call_spec_hot_receiver_standby()
    assert standby.x == pytest.approx(10)
    assert interpolate.sample(receiver, timeline["speech"][0]["t"] + 0.2)[0].x < initial.x
    for moment in (events["ball_collected"], events["trigger_walk_start"], events["trigger_arrival"],
                   front_start, receiver_start):
        assert interpolate.sample(receiver, moment)[0] == standby
    assert all(frame.pos == standby for frame in receiver if events["ball_collected"] <= frame.t <= receiver_start)
    start, _ = interpolate.sample(receiver, release)
    catch_pos, _ = interpolate.sample(receiver, catch)
    at_pass, _ = interpolate.sample(receiver, off_top)
    assert at_pass.x == pytest.approx(jumper.x, abs=0.2)
    assert catch_pos.x <= jumper.x + 1.0
    before_throw, _ = interpolate.sample(receiver, release - 0.1)
    after_throw, _ = interpolate.sample(receiver, release + 0.1)
    assert before_throw.x > start.x > after_throw.x
    just_before_catch, _ = interpolate.sample(receiver, catch - 0.1)
    just_after_catch, _ = interpolate.sample(receiver, catch + 0.1)
    assert just_before_catch.x < catch_pos.x < just_after_catch.x
    assert math.dist(catch_pos.as_tuple(), just_after_catch.as_tuple()) / 0.1 > 0.2
    assert interpolate.sample(receiver, passed)[0].x > interpolate.sample(receiver, catch)[0].x
    assert all(
        math.dist(a.pos.as_tuple(), b.pos.as_tuple()) / (b.t - a.t) <= config.SPEC_HOT_RECEIVER_SPEED_MPS + 1e-6
        for a, b in zip(receiver, receiver[1:]) if receiver_start <= a.t < b.t <= release
    )
    for moment in (catch, (catch + passed) / 2, passed):
        position, _ = interpolate.sample(receiver, moment)
        ball, _ = interpolate.sample(timeline["ball"], moment)
        assert ball.as_tuple() == pytest.approx(position.as_tuple())
    assert timeline["ball"][-1].pos.x > config.FIFTEEN_M_LINE
    assert timeline["ball_holder_changes"][-3:] == [(off_top, None), (catch, "9"), (passed, None)]
    for role in ("J3", "L2"):
        start, _ = interpolate.sample(timeline["players"][role], release)
        end, _ = interpolate.sample(timeline["players"][role], timeline["duration"])
        assert start.as_tuple() == pytest.approx(end.as_tuple())
    hooker_start, _ = interpolate.sample(timeline["players"]["hooker"], release)
    hooker_after, _ = interpolate.sample(timeline["players"]["hooker"], release + 2)
    assert hooker_after.x > hooker_start.x
    assert hooker_after.y < config.ATTACK_LINE_Y
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


def test_squeeze_hot_replans_receiver_after_continuous_approach():
    timeline = build_call_timeline(load_call_spec(SQUEEZE_HOT_PATH))
    events = {event["type"]: event["time"] for event in timeline["events"]}
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > events["hooker_ready"] and holder is None)
    receiver = timeline["players"]["9"]
    before, _ = interpolate.sample(receiver, release - 0.01)
    at_release, _ = interpolate.sample(receiver, release)
    after, _ = interpolate.sample(receiver, release + 0.01)
    pass_start = events["hot_pass_start"]
    before_pass, _ = interpolate.sample(receiver, pass_start - 0.01)
    at_pass, _ = interpolate.sample(receiver, pass_start)
    after_pass, _ = interpolate.sample(receiver, pass_start + 0.01)
    assert before.x > at_release.x > after.x > at_pass.x
    assert math.dist(before.as_tuple(), at_release.as_tuple()) <= config.SPEC_HOT_RECEIVER_SPEED_MPS * 0.01 + 1e-6
    assert math.dist(at_release.as_tuple(), after.as_tuple()) <= config.SPEC_HOT_RECEIVER_SPEED_MPS * 0.01 + 1e-6
    assert math.dist(before_pass.as_tuple(), at_pass.as_tuple()) <= config.SPEC_HOT_RECEIVER_SPEED_MPS * 0.01 + 1e-6
    assert math.dist(at_pass.as_tuple(), after_pass.as_tuple()) <= config.SPEC_HOT_RECEIVER_SPEED_MPS * 0.01 + 1e-6
    assert all(a.t < b.t for a, b in zip(receiver, receiver[1:]))


def test_split_formation_and_target_positions():
    positions = formations.call_spec_positions("5-man-split")
    assert positions["L1"].x < positions["J1"].x < positions["J2"].x
    assert positions["J2"].x < 10
    assert positions["J3"].x > 10
    assert positions["L2"].x < config.FIFTEEN_M_LINE
    assert all(positions[role].y == config.ATTACK_LINE_Y for role in ("L1", "J1", "J2", "J3", "L2"))
    assert formations.call_spec_target("2.jumper", "5-man-split").x == 10
    assert formations.call_spec_target("2.front_lifter", "5-man-split").x < 10
    assert formations.call_spec_target("2.back_lifter", "5-man-split").x > 10


def test_squeeze_1_shorthand_jump_and_cold_maul():
    spec = load_call_spec(SQUEEZE_PATH)
    timeline = build_call_timeline(spec)
    times = {event["type"]: event["time"] for event in timeline["events"]}
    assert (spec.call, timeline["speech"][0]["text"]) == ("1", "Squeeze Cold")
    assert len(timeline["speech"]) == 1
    formed = formations.call_spec_positions(spec.formation)
    assert [formed[role].x for role in ("J1", "J2", "J3")] == pytest.approx([9.2, 10.0, 10.8])
    assert formed["L1"].x == pytest.approx(5.25)
    peak = times["jump_peak"]
    jumper, scale = interpolate.sample(timeline["players"]["J1"], peak)
    front, _ = interpolate.sample(timeline["players"]["L1"], peak)
    back, _ = interpolate.sample(timeline["players"]["J2"], peak)
    assert (front.x, jumper.x, back.x) == pytest.approx((5.42, 6.1, 6.78))
    assert front.x > config.FIVE_M_LINE
    assert scale == config.JUMP_SCALE
    assert (peak, "J1") in timeline["ball_holder_changes"]
    assert timeline["ball_holder_changes"][-2][1] == "J3"
    assert timeline["ball_holder_changes"][-1][1] == "hooker"
    receiver, _ = interpolate.sample(timeline["players"]["J3"], times["jump_landing"])
    assert receiver.x == pytest.approx(jumper.x)
    assert jumper.y - receiver.y == pytest.approx(0.8)
    for step in range(101):
        t = times["trigger_arrival"] + (times["movement_phase_end"] - times["trigger_arrival"]) * step / 100
        j1, _ = interpolate.sample(timeline["players"]["J1"], t)
        j2, _ = interpolate.sample(timeline["players"]["J2"], t)
        assert j2.x - j1.x >= config.SPEC_MIN_SEPARATION_M - 1e-8


def test_squeeze_12_dummy_bailout_real_jump_and_maul():
    spec = load_call_spec(SQUEEZE_12_PATH)
    timeline = build_call_timeline(spec)
    events = {event["type"]: event["time"] for event in timeline["events"]}
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > 0 and holder is None)
    dummy_start, dummy_peak, dummy_end = (events[name] for name in ("dummy_jump_start", "dummy_jump_peak", "dummy_jump_end"))
    assert timeline["speech"][0]["text"] == "5-man Squeeze 12 Cold"
    assert [item["text"] for item in timeline["speech"]] == ["5-man Squeeze 12 Cold"]
    assert dummy_start < dummy_peak < dummy_end < release < events["jump_peak"]
    for role, expected_x in (("J1", 6.1), ("J2", 6.78)):
        before, _ = interpolate.sample(timeline["players"][role], dummy_start)
        at_peak, scale = interpolate.sample(timeline["players"][role], dummy_peak)
        at_end, _ = interpolate.sample(timeline["players"][role], dummy_end)
        assert before.y == pytest.approx(config.ATTACK_LINE_Y)
        assert config.ATTACK_LINE_Y + config.DUMMY_JUMP_OFFSET_Y < at_peak.y < config.ATTACK_LINE_Y
        assert (at_end.x, at_end.y) == pytest.approx((expected_x, config.ATTACK_LINE_Y + config.DUMMY_JUMP_OFFSET_Y))
        assert scale == pytest.approx(config.DUMMY_JUMP_SCALE if role == "J1" else 1)
    for role in ("J1", "J2"):
        frames = timeline["players"][role]
        for i in range(math.ceil((release - dummy_end) * 1000) + 1):
            time = min(dummy_end + i / 1000, release)
            front, _ = interpolate.sample(timeline["players"]["L1"], time)
            dummy, _ = interpolate.sample(frames, time)
            if front.x >= dummy.x:
                assert dummy.y < config.ATTACK_LINE_Y - config.SPEC_MIN_SEPARATION_M
                break
        else:
            pytest.fail(f"L1 did not pass {role}")
    bailout, _ = interpolate.sample(timeline["players"]["J1"], release)
    lifter, _ = interpolate.sample(timeline["players"]["J2"], release)
    assert bailout.as_tuple() == pytest.approx((config.FIVE_M_LINE, config.ATTACK_LINE_Y))
    assert bailout.facing_deg % 360 == pytest.approx(180)
    assert lifter.as_tuple() == pytest.approx((config.FIVE_M_LINE + config.SPEC_POD_PRE_JUMP_HALF_SPACING, config.ATTACK_LINE_Y))
    for role, x in (("L1", 9.32), ("J3", 10.0), ("L2", 10.68)):
        position, scale = interpolate.sample(timeline["players"][role], events["jump_peak"])
        assert (position.x, position.y) == pytest.approx((x, config.ATTACK_LINE_Y))
        assert scale == pytest.approx(config.JUMP_SCALE if role == "J3" else 1)
    assert timeline["ball_holder_changes"][-3:-1] == [
        (events["jump_peak"], "J3"),
        (events["jump_landing"] + config.BALL_PRESENT_DURATION_S, "J2"),
    ]
    assert timeline["ball_holder_changes"][-1][1] == "hooker"
    assert timeline["ball_holder_changes"][-1][0] >= timeline["ball_holder_changes"][-2][0]
    final = [interpolate.sample(timeline["players"][role], timeline["duration"])[0] for role in ("J1", "J2", "R")]
    assert [pos.x for pos in final] == pytest.approx([9.2, 10.0, 10.8])
    assert all(pos.y == pytest.approx(config.ATTACK_LINE_Y - config.MAUL_RECEIVER_DISTANCE_M) for pos in final)
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        time = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6


def test_squeeze_12_overlaps_dummy_return_and_anticipatory_throw():
    timeline = build_call_timeline(load_call_spec(SQUEEZE_12_PATH))
    events = {event["type"]: event["time"] for event in timeline["events"]}
    start, end = events["dummy_jump_start"], events["dummy_jump_end"]
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > 0 and holder is None)
    for role in ("J1", "J2"):
        at_start, _ = interpolate.sample(timeline["players"][role], start)
        moving_out, _ = interpolate.sample(timeline["players"][role], start + 0.1)
        exited, _ = interpolate.sample(timeline["players"][role], end)
        returning, _ = interpolate.sample(timeline["players"][role], end + 0.1)
        assert moving_out.y < at_start.y
        assert returning.x < exited.x
        at_release, _ = interpolate.sample(timeline["players"][role], release)
        turning, _ = interpolate.sample(timeline["players"][role], release + 0.05)
        assert turning.facing_deg != at_release.facing_deg
    front, _ = interpolate.sample(timeline["players"]["L1"], start)
    moving, _ = interpolate.sample(timeline["players"]["L1"], start + 0.1)
    throw_front, _ = interpolate.sample(timeline["players"]["L1"], release)
    later_front, _ = interpolate.sample(timeline["players"]["L1"], release + 0.1)
    assert moving.x > front.x
    assert throw_front.x < later_front.x < formations.call_spec_target("2.front_lifter", "5-man-squeeze").x
    j3, _ = interpolate.sample(timeline["players"]["J3"], start)
    j3_later, _ = interpolate.sample(timeline["players"]["J3"], end)
    assert config.CALL_TOKEN_X["2"] <= j3_later.x <= j3.x
    at_release, _ = interpolate.sample(timeline["players"]["J1"], release)
    heading_to_maul, _ = interpolate.sample(timeline["players"]["J1"], release + 0.5)
    assert heading_to_maul.x > at_release.x


@pytest.mark.parametrize("opening", ["shorthand", "huddle", "walk_in"])
def test_squeeze_trigger_walks_straight_and_turns_at_the_end(opening):
    spec = load_call_spec(SQUEEZE_PATH)
    if opening == "huddle":
        spec = replace(spec, shorthand=False, huddle_call="5-man Squeeze 1 Cold")
    elif opening == "walk_in":
        spec = replace(spec, shorthand=False)
    timeline = build_call_timeline(spec)
    times = {event["type"]: event["time"] for event in timeline["events"]}
    start, end = times["trigger_walk_start"], times["trigger_arrival"]
    frames = timeline["players"]["J2"]
    initial, _ = interpolate.sample(frames, start)
    expected = formations.call_spec_positions(spec.formation)["J2"]
    for i in range(101):
        position, _ = interpolate.sample(frames, start + (end - start) * i / 100)
        assert position.x == pytest.approx(initial.x, abs=1e-8)
    before_turn, _ = interpolate.sample(frames, start + (end - start) * config.SPEC_TRIGGER_WALK_TURN_FRACTION)
    during_turn, _ = interpolate.sample(frames, start + (end - start) * 0.85)
    arrived, _ = interpolate.sample(frames, end)
    assert before_turn.facing_deg == pytest.approx(90)
    assert 90 < during_turn.facing_deg < expected.facing_deg
    assert arrived.as_tuple() == pytest.approx(expected.as_tuple())
    assert arrived.facing_deg == pytest.approx(expected.facing_deg)


def test_squeeze_j1_turns_quickly_while_moving():
    timeline = build_call_timeline(load_call_spec(SQUEEZE_PATH))
    start = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_arrival")
    frames = timeline["players"]["J1"]
    initial, _ = interpolate.sample(frames, start)
    half, _ = interpolate.sample(frames, start + config.SPEC_MOVING_TURN_DURATION_S / 2)
    turned, _ = interpolate.sample(frames, start + config.SPEC_MOVING_TURN_DURATION_S)
    later, _ = interpolate.sample(frames, start + config.SPEC_MOVING_TURN_DURATION_S + 0.2)
    assert later.x < turned.x < half.x < initial.x
    assert initial.facing_deg < half.facing_deg < turned.facing_deg
    assert turned.facing_deg == pytest.approx(180)
    assert later.facing_deg == pytest.approx(180)


def test_squeeze_support_moves_early_and_joins_maul_in_starting_order():
    spec = load_call_spec(SQUEEZE_PATH)
    timeline = build_call_timeline(spec)
    start = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_arrival")
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > 0 and holder is None)
    assert timeline["duration"] - release < 4.0
    jumper_at_start, _ = interpolate.sample(timeline["players"]["J1"], start)
    jumper_after, _ = interpolate.sample(timeline["players"]["J1"], start + 0.1)
    assert jumper_after.x < jumper_at_start.x
    assert jumper_after.facing_deg != jumper_at_start.facing_deg
    for role in ("R", "J3", "L2"):
        initial, _ = interpolate.sample(timeline["players"][role], start)
        soon, _ = interpolate.sample(timeline["players"][role], start + 0.1)
        at_release, _ = interpolate.sample(timeline["players"][role], release)
        assert soon.x < initial.x
        assert at_release.x < initial.x
        for i in range(101):
            position, _ = interpolate.sample(timeline["players"][role], start + (release - start) * i / 100)
            assert position.y <= config.ATTACK_LINE_Y + 1e-8
            if role != "R":
                assert position.y == pytest.approx(config.ATTACK_LINE_Y)
    for i in range(math.ceil((timeline["duration"] - start) * 100) + 1):
        time = min(start + i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], time)[0] for role in spec.roles}
        assert positions["R"].x < positions["J3"].x < positions["L2"].x
        for left, right in combinations(spec.roles, 2):
            assert math.dist(positions[left].as_tuple(), positions[right].as_tuple()) >= config.SPEC_MIN_SEPARATION_M - 1e-6
    final = {role: interpolate.sample(timeline["players"][role], timeline["duration"])[0] for role in ("R", "J3", "L2")}
    assert [final[role].x for role in ("R", "J3", "L2")] == pytest.approx([5.3, 6.1, 6.9])
    assert all(pos.y == pytest.approx(config.ATTACK_LINE_Y - config.MAUL_RECEIVER_DISTANCE_M) for pos in final.values())
    reordered = build_call_timeline(replace(spec, roles=tuple(reversed(spec.roles))))
    for role, pos in final.items():
        assert reordered["players"][role][-1].pos == pos


def test_early_maul_support_rejects_a_receiver_outside_starting_middle():
    spec = load_call_spec(SQUEEZE_PATH)
    phase = spec.phases[-1]
    action = phase.actions[0]
    assert isinstance(action, ColdMaul)
    changed = replace(spec, phases=(*spec.phases[:-1], replace(phase, actions=(replace(action, receiver="R"),))))
    with pytest.raises(ValueError, match="middle player in starting order"):
        build_call_timeline(changed)


def test_squeeze_receiver_respects_approach_cap_and_rejects_an_impossible_cap(monkeypatch):
    spec = load_call_spec(SQUEEZE_PATH)
    slow = build_call_timeline(spec)
    start = next(event["time"] for event in slow["events"] if event["type"] == "trigger_arrival")
    release = next(time for time, holder in slow["ball_holder_changes"] if time > 0 and holder is None)
    frames = slow["players"]["J3"]
    for i in range(math.ceil((release - start) * 100)):
        t1 = start + i / 100
        t2 = min(t1 + 0.01, release)
        p1, _ = interpolate.sample(frames, t1)
        p2, _ = interpolate.sample(frames, t2)
        assert math.dist(p1.as_tuple(), p2.as_tuple()) / (t2 - t1) <= config.SPEC_MAUL_RECEIVER_LINE_SPEED_MPS + 0.01
    monkeypatch.setattr(config, "SPEC_MAUL_RECEIVER_LINE_SPEED_MPS", 0.01)
    with pytest.raises(ValueError, match="Staged receiver exceeds its line approach speed"):
        build_call_timeline(spec)


def test_trigger_waits_behind_line_then_walks_in_and_calls():
    timeline = build_call_timeline(load_walk_in_spec())
    arrival = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_arrival")
    trigger = timeline["players"]["J2"]
    start = trigger[0].pos
    expected = formations.call_spec_positions("5-man-split")["J2"]
    assert start.x == 8
    assert start.y == pytest.approx(config.ATTACK_LINE_Y - 1)
    assert start.facing_deg == pytest.approx(120)
    held, _ = interpolate.sample(trigger, config.SPEC_FORMATION_PAUSE_S / 2)
    assert (held.x, held.y) == (start.x, start.y)
    joined, _ = interpolate.sample(trigger, arrival)
    assert (joined.x, joined.y) == pytest.approx((expected.x, expected.y))
    assert joined.facing_deg % 360 == pytest.approx(expected.facing_deg % 360)
    assert timeline["speech"][0]["t"] == pytest.approx(arrival)
    assert timeline["speech"][0]["role"] == "J2"
    assert timeline["ball_holder_changes"][1][0] >= arrival
    for role, frames in timeline["players"].items():
        if role != "J2" and not role.startswith("D"):
            before, _ = interpolate.sample(frames, arrival / 2)
            assert before == frames[0].pos


def test_call_without_trigger_starts_in_formed_line():
    spec = replace(load_walk_in_spec(), trigger=None)
    timeline = build_call_timeline(spec)
    assert timeline["players"]["J2"][0].pos == formations.call_spec_positions(spec.formation)["J2"]
    assert not any(event["type"] == "trigger_arrival" for event in timeline["events"])


@pytest.mark.parametrize("formation", ["5-man-split", "5-man-squeeze"])
def test_jumpers_wait_centred_and_facing_hooker(formation):
    positions = [formations.call_spec_jumper_standby(formation, role) for role in ("J1", "J2", "J3")]
    assert positions[1].x == pytest.approx(10.0)
    assert positions[1].x - positions[0].x == pytest.approx(config.SPEC_JUMPER_STANDBY_SPACING_M)
    assert positions[2].x - positions[1].x == pytest.approx(config.SPEC_JUMPER_STANDBY_SPACING_M)
    assert all(position.y == pytest.approx(config.ATTACK_LINE_Y - 1.0) for position in positions)
    assert all(position.facing_deg == pytest.approx(120.0) for position in positions)
    assert formations.call_spec_trigger_standby(formation, "J2").x == (8 if formation == "5-man-split" else 10)


@pytest.mark.parametrize("path", [SPEC_PATH, FLYBY_PATH, SPEC_PATH.with_name("5man-split-cold-shorthand.yaml")])
def test_split_forward_receiver_walks_slowly_to_throw_position(path):
    timeline = build_call_timeline(load_call_spec(path))
    events = {event["type"]: event["time"] for event in timeline["events"]}
    standby, _ = interpolate.sample(timeline["players"]["R"], events["ball_collected"])
    joined, _ = interpolate.sample(timeline["players"]["R"], events["trigger_arrival"])
    assert standby.as_tuple() == pytest.approx(formations.call_spec_receiver_standby().as_tuple())
    assert joined.as_tuple() == pytest.approx(formations.call_spec_positions("5-man-split")["R"].as_tuple())
    assert joined.x == pytest.approx(7.5)
    frames = timeline["players"]["R"]
    walk_frames = [frame for frame in frames if events["ball_collected"] <= frame.t <= events["trigger_arrival"]]
    for a, b in zip(walk_frames, walk_frames[1:]):
        assert math.dist(a.pos.as_tuple(), b.pos.as_tuple()) / (b.t - a.t) <= 1.6 + 1e-6
        assert abs(b.pos.facing_deg - a.pos.facing_deg) / (b.t - a.t) <= 120


def test_huddle_call_assembly_and_ball_collection_precede_the_walk_in():
    spec = replace(load_call_spec(SPEC_PATH), shorthand=False, huddle_call="5-man Split 2 Cold")
    timeline = build_call_timeline(spec)
    times = {event["type"]: event["time"] for event in timeline["events"]}
    gathered = times["huddle_gathered"]
    pickup = times["ball_collected"]
    ready = times["hooker_ready"]
    walk_start = times["trigger_walk_start"]
    arrival = times["trigger_arrival"]
    assert 0 < gathered < pickup < ready < walk_start < arrival
    for role in spec.roles:
        start = timeline["players"][role][0].pos
        at_huddle, _ = interpolate.sample(timeline["players"][role], gathered)
        assert math.dist(start.as_tuple(), at_huddle.as_tuple()) > 0
    j2_huddle, _ = interpolate.sample(timeline["players"]["J2"], gathered)
    center_y = j2_huddle.y - config.SPEC_HUDDLE_RADIUS_M * math.sin(math.radians(config.SPEC_HUDDLE_ANGLES_DEG["J2"]))
    assert config.ATTACK_LINE_Y - center_y == pytest.approx(5.0)
    huddle_call, set_call = timeline["speech"]
    assert huddle_call["role"] == "J2"
    assert huddle_call["text"] == "5-man Split 2 Cold"
    assert huddle_call["t"] == pytest.approx(gathered + 0.5)
    assert huddle_call["duration"] == pytest.approx(2.0)
    assert set_call["duration"] == pytest.approx(2.0)
    for role in spec.roles:
        at_call, _ = interpolate.sample(timeline["players"][role], huddle_call["t"])
        after_call, _ = interpolate.sample(timeline["players"][role], huddle_call["t"] + 0.2)
        assert math.dist(at_call.as_tuple(), after_call.as_tuple()) > 0
    assert huddle_call["t"] + huddle_call["duration"] < pickup
    assert set_call["t"] == pytest.approx(arrival)
    assert timeline["ball_holder_changes"][:2] == [(0.0, None), (pickup, "hooker")]
    pickup_point = formations.call_spec_ball_pickup_position()
    before_ball, _ = interpolate.sample(timeline["ball"], pickup - 0.1)
    assert (before_ball.x, before_ball.y) == pytest.approx((pickup_point.x, pickup_point.y))
    assert before_ball.x < config.TOUCHLINE_X
    assert before_ball.y == pytest.approx(config.HOOKER_THROW_POS[1] + 0.2)
    assert before_ball.facing_deg == pytest.approx(30)
    hooker, _ = interpolate.sample(timeline["players"]["hooker"], pickup)
    assert (hooker.x, hooker.y) == pytest.approx(formations.call_spec_hooker_pickup_position().as_tuple())
    for i in range(11):
        during = pickup + (ready - pickup) * i / 10
        hooker, _ = interpolate.sample(timeline["players"]["hooker"], during)
        ball, _ = interpolate.sample(timeline["ball"], during)
        assert ball.x - hooker.x == pytest.approx(config.SPEC_BALL_THROW_OFFSET_M)
        assert ball.y == pytest.approx(hooker.y)
    assert interpolate.sample(timeline["ball"], ready)[0].facing_deg == pytest.approx(0)
    hooker, _ = interpolate.sample(timeline["players"]["hooker"], ready)
    assert (hooker.x, hooker.y) == pytest.approx(config.HOOKER_THROW_POS)
    assert walk_start - ready >= 0.5 - 1e-8
    for role in ("L1", "L2", "R"):
        position, _ = interpolate.sample(timeline["players"][role], pickup)
        expected = formations.call_spec_receiver_standby() if role == "R" else formations.call_spec_positions(spec.formation)[role]
        assert (position.x, position.y) == pytest.approx((expected.x, expected.y))
    receiver_at_arrival, _ = interpolate.sample(timeline["players"]["R"], arrival)
    assert receiver_at_arrival.as_tuple() == pytest.approx(formations.call_spec_positions(spec.formation)["R"].as_tuple())
    for role, offset in (("J1", -1), ("J2", 0), ("J3", 1)):
        standby, _ = interpolate.sample(timeline["players"][role], pickup)
        assert standby.y == pytest.approx(config.ATTACK_LINE_Y - 1.0)
        assert standby.x == pytest.approx(10.0 + offset * config.SPEC_JUMPER_STANDBY_SPACING_M)
        assert standby.facing_deg % 360 == pytest.approx(120)
        if role != "J2":
            after, _ = interpolate.sample(timeline["players"][role], pickup + 0.1)
            assert (after.x, after.y) != (standby.x, standby.y)
            before, _ = interpolate.sample(timeline["players"][role], ready)
            during, _ = interpolate.sample(timeline["players"][role], ready + 0.1)
            assert (during.x, during.y) != (before.x, before.y)
        else:
            waiting, _ = interpolate.sample(timeline["players"][role], walk_start)
            walking, _ = interpolate.sample(timeline["players"][role], walk_start + 0.1)
            after, _ = interpolate.sample(timeline["players"][role], pickup + 0.1)
            assert (after.x, after.y) != (standby.x, standby.y)
            assert (waiting.x, waiting.y) == pytest.approx((8.0, standby.y))
            assert (walking.x, walking.y) != (waiting.x, waiting.y)
            assert times["trigger_reposition_end"] <= walk_start


def test_huddle_rejects_invalid_distance(monkeypatch):
    monkeypatch.setattr(config, "SPEC_HUDDLE_DISTANCE_M", 0)
    with pytest.raises(ValueError, match="Unsupported huddle roles, radius or distance"):
        build_call_timeline(load_call_spec(SPLIT_20_PATH))


def test_shorthand_calls_from_scattered_positions_and_assembles_without_huddle():
    spec = load_call_spec(SPEC_PATH.with_name("5man-split-cold-shorthand.yaml"))
    timeline = build_call_timeline(spec)
    times = {event["type"]: event["time"] for event in timeline["events"]}
    assert "huddle_gathered" not in times
    call, set_call = timeline["speech"]
    assert (call["t"], call["role"], call["text"]) == (0.0, "J2", "Split Cold")
    assert call["duration"] == pytest.approx(2.0)
    assert set_call["duration"] == pytest.approx(2.0)
    assert set_call["t"] == pytest.approx(times["trigger_arrival"])
    assert times["trigger_walk_start"] - times["hooker_ready"] >= 0.5 - 1e-8
    assert timeline["ball_holder_changes"][:2] == [(0.0, None), (times["ball_collected"], "hooker")]
    initial = [timeline["players"][role][0].pos for role in spec.roles]
    assert max(pos.x for pos in initial) - min(pos.x for pos in initial) > 5.0
    assert max(pos.y for pos in initial) - min(pos.y for pos in initial) > 2.0
    for role in spec.roles:
        at_call, _ = interpolate.sample(timeline["players"][role], call["t"])
        after_call, _ = interpolate.sample(timeline["players"][role], call["t"] + 0.2)
        assert math.dist(at_call.as_tuple(), after_call.as_tuple()) > 0
    for role in ("J1", "J2", "J3"):
        standby, _ = interpolate.sample(timeline["players"][role], times["ball_collected"])
        expected = formations.call_spec_jumper_standby(spec.formation, role)
        assert standby.as_tuple() == pytest.approx(expected.as_tuple())
        after, _ = interpolate.sample(timeline["players"][role], times["ball_collected"] + 0.1)
        assert after.as_tuple() != standby.as_tuple()
    waiting, _ = interpolate.sample(timeline["players"]["J2"], times["trigger_walk_start"])
    assert waiting.x == pytest.approx(8.0)


@pytest.mark.parametrize("setting", ["SPEC_HUDDLE_CALL_BUBBLE_S", "SPEC_CALL_BUBBLE_S"])
def test_speech_duration_shorter_than_one_second_is_rejected(monkeypatch, setting):
    monkeypatch.setattr(config, setting, 0.9)
    with pytest.raises(ValueError, match="Speech bubbles must last at least one second"):
        build_call_timeline(load_call_spec(SPEC_PATH))


@pytest.mark.parametrize("path", [SPEC_PATH, HOT_PATH, FLYBY_PATH, SPEC_PATH.with_name("5man-split-cold-shorthand.yaml")])
def test_split_2_front_jumper_leaves_immediately_while_turning(path):
    timeline = build_call_timeline(load_call_spec(path))
    start = next(cue["t"] for cue in timeline["speech"] if cue["text"] == "Set")
    frames = timeline["players"]["J1"]
    initial, _ = interpolate.sample(frames, start)
    during, _ = interpolate.sample(frames, start + 0.1)
    assert during.y < initial.y - 0.001
    angle = abs((during.facing_deg - initial.facing_deg + 180) % 360 - 180)
    assert 1 < angle < 80


def test_split_2_timeline_synchronises_throw_jump_and_cold_presentation():
    timeline = build_call_timeline(load_walk_in_spec())
    peak = next(event["time"] for event in timeline["events"] if event["type"] == "jump_peak")
    release = timeline["ball_holder_changes"][1][0]
    catch = timeline["ball_holder_changes"][2]
    assert catch == (peak, "J3")
    assert timeline["ball_holder_changes"][-1][1] == "hooker"
    assert timeline["speech"][0]["text"] == "Set"

    jumper_pos, scale = interpolate.sample(timeline["players"]["J3"], peak)
    ball_pos, _ = interpolate.sample(timeline["ball"], peak)
    assert jumper_pos.x == 10
    assert scale == config.JUMP_SCALE
    assert ball_pos.x == jumper_pos.x
    assert ball_pos.y == config.HOOKER_THROW_POS[1]
    flight_distance = abs(ball_pos.x - formations.call_spec_throw_position().x)
    assert flight_distance / (peak - release) == pytest.approx(config.SPEC_THROW_SPEED_MPS)
    for i in range(21):
        during_throw, _ = interpolate.sample(timeline["ball"], release + (peak - release) * i / 20)
        assert during_throw.y == config.HOOKER_THROW_POS[1]

    for role, expected_x in (("J1", 10 - config.SPEC_POD_LIFT_HALF_SPACING), ("L2", 10 + config.SPEC_POD_LIFT_HALF_SPACING)):
        pos, _ = interpolate.sample(timeline["players"][role], peak)
        assert pos.x == pytest.approx(expected_x)
        assert abs(pos.x - jumper_pos.x) == pytest.approx(0.68)
    receiver = timeline["players"]["R"][-1].pos
    assert receiver.x == jumper_pos.x
    assert jumper_pos.y - receiver.y == pytest.approx(0.8)
    assert timeline["players"]["L1"][-1].pos.y == receiver.y
    assert timeline["players"]["J2"][-1].pos.y == receiver.y
    assert abs(timeline["players"]["L1"][-1].pos.x - receiver.x) == pytest.approx(0.8)
    assert abs(timeline["players"]["J2"][-1].pos.x - receiver.x) == pytest.approx(0.8)
    assert receiver.y - timeline["players"]["hooker"][-1].pos.y == pytest.approx(0.8)


@pytest.mark.parametrize("huddle", [False, True])
def test_icon_radius_does_not_change_physical_choreography(monkeypatch, huddle):
    spec = replace(load_call_spec(SPEC_PATH), shorthand=False, huddle_call="5-man Split 2 Cold") if huddle else load_walk_in_spec()
    monkeypatch.setattr(config, "PREVIEW_PLAYER_RADIUS_M", 0.2)
    small = build_call_timeline(spec)
    monkeypatch.setattr(config, "PREVIEW_PLAYER_RADIUS_M", 0.5)
    large = build_call_timeline(spec)
    assert small == large


def test_movement_uses_attack_side_and_never_exceeds_maximum_speed():
    timeline = build_call_timeline(load_walk_in_spec())
    front_jumper = timeline["players"]["J1"]
    assert min(frame.pos.y for frame in front_jumper) < config.ATTACK_LINE_Y - 0.5
    for role, frames in timeline["players"].items():
        max_speed = _player_max_speed(role)
        assert [frame.t for frame in frames] == sorted(frame.t for frame in frames)
        for start, end in zip(frames, frames[1:]):
            distance = math.hypot(end.pos.x - start.pos.x, end.pos.y - start.pos.y)
            if distance:
                assert distance / (end.t - start.t) <= max_speed + 1e-8
        previous, _ = interpolate.sample(frames, 0)
        for i in range(1, math.ceil(timeline["duration"] * 100) + 1):
            t = min(i / 100, timeline["duration"])
            pos, _ = interpolate.sample(frames, t)
            dt = t - (i - 1) / 100
            assert math.hypot(pos.x - previous.x, pos.y - previous.y) / dt <= max_speed + 0.01
            previous = pos


def test_slow_ball_delays_jump_to_allow_throw_after_trigger_arrives(monkeypatch):
    monkeypatch.setattr(config, "BALL_MIN_SPEED_MPS", 0.1)
    monkeypatch.setattr(config, "BALL_MAX_SPEED_MPS", 0.1)
    monkeypatch.setattr(config, "SPEC_THROW_SPEED_MPS", 0.1)
    timeline = build_call_timeline(load_walk_in_spec())
    release = timeline["ball_holder_changes"][1][0]
    peak = timeline["ball_holder_changes"][2][0]
    arrival = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_arrival")
    assert release == pytest.approx(arrival)
    assert peak > 95
    bound = next(event["time"] for event in timeline["events"] if event["type"] == "rear_bind")
    possession, holder = timeline["ball_holder_changes"][-1]
    assert bound < peak
    assert holder == "hooker"
    assert possession >= timeline["ball_holder_changes"][-2][0]
    assert [event["time"] for event in timeline["events"]] == sorted(event["time"] for event in timeline["events"])


def test_trigger_fills_vacated_position_and_turns_after_release():
    timeline = build_call_timeline(load_walk_in_spec())
    release = timeline["ball_holder_changes"][1][0]
    arrival = next(event["time"] for event in timeline["events"] if event["type"] == "trigger_arrival")
    initial_j1 = timeline["players"]["J1"][0].pos
    j2_frames = timeline["players"]["J2"]
    j2_start = next(
        a.t for a, b in zip(j2_frames, j2_frames[1:])
        if a.t >= arrival and (a.pos.x, a.pos.y) != (b.pos.x, b.pos.y)
    )
    j1_when_j2_starts, _ = interpolate.sample(timeline["players"]["J1"], j2_start)
    assert math.dist(initial_j1.as_tuple(), j1_when_j2_starts.as_tuple()) < config.SPEC_PLAYER_CLEARANCE_M
    bailout, _ = interpolate.sample(timeline["players"]["J2"], release)
    assert (bailout.x, bailout.y) == (initial_j1.x, initial_j1.y)
    facing_at_release = interpolate.sample(timeline["players"]["J2"], release)[0].facing_deg
    facing_after_release = interpolate.sample(timeline["players"]["J2"], release + 0.1)[0].facing_deg
    assert facing_after_release != facing_at_release


@pytest.mark.parametrize("path", [SPEC_PATH, FLYBY_PATH, SQUEEZE_PATH, SQUEEZE_12_PATH])
def test_shoulder_transfer_overlaps_descent(path):
    timeline = build_call_timeline(load_call_spec(path))
    events = {event["type"]: event["time"] for event in timeline["events"]}
    peak, transfer_end, landing = (events[name] for name in ("jump_peak", "shoulder_transfer_end", "jump_landing"))
    jumper = next(event["role"] for event in timeline["events"] if event["type"] == "jump_peak")
    assert peak < transfer_end <= landing
    scale_during_transfer = interpolate.sample(timeline["players"][jumper], (peak + transfer_end) / 2)[1]
    assert 1 < scale_during_transfer < config.JUMP_SCALE


@pytest.mark.parametrize("path", [SPEC_PATH, FLYBY_PATH, SQUEEZE_12_PATH, SEVEN_SQUEEZE_11_PATH])
def test_cold_and_flyby_hold_at_catch_height_before_descent(path):
    timeline = build_call_timeline(load_call_spec(path))
    events = {event["type"]: event for event in timeline["events"]}
    peak = events["jump_peak"]["time"]
    descent = events["jump_descent_start"]["time"]
    landing = events["jump_landing"]["time"]
    assert descent - peak == pytest.approx(config.SPEC_COLD_FLYBY_JUMP_HOLD_S)
    assert landing - descent == pytest.approx(config.SPEC_JUMP_DESCENT_S)
    assert events["shoulder_transfer_end"]["time"] - descent == pytest.approx(config.SPEC_SHOULDER_TRANSFER_S)
    jumper = events["jump_peak"]["role"]
    catch = interpolate.sample(timeline["ball"], peak)[0]
    for fraction in (0.0, 0.25, 0.5, 0.75, 1.0):
        moment = peak + (descent - peak) * fraction
        assert interpolate.sample(timeline["players"][jumper], moment)[1] == pytest.approx(config.JUMP_SCALE)
        assert interpolate.sample(timeline["ball"], moment)[0].as_tuple() == pytest.approx(catch.as_tuple())


def test_jump_hold_does_not_change_hot_timing(monkeypatch):
    spec = load_call_spec(HOT_PATH)
    original = build_call_timeline(spec)
    monkeypatch.setattr(config, "SPEC_COLD_FLYBY_JUMP_HOLD_S", 0.7)
    assert build_call_timeline(spec) == original
    events = {event["type"]: event["time"] for event in original["events"]}
    assert events["jump_descent_start"] == events["jump_peak"]
    assert events["jump_landing"] - events["jump_peak"] == pytest.approx(config.SPEC_JUMP_DESCENT_S)


@pytest.mark.parametrize("hold", [-0.1, math.nan, math.inf])
def test_invalid_jump_hold_is_reported(monkeypatch, hold):
    monkeypatch.setattr(config, "SPEC_COLD_FLYBY_JUMP_HOLD_S", hold)
    with pytest.raises(ValueError, match="Jump hold duration must be finite and non-negative"):
        build_call_timeline(load_call_spec(SPEC_PATH))


@pytest.mark.parametrize("path", [SPEC_PATH, FLYBY_PATH, SQUEEZE_12_PATH, SEVEN_SQUEEZE_11_PATH])
def test_receiver_approach_accelerates_and_arrives_before_rip(path):
    spec = load_call_spec(path)
    timeline = build_call_timeline(spec)
    rip = next(event for event in timeline["events"] if event["type"] == "rip_start")
    receiver = timeline["players"][rip["role"]]
    peak = next(event for event in timeline["events"] if event["type"] == "jump_peak")
    release = next(time for time, holder in timeline["ball_holder_changes"]
                   if holder is None and 0 < time < peak["time"])
    step = 0.01
    points = [interpolate.sample(receiver, release + i * step)[0].as_tuple()
              for i in range(-1, math.ceil((rip["time"] - release) / step) + 2)]
    velocities = [((b[0] - a[0]) / step, (b[1] - a[1]) / step) for a, b in zip(points, points[1:])]
    assert 0 < max(math.hypot(*velocity) for velocity in velocities) <= _player_max_speed(rip["role"]) + 1e-4
    assert max(math.dist(a, b) / step for a, b in zip(velocities, velocities[1:])) <= 3.01
    jumper = interpolate.sample(timeline["players"][peak["role"]], peak["time"])[0]
    expected = formations.call_spec_receiver_position(jumper)
    assert interpolate.sample(receiver, rip["time"])[0].as_tuple() == pytest.approx(expected.as_tuple())


def test_receiver_is_ready_on_landing_and_ball_moves_between_shoulders():
    timeline = build_call_timeline(load_walk_in_spec())
    peak = next(event["time"] for event in timeline["events"] if event["type"] == "jump_peak")
    transfer_end = next(event["time"] for event in timeline["events"] if event["type"] == "shoulder_transfer_end")
    landing = next(event["time"] for event in timeline["events"] if event["type"] == "jump_landing")
    release = timeline["ball_holder_changes"][1][0]
    jumper, _ = interpolate.sample(timeline["players"]["J3"], peak)
    outside, _ = interpolate.sample(timeline["ball"], peak)
    inside, _ = interpolate.sample(timeline["ball"], transfer_end)
    assert outside.y > jumper.y > inside.y
    assert outside.y - jumper.y == pytest.approx(jumper.y - inside.y)
    assert inside.x == pytest.approx(outside.x)
    assert transfer_end - peak == pytest.approx(config.SPEC_COLD_FLYBY_JUMP_HOLD_S + config.SPEC_SHOULDER_TRANSFER_S)
    assert landing - peak == pytest.approx(config.SPEC_COLD_FLYBY_JUMP_HOLD_S + config.SPEC_JUMP_DESCENT_S)
    assert 1 < interpolate.sample(timeline["players"]["J3"], transfer_end)[1] < config.JUMP_SCALE
    assert interpolate.sample(timeline["players"]["J3"], landing)[1] == 1
    held_at_landing, _ = interpolate.sample(timeline["ball"], landing)
    assert (held_at_landing.x, held_at_landing.y) == pytest.approx((inside.x, inside.y))

    receiver, _ = interpolate.sample(timeline["players"]["R"], landing)
    expected = formations.call_spec_receiver_position(jumper)
    assert receiver.x == pytest.approx(expected.x)
    assert receiver.y == pytest.approx(expected.y)
    rip_start = next(event["time"] for event in timeline["events"] if event["type"] == "rip_start")
    assert rip_start == landing
    assert timeline["ball_holder_changes"][-3] == (peak, "J3")
    assert timeline["ball_holder_changes"][-2] == (landing + config.BALL_PRESENT_DURATION_S, "R")

    for role in ("L1", "J2", "R"):
        frames = timeline["players"][role]
        at_release, _ = interpolate.sample(frames, release)
        shortly_after, _ = interpolate.sample(frames, release + 0.1)
        if role != "L1":
            assert shortly_after.facing_deg != at_release.facing_deg
        movement_start = next(
            a.t for a, b in zip(frames, frames[1:])
            if a.t >= release - 1e-8 and (a.pos.x, a.pos.y) != (b.pos.x, b.pos.y)
        )
        assert movement_start - release <= config.TURN_STEP_DEFAULT_DURATION_S + 0.4


def test_impossible_receiver_arrival_is_reported():
    spec = load_walk_in_spec()
    phase = spec.phases[-1]
    action = phase.actions[0]
    assert isinstance(action, ColdMaul)
    changed = replace(spec, phases=(*spec.phases[:-1], replace(phase, actions=(replace(action, support_start="after_catch"),))))
    with pytest.raises(ValueError, match="Receiver cannot reach the jumper before landing"):
        build_call_timeline(changed)


def test_maul_players_turn_to_their_roles():
    timeline = build_call_timeline(load_walk_in_spec())
    expected = {"J3": 270.0, "J1": 75.0, "L2": 105.0, "L1": 90.0, "J2": 90.0, "R": 90.0, "hooker": 90.0}
    for role, angle in expected.items():
        position, _ = interpolate.sample(timeline["players"][role], timeline["duration"])
        assert position.facing_deg % 360 == pytest.approx(angle)


def test_lifters_step_in_throughout_the_rise_and_pod_turns_during_descent():
    timeline = build_call_timeline(load_walk_in_spec())
    peak = next(event["time"] for event in timeline["events"] if event["type"] == "jump_peak")
    descent = next(event["time"] for event in timeline["events"] if event["type"] == "shoulder_transfer_end")
    landing = next(event["time"] for event in timeline["events"] if event["type"] == "jump_landing")
    for role in ("J1", "L2"):
        frames = timeline["players"][role]
        start, _ = interpolate.sample(frames, peak - config.SPEC_JUMP_RISE_S)
        early, _ = interpolate.sample(frames, peak - config.SPEC_JUMP_RISE_S * 0.75)
        late, _ = interpolate.sample(frames, peak - config.SPEC_JUMP_RISE_S * 0.25)
        end, _ = interpolate.sample(frames, peak)
        assert 0 < abs(early.x - start.x) < abs(late.x - start.x) < abs(end.x - start.x)
    for role in ("J1", "L2", "J3"):
        frames = timeline["players"][role]
        start, _ = interpolate.sample(frames, descent)
        middle, _ = interpolate.sample(frames, (descent + landing) / 2)
        end, _ = interpolate.sample(frames, landing)
        assert 0 < abs(middle.facing_deg - start.facing_deg) < abs(end.facing_deg - start.facing_deg)


def test_front_lifter_arrives_facing_jumper_without_spinning_during_lift():
    timeline = build_call_timeline(load_walk_in_spec())
    phase_end = next(event["time"] for event in timeline["events"] if event["type"] == "movement_phase_end")
    peak = next(event["time"] for event in timeline["events"] if event["type"] == "jump_peak")
    frames = timeline["players"]["J1"]
    arrival, _ = interpolate.sample(frames, phase_end)
    assert arrival.facing_deg % 360 == pytest.approx(0)
    for i in range(21):
        during, _ = interpolate.sample(frames, phase_end + (peak - phase_end) * i / 20)
        assert abs(during.facing_deg - arrival.facing_deg) < 1e-6


def test_maul_support_follows_its_path_and_arrives_facing_forward():
    timeline = build_call_timeline(load_walk_in_spec())
    release = timeline["ball_holder_changes"][1][0]
    for role in ("L1", "J2", "R", "hooker"):
        frames = timeline["players"][role]
        movement = [(a, b) for a, b in zip(frames, frames[1:]) if a.t >= release and math.dist(a.pos.as_tuple(), b.pos.as_tuple()) > 1e-12]
        assert movement
        last = movement[-1][1]
        assert frames[-1].pos.facing_deg % 360 == pytest.approx(90)
        assert last.pos.facing_deg % 360 == pytest.approx(90, abs=0.05)
        assert all(
            abs(frame.pos.facing_deg - last.pos.facing_deg) < 0.05
            for frame in frames if frame.t > last.t
        )
        for a, b in movement:
            heading = math.degrees(math.atan2(b.pos.y - a.pos.y, b.pos.x - a.pos.x))
            facing = (a.pos.facing_deg + b.pos.facing_deg) / 2
            assert abs((facing - heading + 180) % 360 - 180) < 10


def test_hooker_leaves_on_throw_and_receives_ball_behind_receiver():
    timeline = build_call_timeline(load_walk_in_spec())
    release = timeline["ball_holder_changes"][1][0]
    bound = next(event["time"] for event in timeline["events"] if event["type"] == "rear_bind")
    possession, holder = timeline["ball_holder_changes"][-1]
    hooker = timeline["players"]["hooker"]
    at_release, _ = interpolate.sample(hooker, release)
    after_release, _ = interpolate.sample(hooker, release + 0.1)
    assert at_release == hooker[0].pos
    assert (after_release.x, after_release.y) != (at_release.x, at_release.y)
    assert after_release.facing_deg != at_release.facing_deg
    moving, _ = interpolate.sample(hooker, release + 0.6)
    assert (moving.x, moving.y) != (at_release.x, at_release.y)
    assert possession >= bound
    assert holder == "hooker"
    at_bind, _ = interpolate.sample(hooker, bound)
    assert at_bind.facing_deg % 360 == pytest.approx(90)
    assert not any(frame.t > bound + 1e-8 for frame in hooker)
    running_time = release + 1
    before, _ = interpolate.sample(hooker, running_time - 0.02)
    running, _ = interpolate.sample(hooker, running_time)
    after, _ = interpolate.sample(hooker, running_time + 0.02)
    direction = math.degrees(math.atan2(after.y - before.y, after.x - before.x))
    assert abs((running.facing_deg - direction + 180) % 360 - 180) < 5
    approaching, _ = interpolate.sample(hooker, bound - (bound - release) * 0.1)
    assert 0 < approaching.facing_deg % 360 < 90

    final_hooker, _ = interpolate.sample(hooker, timeline["duration"])
    receiver, _ = interpolate.sample(timeline["players"]["R"], timeline["duration"])
    assert final_hooker.x == pytest.approx(receiver.x)
    assert final_hooker.y < receiver.y
    ball, _ = interpolate.sample(timeline["ball"], timeline["duration"])
    expected = formations.call_spec_presented_ball_position(receiver)
    assert (ball.x, ball.y) == pytest.approx((expected.x, expected.y))
    after_rip, _ = interpolate.sample(timeline["ball"], timeline["ball_holder_changes"][-2][0])
    assert (after_rip.x, after_rip.y) == pytest.approx((ball.x, ball.y))


def test_hooker_reaches_maul_sooner_without_changing_other_players(monkeypatch):
    spec = load_walk_in_spec()
    fast = build_call_timeline(spec)
    monkeypatch.setattr(config, "SPEC_HOOKER_MAUL_SPEED_MPS", config.PLAYER_MAX_SPEED_MPS)
    normal = build_call_timeline(spec)
    fast_bind = next(event["time"] for event in fast["events"] if event["type"] == "rear_bind")
    normal_bind = next(event["time"] for event in normal["events"] if event["type"] == "rear_bind")
    assert fast_bind < normal_bind
    for role in fast["players"]:
        if role != "hooker":
            assert fast["players"][role] == normal["players"][role]


def test_cold_maul_without_rear_player_keeps_receiver_in_possession():
    spec = load_walk_in_spec()
    phase = spec.phases[-1]
    action = phase.actions[0]
    assert isinstance(action, ColdMaul) and action.rear == "hooker"
    updated = replace(action, rear=None, support_routes=(("J2", "attack_side_wide"),))
    timeline = build_call_timeline(replace(spec, phases=(*spec.phases[:-1], replace(phase, actions=(updated,)))))
    assert timeline["ball_holder_changes"][-1][1] == "R"
    assert not any(event["type"] == "rear_bind" for event in timeline["events"])


@pytest.mark.parametrize("opening", ["formed", "huddle", "shorthand"])
def test_players_maintain_configured_clearance_on_split_2_approach_or_maul(opening):
    spec = (
        load_walk_in_spec() if opening == "formed"
        else load_call_spec(SPEC_PATH.with_name("5man-split-cold-shorthand.yaml")) if opening == "shorthand"
        else replace(load_call_spec(SPEC_PATH), shorthand=False, huddle_call="5-man Split 2 Cold")
    )
    timeline = build_call_timeline(spec)
    roles = tuple(timeline["players"])
    for i in range(math.ceil(timeline["duration"] * 100) + 1):
        t = min(i / 100, timeline["duration"])
        positions = {role: interpolate.sample(timeline["players"][role], t)[0] for role in roles}
        for a, b in combinations(roles, 2):
            distance = math.hypot(positions[a].x - positions[b].x, positions[a].y - positions[b].y)
            assert distance >= config.SPEC_MIN_SEPARATION_M - 1e-6, (a, b, t, distance)


def test_j2_support_route_is_shorter_and_less_wide(monkeypatch):
    spec = load_walk_in_spec()
    current = build_call_timeline(spec)["players"]["J2"]
    monkeypatch.setattr(config, "WIDE_ATTACK_SIDE_ROUTE_DISTANCE_M", 2.4)
    monkeypatch.setattr(config, "WIDE_ATTACK_SIDE_OVERSHOOT_M", 1.2)
    previous = build_call_timeline(spec)["players"]["J2"]
    length = lambda frames: sum(
        math.dist(a.pos.as_tuple(), b.pos.as_tuple()) for a, b in zip(frames, frames[1:])
    )
    assert length(current) < length(previous)
    assert min(frame.pos.y for frame in current) > min(frame.pos.y for frame in previous)


def test_unknown_targets_and_incomplete_pods_are_rejected():
    spec = load_walk_in_spec()
    first = spec.phases[0]
    for move, message in [
        (Move("J3", "unknown"), "Unknown position target"),
        (Move("J3", "1.jumper"), "not staged"),
        (Move("J3", "2.jumper", "unknown"), "Unknown route"),
    ]:
        actions = tuple(move if isinstance(item, Move) and item.actor == "J3" else item for item in first.actions)
        changed = replace(spec, phases=(replace(first, actions=actions), *spec.phases[1:]))
        with pytest.raises(ValueError, match=message):
            build_call_timeline(changed)
