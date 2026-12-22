# Writing attacking calls in YAML

[Home](../README.md) | [YAML reference](yaml-reference.md) | [Rendering](rendering.md)

## Two different kinds of YAML

* A file in [call_specs/](../call_specs/) describes **one attacking
  formation/call/play combination**, including the actual movement sequence.
* [Batch metadata](rendering.md#editing-the-metadata) lists identifiers to
  render. It selects existing call specs; it contains no choreography.

Defence is [configured separately](defence.md). Do not add defensive roles,
actions or a `defence` field to an attacking call.

## Start from the nearest existing call

1. Find an example in the [supported-call list](calls.md).
2. Copy it into `call_specs/`, or edit it in place.
3. Keep the role names consistent across every action.
4. Change the **sequence**, not just the label, to change movement.
5. Render that file and inspect the result.
6. Add its formation/call/play identifiers to [animations.yaml](../animations.yaml)
   if it should be included in your batch.

For example, `call: "12"` labels the call. It does **not** automatically
interpret "front dummy, then middle lift"; the phases below implement that.
Likewise, changing `play: cold` to `hot` is not enough: the follow-up actions
must be changed to an actual Hot sequence.

## Walkthrough: 5-man Squeeze 12 Cold

This is the structure of
[5man-squeeze-12-cold.yaml](../call_specs/5man-squeeze-12-cold.yaml):

```yaml
formation: 5-man-squeeze
call: "12"
play: cold
trigger: J2
huddle_call: 5-man Squeeze 12 Cold

roles: [hooker, L1, J1, J2, J3, L2, R]

sequence:
  - parallel:
      - {action: move, actor: J1, to: "1.jumper", turn_while_moving: true}
      - {action: move, actor: J2, to: "1.back_lifter", after_movement: J1}
      - {action: move, actor: J3, to: "2.jumper", after_movement: J2, speed: 0.4}
      - {action: move, actor: L2, to: "2.back_lifter", after_movement: J3}

  - parallel:
      - {action: dummy_jump, jumper: J1, lifter: J2, target: "1", overlap_next: true}

  - parallel:
      - {action: move, actor: L1, to: "2.front_lifter", speed: 1.3}
      - {action: move, actor: J1, to: five_m_bailout, via: arrival, after_movement: L1}
      - {action: move, actor: J2, to: five_m_bailout_back, via: arrival, after_movement: L1, avoid: [J1]}

  - parallel:
      - {action: lift_and_jump, jumper: J3, lifters: [L1, L2], target: "2"}
      - {action: throw, from: hooker, to: J3, arrive_at: jump_peak, after_players: [J1, J2]}

  - parallel:
      - action: cold_maul
        carrier: J3
        receiver: J2
        rear: hooker
        support_start: throw_release
        preserve_order: true
        support_routes: {hooker: attack_side, J1: direct}
```

### Read it as five phases

| Phase | Intent |
| --- | --- |
| 1. Stage | J1 takes the front jumper position; J2 follows as lifter. J3 and L2 prepare the middle pod |
| 2. Dummy | J1/J2 make the front dummy; `overlap_next` allows the next phase to proceed without waiting for its full finish |
| 3. Rearrange | L1 joins the middle pod; J1/J2 return towards 5 m after L1 starts, maintaining clearance |
| 4. Catch | L1/L2 lift J3; the hooker times arrival for the jump peak, waiting for J1/J2 to be ready |
| 5. Maul | J2 receives the ball; the hooker joins behind. Support starts on release and preserves back-wall order |

Each `parallel` list contains concurrent **intended** actions. Dependencies,
acceleration, clearance and ball timing determine the actual starts and
finishes; parallel does not mean everyone moves instantly together.

### What the role names mean

| Role | Meaning |
| --- | --- |
| `hooker` | Thrower; can later join the maul or running pod |
| `L1`, `L2` | Front-row lifters |
| `J1`, `J2`, `J3` | Loose-forward jumpers, who can also lift or receive |
| `R` | Forward receiver / +1 |
| `F` | Additional forward in supplied 7-man calls |
| `"9"` | Scrum-half in calls that use one; quote this numeric YAML role |

The roles list must include every actor and referenced participant. A role
cannot perform two separate actions in one phase; a throw may target the
jumper/catcher acting in that same phase.

## Making a focused edit

To alter an approach, change its target, route, requested speed or dependency.
For example, this existing move explicitly slows L1's staging:

```yaml
- {action: move, actor: L1, to: "2.front_lifter", speed: 1.3}
```

A larger valid speed requests a quicker approach, but does not bypass
acceleration, role caps or clearance. It can change which players are ready
for a throw, so inspect the **whole animation**, not just that player.

Prefer named geometry such as `"2.jumper"` and `five_m_bailout` over pitch
coordinates. The [reference](yaml-reference.md#targets-and-routes) explains
targets, routes and timing fields.

Render after editing:

```bash
python build.py call_specs/5man-squeeze-12-cold.yaml --out output/edited-squeeze-12.gif
```

If it belongs in a batch, check its selection before generating the full set:

```bash
python build.py animations.yaml --batch --list
```

## Openings and Bang

* `trigger: J2` lets J2 walk in before the phases.
* `huddle_call` gathers the forwards for the call before assembly.
* **5-man Split 2 and Squeeze 1 must use `shorthand: true`, with no
  `huddle_call`.** Only those two calls have shorthand defaults; 7-man
  Squeeze 1 still uses its huddle.
* Without a trigger/opening, the timeline starts with the line formed.
* `trigger_walk_fraction` can begin the phases partway through the walk;
  the interrupted player brakes before changing direction.

Bang is a **rendering override**, not another `play` value or a defence.
All supplied calls support it. J2 calls during the walk-in and the hooker
releases on J2's arrival. Split lifts J1 at the front; Squeeze lifts J2 in the
middle. Formation/play-specific follow-ups live in [bang_specs/](../bang_specs/).

For a custom Bang-compatible call, keep the supported formation/play,
J2 trigger and standard role set. Use the override rather than duplicating
Bang sequences in every attacking call:

```bash
python build.py call_specs/5man-squeeze-12-cold.yaml --bang --out output/edited-bang.gif
```

## Before sharing a new pattern

Validate it with the CLI, inspect Normal and Bang where applicable, and check
the role-speed, acceleration and clearance tests described in
[development](development.md#testing). New labels within existing geometry can
use YAML; new formations/actions require general engine support, not a
one-off exception for the call name.
