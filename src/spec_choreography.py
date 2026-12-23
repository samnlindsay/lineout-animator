"""Build a timeline from the new call format."""

from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right
from collections.abc import Callable
from dataclasses import dataclass, replace

from src import config, formations, interpolate
from src.call_spec import (
    CallSpec, ColdMaul, DummyJump, FlybyPod, GroundCatch, GroundedFeint, HotPass, LiftAndJump, Move, Throw,
)
from src.models import BannerHighlight, Keyframe, Player, Position, Team


def _banner_highlights(
    spec: CallSpec, events: list[dict], release: float | None,
    staging_moves: list[tuple[str, float, float]],
) -> list[BannerHighlight]:
    duration = config.BANNER_HIGHLIGHT_DURATION_S
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Banner highlight duration must be positive and finite")
    highlights: list[BannerHighlight] = []
    ordered = sorted(events, key=lambda event: event["time"])

    def event_time(*types: str) -> float | None:
        return next((event["time"] for event in ordered if event["type"] in types), None)

    walk_start = event_time("trigger_walk_start")
    walk_end = event_time("trigger_arrival", "trigger_departure")
    if walk_start is not None and walk_end is not None:
        assembly = event_time("assembly_ready")
        start = assembly if assembly is not None else walk_start
        formation_length = len(spec.formation.rsplit("-", 1)[-1])
        highlights.append(BannerHighlight("formation", start, max(walk_end, start + duration), -formation_length))

    if release is not None:
        if spec.bang:
            highlights.append(BannerHighlight("call", release, release + duration, len(spec.call) + 3))
        else:
            tokens = list(re.finditer(r"\d[+-]?", spec.call))
            dummy_starts = [
                event for event in ordered
                if event["type"] in {"dummy_jump_start", "grounded_feint_start"} and event["time"] <= release
            ]
            for index, token in enumerate(tokens[:-1]):
                if index < len(dummy_starts):
                    dummy = dummy_starts[index]
                    end_type = dummy["type"].replace("_start", "_end")
                    end = next(
                        (event["time"] for event in ordered
                         if event["type"] == end_type and event["role"] == dummy["role"]
                         and event["time"] >= dummy["time"]),
                        dummy["time"],
                    )
                    start = dummy["time"]
                else:
                    staging = next(
                        (move for move in staging_moves if move[0] == token.group() and move[1] < release),
                        None,
                    )
                    if staging is None:
                        continue
                    _, start, end = staging
                highlights.append(BannerHighlight(
                    "call", start, max(end, start + duration), token.start(), token.end(),
                ))
            if tokens:
                token = tokens[-1]
                highlights.append(BannerHighlight("call", release, release + duration, token.start(), token.end()))

    if spec.play == "hot":
        play_start = event_time("hot_pass_start")
    elif spec.play == "flyby":
        play_start = event_time("jump_descent_start")
    else:
        play_start = event_time("rip_start")
    if play_start is not None:
        highlights.append(BannerHighlight("play", play_start, play_start + duration))
    return highlights


def _hold(frames: list[Keyframe], time: float) -> None:
    last = frames[-1]
    if last.t < time:
        frames.append(Keyframe(time, last.pos, last.scale))


def _turn(frames: list[Keyframe], time: float, facing: float, duration: float | None = None) -> float:
    _hold(frames, time)
    pos = frames[-1].pos
    difference = (facing - pos.facing_deg + 180.0) % 360.0 - 180.0
    if abs(difference) < 1e-9:
        return time
    end = time + (config.TURN_STEP_DEFAULT_DURATION_S if duration is None else duration)
    frames.append(Keyframe(end, Position(pos.x, pos.y, pos.facing_deg + difference)))
    return end


def _player_max_speed(role: str, backwards: bool = False) -> float:
    if role in {"hooker", "L1", "L2", "D_hooker"}:
        speed = config.FRONT_ROW_MAX_SPEED_MPS
    elif role in {"9", "D_scrum_half"}:
        speed = config.SCRUM_HALF_MAX_SPEED_MPS
    else:
        speed = config.LOOSE_FORWARD_MAX_SPEED_MPS
    fraction = config.PLAYER_BACKWARDS_SPEED_FRACTION
    if not math.isfinite(speed) or speed <= 0 or not math.isfinite(fraction) or not 0 < fraction < 1:
        raise ValueError("Player speed limits and backwards fraction are invalid")
    return speed * fraction if backwards else speed


def _move(
    frames: list[Keyframe], time: float, target: Position, not_before: float = 0.0,
    speed: float | None = None, turn_while_moving: bool = False, backwards: bool = False,
    constant_speed: bool = False, acceleration: float | None = None,
    moving_facing: float | None = None,
) -> float:
    speed = config.PLAYER_MAX_SPEED_MPS if speed is None else speed
    if not math.isfinite(speed) or speed <= 0:
        raise ValueError("Movement speed must be positive")
    _hold(frames, time)
    start = frames[-1].pos
    distance = math.hypot(target.x - start.x, target.y - start.y)
    if distance < 1e-9:
        return time
    facing = math.degrees(math.atan2(target.y - start.y, target.x - start.x))
    if backwards:
        facing += 180.0
    if not turn_while_moving:
        time = _turn(frames, time, facing)
    time = max(time, not_before)
    _hold(frames, time)
    end = time + distance * (1 if constant_speed else math.pi / 2) / speed
    if acceleration is not None:
        if not math.isfinite(acceleration) or acceleration <= 0 or constant_speed:
            raise ValueError("Acceleration must be positive and requires a slowing movement")
        end = time + max(math.pi * distance / (2 * speed),
                         math.pi * math.sqrt(distance / (2 * acceleration * 0.94)))
    end_facing = frames[-1].pos.facing_deg
    if turn_while_moving:
        if config.SPEC_MOVING_TURN_DURATION_S <= 0:
            raise ValueError("Moving turn duration must be positive")
        desired_facing = facing if moving_facing is None else moving_facing
        end_facing += (desired_facing - end_facing + 180.0) % 360.0 - 180.0
        duration = end - time
        turn_duration = min(config.SPEC_MOVING_TURN_DURATION_S, duration) if backwards else config.SPEC_MOVING_TURN_DURATION_S
        count = config.SPEC_CURVE_SAMPLES
        if count < 2:
            raise ValueError("A moving turn requires at least two samples")
        if acceleration is not None:
            count = max(count, math.ceil(8000 * duration))
        fractions = {i / count for i in range(1, count + 1)}
        fractions.add(min(turn_duration / duration, 1.0))
        for fraction in sorted(fractions):
            elapsed = duration * fraction
            progress = fraction if constant_speed else (1 - math.cos(math.pi * fraction)) / 2
            turn_progress = min(elapsed / turn_duration, 1.0)
            frames.append(Keyframe(
                time + elapsed,
                Position(
                    start.x + (target.x - start.x) * progress,
                    start.y + (target.y - start.y) * progress,
                    start.facing_deg + (end_facing - start.facing_deg) * turn_progress,
                ),
            ))
        return end
    frames.append(Keyframe(end, Position(target.x, target.y, end_facing),
                           ease="linear" if constant_speed else "ease_in_out"))
    return end


def _straight_walk_in(frames: list[Keyframe], time: float, target: Position, speed: float) -> float:
    align = config.SPEC_TRIGGER_WALK_ALIGN_FRACTION
    turn = config.SPEC_TRIGGER_WALK_TURN_FRACTION
    if not 0 < align < turn < 1:
        raise ValueError("Straight walk-in alignment and turn fractions must be ordered between zero and one")
    start = frames[-1].pos
    if _same_position(start, target):
        raise ValueError("Straight walk-in requires a distinct start and target")
    heading = math.degrees(math.atan2(target.y - start.y, target.x - start.x))
    heading = start.facing_deg + (heading - start.facing_deg + 180.0) % 360.0 - 180.0
    final = heading + (target.facing_deg - heading + 180.0) % 360.0 - 180.0
    before = len(frames)
    end = _move(frames, time, target, speed=speed, turn_while_moving=True,
                acceleration=config.PLAYER_ACCELERATION_MPS2)
    for fraction in (align, turn):
        boundary = time + (end - time) * fraction
        position, scale = interpolate.sample(frames, boundary)
        index = bisect_right([frame.t for frame in frames], boundary)
        if not math.isclose(frames[index - 1].t, boundary, abs_tol=1e-9):
            frames.insert(index, Keyframe(boundary, position, scale))
    for index in range(before, len(frames)):
        frame = frames[index]
        progress = (frame.t - time) / (end - time)
        if progress < align:
            facing = start.facing_deg + (heading - start.facing_deg) * progress / align
        elif progress < turn:
            facing = heading
        else:
            facing = heading + (final - heading) * (progress - turn) / (1 - turn)
        frames[index] = replace(frame, pos=replace(frame.pos, facing_deg=facing))
    return end


def _curve_motion_profile(
    at: Callable[[float], tuple[float, float]], speed: float, acceleration: float,
    initial_speed: float = 0.0, coast_at_end: bool = False,
) -> tuple[float, list[float]]:
    """Build a sampled speed profile that accounts for turning and braking."""
    count = 8192
    points = [at(i / count) for i in range(count + 1)]
    lengths = [math.dist(a, b) for a, b in zip(points, points[1:])]
    if any(length <= 1e-12 for length in lengths):
        raise ValueError("Accelerated curved movement requires a regular route")
    curvature = [0.0] * (count + 1)
    for i in range(1, count):
        a = (points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1])
        b = (points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1])
        chord = math.hypot(a[0] + b[0], a[1] + b[1])
        if chord <= 1e-12:
            raise ValueError("Accelerated curved movement cannot reverse direction")
        curvature[i] = 2 * abs(a[0] * b[1] - a[1] * b[0]) / (lengths[i - 1] * lengths[i] * chord)
    curvature[0], curvature[-1] = curvature[1], curvature[-2]
    # Leave margin for curvature and piecewise-linear keyframe interpolation.
    limit = acceleration * 0.94
    max_speed = max(speed * 0.999, initial_speed)
    speeds = [min(speed * 0.999, math.sqrt(limit * 0.9 / value)) if value else speed * 0.999 for value in curvature]
    braking_speed = initial_speed
    for i in range(count):
        normal = max(curvature[i], curvature[i + 1]) * braking_speed ** 2
        braking = math.sqrt(max(0.0, limit ** 2 - normal ** 2)) * 0.95
        braking_speed = math.sqrt(max(0.0, braking_speed ** 2 - 2 * braking * lengths[i]))
        if braking_speed > speeds[i + 1]:
            speeds[i + 1] = min(max_speed, math.sqrt(limit * 0.9 / curvature[i + 1])) if curvature[i + 1] else max_speed
            speeds[i + 1] = min(speeds[i + 1], braking_speed)
    speeds[0] = initial_speed
    if not coast_at_end:
        speeds[-1] = 0.0
    # Forward and reverse passes enforce acceleration from rest and braking to rest.
    for indices in (range(count), range(count - 1, -1, -1)):
        forwards = indices.start == 0
        for i in indices:
            start_index, end_index = (i, i + 1) if forwards else (i + 1, i)
            initial = speeds[start_index]
            k = max(curvature[i], curvature[i + 1])
            normal = k * initial ** 2
            if normal > limit:
                raise ValueError("Curved movement exceeds its directional acceleration limit")
            coefficient = 1 + (2 * lengths[i] * k) ** 2
            # Solve the combined tangential/normal acceleration bound for v**2.
            maximum_squared = (
                initial ** 2 + 2 * lengths[i] * math.sqrt(limit ** 2 * coefficient - normal ** 2)
            ) / coefficient
            speeds[end_index] = min(speeds[end_index], math.sqrt(maximum_squared))
    if speeds[0] < initial_speed - 1e-6:
        raise ValueError("Curved movement cannot preserve its incoming velocity within the limits")
    times = [0.0]
    for i, length in enumerate(lengths):
        if speeds[i] + speeds[i + 1] <= 1e-12:
            raise ValueError("Accelerated curved movement cannot traverse its route")
        times.append(times[-1] + 2 * length / (speeds[i] + speeds[i + 1]))
    duration = times[-1]
    samples = max(count, math.ceil(8000 * duration))
    parameters = [0.0]
    for i in range(1, samples):
        elapsed = duration * i / samples
        index = min(bisect_right(times, elapsed) - 1, count - 1)
        delta = elapsed - times[index]
        segment_time = times[index + 1] - times[index]
        distance = speeds[index] * delta + (speeds[index + 1] - speeds[index]) * delta ** 2 / (2 * segment_time)
        parameters.append((index + distance / lengths[index]) / count)
    parameters.append(1.0)
    return duration, parameters


def _curve_move(
    frames: list[Keyframe], time: float, route: list[Position], speed: float | None = None,
    turn_while_moving: bool = False, not_before: float = 0.0, coast_at_end: bool = False,
    smooth_turn: bool = False, constant_speed: bool = False, turn_duration: float | None = None,
    acceleration: float | None = None, motion_profile: bool = False,
    initial_velocity: tuple[float, float] | None = None,
    preserve_route: bool = False,
) -> float:
    speed = config.PLAYER_MAX_SPEED_MPS if speed is None else speed
    if not math.isfinite(speed) or speed <= 0:
        raise ValueError("Movement speed must be positive")
    turn_duration = config.SPEC_MOVING_TURN_DURATION_S if turn_duration is None else turn_duration
    if smooth_turn and turn_duration <= 0:
        raise ValueError("Moving turn duration must be positive")
    _hold(frames, time)
    start = frames[-1].pos
    target = route[-1]
    control = route[0] if len(route) > 1 else Position((start.x + target.x) / 2, (start.y + target.y) / 2)
    second_control = route[1] if len(route) == 3 else None
    initial_speed = 0.0 if initial_velocity is None else math.hypot(*initial_velocity)
    if not math.isfinite(initial_speed):
        raise ValueError("Incoming curved velocity must be finite")
    if initial_velocity is not None and initial_speed > 1e-8:
        if acceleration is None or not motion_profile:
            raise ValueError("Incoming curved velocity requires an accelerated motion profile")
        if not preserve_route:
            control, second_control, target = formations.call_spec_continuing_route(
                start, route, initial_velocity, acceleration,
            )
    samples = config.SPEC_CURVE_SAMPLES
    if samples < 2:
        raise ValueError("A curved route requires at least two samples")

    def at(q: float) -> tuple[float, float]:
        if second_control is not None:
            return (
                (1 - q) ** 3 * start.x + 3 * (1 - q) ** 2 * q * control.x
                + 3 * (1 - q) * q ** 2 * second_control.x + q ** 3 * target.x,
                (1 - q) ** 3 * start.y + 3 * (1 - q) ** 2 * q * control.y
                + 3 * (1 - q) * q ** 2 * second_control.y + q ** 3 * target.y,
            )
        return (
            (1 - q) ** 2 * start.x + 2 * (1 - q) * q * control.x + q ** 2 * target.x,
            (1 - q) ** 2 * start.y + 2 * (1 - q) * q * control.y + q ** 2 * target.y,
        )

    dense_count = samples * 4
    dense = [at(i / dense_count) for i in range(dense_count + 1)]
    distances = [0.0]
    for a, b in zip(dense, dense[1:]):
        distances.append(distances[-1] + math.dist(a, b))
    if distances[-1] < 1e-9:
        return time
    if acceleration is not None:
        if not math.isfinite(acceleration) or acceleration <= 0 or constant_speed or (coast_at_end and not motion_profile):
            raise ValueError("Acceleration must be positive and requires a slowing curved movement")
        if not math.isfinite(config.SPEC_CLEARANCE_SAMPLE_S) or config.SPEC_CLEARANCE_SAMPLE_S <= 0:
            raise ValueError("Clearance sample interval must be positive")

        if motion_profile:
            duration, parameters = _curve_motion_profile(at, speed, acceleration, initial_speed, coast_at_end)
            samples = len(parameters) - 1
        else:
            controls = [start, control]
            if second_control is not None:
                controls.append(second_control)
            controls.append(target)
            degree = len(controls) - 1
            first = [(b.x - a.x, b.y - a.y) for a, b in zip(controls, controls[1:])]
            second = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(first, first[1:])]
            first_bound = degree * max(math.hypot(*v) for v in first)
            second_bound = degree * (degree - 1) * max(math.hypot(*v) for v in second)
            third_bound = (6 * math.dist(second[0], second[1]) if degree == 3 else 0.0)
            q1, q2, q3 = math.pi / 2, math.pi ** 2 / 2, math.pi ** 3 / 2
            curvature_bound = second_bound * q1 ** 2 + first_bound * q2
            jerk_bound = third_bound * q1 ** 3 + 3 * second_bound * q1 * q2 + first_bound * q3
            checks = 256
            maximum_velocity = maximum_acceleration = 0.0
            for i in range(checks + 1):
                u = i / checks
                q = (1 - math.cos(math.pi * u)) / 2
                dq = q1 * math.sin(math.pi * u)
                ddq = q2 * math.cos(math.pi * u)
                if degree == 3:
                    derivative = tuple(3 * ((1 - q) ** 2 * first[0][j]
                                           + 2 * (1 - q) * q * first[1][j]
                                           + q ** 2 * first[2][j]) for j in range(2))
                    derivative2 = tuple(6 * ((1 - q) * second[0][j] + q * second[1][j])
                                        for j in range(2))
                else:
                    derivative = tuple(2 * ((1 - q) * first[0][j] + q * first[1][j]) for j in range(2))
                    derivative2 = tuple(2 * second[0][j] for j in range(2))
                maximum_velocity = max(maximum_velocity, math.hypot(*(v * dq for v in derivative)))
                maximum_acceleration = max(maximum_acceleration, math.hypot(*(
                    derivative2[j] * dq ** 2 + derivative[j] * ddq for j in range(2)
                )))
            # Bound possible extrema between derivative samples, including curvature.
            maximum_velocity += curvature_bound / (2 * checks)
            maximum_acceleration += jerk_bound / (2 * checks)
            duration = max(maximum_velocity / speed, math.sqrt(maximum_acceleration / acceleration))
            samples = max(samples, math.ceil(8000 * duration))
            parameters = [(1 - math.cos(math.pi * i / samples)) / 2 for i in range(samples + 1)]
    else:
        if motion_profile:
            raise ValueError("Curve motion profile requires acceleration")
        parameters = []
        for i in range(samples + 1):
            fraction = i / samples
            progress = (fraction if constant_speed else
                        (1 - math.cos(math.pi * fraction / 2)) if coast_at_end else
                        (1 - math.cos(math.pi * fraction)) / 2)
            distance = distances[-1] * progress
            index = min(bisect_right(distances, distance) - 1, dense_count - 1)
            length = distances[index + 1] - distances[index]
            fraction = (distance - distances[index]) / length if length else 0.0
            parameters.append((index + fraction) / dense_count)
    points = [at(q) for q in parameters]
    max_step = max(math.dist(a, b) for a, b in zip(points, points[1:]))
    if max_step < 1e-9:
        return time
    initial_facing = math.degrees(math.atan2(control.y - start.y, control.x - start.x))
    if not turn_while_moving:
        time = _turn(frames, time, initial_facing)
    time = max(time, not_before)
    _hold(frames, time)
    if acceleration is None:
        duration = max_step * samples / speed
    facing = frames[-1].pos.facing_deg
    starting_facing = facing
    for i, (x, y) in enumerate(points[1:], start=1):
        q = parameters[i]
        if second_control is not None:
            dx = 3 * ((1 - q) ** 2 * (control.x - start.x)
                      + 2 * (1 - q) * q * (second_control.x - control.x)
                      + q ** 2 * (target.x - second_control.x))
            dy = 3 * ((1 - q) ** 2 * (control.y - start.y)
                      + 2 * (1 - q) * q * (second_control.y - control.y)
                      + q ** 2 * (target.y - second_control.y))
        else:
            dx = 2 * ((1 - q) * (control.x - start.x) + q * (target.x - control.x))
            dy = 2 * ((1 - q) * (control.y - start.y) + q * (target.y - control.y))
        target_facing = math.degrees(math.atan2(dy, dx))
        facing += (target_facing - facing + 180.0) % 360.0 - 180.0
        elapsed = duration * i / samples
        progress = min(elapsed / turn_duration, 1.0) if smooth_turn else 1.0
        frames.append(Keyframe(time + elapsed, Position(x, y, starting_facing + (facing - starting_facing) * progress)))
    return time + duration


def _clearance_time(frames: list[Keyframe], start_time: float) -> float:
    start, _ = interpolate.sample(frames, start_time)
    previous_time = start_time
    for frame in frames:
        if frame.t <= start_time:
            continue
        if math.hypot(frame.pos.x - start.x, frame.pos.y - start.y) >= config.SPEC_PLAYER_CLEARANCE_M:
            low, high = previous_time, frame.t
            for _ in range(32):
                middle = (low + high) / 2
                position, _ = interpolate.sample(frames, middle)
                if math.hypot(position.x - start.x, position.y - start.y) >= config.SPEC_PLAYER_CLEARANCE_M:
                    high = middle
                else:
                    low = middle
            return high
        previous_time = frame.t
    raise ValueError("Referenced movement never clears its starting position")


def _velocity_at(frames: list[Keyframe], time: float) -> tuple[float, float]:
    index = bisect_left([frame.t for frame in frames], time)
    if index == 0 or index == len(frames):
        return (0.0, 0.0)
    a, b = frames[index - 1:index + 1]
    if b.t <= a.t:
        raise ValueError("Movement keyframes must have increasing times")
    if b.ease == "ease_in_out":
        fraction = (time - a.t) / (b.t - a.t)
        factor = math.pi * math.sin(math.pi * fraction) / 2
    else:
        factor = 1.0
    return ((b.pos.x - a.pos.x) * factor / (b.t - a.t), (b.pos.y - a.pos.y) * factor / (b.t - a.t))


def _brake(frames: list[Keyframe], time: float, velocity: tuple[float, float]) -> float:
    speed = math.hypot(*velocity)
    if speed < 1e-8:
        return time
    duration = speed / (config.PLAYER_ACCELERATION_MPS2 * 0.94)
    _hold(frames, time)
    start = frames[-1].pos
    count = max(2, math.ceil(8000 * duration))
    for i in range(1, count + 1):
        elapsed = duration * i / count
        progress = elapsed * (1 - elapsed / (2 * duration))
        frames.append(Keyframe(time + elapsed, Position(
            start.x + velocity[0] * progress, start.y + velocity[1] * progress, start.facing_deg,
        )))
    return time + duration


def _coast_until(frames: list[Keyframe], end: float) -> None:
    last = frames[-1]
    if last.t >= end:
        return
    vx, vy = _velocity_at(frames, last.t)
    duration = end - last.t
    frames.append(Keyframe(end, Position(
        last.pos.x + vx * duration, last.pos.y + vy * duration, last.pos.facing_deg,
    ), last.scale))


def _timed_motion_limits(
    delta: tuple[float, float], initial: tuple[float, float], final: tuple[float, float], duration: float,
) -> tuple[float, float]:
    middle = tuple(3 * delta[j] / duration - initial[j] - final[j] for j in (0, 1))
    checks = 512
    speed = max(math.hypot(*(
        (1 - i / checks) ** 2 * initial[j] + 2 * (1 - i / checks) * (i / checks) * middle[j]
        + (i / checks) ** 2 * final[j]
        for j in (0, 1)
    )) for i in range(checks + 1))
    speed += max(math.dist(initial, middle), math.dist(middle, final)) / checks
    acceleration = 2 * max(math.dist(initial, middle), math.dist(middle, final)) / duration
    return speed, acceleration


def _smooth_move(
    frames: list[Keyframe], time: float, target: Position, speed: float,
    initial_velocity: tuple[float, float] = (0.0, 0.0),
    final_velocity: tuple[float, float] = (0.0, 0.0),
    duration: float | None = None,
) -> float:
    acceleration = config.PLAYER_ACCELERATION_MPS2
    if not all(math.isfinite(value) for value in (time, speed, acceleration, *initial_velocity, *final_velocity)):
        raise ValueError("Continuous movement settings must be finite")
    if speed <= 0 or acceleration <= 0:
        raise ValueError("Continuous movement speed and acceleration must be positive")
    if max(math.hypot(*initial_velocity), math.hypot(*final_velocity)) > speed + 1e-6:
        raise ValueError("Continuous movement boundary velocity exceeds its speed limit")
    _hold(frames, time)
    start = frames[-1].pos
    delta = (target.x - start.x, target.y - start.y)
    fixed_duration = duration is not None
    duration = max(0.05, math.hypot(*delta) / speed) if duration is None else duration
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Continuous movement duration must be positive and finite")
    for _ in range(240):
        middle = tuple(3 * delta[j] / duration - initial_velocity[j] - final_velocity[j] for j in (0, 1))
        maximum_speed, maximum_acceleration = _timed_motion_limits(delta, initial_velocity, final_velocity, duration)
        if maximum_speed <= speed + 1e-9 and maximum_acceleration <= acceleration * 0.94:
            break
        if fixed_duration:
            raise ValueError("Continuous movement cannot meet the requested arrival within its limits")
        duration *= 1.025
    else:
        raise ValueError("Cannot find a physically valid continuous movement duration")
    control, second, target = formations.call_spec_timed_route(start, target, initial_velocity, final_velocity, duration)
    count = max(8192, math.ceil(8000 * duration))
    facing = start.facing_deg
    for i in range(1, count + 1):
        q = i / count
        x = (1 - q) ** 3 * start.x + 3 * (1 - q) ** 2 * q * control.x + 3 * (1 - q) * q ** 2 * second.x + q ** 3 * target.x
        y = (1 - q) ** 3 * start.y + 3 * (1 - q) ** 2 * q * control.y + 3 * (1 - q) * q ** 2 * second.y + q ** 3 * target.y
        dx = (1 - q) ** 2 * initial_velocity[0] + 2 * (1 - q) * q * middle[0] + q ** 2 * final_velocity[0]
        dy = (1 - q) ** 2 * initial_velocity[1] + 2 * (1 - q) * q * middle[1] + q ** 2 * final_velocity[1]
        if math.hypot(dx, dy) > 1e-8:
            heading = math.degrees(math.atan2(dy, dx))
            facing += (heading - facing + 180.0) % 360.0 - 180.0
        if i == count:
            facing += (target.facing_deg - facing + 180.0) % 360.0 - 180.0
        frames.append(Keyframe(time + duration * q, Position(x, y, facing)))
    return time + duration


def _dependent_move(
    frames: list[Keyframe], time: float, target: Position, leader: list[Keyframe],
    route: list[Position] | None = None, turn_while_moving: bool = False, speed: float | None = None,
    avoid: tuple[list[Keyframe], ...] = (), coast_at_end: bool = False,
    smooth_turn: bool = False, turn_duration: float | None = None, backwards: bool = False,
    constant_speed: bool = False, acceleration: float | None = None, motion_profile: bool = False,
    slow_to_clear: bool = False, finish_after: float | None = None,
) -> float:
    step = config.SPEC_STAGGER_STEP_S
    sample_step = config.SPEC_CLEARANCE_SAMPLE_S
    if step <= 0 or sample_step <= 0 or config.SPEC_MIN_SEPARATION_M <= 0:
        raise ValueError("Movement stagger and clearance settings must be positive")
    leaders = (leader, *avoid)
    attempts = math.ceil(max(0.0, max(item[-1].t for item in leaders) - time) / step) + 1
    profiled: list[Keyframe] | None = None
    profile_end = time
    if (motion_profile or slow_to_clear) and route is not None:
        profiled = list(frames)
        profile_end = _curve_move(
            profiled, time, route, speed, turn_while_moving=turn_while_moving,
            smooth_turn=smooth_turn, turn_duration=turn_duration,
            constant_speed=constant_speed,
            acceleration=acceleration, motion_profile=motion_profile,
            coast_at_end=coast_at_end,
        )
    if slow_to_clear:
        if profiled is None or profile_end <= time:
            raise ValueError("Coordinated slowing requires a nonempty curved movement")
        if finish_after is not None and not math.isfinite(finish_after):
            raise ValueError("Coordinated arrival time must be finite")
        duration = profile_end - time
        minimum_factor = max(1.0, ((time if finish_after is None else finish_after) - time) / duration)
        maximum_factor = max(minimum_factor, 1 + (max(item[-1].t for item in leaders) - time) / duration)
        attempts = math.ceil((maximum_factor - minimum_factor) / step) + 1
    for i in range(attempts):
        trial = list(frames)
        if slow_to_clear and profiled is not None:
            factor = minimum_factor + i * step
            _hold(trial, time)
            trial.extend(replace(frame, t=time + (frame.t - time) * factor)
                         for frame in profiled if frame.t > time)
            end = time + (profile_end - time) * factor
        elif profiled is not None:
            delay = i * step
            _hold(trial, time + delay)
            trial.extend(replace(frame, t=frame.t + delay) for frame in profiled if frame.t > time)
            end = profile_end + delay
        else:
            end = (
                _curve_move(trial, time, route, speed, turn_while_moving=turn_while_moving,
                            not_before=time + i * step, coast_at_end=coast_at_end,
                            smooth_turn=smooth_turn, turn_duration=turn_duration, constant_speed=constant_speed,
                            acceleration=acceleration, motion_profile=motion_profile)
                if route is not None else _move(
                    trial, time, target, time + i * step, speed, turn_while_moving, backwards, constant_speed,
                    acceleration,
                )
            )
        duration = max(end, *(item[-1].t for item in leaders)) - time
        count = math.ceil(duration / (sample_step / 4))
        for j in range(count + 1):
            t = time + min(j * sample_step / 4, duration)
            a, _ = interpolate.sample(trial, t)
            for other in leaders:
                b, _ = interpolate.sample(other, t)
                if math.hypot(a.x - b.x, a.y - b.y) < config.SPEC_MIN_SEPARATION_M - 1e-9:
                    break
            else:
                continue
            break
        else:
            frames[:] = trial
            return end
    raise ValueError("Cannot safely stagger the dependent movement")


def _receiver_approach(
    frames: list[Keyframe], start_time: float, target: Position, landing: float, continuing: bool = False,
    speed: float | None = None,
    initial_velocity: tuple[float, float] | None = None,
) -> float:
    if frames[-1].t > start_time + 1e-9:
        raise ValueError("Receiver is not available when support starts")
    start_time = max(start_time, frames[-1].t)
    route = formations.call_spec_maul_receiver_route(frames[-1].pos, target)
    arrival = _curve_move(
        frames, start_time, route, speed=speed, turn_while_moving=True,
        acceleration=config.PLAYER_ACCELERATION_MPS2, motion_profile=True,
        initial_velocity=initial_velocity,
    )
    if not continuing and arrival > landing + 1e-9:
        raise ValueError("Receiver cannot reach the jumper before landing at the configured speeds")
    return arrival


def _truncate_movement(frames: list[Keyframe], time: float) -> None:
    if frames[-1].t <= time:
        _hold(frames, time)
        return
    position, scale = interpolate.sample(frames, time)
    frames[:] = [frame for frame in frames if frame.t < time]
    frames.append(Keyframe(time, position, scale))


def _extend_overlap(frames: list[Keyframe], start: float, boundary: float) -> None:
    end = boundary + config.SPEC_JUMP_RISE_S
    if start < frames[-1].t < end:
        factor = (end - start) / (frames[-1].t - start)
        _retime_after(frames, start, factor)


def _observe_trigger(
    frames: list[Keyframe], start: float, end: float, front_x: float, middle_x: float,
) -> tuple[float, str] | None:
    step = config.SPEC_DEFENCE_OBSERVATION_STEP_S
    distance = config.SPEC_DEFENCE_OBSERVATION_DISTANCE_M
    scale_change = config.SPEC_DEFENCE_OBSERVATION_SCALE
    if not all(math.isfinite(value) and value > 0 for value in (step, distance, scale_change)):
        raise ValueError("Defensive observation thresholds and sampling interval must be positive")
    origin, initial_scale = interpolate.sample(frames, start)
    for index in range(1, math.ceil(max(0.0, end - start) / step) + 1):
        moment = min(start + index * step, end)
        position, scale = interpolate.sample(frames, moment)
        dx = position.x - origin.x
        moved = math.dist(position.as_tuple(), origin.as_tuple()) >= distance
        jumping = scale - initial_scale >= scale_change
        if moved or jumping:
            if moved and abs(dx) >= distance / 10:
                target = "front" if dx < 0 else "middle"
            else:
                target = "front" if abs(position.x - front_x) < abs(position.x - middle_x) else "middle"
            return moment, target
    return None


@dataclass(frozen=True)
class _AttackingPod:
    ready: float
    lift_start: float
    jumper: str
    target_x: float


def _staged_since(frames: list[Keyframe], time: float) -> float:
    position, _ = interpolate.sample(frames, time)
    ready = time
    for frame in reversed(frames):
        if frame.t > time:
            continue
        if not _same_position(frame.pos, position):
            break
        ready = frame.t
    return ready


def _schedule_spread_defence(
    spec: CallSpec, players: dict[str, list[Keyframe]], events: list[dict],
    pods: list[_AttackingPod], end: float,
) -> None:
    if not pods:
        return
    reaction = config.SPEC_DEFENCE_REACTION_DELAY_S
    lift_delay = config.SPEC_SPREAD_LIFT_DELAY_S
    spacing = config.SPEC_POD_PRE_JUMP_HALF_SPACING
    lift_spacing = config.SPEC_POD_LIFT_HALF_SPACING
    if (not all(math.isfinite(value) for value in (reaction, lift_delay, spacing, lift_spacing))
            or reaction < 0 or lift_delay < 0.2 or spacing < config.SPEC_MIN_SEPARATION_M
            or lift_spacing < config.SPEC_MIN_SEPARATION_M):
        raise ValueError("Spread reaction, lift delay and spacing settings are invalid")
    if abs(spacing - lift_spacing) * math.pi / (2 * config.SPEC_JUMP_RISE_S) > config.PLAYER_MAX_SPEED_MPS:
        raise ValueError("Defensive lifters cannot reach the jumper at the configured speed")

    threat = min(pods, key=lambda pod: (pod.ready, pod.lift_start, pod.jumper))
    commit = threat.lift_start + reaction
    if commit >= end:
        return
    pod = formations.call_spec_spread_pod(spec.formation, threat.target_x)
    events.append({"type": "spread_commit", "time": commit, "observed_at": threat.lift_start,
                   "pod_ready_at": threat.ready,
                   "attacking_jumper": threat.jumper, "attack_lift_start": threat.lift_start,
                   "role": pod[1][0], "target_x": threat.target_x})
    distances = [
        (role, math.dist(players[role][-1].pos.as_tuple(), target.as_tuple()))
        for role, target in pod
    ]
    acceleration = config.PLAYER_ACCELERATION_MPS2
    if (not math.isfinite(acceleration) or acceleration <= 0
            or not math.isfinite(config.PLAYER_MAX_SPEED_MPS) or config.PLAYER_MAX_SPEED_MPS <= 0):
        raise ValueError("Player speed and acceleration must be positive")
    duration = max(
        config.TURN_STEP_DEFAULT_DURATION_S,
        *(distance * math.pi / (2 * min(config.PLAYER_MAX_SPEED_MPS, _player_max_speed(role)))
          for role, distance in distances),
        *(math.pi * math.sqrt(distance / (2 * acceleration)) for _, distance in distances),
    )
    arrived = commit + duration
    for role, target in pod:
        frames = players[role]
        _hold(frames, commit)
        initial = frames[-1].pos
        facing = initial.facing_deg + (target.facing_deg - initial.facing_deg + 180.0) % 360.0 - 180.0
        frames.append(Keyframe(arrived, replace(target, facing_deg=facing), ease="ease_in_out"))

    jump_start = max(arrived, threat.lift_start + lift_delay)
    if jump_start < end:
        peak = jump_start + config.SPEC_JUMP_RISE_S
        landing = peak + config.SPEC_JUMP_DESCENT_S
        events.append({"type": "defence_jump_start", "time": jump_start,
                       "role": pod[1][0], "target_x": threat.target_x})
        for (role, _), side in ((pod[0], -1), (pod[2], 1)):
            frames = players[role]
            _hold(frames, jump_start)
            frames.append(Keyframe(peak, replace(frames[-1].pos, x=threat.target_x + side * lift_spacing),
                                   ease="ease_in_out"))
        jumper = players[pod[1][0]]
        _hold(jumper, jump_start)
        jumper.append(Keyframe(peak, jumper[-1].pos, config.JUMP_SCALE, ease="ease_in_out"))
        jumper.append(Keyframe(landing, jumper[-1].pos, ease="ease_in_out"))

    for role, _ in pod:
        if players[role][-1].t > end:
            _truncate_movement(players[role], end)


def _schedule_hinge_defence(
    spec: CallSpec, players: dict[str, list[Keyframe]], events: list[dict],
    holder_changes: list[tuple[float, str | None]], formation_ready: float, end: float,
) -> None:
    roles = formations.call_spec_hinge_roles(spec.formation)
    front = players[roles.front_jumper][0].pos.x
    middle = players[roles.middle_jumper][0].pos.x
    hinge = players[roles.hinge]
    prepare_distance = config.SPEC_HINGE_PREPARE_DISTANCE_M
    prepare_duration = config.SPEC_HINGE_PREPARE_DURATION_S
    reaction_delay = config.SPEC_DEFENCE_REACTION_DELAY_S
    if (not all(math.isfinite(value) for value in (prepare_distance, prepare_duration, reaction_delay))
            or prepare_distance <= 0 or prepare_duration <= 0 or reaction_delay < 0
            or prepare_distance + config.SPEC_MIN_SEPARATION_M >= (middle - front) / 2):
        raise ValueError("Hinge preparation and reaction settings are invalid")
    acceleration = config.PLAYER_ACCELERATION_MPS2
    if (not math.isfinite(acceleration) or acceleration <= 0
            or not math.isfinite(config.SPEC_CLEARANCE_SAMPLE_S) or config.SPEC_CLEARANCE_SAMPLE_S <= 0):
        raise ValueError("Player acceleration and sampling interval must be positive")
    acceleration *= 0.94
    prepare_duration = max(
        prepare_duration,
        math.pi * prepare_distance / (2 * min(config.PLAYER_MAX_SPEED_MPS, _player_max_speed(roles.hinge))),
        math.pi * math.sqrt(prepare_distance / (2 * acceleration)),
    )
    if (config.SPEC_POD_LIFT_HALF_SPACING < config.SPEC_MIN_SEPARATION_M
            or config.SPEC_POD_PRE_JUMP_HALF_SPACING < config.SPEC_MIN_SEPARATION_M
            or abs(config.SPEC_POD_PRE_JUMP_HALF_SPACING - config.SPEC_POD_LIFT_HALF_SPACING)
            * math.pi / (2 * config.SPEC_JUMP_RISE_S) > config.PLAYER_MAX_SPEED_MPS):
        raise ValueError("Defensive lifters cannot maintain clearance at the configured speed")

    bias = "front" if spec.formation.endswith("-split") else "middle"
    direction = -1 if bias == "front" else 1
    facing = 270.0 + direction * 45.0
    turn_end = _turn(hinge, formation_ready, facing)
    walk_start = next(
        (event["time"] for event in events if event["type"] == "trigger_walk_start"),
        formation_ready,
    )
    move_start = max(formation_ready, walk_start)
    if move_start < turn_end:
        _truncate_movement(hinge, move_start)
    else:
        _hold(hinge, move_start)
    initial = hinge[-1].pos
    move_end = move_start + prepare_duration
    samples = max(2, math.ceil(8000 * prepare_duration))
    fractions = {index / samples for index in range(1, samples + 1)}
    if move_start < turn_end < move_end:
        fractions.add((turn_end - move_start) / prepare_duration)
    for fraction in sorted(fractions):
        elapsed = prepare_duration * fraction
        progress = (1 - math.cos(math.pi * fraction)) / 2
        turn_progress = min(elapsed / (turn_end - move_start), 1.0) if turn_end > move_start else 1.0
        hinge.append(Keyframe(
            move_start + elapsed,
            Position(initial.x + direction * prepare_distance * progress, initial.y,
                     initial.facing_deg + (facing - initial.facing_deg) * turn_progress),
        ))
    if turn_end > move_end:
        _turn(hinge, move_end, facing, turn_end - move_end)
    events.append({"type": "hinge_prepare", "time": formation_ready, "role": roles.hinge, "target": bias})
    events.append({"type": "hinge_move_start", "time": move_start, "role": roles.hinge, "target": bias})

    boundary = next(
        (event.get("movement_start", event["time"]) for event in events
         if event["type"] in {"trigger_arrival", "trigger_departure"}),
        None,
    )
    observed = (
        _observe_trigger(players[spec.trigger], boundary, end, front, middle)
        if spec.trigger and boundary is not None else None
    )
    if observed is not None:
        observation_time, target = observed
        commit = max(observation_time + reaction_delay, formation_ready)
        if commit <= end:
            velocity = _velocity_at(hinge, commit)
            _truncate_movement(hinge, commit)
            events.append({"type": "hinge_commit", "time": commit, "role": roles.hinge,
                           "target": target, "observed_at": observation_time})
            jumper = roles.front_jumper if target == "front" else roles.middle_jumper
            other_lifter = roles.front_lifter if target == "front" else roles.back_lifter
            jumper_x = front if target == "front" else middle
            side = 1 if target == "front" else -1
            stage = Position(jumper_x + side * config.SPEC_POD_PRE_JUMP_HALF_SPACING,
                             config.DEFENCE_LINE_Y, 180.0 if side == 1 else 0.0)
            movement_start = commit
            if move_start < commit < move_end:
                movement_start = _brake(hinge, commit, velocity)
            arrived = _move(hinge, movement_start, stage, turn_while_moving=True,
                            speed=min(config.PLAYER_MAX_SPEED_MPS, _player_max_speed(roles.hinge)),
                            acceleration=acceleration)
            arrived = _turn(hinge, arrived, stage.facing_deg)
            release = next(
                (moment for moment, holder in holder_changes if holder is None and moment >= boundary),
                None,
            )
            if release is not None:
                jump_start = max(arrived, release)
                peak = jump_start + config.SPEC_JUMP_RISE_S
                landing = peak + config.SPEC_JUMP_DESCENT_S
                if jump_start < end:
                    events.append({"type": "defence_jump_start", "time": jump_start,
                                   "role": jumper, "target": target})
                    for lifter, lifter_side in ((roles.hinge, side), (other_lifter, -side)):
                        frames = players[lifter]
                        _hold(frames, jump_start)
                        pos = frames[-1].pos
                        frames.append(Keyframe(
                            peak, replace(pos, x=jumper_x + lifter_side * config.SPEC_POD_LIFT_HALF_SPACING),
                            ease="ease_in_out",
                        ))
                    jumper_frames = players[jumper]
                    _hold(jumper_frames, jump_start)
                    jumper_pos = jumper_frames[-1].pos
                    jumper_frames.append(Keyframe(peak, jumper_pos, config.JUMP_SCALE, ease="ease_in_out"))
                    jumper_frames.append(Keyframe(landing, jumper_pos, ease="ease_in_out"))

    for role in (roles.hinge, roles.front_jumper, roles.middle_jumper, roles.front_lifter, roles.back_lifter):
        if players[role][-1].t > end:
            _truncate_movement(players[role], end)


def _stage_maul_support(
    players: dict[str, list[Keyframe]], roles: list[str], maul_positions: dict[str, Position],
    jump: LiftAndJump, receiver: str, start: float, release: float, formation: str, landing: float,
) -> None:
    duration = landing - start
    delay = config.SPEC_MAUL_STAGE_HORIZONTAL_DELAY_FRACTION
    if not math.isfinite(delay) or not 0 <= delay < 1:
        raise ValueError("Staged horizontal delay fraction must be between zero and one")
    if not start < release < landing:
        raise ValueError("Staged support requires movement before throw and landing")
    for role in roles:
        if players[role][-1].t > start + 1e-9:
            raise ValueError(f"{role} is not available when maul support movement starts")
        frames = players[role]
        _hold(frames, start)
        position = frames[-1].pos
        target = maul_positions[role]
        y_start = release if math.isclose(position.y, config.ATTACK_LINE_Y, abs_tol=1e-8) else start
        dx, dy = target.x - position.x, target.y - position.y
        a1 = config.PLAYER_ACCELERATION_MPS2 * config.SPEC_MAUL_STAGE_VERTICAL_ACCELERATION_FRACTION
        a2 = config.PLAYER_ACCELERATION_MPS2 * config.SPEC_MAUL_STAGE_VERTICAL_BRAKING_FRACTION
        if not all(math.isfinite(value) and 0 < value < config.PLAYER_ACCELERATION_MPS2 for value in (a1, a2)):
            raise ValueError("Staged vertical acceleration fractions must be between zero and one")
        vertical_speed = math.sqrt(2 * abs(dy) / (1 / a1 + 1 / a2))
        accelerate_for, brake_for = vertical_speed / a1, vertical_speed / a2
        y_duration = accelerate_for + brake_for
        if y_start == start:
            y_duration = duration
        if y_start + y_duration > landing:
            raise ValueError("Staged supporters cannot descend into the maul before landing")

        def vertical(at: float) -> tuple[float, float, float]:
            elapsed = at - y_start
            direction = 1 if dy >= 0 else -1
            if y_start == start:
                q = max(0.0, min(1.0, elapsed / duration))
                return (position.y + dy * (1 - math.cos(math.pi * q)) / 2,
                        dy * math.pi * math.sin(math.pi * q) / (2 * duration),
                        dy * math.pi ** 2 * math.cos(math.pi * q) / (2 * duration ** 2))
            if elapsed < 0:
                return position.y, 0.0, 0.0
            if elapsed <= accelerate_for:
                return position.y + direction * a1 * elapsed ** 2 / 2, direction * a1 * elapsed, direction * a1
            if elapsed < y_duration:
                remaining = y_duration - elapsed
                return target.y - direction * a2 * remaining ** 2 / 2, direction * a2 * remaining, -direction * a2
            return target.y, 0.0, 0.0

        checks = 2048
        times = {start + duration * i / checks for i in range(checks + 1)}
        for boundary in (y_start, y_start + accelerate_for, y_start + y_duration):
            times.update((boundary, boundary - 1e-9, boundary + 1e-9))
        maximum_acceleration = maximum_speed = 0.0
        for at in times:
            q = (at - start) / duration
            qx = q - delay * q * (1 - q)
            qdot = (1 - delay + 2 * delay * q) / duration
            ax = dx * (math.pi ** 2 * math.cos(math.pi * qx) * qdot ** 2
                       + math.pi * math.sin(math.pi * qx) * 2 * delay / duration ** 2) / 2
            vx = dx * math.pi * math.sin(math.pi * qx) * qdot / 2
            _, vy, ay = vertical(at)
            maximum_speed = max(maximum_speed, math.hypot(vx, vy))
            maximum_acceleration = max(maximum_acceleration, math.hypot(ax, ay))
        jerk_bound = abs(dx) * (math.pi ** 3 * (1 + delay) ** 3
                               + 6 * math.pi ** 2 * delay * (1 + delay)) / (2 * duration ** 3)
        if (maximum_speed + config.PLAYER_ACCELERATION_MPS2 * duration / (2 * checks) > _player_max_speed(role)
                or maximum_acceleration + jerk_bound * duration / (2 * checks) > config.PLAYER_ACCELERATION_MPS2):
            raise ValueError("Staged supporters cannot reach the maul within their motion limits")
        count = max(8192, math.ceil(8000 * duration))
        facing = position.facing_deg
        for i in range(1, count + 1):
            at = start + duration * i / count
            q = i / count
            qx = q - delay * q * (1 - q)
            vx = dx * math.pi * math.sin(math.pi * qx) * (1 - delay + 2 * delay * q) / (2 * duration)
            if role == receiver and at <= release and abs(vx) > config.SPEC_MAUL_RECEIVER_LINE_SPEED_MPS:
                raise ValueError("Staged receiver exceeds its line approach speed")
            y, vy, _ = vertical(at)
            if math.hypot(vx, vy) > 1e-8:
                heading = math.degrees(math.atan2(vy, vx))
                facing += (heading - facing + 180.0) % 360.0 - 180.0
            turn = max(0.0, 1 - (landing - at) / config.SPEC_MOVING_TURN_DURATION_S)
            final = facing + (target.facing_deg - facing + 180.0) % 360.0 - 180.0
            frames.append(Keyframe(at, Position(
                position.x + dx * (1 - math.cos(math.pi * qx)) / 2,
                y,
                facing + (final - facing) * turn,
            )))


def _ball_hold(ball: list[Keyframe], time: float) -> None:
    _hold(ball, time)


def _same_position(a: Position, b: Position) -> bool:
    return math.isclose(a.x, b.x, abs_tol=1e-8) and math.isclose(a.y, b.y, abs_tol=1e-8)


def _time_at_x(frames: list[Keyframe], start: float, x: float) -> float:
    if interpolate.sample(frames, start)[0].x > x or frames[-1].pos.x < x:
        raise ValueError("Movement does not cross the requested infield position")
    low, high = start, frames[-1].t
    for _ in range(40):
        middle = (low + high) / 2
        if interpolate.sample(frames, middle)[0].x < x:
            low = middle
        else:
            high = middle
    return high


def _retime_after(frames: list[Keyframe], time: float, factor: float) -> None:
    if not math.isfinite(factor) or not math.isfinite(time) or factor < 1 or time >= frames[-1].t:
        raise ValueError("Speed change must occur before the movement finishes")
    position, scale = interpolate.sample(frames, time)
    after = [frame for frame in frames if frame.t > time]
    frames[:] = [frame for frame in frames if frame.t < time]
    frames.append(Keyframe(time, position, scale))
    frames.extend(replace(frame, t=time + (frame.t - time) * factor) for frame in after)


def build_call_timeline(spec: CallSpec, defence: str = "hinge") -> dict:
    """Build the currently supported phases; reject combinations not yet implemented."""
    if defence not in {"hinge", "spread", "stationary"}:
        raise ValueError(f"Unsupported defence: {defence!r}")
    if spec.formation == "7-man-squeeze" and spec.play not in {"cold", "flyby"}:
        raise ValueError("Only cold and flyby plays are currently supported for 7-man Squeeze")
    positions = formations.call_spec_adjusted_positions(
        spec.formation, "9" if "9" in spec.roles and "R" not in spec.roles else "R",
        spec.formation_offsets, spec.formation_facings,
    )
    if set(spec.roles) != set(positions):
        raise ValueError("Call roles must match the roles in the selected formation")
    if config.PLAYER_MAX_SPEED_MPS <= 0 or not 0 < config.BALL_MIN_SPEED_MPS <= config.BALL_MAX_SPEED_MPS:
        raise ValueError("Movement and ball speeds must be positive and ball speed bounds ordered")
    if not config.BALL_MIN_SPEED_MPS <= config.SPEC_THROW_SPEED_MPS <= config.BALL_MAX_SPEED_MPS:
        raise ValueError("Throw speed must be within the configured ball speed bounds")
    if config.SPEC_JUMP_RISE_S <= 0 or config.SPEC_JUMP_DESCENT_S <= 0:
        raise ValueError("Jump rise and descent durations must be positive")
    if (config.TURN_STEP_DEFAULT_DURATION_S <= 0 or config.BALL_PRESENT_DURATION_S <= 0
            or config.SPEC_SHOULDER_TRANSFER_S <= 0):
        raise ValueError("Turn and ball transfer durations must be positive")
    if config.SPEC_FORMATION_PAUSE_S < 0:
        raise ValueError("Formation pause cannot be negative")
    if config.SPEC_HUDDLE_CALL_DELAY_S < 0:
        raise ValueError("Huddle call delay must be non-negative")
    if config.SPEC_HUDDLE_CALL_BUBBLE_S < 1.0 or config.SPEC_CALL_BUBBLE_S < 1.0:
        raise ValueError("Speech bubbles must last at least one second")

    starting_positions = dict(positions)
    if spec.shorthand:
        forwards = tuple(role for role in spec.roles if role != "9")
        starting_positions = formations.call_spec_scattered_positions(forwards)
        if "9" in spec.roles:
            starting_positions["9"] = formations.call_spec_hot_receiver_start()
    elif spec.huddle_call:
        forwards = tuple(role for role in spec.roles if role != "9")
        starting_positions = formations.call_spec_huddle_positions(forwards, config.SPEC_HUDDLE_SCATTER_RADIUS_M)
        if "9" in spec.roles:
            starting_positions["9"] = formations.call_spec_hot_receiver_start()
    elif spec.trigger:
        starting_positions[spec.trigger] = formations.call_spec_trigger_standby(spec.formation, spec.trigger)
    roster = {
        role: Player(
            id=role,
            role=role,
            team=Team.ATTACK_JUMPER if role.startswith("J") else Team.ATTACK_LIFTER,
            pos=position,
            label="2" if role == "hooker" else " " if role == "F" else role,
            is_caller=role == spec.trigger if spec.trigger else role == "J2",
        )
        for role, position in starting_positions.items()
    }
    defender_positions = (
        formations.call_spec_hinge_defenders(spec.formation) if defence == "hinge"
        else formations.call_spec_defenders(spec.formation)
    )
    defender_positions.update(formations.call_spec_defence_backs())
    roster.update({
        role: Player(id=role, role=role, team=Team.DEFENCE, pos=position, label=" ")
        for role, position in defender_positions.items()
    })
    players = {role: [Keyframe(0.0, player.pos)] for role, player in roster.items()}
    ball = [Keyframe(0.0, formations.call_spec_ball_pickup_position() if spec.huddle_call or spec.shorthand else formations.call_spec_throw_position())]
    holder: str | None = None if spec.huddle_call or spec.shorthand else "hooker"
    holder_changes: list[tuple[float, str | None]] = [(0.0, holder)]
    speech = []
    events = []
    staging_moves: list[tuple[str, float, float]] = []
    attacking_pods: list[_AttackingPod] = []
    last_jump: LiftAndJump | None = None
    last_ground_catch: GroundCatch | None = None
    last_release: float | None = None
    last_thrower: str | None = None
    last_maul_support: list[str] = []
    end_on_ball_exit_after: float | None = None
    hold_final_frame = True
    time = 0.0
    if spec.huddle_call or spec.shorthand:
        if not spec.trigger:
            raise ValueError("A huddle or shorthand call requires a trigger")
        if spec.huddle_call:
            forwards = tuple(role for role in spec.roles if role != "9")
            huddle = formations.call_spec_huddle_positions(forwards, config.SPEC_HUDDLE_RADIUS_M)
            gather_end = max(
                _move(players[role], time, huddle[role],
                      speed=min(config.SPEC_HUDDLE_GATHER_SPEED_MPS, _player_max_speed(role)),
                      acceleration=config.PLAYER_ACCELERATION_MPS2)
                for role in forwards
            )
            events.append({"type": "huddle_gathered", "time": gather_end})
            time = gather_end + config.SPEC_HUDDLE_CALL_DELAY_S
        speech.append({
            "t": time,
            "duration": config.SPEC_HUDDLE_CALL_BUBBLE_S,
            "text": spec.huddle_call if spec.huddle_call else f"{spec.formation.rsplit('-', 1)[-1].title()} {spec.play.title()}",
            "role": spec.trigger,
        })
        assembly_endings = {}
        for role in spec.roles:
            if role == "hooker" or (role == "9" and spec.formation == "7-man-squeeze"):
                continue
            if role.startswith("J"):
                target = formations.call_spec_jumper_standby(spec.formation, role)
            elif role == "9" and spec.formation != "7-man-squeeze":
                target = formations.call_spec_hot_receiver_standby()
            elif role == "R" and spec.formation == "5-man-split":
                target = formations.call_spec_receiver_standby()
            else:
                target = positions[role]
            start = players[role][-1].pos
            route = formations.call_spec_huddle_exit_route(role, start, target)
            speed = (
                config.SPEC_JUMPER_ASSEMBLY_SPEED_MPS if role.startswith("J")
                else config.SPEC_HOT_RECEIVER_ASSEMBLY_SPEED_MPS if role == "9"
                else config.SPEC_SPLIT_RECEIVER_ASSEMBLY_SPEED_MPS
                if role == "R" and spec.formation == "5-man-split" else config.PLAYER_MAX_SPEED_MPS
            )
            speed = min(speed, _player_max_speed(role))
            delay = config.SPEC_HUDDLE_ASSEMBLY_DELAYS_S.get(role, 0.0)
            if role == "R" and spec.shorthand and spec.formation == "5-man-split":
                delay += config.SPEC_SPLIT_SHORTHAND_RECEIVER_ASSEMBLY_DELAY_S
            if delay < 0:
                raise ValueError(f"Assembly delay cannot be negative for {role}")
            assembly_endings[role] = _curve_move(
                players[role], time + delay, route, speed,
                turn_while_moving=True,
                smooth_turn=role == "9" or (role == "R" and spec.formation == "5-man-split"),
                acceleration=config.PLAYER_ACCELERATION_MPS2,
            )
        if spec.formation == "7-man-squeeze":
            frames = players["9"]
            target = positions["9"]
            route = formations.call_spec_seven_man_nine_assembly_route(frames[-1].pos, target)
            others = [players[role] for role in spec.roles if role != "9"]
            assembly_endings["9"] = _dependent_move(
                frames, time, target, others[0], route, turn_while_moving=True,
                speed=min(config.SPEC_7MAN_NINE_ASSEMBLY_SPEED_MPS, _player_max_speed("9")),
                avoid=tuple(others[1:]), smooth_turn=True, acceleration=config.PLAYER_ACCELERATION_MPS2,
            )
            turn_duration = config.SPEC_7MAN_NINE_ARRIVAL_TURN_S
            if turn_duration <= 0:
                raise ValueError("Nine's assembly arrival turn duration must be positive")
            turn_start = max(time, assembly_endings["9"] - turn_duration)
            for index, frame in enumerate(frames):
                if frame.t <= turn_start:
                    continue
                progress = (frame.t - turn_start) / (assembly_endings["9"] - turn_start)
                difference = (target.facing_deg - frame.pos.facing_deg + 180.0) % 360.0 - 180.0
                frames[index] = replace(
                    frame, pos=replace(frame.pos, facing_deg=frame.pos.facing_deg + difference * progress)
                )
        hooker_frames = players["hooker"]
        pickup_position = formations.call_spec_hooker_pickup_position()
        hooker_delay = config.SPEC_HUDDLE_ASSEMBLY_DELAYS_S.get("hooker", 0.0)
        if hooker_delay < 0:
            raise ValueError("Assembly delay cannot be negative for hooker")
        trial = list(hooker_frames)
        hooker_speed = min(config.SPEC_HOOKER_ASSEMBLY_SPEED_MPS, _player_max_speed("hooker"))
        trial_end = _move(trial, time + hooker_delay, pickup_position, speed=hooker_speed,
                          turn_while_moving=True, acceleration=config.PLAYER_ACCELERATION_MPS2)
        hooker_start = time + hooker_delay + max(0.0, max(assembly_endings.values()) - trial_end)
        pickup = _move(hooker_frames, hooker_start, pickup_position, speed=hooker_speed,
                       turn_while_moving=True, acceleration=config.PLAYER_ACCELERATION_MPS2)
        holder_changes.append((pickup, "hooker"))
        holder = "hooker"
        events.append({"type": "ball_collected", "time": pickup, "role": "hooker"})
        time = max(pickup, *assembly_endings.values())
        events.append({"type": "assembly_ready", "time": time})
        _ball_hold(ball, pickup)
        hooker_ready = _move(hooker_frames, pickup, positions["hooker"], speed=hooker_speed,
                             acceleration=config.PLAYER_ACCELERATION_MPS2)
        _ball_hold(ball, hooker_frames[-2].t)
        ball.append(Keyframe(hooker_ready, formations.call_spec_throw_position(), ease="ease_in_out"))
        events.append({"type": "hooker_ready", "time": hooker_ready, "role": "hooker"})
        if config.SPEC_TRIGGER_WALK_DELAY_S < 0:
            raise ValueError("Trigger walk delay cannot be negative")
        join_endings = []
        desired_join_end = hooker_ready + config.SPEC_TRIGGER_WALK_DELAY_S / 2
        for role in spec.roles:
            if not role.startswith("J") or role == spec.trigger:
                continue
            frames = players[role]
            route = formations.call_spec_jumper_join_route(frames[-1].pos, positions[role])
            trial = list(frames)
            speed = min(config.PLAYER_MAX_SPEED_MPS, _player_max_speed(role))
            trial_end = _curve_move(trial, time, route, speed, turn_while_moving=True,
                                    acceleration=config.PLAYER_ACCELERATION_MPS2)
            if trial_end < desired_join_end:
                speed *= (trial_end - time) / (desired_join_end - time)
            join_endings.append(_curve_move(frames, time, route, speed, turn_while_moving=True,
                                            acceleration=config.PLAYER_ACCELERATION_MPS2))
        formation_ready = max(join_endings, default=time)
        joining_receiver = (
            "9" if "9" in spec.roles and "R" not in spec.roles and spec.receiver_join == "auto"
            else "R" if "R" in spec.roles and spec.formation == "5-man-split" else None
        )
        if joining_receiver:
            frames = players[joining_receiver]
            if joining_receiver == "9":
                route = formations.call_spec_jumper_join_route(frames[-1].pos, positions[joining_receiver])
                receiver_join_end = _curve_move(
                    frames, time, route, min(config.SPEC_HOT_RECEIVER_SPEED_MPS, _player_max_speed("9")),
                    turn_while_moving=True, smooth_turn=True, acceleration=config.PLAYER_ACCELERATION_MPS2,
                )
            else:
                if _same_position(frames[-1].pos, positions[joining_receiver]):
                    receiver_join_end = time
                else:
                    receiver_join_end = _straight_walk_in(
                        frames, time, positions[joining_receiver],
                        min(config.SPEC_SPLIT_RECEIVER_WALK_IN_SPEED_MPS, _player_max_speed(joining_receiver)),
                    )
            join_endings.append(receiver_join_end)
        trigger_frames = players[spec.trigger]
        trigger_standby = formations.call_spec_trigger_standby(spec.formation, spec.trigger)
        trigger_reposition_end = time
        if not _same_position(trigger_frames[-1].pos, trigger_standby):
            route = formations.call_spec_jumper_join_route(trigger_frames[-1].pos, trigger_standby)
            trigger_reposition_end = _curve_move(
                trigger_frames, time, route, min(config.PLAYER_MAX_SPEED_MPS, _player_max_speed(spec.trigger)),
                turn_while_moving=True, acceleration=config.PLAYER_ACCELERATION_MPS2,
            )
        events.append({"type": "trigger_reposition_end", "time": trigger_reposition_end, "role": spec.trigger})
    else:
        join_endings = []
        formation_ready = 0.0
        time = config.SPEC_FORMATION_PAUSE_S
    if spec.trigger:
        frames = players[spec.trigger]
        speed = min(spec.walk_in.speed if spec.walk_in else config.PLAYER_MAX_SPEED_MPS,
                    _player_max_speed(spec.trigger))
        walk_target = (
            formations.call_spec_target(spec.walk_in.target, spec.formation)
            if spec.walk_in else positions[spec.trigger]
        )
        if spec.huddle_call or spec.shorthand:
            time = max(time, formation_ready, trigger_reposition_end,
                       hooker_ready + config.SPEC_TRIGGER_WALK_DELAY_S)
            if spec.walk_in and join_endings:
                time = max(time, *join_endings)
            if joining_receiver:
                trial = list(frames)
                if (spec.formation, spec.trigger) in config.SPEC_STRAIGHT_TRIGGER_WALK_INS:
                    trial_end = _straight_walk_in(trial, time, walk_target, speed)
                else:
                    trial_route = formations.call_spec_arrival_route(
                        frames[-1].pos, walk_target, config.SPEC_TRIGGER_WALK_TANGENT_M,
                    )
                    trial_end = _curve_move(trial, time, trial_route, speed, turn_while_moving=True,
                                            acceleration=config.PLAYER_ACCELERATION_MPS2)
                time = max(time, receiver_join_end - (trial_end - time) * spec.trigger_walk_fraction)
            if spec.trigger_walk_fraction < 1 and join_endings:
                trial = list(frames)
                if (spec.formation, spec.trigger) in config.SPEC_STRAIGHT_TRIGGER_WALK_INS:
                    trial_end = _straight_walk_in(trial, time, positions[spec.trigger], speed)
                else:
                    trial_route = formations.call_spec_arrival_route(
                        frames[-1].pos, positions[spec.trigger], config.SPEC_TRIGGER_WALK_TANGENT_M,
                    )
                    trial_end = _curve_move(trial, time, trial_route, speed, turn_while_moving=True,
                                            acceleration=config.PLAYER_ACCELERATION_MPS2)
                time = max(time, max(join_endings) - (trial_end - time) * spec.trigger_walk_fraction)
        walk_start = time
        events.append({"type": "trigger_walk_start", "time": time, "role": spec.trigger})
        if (spec.formation, spec.trigger) in config.SPEC_STRAIGHT_TRIGGER_WALK_INS:
            time = _straight_walk_in(frames, time, walk_target, speed)
        else:
            route = formations.call_spec_arrival_route(
                frames[-1].pos, walk_target, config.SPEC_TRIGGER_WALK_TANGENT_M,
            )
            time = _curve_move(frames, time, route, speed, turn_while_moving=True,
                               acceleration=config.PLAYER_ACCELERATION_MPS2)
        if spec.walk_in:
            cue_time = walk_start + (time - walk_start) * spec.walk_in.cue_fraction
            speech.append({
                "t": cue_time, "duration": config.SPEC_CALL_BUBBLE_S,
                "text": spec.walk_in.cue.text, "role": spec.walk_in.cue.speaker,
            })
            for role, target in spec.walk_in.prepare:
                destination = formations.call_spec_target(target, spec.formation)
                actor_frames = players[role]
                start = max(cue_time, actor_frames[-1].t)
                end = _move(actor_frames, start, destination, turn_while_moving=True,
                            speed=_player_max_speed(role), acceleration=config.PLAYER_ACCELERATION_MPS2,
                            moving_facing=destination.facing_deg)
                end = _turn(actor_frames, end, destination.facing_deg)
                if end > time + 1e-8:
                    raise ValueError(f"{role} cannot prepare before the trigger arrives")
        if spec.trigger_walk_fraction < 1:
            time = walk_start + (time - walk_start) * spec.trigger_walk_fraction
            departure = time
            velocity = _velocity_at(frames, time)
            _truncate_movement(frames, time)
            time = _brake(frames, time, velocity)
            events.append({"type": "trigger_departure", "time": departure, "role": spec.trigger,
                           "movement_start": time})
        else:
            events.append({"type": "trigger_arrival", "time": time, "role": spec.trigger})
    if join_endings:
        if max(join_endings) > time + 1e-9:
            raise ValueError("Other jumpers cannot join the line before the trigger")
    earliest_throw = time
    movement_phase_start: float | None = None
    movement_starts: dict[str, float] = {}
    overlapping_moves: set[str] = set()
    overlap_starts: dict[str, float] = {}
    dummy_overlaps: set[str] = set()

    for phase_index, phase in enumerate(spec.phases):
        for role in tuple(dummy_overlaps):
            if players[role][-1].t <= time + 1e-9:
                dummy_overlaps.remove(role)
                overlapping_moves.discard(role)
                overlap_starts.pop(role, None)
        if phase.cue:
            speech.append({
                "t": time,
                "duration": config.SPEC_CALL_BUBBLE_S,
                "text": phase.cue.text,
                "role": phase.cue.speaker,
            })
        if all(isinstance(action, Move) for action in phase.actions):
            movement_phase_start = time
            endings = []
            movement_starts = {}
            ongoing = {role: list(frames) for role, frames in players.items() if frames[-1].t > time + 1e-9}
            pending = list(phase.actions)
            while pending:
                ready = next(
                    (item for item in pending if isinstance(item, Move)
                     and (item.after_movement is None or item.after_movement in movement_starts)
                     and all(role in movement_starts for role in item.avoid)),
                    None,
                )
                if ready is None:
                    raise ValueError("Movement dependencies are cyclic or refer to a move without displacement")
                action = ready
                pending.remove(action)
                if action.actor == holder:
                    raise ValueError("Movement of a ball carrier is not supported in this phase")
                frames = players[action.actor]
                target = formations.call_spec_target(action.target, spec.formation)
                actor_time = max(
                    frames[-1].t,
                    (movement_starts[action.after_movement] if action.after_movement else time) + action.start_delay,
                )
                before = len(frames) - 1
                dummy_facing = frames[-1].pos.facing_deg
                staged_dummy = action.dummy_jump and action.via == "sidestep"
                if staged_dummy:
                    token = action.target.partition(".")[0]
                    expected = formations.call_spec_target(f"{token}.jumper", spec.formation)
                    if not _same_position(frames[-1].pos, expected):
                        raise ValueError("Sidestepping dummy jumper must start at the jumping position")
                turn_while_moving = action.turn_while_moving or staged_dummy
                route = formations.call_spec_route(frames[-1].pos, target, action.via)
                requested_speed = config.PLAYER_MAX_SPEED_MPS if action.speed is None else action.speed
                move_speed = min(requested_speed, _player_max_speed(action.actor, action.backwards))
                constant_speed = False
                acceleration = config.PLAYER_ACCELERATION_MPS2
                if action.via == "line_exit":
                    if action.after_movement:
                        raise ValueError("A line exit cannot depend on another move")
                    actor_time = _curve_move(
                        frames, actor_time, route, speed=move_speed,
                        turn_while_moving=turn_while_moving,
                        smooth_turn=action.smooth_turn or turn_while_moving,
                        acceleration=acceleration, motion_profile=True,
                        coast_at_end=action.overlap_next,
                    )
                elif action.after_movement:
                    obstacles = tuple(players[role] for role in action.avoid)
                    obstacles += tuple(
                        item for role, item in ongoing.items()
                        if role in dummy_overlaps
                        and role not in {action.actor, action.after_movement, *action.avoid}
                    )
                    actor_time = _dependent_move(
                        frames, actor_time, target, players[action.after_movement],
                        route if action.via else None,
                        turn_while_moving=turn_while_moving, speed=move_speed,
                        avoid=obstacles,
                        smooth_turn=action.smooth_turn or (action.actor == "9" and action.turn_while_moving),
                        turn_duration=config.SPEC_HOT_WALK_IN_TURN_S if action.actor == "9" else None,
                        backwards=action.backwards, constant_speed=constant_speed, acceleration=acceleration,
                        motion_profile=action.via is not None,
                    )
                elif ongoing:
                    obstacles = tuple(item for role, item in ongoing.items() if role != action.actor)
                    actor_time = _dependent_move(
                        frames, actor_time, target, obstacles[0], route if action.via else None,
                        turn_while_moving=turn_while_moving, speed=move_speed,
                        avoid=obstacles[1:], acceleration=acceleration,
                        motion_profile=action.via is not None,
                        smooth_turn=action.smooth_turn, backwards=action.backwards,
                    ) if obstacles else (
                        _curve_move(frames, actor_time, route, move_speed,
                                    turn_while_moving=turn_while_moving,
                                    acceleration=acceleration, motion_profile=True)
                        if action.via else _move(frames, actor_time, target, speed=move_speed,
                                                turn_while_moving=turn_while_moving,
                                                acceleration=acceleration, backwards=action.backwards)
                    )
                elif action.via:
                    actor_time = _curve_move(
                        frames, actor_time, route, move_speed, turn_while_moving=turn_while_moving,
                        smooth_turn=action.smooth_turn, constant_speed=constant_speed,
                        acceleration=acceleration, motion_profile=True,
                    )
                else:
                    actor_time = _move(frames, actor_time, route[0], speed=move_speed,
                                       turn_while_moving=turn_while_moving, backwards=action.backwards,
                                       constant_speed=constant_speed, acceleration=acceleration)
                for a, b in zip(frames[before:], frames[before + 1:]):
                    if not _same_position(a.pos, b.pos):
                        movement_starts[action.actor] = a.t
                        break
                token, separator, position = action.target.partition(".")
                if separator and position == "jumper" and action.actor in movement_starts:
                    staging_moves.append((token, movement_starts[action.actor], actor_time))
                if action.dummy_jump:
                    move_start = movement_starts.get(action.actor)
                    if move_start is None:
                        raise ValueError("A moving dummy jump requires a nonempty movement")
                    fraction = config.SPEC_MOVING_DUMMY_PEAK_FRACTION
                    rise, fall = config.DUMMY_JUMP_RISE_S, config.DUMMY_JUMP_FALL_S
                    if (not all(math.isfinite(value) for value in (fraction, rise, fall, config.DUMMY_JUMP_SCALE))
                            or not 0 < fraction < 1 or rise <= 0 or fall <= 0 or config.DUMMY_JUMP_SCALE <= 1):
                        raise ValueError("Moving dummy jump timing and scale must be positive and finite")
                    jump_start = move_start if staged_dummy else move_start + (actor_time - move_start) * fraction - rise
                    jump_peak, jump_end = jump_start + rise, jump_start + rise + fall
                    if jump_start < move_start or jump_end > actor_time:
                        raise ValueError("Moving dummy jump must fit within its movement")
                    for index in range(before + 1, len(frames)):
                        frame = frames[index]
                        if staged_dummy:
                            frame = replace(frame, pos=replace(frame.pos, facing_deg=dummy_facing))
                            frames[index] = frame
                        if jump_start < frame.t < jump_end:
                            progress = ((frame.t - jump_start) / (jump_peak - jump_start)
                                        if frame.t <= jump_peak
                                        else (jump_end - frame.t) / (jump_end - jump_peak))
                            frames[index] = replace(
                                frame, scale=1 + (config.DUMMY_JUMP_SCALE - 1) * progress,
                            )
                    events.extend([
                        {"type": "dummy_jump_start", "time": jump_start, "role": action.actor},
                        {"type": "dummy_jump_peak", "time": jump_peak, "role": action.actor},
                        {"type": "dummy_jump_end", "time": jump_end, "role": action.actor},
                    ])
                    if defence == "spread":
                        token = action.target.partition(".")[0]
                        attacking_pods.append(_AttackingPod(
                            jump_start, jump_start, action.actor,
                            formations.call_spec_jump_x(token, spec.formation),
                        ))
                if action.overlap_next:
                    overlapping_moves.add(action.actor)
                    overlap_starts[action.actor] = movement_starts.get(action.actor, actor_time)
                    if action.dummy_jump:
                        dummy_overlaps.add(action.actor)
                else:
                    overlapping_moves.discard(action.actor)
                    overlap_starts.pop(action.actor, None)
                    endings.append(actor_time)
            time = max(endings, default=time)
            events.append({"type": "movement_phase_end", "time": time})
            continue

        if len(phase.actions) == 1 and isinstance(phase.actions[0], GroundedFeint):
            feint = phase.actions[0]
            jumper = players[feint.jumper]
            supporter = players[feint.supporter]
            jumper_target = formations.call_spec_target(f"{feint.target}.jumper", spec.formation)
            supporter_targets = [
                formations.call_spec_target(f"{feint.target}.{side}_lifter", spec.formation)
                for side in ("front", "back")
            ]
            if not _same_position(jumper[-1].pos, jumper_target) or not any(
                _same_position(supporter[-1].pos, target) for target in supporter_targets
            ):
                raise ValueError("Grounded feint players are not staged at the expected positions")
            duration = config.SPEC_GROUNDED_FEINT_DURATION_S
            acceleration = config.PLAYER_ACCELERATION_MPS2
            step_limit = config.SPEC_GROUNDED_FEINT_STEP_M
            if not all(math.isfinite(value) and value > 0 for value in (duration, acceleration, step_limit)):
                raise ValueError("Grounded feint duration, step and acceleration must be positive")
            if feint.overlap_next:
                if movement_phase_start is None:
                    raise ValueError("Overlapping grounded feint requires a preceding movement phase")
                feint_start = max(movement_phase_start, jumper[-1].t, supporter[-1].t)
            else:
                feint_start = max(time, jumper[-1].t, supporter[-1].t)
            speed = min(_player_max_speed(feint.jumper), _player_max_speed(feint.supporter))
            step = min(step_limit, acceleration * duration ** 2 / (2 * math.pi ** 2), speed * duration / math.pi)
            positions = formations.call_spec_grounded_feint_positions(jumper[-1].pos, supporter[-1].pos, step)
            for frames, position in zip((jumper, supporter), positions):
                _hold(frames, feint_start)
                start = frames[-1].pos
                frames.append(Keyframe(feint_start + duration / 2, position, ease="ease_in_out"))
                frames.append(Keyframe(feint_start + duration, start, ease="ease_in_out"))
            overlapping_moves.difference_update((feint.jumper, feint.supporter))
            events.extend([
                {"type": "grounded_feint_start", "time": feint_start, "role": feint.jumper},
                {"type": "grounded_feint_end", "time": feint_start + duration, "role": feint.jumper},
            ])
            if not feint.overlap_next:
                time = feint_start + duration
            continue

        if len(phase.actions) == 1 and isinstance(phase.actions[0], DummyJump):
            dummy = phase.actions[0]
            jumper = players[dummy.jumper]
            lifter = players[dummy.lifter]
            jumper_target = formations.call_spec_target(f"{dummy.target}.jumper", spec.formation)
            lifter_targets = [
                formations.call_spec_target(f"{dummy.target}.{side}_lifter", spec.formation)
                for side in ("front", "back")
            ]
            if not _same_position(jumper[-1].pos, jumper_target) or not any(
                _same_position(lifter[-1].pos, target) for target in lifter_targets
            ):
                raise ValueError("Dummy jumper and lifter are not staged at the expected positions")
            if config.DUMMY_JUMP_RISE_S <= 0 or config.DUMMY_JUMP_FALL_S <= 0 or config.DUMMY_JUMP_SCALE <= 1:
                raise ValueError("Dummy jump durations and scale must be positive")
            if dummy.overlap_next:
                if movement_phase_start is None:
                    raise ValueError("Overlapping dummy jump requires a preceding movement phase")
                time = max(movement_phase_start, jumper[-1].t, lifter[-1].t)
            if defence == "spread":
                attacking_pods.append(_AttackingPod(
                    max(formation_ready, _staged_since(jumper, time), _staged_since(lifter, time)),
                    time, dummy.jumper, jumper_target.x,
                ))
            exits = formations.call_spec_dummy_exit_positions(jumper[-1].pos, lifter[-1].pos)
            distance = max(math.dist(frames[-1].pos.as_tuple(), target.as_tuple())
                           for frames, target in zip((jumper, lifter), exits))
            total = max(config.DUMMY_JUMP_RISE_S + config.DUMMY_JUMP_FALL_S,
                        distance * math.pi / (2 * min(_player_max_speed(dummy.jumper), _player_max_speed(dummy.lifter))),
                        math.pi * math.sqrt(distance / (2 * config.PLAYER_ACCELERATION_MPS2 * 0.94)))
            peak_fraction = config.DUMMY_JUMP_RISE_S / (config.DUMMY_JUMP_RISE_S + config.DUMMY_JUMP_FALL_S)
            peak = time + total * peak_fraction
            end = time + total
            count = max(config.SPEC_CURVE_SAMPLES, math.ceil(8000 * total))
            if count < 2:
                raise ValueError("A dummy jump requires at least two samples")
            fractions = {i / count for i in range(1, count + 1)}
            fractions.add(peak_fraction)
            for frames, target, max_scale in ((jumper, exits[0], config.DUMMY_JUMP_SCALE), (lifter, exits[1], 1.0)):
                _hold(frames, time)
                start = frames[-1].pos
                for fraction in sorted(fractions):
                    progress = (1 - math.cos(math.pi * fraction)) / 2
                    scale_progress = fraction / peak_fraction if fraction <= peak_fraction else (1 - fraction) / (1 - peak_fraction)
                    frames.append(Keyframe(
                        time + total * fraction,
                        Position(start.x + (target.x - start.x) * progress,
                                 start.y + (target.y - start.y) * progress, start.facing_deg),
                        1 + (max_scale - 1) * scale_progress,
                    ))
            events.extend([
                {"type": "dummy_jump_start", "time": time, "role": dummy.jumper},
                {"type": "dummy_jump_peak", "time": peak, "role": dummy.jumper},
                {"type": "dummy_jump_end", "time": end, "role": dummy.jumper},
            ])
            if not dummy.overlap_next:
                time = end
            continue

        jumps = [action for action in phase.actions if isinstance(action, LiftAndJump)]
        ground_catches = [action for action in phase.actions if isinstance(action, GroundCatch)]
        throws = [action for action in phase.actions if isinstance(action, Throw)]
        if len(phase.actions) == 2 and len(ground_catches) == 1 and len(throws) == 1:
            catch, throw = ground_catches[0], throws[0]
            if throw.thrower != holder:
                raise ValueError(f"Cannot throw: ball is held by {holder!r}, not {throw.thrower!r}")
            expected = [
                (catch.binders[0], formations.call_spec_target(f"{catch.target}.front_lifter", spec.formation)),
                (catch.catcher, formations.call_spec_target(f"{catch.target}.jumper", spec.formation)),
                (catch.binders[1], formations.call_spec_target(f"{catch.target}.back_lifter", spec.formation)),
            ]
            for role, position in expected:
                if not _same_position(players[role][-1].pos, position):
                    raise ValueError(f"{role} is not staged at the expected catch position")
            release = max(time, earliest_throw, players[throw.thrower][-1].t,
                          *(players[role][-1].t for role, _ in expected),
                          *(players[role][-1].t for role in throw.after_players))
            catch_pos = formations.call_spec_catch_position(catch.target, spec.formation)
            speed = config.SPEC_THROW_SPEED_MPS if throw.speed is None else throw.speed
            if not config.BALL_MIN_SPEED_MPS <= speed <= config.BALL_MAX_SPEED_MPS:
                raise ValueError("Throw speed must be within the configured ball speed bounds")
            if config.SPEC_SHOULDER_TRANSFER_S <= 0:
                raise ValueError("Shoulder transfer duration must be positive")
            flight = math.dist(ball[-1].pos.as_tuple(), catch_pos.as_tuple()) / speed
            caught = release + flight
            transfer = caught + config.SPEC_SHOULDER_TRANSFER_S
            _ball_hold(ball, release)
            ball.append(Keyframe(caught, catch_pos))
            ball.append(Keyframe(transfer, formations.call_spec_inside_shoulder(players[catch.catcher][-1].pos),
                                 ease="ease_in_out"))
            holder_changes.extend([(release, None), (caught, catch.catcher)])
            events.extend([
                {"type": "ground_catch", "time": caught, "role": catch.catcher},
                {"type": "shoulder_transfer_end", "time": transfer, "role": catch.catcher},
            ])
            holder = catch.catcher
            last_ground_catch = catch
            last_jump = None
            last_release = release
            last_thrower = throw.thrower
            time = transfer
            continue
        if len(phase.actions) == 2 and len(jumps) == 1 and len(throws) == 1:
            jump, throw = jumps[0], throws[0]
            if throw.thrower != holder:
                raise ValueError(f"Cannot throw: ball is held by {holder!r}, not {throw.thrower!r}")
            front, jump_pos, back = formations.call_spec_lift_positions(jump.target, spec.formation)
            expected = [
                (jump.lifters[0], formations.call_spec_target(f"{jump.target}.front_lifter", spec.formation)),
                (jump.jumper, formations.call_spec_target(f"{jump.target}.jumper", spec.formation)),
                (jump.lifters[1], formations.call_spec_target(f"{jump.target}.back_lifter", spec.formation)),
            ]
            for role, position in expected:
                if not _same_position(players[role][-1].pos, position):
                    raise ValueError(f"{role} is not staged at the expected jump position")

            time = max(time, *(players[role][-1].t for role, _ in expected))
            turn_ends = [
                _turn(players[role], time, facing)
                for role, facing in ((jump.lifters[0], 0.0), (jump.jumper, 180.0), (jump.lifters[1], 180.0))
            ]
            jump_start = max(turn_ends)
            rise = config.SPEC_JUMP_RISE_S
            transfer = config.SPEC_SHOULDER_TRANSFER_S
            fall = config.SPEC_JUMP_DESCENT_S
            hold = config.SPEC_COLD_FLYBY_JUMP_HOLD_S if spec.play in {"cold", "flyby"} else 0.0
            if not math.isfinite(hold) or hold < 0:
                raise ValueError("Jump hold duration must be finite and non-negative")
            if transfer > fall:
                raise ValueError("Shoulder transfer must finish no later than the jump landing")
            catch_pos = formations.call_spec_catch_position(jump.target, spec.formation)
            thrower_pos = ball[-1].pos
            throw_speed = config.SPEC_THROW_SPEED_MPS if throw.speed is None else throw.speed
            if throw.on_trigger_arrival:
                distance = math.hypot(catch_pos.x - thrower_pos.x, catch_pos.y - thrower_pos.y)
                throw_speed = min(config.BALL_MAX_SPEED_MPS, distance / rise)
            if not config.BALL_MIN_SPEED_MPS <= throw_speed <= config.BALL_MAX_SPEED_MPS:
                raise ValueError("Throw speed must be within the configured ball speed bounds")
            flight = math.hypot(catch_pos.x - thrower_pos.x, catch_pos.y - thrower_pos.y) / throw_speed
            jump_start = max(jump_start, earliest_throw + flight - rise)
            if throw.after_staging:
                jump_start = max(jump_start, time + flight - rise)
            if throw.after_players:
                jump_start = max(jump_start, max(players[role][-1].t for role in throw.after_players) + flight - rise)
            peak = jump_start + rise
            release = peak - flight
            if throw.on_trigger_arrival and not math.isclose(release, earliest_throw, abs_tol=1e-8):
                raise ValueError("Cannot release at trigger arrival with this jump staging and ball speed")
            if release < ball[-1].t or release < players[throw.thrower][-1].t:
                raise ValueError("Cannot schedule throw before the ball and thrower are available")

            if defence == "spread":
                attacking_pods.append(_AttackingPod(
                    max(formation_ready, *(_staged_since(players[role], jump_start) for role, _ in expected)),
                    jump_start, jump.jumper, jump_pos.x,
                ))
            for role, destination in ((jump.lifters[0], front), (jump.lifters[1], back)):
                frames = players[role]
                _hold(frames, jump_start)
                distance = math.hypot(destination.x - frames[-1].pos.x, destination.y - frames[-1].pos.y)
                if distance * math.pi / (2 * rise) > config.PLAYER_MAX_SPEED_MPS:
                    raise ValueError("Lifters cannot reach the jumper by the jump peak")
                facing = frames[-1].pos.facing_deg
                facing += (destination.facing_deg - facing + 180.0) % 360.0 - 180.0
                frames.append(Keyframe(peak, replace(destination, facing_deg=facing), ease="ease_in_out"))
            jumper = players[jump.jumper]
            _hold(jumper, jump_start)
            jump_pos = replace(jump_pos, facing_deg=jumper[-1].pos.facing_deg)
            jumper.append(Keyframe(peak, jump_pos, config.JUMP_SCALE, ease="ease_in_out"))
            descent = peak + hold
            _hold(jumper, descent)
            landing = descent + fall
            jumper.append(Keyframe(landing, jump_pos, ease="ease_in_out"))

            _ball_hold(ball, release)
            ball.append(Keyframe(peak, catch_pos))
            _ball_hold(ball, descent)
            ball.append(Keyframe(descent + transfer, formations.call_spec_inside_shoulder(jump_pos), ease="ease_in_out"))
            _ball_hold(ball, landing)
            holder_changes.extend([(release, None), (peak, jump.jumper)])
            events.append({"type": "jump_peak", "time": peak, "role": jump.jumper})
            events.append({"type": "jump_descent_start", "time": descent, "role": jump.jumper})
            events.append({"type": "shoulder_transfer_end", "time": descent + transfer, "role": jump.jumper})
            events.append({"type": "jump_landing", "time": landing, "role": jump.jumper})
            holder = jump.jumper
            last_jump = jump
            last_ground_catch = None
            last_release = release
            last_thrower = throw.thrower
            time = landing
            continue

        if len(phase.actions) == 1 and isinstance(phase.actions[0], HotPass):
            action = phase.actions[0]
            if holder != action.carrier or last_jump is None or last_jump.jumper != action.carrier or last_release is None:
                raise ValueError("Hot pass requires the latest jumper holding the ball")
            if action.receiver in last_jump.lifters or any(role in last_jump.lifters for role in action.followers):
                raise ValueError("Hot receiver and followers must be outside the lifting pod")
            if action.hooker != "hooker":
                raise ValueError("Hot hooker must be the throwing hooker")
            if not all(math.isfinite(value) and value > 0
                       for value in (config.SPEC_HOT_OFF_TOP_DELAY_S, config.SPEC_HOT_CARRY_S)):
                raise ValueError("Hot pass timing must be positive and finite")
            if not math.isfinite(config.SPEC_RUN_COORDINATION_LIMIT_S) or config.SPEC_RUN_COORDINATION_LIMIT_S <= 0:
                raise ValueError("Running coordination time limit must be positive and finite")
            peak = next(event["time"] for event in reversed(events) if event["type"] == "jump_peak")
            pass_start = peak + config.SPEC_HOT_OFF_TOP_DELAY_S
            receiver = players[action.receiver]
            approaching = action.receiver in overlapping_moves
            if not approaching and receiver[-1].t > last_release:
                raise ValueError("Hot receiver is not available at throw release")
            run_start = pass_start if approaching else last_release
            if approaching:
                velocity = _velocity_at(receiver, run_start)
                _truncate_movement(receiver, run_start)
                run_start = _brake(receiver, run_start, velocity)
            stationary = tuple(
                interpolate.sample(players[role], last_release)[0]
                for role in spec.roles
                if role not in {action.carrier, action.receiver, action.hooker, *last_jump.lifters, *action.followers}
            )
            route = formations.call_spec_hot_run_route(receiver[-1].pos, last_jump.target, stationary, from_pass=approaching)
            bend_end = _curve_move(
                receiver, run_start, route, min(config.SPEC_HOT_RECEIVER_SPEED_MPS, _player_max_speed(action.receiver)),
                turn_while_moving=True, coast_at_end=True, smooth_turn=True,
                turn_duration=config.SPEC_HOT_WALK_IN_TURN_S if approaching else None,
                acceleration=config.PLAYER_ACCELERATION_MPS2, motion_profile=True,
            )
            pass_origin = interpolate.sample(ball, peak)[0]

            def arrival_error(at: float) -> float:
                position, _ = interpolate.sample(receiver, at)
                return math.dist(pass_origin.as_tuple(), position.as_tuple()) - config.SPEC_THROW_SPEED_MPS * (at - pass_start)

            while True:
                if bend_end > pass_start and arrival_error(bend_end) <= 0:
                    low, high = pass_start, bend_end
                    for _ in range(40):
                        middle = (low + high) / 2
                        if arrival_error(middle) > 0:
                            low = middle
                        else:
                            high = middle
                    catch = high
                    if catch + config.SPEC_HOT_CARRY_S < bend_end:
                        break
                if bend_end > pass_start + config.SPEC_RUN_COORDINATION_LIMIT_S:
                    raise ValueError("Hot receiver cannot catch and pass while running through the arc")
                _retime_after(receiver, run_start, 1.05)
                bend_end = receiver[-1].t
            straight_target = formations.call_spec_hot_straight_target(route[-1])
            straight_distance = math.dist(route[-1].as_tuple(), straight_target.as_tuple())
            if straight_distance <= 0:
                raise ValueError("Hot receiver's straight run must have positive length")
            heading = math.radians(straight_target.facing_deg)
            straight_speed = min(config.SPEC_HOT_RECEIVER_SPEED_MPS, _player_max_speed(action.receiver)) * 0.98
            run_end = _smooth_move(
                receiver, bend_end, straight_target, _player_max_speed(action.receiver),
                initial_velocity=_velocity_at(receiver, bend_end),
                final_velocity=(math.cos(heading) * straight_speed, math.sin(heading) * straight_speed),
            )
            events[:] = [
                event for event in events
                if event["type"] != "shoulder_transfer_end" or not math.isclose(event["time"], peak + config.SPEC_SHOULDER_TRANSFER_S)
            ]
            jumper = players[action.carrier]
            landing_frame = jumper[-1]
            facing = landing_frame.pos.facing_deg
            facing += (config.SPEC_HOT_POST_JUMP_FACING_DEG - facing + 180.0) % 360.0 - 180.0
            jumper[-1] = replace(landing_frame, pos=replace(landing_frame.pos, facing_deg=facing))
            for role in last_jump.lifters:
                _turn(players[role], time - config.SPEC_JUMP_DESCENT_S,
                      config.SPEC_HOT_POST_JUMP_FACING_DEG, config.SPEC_JUMP_DESCENT_S)
            ball[:] = [frame for frame in ball if frame.t <= peak]
            _ball_hold(ball, pass_start)
            pass_origin = ball[-1].pos

            final_pass = catch + config.SPEC_HOT_CARRY_S
            if not catch < final_pass < bend_end:
                raise ValueError("Hot receiver must pass while running through the arc")
            catch_pos, _ = interpolate.sample(receiver, catch)
            ball.append(Keyframe(catch, catch_pos))
            for frame in receiver:
                if catch < frame.t < final_pass:
                    ball.append(Keyframe(frame.t, frame.pos))
            pass_pos, _ = interpolate.sample(receiver, final_pass)
            ball.append(Keyframe(final_pass, pass_pos))
            out = formations.call_spec_hot_offscreen_target(pass_pos)
            flight = math.dist(pass_pos.as_tuple(), out.as_tuple()) / config.SPEC_THROW_SPEED_MPS
            ball.append(Keyframe(final_pass + flight, out))
            holder_changes.extend([(pass_start, None), (catch, action.receiver), (final_pass, None)])
            events.extend([
                {"type": "hot_pass_start", "time": pass_start, "role": action.carrier},
                {"type": "hot_catch", "time": catch, "role": action.receiver},
                {"type": "hot_final_pass", "time": final_pass, "role": action.receiver},
            ])
            support_end = last_release
            receiver_start, _ = interpolate.sample(receiver, last_release)
            for index, role in enumerate(action.followers):
                frames = players[role]
                start = max(last_release, frames[-1].t)
                follower_route = formations.call_spec_hot_follower_route(frames[-1].pos, receiver_start, route[-1], index)
                obstacles = tuple(players[other] for other in (*last_jump.lifters, last_jump.jumper, *action.followers[:index]))
                support_end = max(support_end, _dependent_move(
                    frames, start, follower_route[-1], receiver, follower_route,
                    turn_while_moving=True, avoid=obstacles, coast_at_end=True,
                    speed=_player_max_speed(role), acceleration=config.PLAYER_ACCELERATION_MPS2, motion_profile=True,
                ))
            hooker = players[action.hooker]
            hooker_route = formations.call_spec_hot_hooker_route(hooker[-1].pos)
            support_end = max(support_end, _curve_move(
                hooker, last_release, hooker_route,
                min(config.SPEC_HOT_HOOKER_SPEED_MPS, _player_max_speed(action.hooker)),
                turn_while_moving=True, smooth_turn=True,
                acceleration=config.PLAYER_ACCELERATION_MPS2, motion_profile=True,
            ))
            end_on_ball_exit_after = final_pass
            holder = None
            time = max(time, run_end, support_end, final_pass + flight)
            for role in (action.receiver, *action.followers):
                _coast_until(players[role], time)
            continue

        if len(phase.actions) == 1 and isinstance(phase.actions[0], FlybyPod):
            action = phase.actions[0]
            if holder != action.receiver or last_jump is None or last_release is None:
                raise ValueError("Flyby requires the maul receiver to have ripped the ball")
            runners = {role for role in (action.lead, action.link, action.cleaner, action.pull) if role}
            if runners & {*last_jump.lifters, last_jump.jumper}:
                raise ValueError("Flyby runners must be outside the lifting pod")
            if not 0 < config.SPEC_FLYBY_LEAD_SPEED_MPS <= config.SPEC_FLYBY_LEAD_RUN_SPEED_MPS <= config.PLAYER_MAX_SPEED_MPS:
                raise ValueError("Flyby lead speeds must be positive, ordered and within the player maximum")
            lead = players[action.lead]
            link = players[action.link]
            receiver = players[action.receiver]
            if action.link in overlap_starts:
                _extend_overlap(link, overlap_starts[action.link], last_release)
            link_velocity = _velocity_at(link, last_release) if action.link in overlapping_moves else (0.0, 0.0)
            if action.link in overlapping_moves and link[-1].t > last_release:
                _truncate_movement(link, last_release)
            if lead[-1].t > last_release + 1e-8 or link[-1].t > last_release + 1e-8:
                raise ValueError("Flyby runners must be available at the throw")
            for frames in (lead, link):
                if frames[-1].t > last_release:
                    _truncate_movement(frames, last_release)
            link_speed = formations.call_spec_flyby_link_speed(lead[-1].pos, spec.formation, action.finish)
            if link_speed <= 0 or not 0 < config.SPEC_FLYBY_PULL_SPEED_MPS <= config.PLAYER_MAX_SPEED_MPS:
                raise ValueError("Flyby link and pull speeds must be positive, with pull within the player maximum")
            outside_link = link[-1].pos.x > lead[-1].pos.x
            jump_x = formations.call_spec_jump_x(last_jump.target, spec.formation)
            end_x = formations.call_spec_flyby_finish_x(action.finish, jump_x)
            lead_route, link_route = formations.call_spec_flyby_routes(
                lead[-1].pos, link[-1].pos, spec.formation, action.finish, end_x=end_x,
            )
            lead_start = (
                last_release if action.lead_start == "throw_release" or action.lead == last_thrower
                else _time_at_x(ball, last_release, lead[-1].pos.x)
            )
            lead_origin = lead[-1].pos
            _curve_move(
                lead, lead_start, lead_route, _player_max_speed(action.lead),
                turn_while_moving=True, coast_at_end=True, smooth_turn=True,
                acceleration=config.PLAYER_ACCELERATION_MPS2, motion_profile=True,
            )
            rip_time = next(t for t, role in reversed(holder_changes) if role == action.receiver)
            _hold(receiver, rip_time)
            start = receiver[-1].pos
            detach = formations.call_spec_flyby_detach_position(start)
            distance = math.dist(start.as_tuple(), detach.as_tuple())
            duration = config.SPEC_FLYBY_TURN_DURATION_S
            if (distance <= 0 or duration <= 0 or config.SPEC_FLYBY_PASS_DISTANCE_M <= 0
                    or not 0 < config.SPEC_FLYBY_DETACH_SPEED_MPS <= config.PLAYER_MAX_SPEED_MPS
                    or distance * math.pi / (2 * duration) > config.SPEC_FLYBY_DETACH_SPEED_MPS):
                raise ValueError("Flyby turn, retreat and pass settings must be positive and within the speed limit")
            turn_end = rip_time + duration
            turn_samples = max(8192, math.ceil(8000 * duration))
            for i in range(1, turn_samples + 1):
                fraction = i / turn_samples
                progress = (1 - math.cos(math.pi * fraction)) / 2
                receiver.append(Keyframe(
                    rip_time + duration * fraction,
                    Position(start.x + (detach.x - start.x) * progress,
                             start.y + (detach.y - start.y) * progress,
                             start.facing_deg + 180.0 * fraction),
                ))

            def pass_alignment(at: float) -> float:
                position, _ = interpolate.sample(receiver, at)
                target = formations.call_spec_flyby_pass_target(formations.call_spec_ball_in_front(position))
                crossing = _time_at_x(lead, lead_start, target.x)
                lead_pos, _ = interpolate.sample(lead, crossing)
                return lead_pos.y - target.y

            low = rip_time
            low_error = pass_alignment(low)
            for i in range(1, config.SPEC_CURVE_SAMPLES + 1):
                high = rip_time + duration * i / config.SPEC_CURVE_SAMPLES
                high_error = pass_alignment(high)
                if low_error * high_error <= 0:
                    break
                low, low_error = high, high_error
            else:
                raise ValueError("Flyby lead route does not intersect the one-metre backward pass")
            for _ in range(40):
                middle = (low + high) / 2
                if low_error * pass_alignment(middle) > 0:
                    low, low_error = middle, pass_alignment(middle)
                else:
                    high = middle
            passed = high
            if not rip_time < passed < turn_end:
                raise ValueError("Flyby pass must occur while the receiver is turning")
            receiver_pos, _ = interpolate.sample(receiver, passed)
            pass_origin = formations.call_spec_ball_in_front(receiver_pos)
            target = formations.call_spec_flyby_pass_target(pass_origin)
            caught = passed + config.SPEC_FLYBY_PASS_DISTANCE_M / config.SPEC_THROW_SPEED_MPS
            crossing = _time_at_x(lead, lead_start, target.x)
            factor = (caught - lead_start) / (crossing - lead_start)
            if factor < 1:
                raise ValueError("Flyby lead cannot reach the backward pass with realistic acceleration")
            _retime_after(lead, lead_start, factor)
            catch_velocity = _velocity_at(lead, caught)
            catch_pos = interpolate.sample(lead, caught)[0]
            _truncate_movement(lead, caught)
            remainder = formations.call_spec_curve_remainder(lead_origin, lead_route, catch_pos.x)
            link_start = _brake(link, last_release, link_velocity)
            _, link_route = formations.call_spec_flyby_routes(
                lead_origin, link[-1].pos, spec.formation, action.finish, end_x=end_x,
            )
            lead_end = lead_route[-1]
            plans: dict[str, tuple[float, list[Position], float]] = {}
            if action.link_approach == "retreat":
                setback = config.SPEC_FLYBY_LINK_PASS_SETBACK_M
                if not math.isfinite(setback) or setback <= 0:
                    raise ValueError("Flyby link pass setback must be positive and finite")
                link_route[-1] = replace(link_route[-1], y=lead_end.y - setback)
                retreat = formations.call_spec_flyby_link_retreat(link[-1].pos, lead_end)
                retreat_route = formations.call_spec_flyby_link_retreat_route(link[-1].pos, retreat)
                link_start = _dependent_move(
                    link, link_start, retreat, lead, retreat_route,
                    speed=min(link_speed, _player_max_speed(action.link)),
                    avoid=tuple(players[role] for role in spec.roles if role not in {action.link, action.lead}),
                    turn_while_moving=True, smooth_turn=True,
                    acceleration=config.PLAYER_ACCELERATION_MPS2, motion_profile=True,
                )
                link_start = _turn(link, link_start, retreat.facing_deg)
                events.append({"type": "flyby_link_prepared", "time": link_start, "role": action.link})
                link_route = formations.call_spec_flyby_link_forward_route(retreat, link_route[-1])
                link_start = max(link_start, caught)
            elif link[-1].pos.x > lead_origin.x:
                departure_x = min(catch_pos.x, max(
                    lead_origin.x, link[-1].pos.x - config.SPEC_FLYBY_OUTSIDE_LINK_DEPARTURE_GAP_M,
                ))
                link_start = max(link_start, _time_at_x(lead, lead_start, departure_x))
            plans[action.link] = (link_start, link_route, min(link_speed, _player_max_speed(action.link)))
            support_at_turn = [interpolate.sample(players[role], turn_end)[0] for role in last_maul_support]
            clear_infield_side = any(
                start.x < position.x <= start.x + 2 * config.SPEC_MAUL_SUPPORT_SPACING_M
                and abs(position.y - start.y) < config.SPEC_MIN_SEPARATION_M for position in support_at_turn
            )
            if action.pull is None:
                pull_route = formations.call_spec_flyby_pull_route(receiver[-1].pos, lead_end, clear_infield_side)
                plans[action.receiver] = (turn_end, pull_route,
                                          min(config.SPEC_FLYBY_PULL_SPEED_MPS, _player_max_speed(action.receiver)))
            else:
                rejoin_end = _move(receiver, turn_end, start, turn_while_moving=True,
                                   speed=_player_max_speed(action.receiver), acceleration=config.PLAYER_ACCELERATION_MPS2)
                _turn(receiver, rejoin_end, start.facing_deg)
            pull_offset: tuple[float, float] | None = None
            for role, position in ((action.cleaner, "cleaner"), (action.pull, "pull")):
                if role is None:
                    continue
                frames = players[role]
                if frames[-1].t > last_release + 1e-9:
                    raise ValueError(f"Flyby {position} must be available at the throw")
                follower_route = formations.call_spec_flyby_follower_route(frames[-1].pos, lead_end, position)
                follower_target = follower_route[-1]
                if position == "pull":
                    pull_offset = (follower_target.x - lead_end.x, follower_target.y - lead_end.y)
                    waypoint = Position(catch_pos.x + pull_offset[0], catch_pos.y + pull_offset[1], catch_pos.facing_deg)
                    _smooth_move(frames, last_release, waypoint, _player_max_speed(role),
                                 final_velocity=catch_velocity, duration=caught - last_release)
                else:
                    plans[role] = (last_release, follower_route, _player_max_speed(role))
            limit = config.SPEC_RUN_COORDINATION_LIMIT_S
            if not math.isfinite(limit) or limit <= 0:
                raise ValueError("Flyby coordination time limit must be positive and finite")
            prepared: dict[str, list[Keyframe]] = {}
            for role, (move_start, route, speed_limit) in plans.items():
                prepared[role] = list(players[role])
                if role == action.link:
                    _dependent_move(
                        prepared[role], move_start, route[-1], lead, route,
                        avoid=tuple(players[other] for other in spec.roles
                                    if other not in {role, action.lead, action.receiver, action.cleaner, action.pull}),
                        speed=speed_limit, turn_while_moving=True, smooth_turn=True, coast_at_end=True,
                        acceleration=config.PLAYER_ACCELERATION_MPS2, motion_profile=True,
                    )
                else:
                    _curve_move(prepared[role], move_start, route, speed_limit, turn_while_moving=True,
                                smooth_turn=True, coast_at_end=True,
                                acceleration=config.PLAYER_ACCELERATION_MPS2, motion_profile=True)
            maximum_speed = max(config.SPEC_FLYBY_LEAD_RUN_SPEED_MPS, math.hypot(*catch_velocity) / 0.999)
            for index in range(33):
                speed = maximum_speed + (config.SPEC_FLYBY_LEAD_SPEED_MPS / 2 - maximum_speed) * index / 32
                trial = dict(players)
                trial[action.lead] = list(lead)
                pod_time = _curve_move(
                    trial[action.lead], caught, remainder, speed, turn_while_moving=True,
                    smooth_turn=True, coast_at_end=True, acceleration=config.PLAYER_ACCELERATION_MPS2,
                    motion_profile=True, initial_velocity=catch_velocity, preserve_route=True,
                )
                if pod_time > caught + limit or any(frames[-1].t > pod_time for frames in prepared.values()):
                    continue
                for role, frames in prepared.items():
                    trial[role] = list(frames)
                    move_start = plans[role][0]
                    _retime_after(trial[role], move_start, (pod_time - move_start) / (frames[-1].t - move_start))
                if action.pull:
                    assert pull_offset is not None
                    trial[action.pull] = list(players[action.pull])
                    trial[action.pull].extend(replace(
                        frame, pos=Position(frame.pos.x + pull_offset[0], frame.pos.y + pull_offset[1], frame.pos.facing_deg),
                    ) for frame in trial[action.lead] if frame.t > caught)
                sample_step = config.SPEC_CLEARANCE_SAMPLE_S / 4
                for sample_index in range(math.ceil((pod_time - last_release) / sample_step) + 1):
                    at = min(last_release + sample_index * sample_step, pod_time)
                    positions_at = {role: interpolate.sample(trial[role], at)[0] for role in spec.roles}
                    if any(
                        math.dist(positions_at[left].as_tuple(), positions_at[right].as_tuple())
                        < config.SPEC_MIN_SEPARATION_M - 1e-9
                        for left_index, left in enumerate(spec.roles) for right in spec.roles[left_index + 1:]
                    ):
                        break
                else:
                    before_finish = _time_at_x(trial[action.lead], lead_start, end_x - config.SPEC_FLYBY_RUN_ON_M)
                    if any(abs(math.dist(
                        interpolate.sample(trial[action.lead], at)[0].as_tuple(),
                        interpolate.sample(trial[action.link], at)[0].as_tuple(),
                    ) - config.SPEC_FLYBY_POD_SPACING_M) > config.SPEC_FLYBY_POD_SPACING_TOLERANCE_M
                           for at in (before_finish, pod_time)):
                        continue
                    players.update(trial)
                    lead, link, receiver = (players[role] for role in (action.lead, action.link, action.receiver))
                    break
            else:
                raise ValueError("Cannot coordinate Flyby runners within their motion and clearance limits")
            for frame in receiver:
                if rip_time < frame.t < passed:
                    ball.append(Keyframe(frame.t, formations.call_spec_ball_in_front(frame.pos)))
            ball.append(Keyframe(passed, pass_origin))
            ball.append(Keyframe(caught, catch_pos))
            for frame in lead:
                if caught < frame.t < pod_time:
                    ball.append(Keyframe(frame.t, frame.pos))
            final_pos, _ = interpolate.sample(lead, pod_time)
            ball.append(Keyframe(pod_time, final_pos))
            holder_changes.extend([(passed, None), (caught, action.lead)])
            events.extend([
                {"type": "flyby_detach", "time": rip_time, "role": action.receiver},
                {"type": "flyby_turn_start", "time": rip_time, "role": action.receiver},
                {"type": "flyby_turn_end", "time": turn_end, "role": action.receiver},
                {"type": "flyby_pass", "time": passed, "role": action.receiver},
                {"type": "flyby_catch", "time": caught, "role": action.lead},
                {"type": "flyby_pod_finish", "time": pod_time},
            ])
            if action.finish == "15m":
                events.append({"type": "flyby_pod_at_15m", "time": pod_time})
            for frames in players.values():
                if frames[-1].t > pod_time:
                    _truncate_movement(frames, pod_time)
            holder = action.lead
            time = pod_time
            hold_final_frame = False
            continue

        if len(phase.actions) == 1 and isinstance(phase.actions[0], ColdMaul):
            action = phase.actions[0]
            landing_time = time
            if holder != action.carrier:
                raise ValueError(f"Cannot form maul: ball is held by {holder!r}, not {action.carrier!r}")
            catch_carrier = last_jump.jumper if last_jump else last_ground_catch.catcher if last_ground_catch else None
            binders = last_jump.lifters if last_jump else last_ground_catch.binders if last_ground_catch else ()
            if catch_carrier != action.carrier or action.receiver in binders:
                raise ValueError("Cold maul requires the latest catcher and a receiver outside the pod")
            if action.rear in binders:
                raise ValueError("A pod supporter cannot also be the rear maul player")
            carrier_pos = players[action.carrier][-1].pos
            transfer_time = next(
                event["time"] for event in reversed(events) if event["type"] == "shoulder_transfer_end"
            )
            available_support = [
                role for role in spec.roles
                if role not in {action.carrier, action.receiver, action.rear, *binders,
                                *(role for role, _ in action.late_support)}
                and (role != "hooker" or spec.play == "flyby" and role in (action.support or ()))
            ]
            support = list(action.support) if action.support is not None else available_support
            if set(support) - set(available_support):
                raise ValueError("Maul support must be outside the lifting pod and receiver")
            last_maul_support = support
            if action.support_start == "movement" or action.preserve_order:
                if action.support_start == "movement":
                    if movement_phase_start is None:
                        raise ValueError("Movement-start maul support requires a preceding movement phase")
                    order_time = movement_phase_start
                else:
                    order_time = last_release if action.support_start == "throw_release" else time
                    if order_time is None:
                        raise ValueError("Maul support cannot start before a throw")
                ordered = sorted(
                    [*support, action.receiver],
                    key=lambda role: interpolate.sample(players[role], order_time)[0].x,
                )
                if len(ordered) != 3 or ordered[1] != action.receiver:
                    raise ValueError("The middle player in starting order must be the maul receiver")
                support = [ordered[0], ordered[2]]
            support_positions = {role: interpolate.sample(players[role], time)[0] for role in support}
            maul_positions = formations.call_spec_maul_positions(carrier_pos, support, action.receiver, support_positions)
            if set(dict(action.support_targets)) - set(support):
                raise ValueError("Maul support targets must name supporting players")
            support_speeds = dict(action.support_speeds)
            if set(support_speeds) - set(support):
                raise ValueError("Maul support speeds must name supporting players")
            for role, target in action.support_targets:
                maul_positions[role] = formations.call_spec_target(target, spec.formation)
            jumper_facing, front_facing, back_facing, _ = formations.call_spec_maul_facings(
                carrier_pos, maul_positions[action.receiver]
            )
            routes = dict(action.support_routes)
            route_roles = set(support)
            if action.rear:
                route_roles.add(action.rear)
            if set(routes) - route_roles:
                raise ValueError("Maul support routes must name supporting players")
            support_start = time
            if action.support_start in {"throw_release", "ball_passes", "movement"}:
                if last_release is None:
                    raise ValueError("Maul support cannot start before a throw")
                support_start = last_release
            if action.support_start == "movement":
                if movement_phase_start is None:
                    raise ValueError("Movement-start maul support requires a preceding movement phase")
                if last_jump is None:
                    raise ValueError("Movement-start maul support requires a lifted catch")
                _stage_maul_support(
                    players, [*support, action.receiver], maul_positions, last_jump, action.receiver,
                    movement_phase_start, support_start, spec.formation, time,
                )
            if action.support_start == "after_rip":
                support_start = transfer_time if spec.play == "flyby" else time + config.BALL_PRESENT_DURATION_S
            receiver_start = last_release if action.support_start == "after_rip" else support_start
            if action.receiver_start_with is not None:
                if action.receiver_start_with not in movement_starts:
                    raise ValueError(f"Maul receiver cannot start with {action.receiver_start_with}: no preceding move")
                receiver_start = movement_starts[action.receiver_start_with]
            if receiver_start is None:
                raise ValueError("Maul receiver cannot start before a throw")
            if action.receiver in overlap_starts:
                _extend_overlap(players[action.receiver], overlap_starts[action.receiver], receiver_start)
            receiver_continuing = action.receiver in overlapping_moves and players[action.receiver][-1].t > receiver_start
            receiver_velocity = _velocity_at(players[action.receiver], receiver_start) if (
                receiver_continuing or action.support_start == "movement"
            ) else None
            if receiver_continuing:
                if action.support_start != "throw_release" or spec.play == "flyby":
                    raise ValueError("A continuing maul receiver requires Cold support starting on the throw")
                _truncate_movement(players[action.receiver], receiver_start)
            receiver_arrival = time if action.support_start == "movement" else _receiver_approach(
                players[action.receiver], receiver_start, maul_positions[action.receiver],
                transfer_time if spec.play == "flyby" else time, continuing=receiver_continuing,
                speed=_player_max_speed(action.receiver),
                initial_velocity=receiver_velocity,
            )
            if receiver_continuing:
                time = max(time, receiver_arrival)
            support_end = time
            rear_arrival: float | None = None
            if action.rear:
                rear_frames = players[action.rear]
                rear_start = max(support_start, rear_frames[-1].t)
                if action.rear_after_support:
                    if last_release is None:
                        raise ValueError("Rear support cannot start before a throw")
                    rear_start = max(last_release, rear_frames[-1].t)
                rear_target = formations.call_spec_maul_rear_position(maul_positions[action.receiver])
                rear_route = formations.call_spec_route(
                    rear_frames[-1].pos, rear_target, routes.get(action.rear), align_start=action.rear == "hooker"
                )
                if action.rear not in routes:
                    rear_route = formations.call_spec_arrival_route(rear_frames[-1].pos, rear_target)
                rear_speed = action.rear_speed
                if rear_speed is None and action.rear == "hooker":
                    rear_speed = config.SPEC_HOOKER_MAUL_SPEED_MPS
                if rear_speed is not None:
                    rear_speed = min(rear_speed, _player_max_speed(action.rear))
            leader: str | None = None
            ordered_support = support if action.support_order == "listed" else sorted(
                support, key=lambda item: maul_positions[item].x, reverse=True
            )
            for role in (() if action.support_start == "movement" else ordered_support):
                frames = players[role]
                speed = support_speeds.get(role, action.support_speed)
                speed = _player_max_speed(role) if speed is None else min(speed, _player_max_speed(role))
                if role in overlap_starts:
                    _extend_overlap(frames, overlap_starts[role], support_start)
                continuing_move = (
                    action.support_start == "throw_release"
                    and role in overlapping_moves and frames[-1].t > support_start + 1e-9
                )
                initial_velocity = _velocity_at(frames, support_start) if (
                    continuing_move or action.support_start == "movement"
                ) else None
                if continuing_move:
                    _truncate_movement(frames, support_start)
                start = max(support_start, frames[-1].t)
                if initial_velocity is not None:
                    start = _brake(frames, start, initial_velocity)
                    initial_velocity = None
                if action.support_start == "ball_passes":
                    if last_release is None:
                        raise ValueError("Maul support cannot start before a throw")
                    start = max(start, _time_at_x(ball, last_release, frames[-1].pos.x))
                not_before = start
                if leader and role in routes and routes[role] != "direct":
                    leader_frames = players[leader]
                    leader_start = next(
                        (a.t for a, b in zip(leader_frames, leader_frames[1:])
                         if a.t >= support_start and not _same_position(a.pos, b.pos)),
                        None,
                    )
                    if leader_start is None:
                        raise ValueError("Maul support leader did not move")
                    not_before = max(start, _clearance_time(leader_frames, leader_start))
                route = formations.call_spec_route(frames[-1].pos, maul_positions[role], routes.get(role))
                if role not in routes:
                    route = formations.call_spec_route(frames[-1].pos, maul_positions[role], "direct_arrival")
                acceleration = config.PLAYER_ACCELERATION_MPS2
                obstacles = tuple(
                    players[other] for other in (
                        action.receiver, *binders, action.carrier,
                        *ordered_support[:ordered_support.index(role)],
                    )
                )
                end = _dependent_move(
                    frames, max(start, not_before), maul_positions[role], obstacles[0], route,
                    turn_while_moving=action.support_turn_while_moving,
                    speed=speed, avoid=obstacles[1:], smooth_turn=action.support_turn_while_moving,
                    acceleration=acceleration, motion_profile=True,
                )
                end = _turn(frames, end, maul_positions[role].facing_deg)
                support_end = max(support_end, end)
                leader = role
            if action.rear:
                if action.rear_after_support:
                    trial = list(rear_frames)
                    trial_end = _curve_move(
                        trial, rear_start, rear_route, rear_speed, turn_while_moving=action.rear == "hooker",
                        acceleration=config.PLAYER_ACCELERATION_MPS2, motion_profile=True,
                    )
                    rip_end = transfer_time if spec.play == "flyby" else time + config.BALL_PRESENT_DURATION_S
                    rear_start += max(0.0, max(support_end, rip_end) - trial_end)
                    obstacles = [players[role] for role in spec.roles if role != action.rear]
                    rear_arrival = _dependent_move(
                        rear_frames, rear_start, rear_target, obstacles[0], rear_route,
                        turn_while_moving=action.rear == "hooker", speed=rear_speed, avoid=tuple(obstacles[1:]),
                        acceleration=config.PLAYER_ACCELERATION_MPS2, motion_profile=True,
                    )
                else:
                    obstacles = [players[role] for role in (action.receiver, *binders, action.carrier, *support)]
                    rear_arrival = _dependent_move(
                        rear_frames, rear_start, rear_target, obstacles[0], rear_route, speed=rear_speed,
                        turn_while_moving=action.rear == "hooker", avoid=tuple(obstacles[1:]),
                        acceleration=config.PLAYER_ACCELERATION_MPS2, motion_profile=True,
                        slow_to_clear=True,
                        finish_after=max(
                            support_end, transfer_time if spec.play == "flyby" else time + config.BALL_PRESENT_DURATION_S,
                        ) if action.support_order == "listed" else None,
                    )
                assert rear_arrival is not None
                support_end = max(support_end, rear_arrival)
                events.append({"type": "rear_bind", "time": rear_arrival, "role": action.rear})
            if spec.play == "flyby":
                shoulder_frame = next(frame for frame in ball if frame.t == transfer_time)
                ball[:] = [frame for frame in ball if frame.t < transfer_time]
                ball.append(replace(shoulder_frame, pos=formations.call_spec_ball_in_front(maul_positions[action.receiver])))
            else:
                _ball_hold(ball, time)
            jumper_frames = players[action.carrier]
            if last_jump:
                landing_frame = jumper_frames[-1]
                facing = landing_frame.pos.facing_deg
                facing += (jumper_facing - facing + 180.0) % 360.0 - 180.0
                jumper_frames[-1] = replace(landing_frame, pos=replace(landing_frame.pos, facing_deg=facing))
                descent_start = landing_time - config.SPEC_JUMP_DESCENT_S
                _turn(players[binders[0]], descent_start, front_facing, config.SPEC_JUMP_DESCENT_S)
                _turn(players[binders[1]], descent_start, back_facing, config.SPEC_JUMP_DESCENT_S)
            else:
                _turn(jumper_frames, time, jumper_facing)
                _turn(players[binders[0]], time, front_facing)
                _turn(players[binders[1]], time, back_facing)
            rip_time = transfer_time if spec.play == "flyby" else time
            events.append({"type": "rip_start", "time": rip_time, "role": action.receiver})
            if spec.play == "flyby":
                holder_changes.append((rip_time, action.receiver))
            else:
                time += config.BALL_PRESENT_DURATION_S
                receiver_pos = formations.call_spec_presented_ball_position(maul_positions[action.receiver])
                ball.append(Keyframe(time, receiver_pos, ease="ease_in_out"))
                holder_changes.append((time, action.receiver))
            holder = action.receiver
            if action.rear and rear_arrival is not None:
                rear_possession = max(time, rear_arrival)
                _ball_hold(ball, rear_possession)
                holder_changes.append((rear_possession, action.rear))
                holder = action.rear
            if action.late_support:
                if action.rear is None:
                    raise ValueError("Late maul support requires a rear player")
                peak = next(event["time"] for event in reversed(events) if event["type"] == "jump_peak")
                rear_target = formations.call_spec_maul_rear_position(maul_positions[action.receiver])
                for role, position in action.late_support:
                    if role in binders:
                        raise ValueError("Late maul support cannot be a lifter")
                    if role in overlap_starts:
                        _extend_overlap(players[role], overlap_starts[role], peak)
                    continuing_move = role in overlapping_moves and players[role][-1].t > peak + 1e-9
                    initial_velocity = _velocity_at(players[role], peak) if continuing_move else None
                    if players[role][-1].t > peak + 1e-9:
                        if not continuing_move:
                            raise ValueError(f"{role} is not available when late maul support starts")
                        _truncate_movement(players[role], peak)
                    late_start = _brake(players[role], peak, initial_velocity) if initial_velocity is not None else peak
                    target = formations.call_spec_maul_late_position(rear_target, position)
                    route = formations.call_spec_maul_late_route(players[role][-1].pos, target, position)
                    others = [players[other] for other in spec.roles if other != role]
                    end = _dependent_move(
                        players[role], late_start, target, others[0], route,
                        turn_while_moving=True,
                        speed=min(config.SPEC_MAUL_LATE_SUPPORT_SPEED_MPS, _player_max_speed(role)),
                        avoid=tuple(others[1:]), smooth_turn=continuing_move,
                        acceleration=config.PLAYER_ACCELERATION_MPS2, motion_profile=True,
                        slow_to_clear=continuing_move,
                    )
                    end = _turn(players[role], end, target.facing_deg)
                    support_end = max(support_end, end)
                    events.append({"type": "late_maul_support", "time": end, "role": role})
            time = max(time, support_end)
            continue

        raise ValueError("Unsupported phase combination in call timeline")

    time = max(time, *(frames[-1].t for frames in players.values()))
    if defence == "hinge":
        _schedule_hinge_defence(spec, players, events, holder_changes, formation_ready, time)
    elif defence == "spread":
        _schedule_spread_defence(spec, players, events, attacking_pods, time)
    return {
        "duration": time,
        "players": players,
        "ball": ball,
        "ball_holder_changes": holder_changes,
        "speech": speech,
        "roster": roster,
        "events": sorted(events, key=lambda event: event["time"]),
        "banner_highlights": _banner_highlights(spec, events, last_release, staging_moves),
        "end_on_ball_exit_after": end_on_ball_exit_after,
        "hold_final_frame": hold_final_frame,
        "fit_players_at_end": spec.fit_players_at_end if spec.fit_players_at_end is not None else spec.play == "flyby",
    }
