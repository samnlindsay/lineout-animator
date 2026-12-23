# Attacking-call YAML reference

[Home](../README.md) | [Worked example](writing-calls.md) | [Parameters](parameters.md)

Use spaces for indentation. Quote numeric labels and the role `"9"`.
Unknown fields/actions, undeclared roles and incompatible participants are
rejected. The authoritative parser is [call_spec.py](../src/call_spec.py);
geometry is resolved by [formations.py](../src/formations.py).

## Top-level fields

| Field | Meaning |
| --- | --- |
| `formation` | Required; supplied engine formations are `5-man-split`, `5-man-squeeze`, `7-man-squeeze` |
| `call` | Quoted label; required except when shorthand supplies its default |
| `play` | Required: `cold`, `hot`, `flyby` |
| `roles` | Required non-empty list of distinct role strings |
| `sequence` | Required non-empty list of phases, each with a non-empty `parallel` action list |
| `trigger` | Role walking into formation before the sequence |
| `huddle_call` | Huddle speech; requires a trigger and cannot accompany shorthand |
| `shorthand` | Default `false`; only 5-man Split 2 / Squeeze 1 support it and must use it |
| `receiver_join` | `auto` (default) or `manual`; manual requires `"9"`, an opening and an explicit move for 9 |
| `formation_offsets` | Role -> initial X offset in metres; positive is away from touch |
| `formation_facings` | Role -> initial user-facing angle: 0 towards defence, 90 away from touch, -90 towards hooker |
| `trigger_walk_fraction` | Default `1`; fraction in `(0, 1]` of the walk before the sequence; a partial walk requires a trigger |
| `walk_in` | Advanced walk cue/preparation structure; requires a trigger and a complete walk |
| `fit_players_at_end` | Optional boolean; Flyby normally expands the frame to fit the finish; `false` retains standard framing |

A phase may also have `cue: {speaker: J2, text: "..."}`. Speech does not add
a second movement action for that player.

`walk_in` contains `cue: {speaker, text}`, `cue_fraction` strictly between
0 and 1, `target`, `speed` and `prepare: {role: named_target}`. It moves the
trigger to the target while other roles prepare after the cue. Do not include
the trigger in `prepare`. This structure supports the supplied Bang templates;
preparations must fit before arrival.

## Actions

All named participants must exist in `roles`. Targets for a lift/catch/dummy
are quoted tokens, e.g. `target: "2"`, not `"2.jumper"`.

| Action | Required fields besides `action` | Optional fields |
| --- | --- | --- |
| `move` | `actor`, `to` | See below |
| `lift_and_jump` | `jumper`, `lifters: [role, role]`, `target` | None |
| `ground_catch` | `catcher`, `binders: [role, role]`, `target` | None |
| `dummy_jump` | `jumper`, `lifter`, `target` | `overlap_next` |
| `grounded_feint` | `jumper`, `supporter`, `target` | `overlap_next` |
| `throw` | `from`, `to`, `arrive_at` | See below |
| `cold_maul` | `carrier`, `receiver` | See below |
| `hot_pass` | `carrier`, `receiver`, `followers`, `hooker` | None |
| `flyby_pod` | `receiver`, `lead`, `link` | `finish`, `cleaner`, `pull`, `lead_start`, `link_approach` |

Lifts and ground catches need two distinct supporters, neither the jumper
nor catcher. A dummy uses one lifter and a reduced jump; a grounded feint
uses no lift. The latter is not needed for the supplied Split 20/21 patterns,
which simply stage their prospective pod.

### Move fields

| Field | Effect / restriction |
| --- | --- |
| `via` | Named route; omitted means direct |
| `after_movement` | Follow another mover's start in the **same phase**; entry can be staggered for clearance |
| `start_delay` | Additional non-negative finite delay in seconds; default `0` |
| `avoid` | Additional movers in that phase to clear; requires `after_movement` and excludes that role and the actor |
| `speed` | Positive requested ceiling; at defaults at most 3 m/s, or 4 m/s for `"9"` |
| `turn_while_moving` | Default `false`; turn during departure rather than before it |
| `smooth_turn` | Default `false`; gradual initial turn, especially on curved routes; requires `turn_while_moving` |
| `backwards` | Default `false`; direct backward movement facing away from travel; no `via` or `constant_speed` |
| `constant_speed` | Compatibility field; still obeys acceleration and braking |
| `overlap_next` | Default `false`; let an approach continue into later phases and redirect at a handoff |
| `dummy_jump` | Default `false`; add an unassisted dummy hop during `via: sidestep` or `via: dummy_exit` |

`speed` validation uses `PLAYER_MAX_SPEED_MPS` (or
`SPEC_HOT_RECEIVER_SPEED_MPS` for 9), not the higher role caps. A valid request
can still be slowed by role, backward, acceleration, timing or clearance limits.

For a dummy/feint, `overlap_next: true` also lets it start when its own players
are staged, without waiting for unrelated movements to finish.

A staged dummy with `via: sidestep` starts at the token's jumper position in
the lineout. The hop starts immediately with the sideways exit, and the
jumper keeps the same facing throughout the entire exit. Squeeze 11 uses
this after J1's separate approach to the front, allowing J2 to follow into
the vacated position. There is no extra stationary turn or separate hop
before sidestepping.

Alternatively, `via: dummy_exit` combines the frontward approach and exit
in one curve, with a hop towards the end; it is not used by Squeeze 11.
Its `dummy_jump_start`, `dummy_jump_peak` and `dummy_jump_end` events describe
the hop in either case; Spread treats it as the first dummy threat. A following mover is
checked against the overlapping departure. This is separate from the
two-player `dummy_jump` action, which requires a staged lifter.

### Throw fields

| Field | Effect |
| --- | --- |
| `arrive_at` | `jump_peak` or `ground_catch`; matching lift/catch must be in the same phase and target `to` |
| `after_players` | Wait until named non-throwing, non-catching players are ready |
| `after_staging` | Default `false`; wait for the entire preceding movement phase |
| `speed` | Optional flight speed between configured ball minimum and maximum (default bounds 5-10 m/s) |
| `on_trigger_arrival` | Default `false`; release exactly at the advanced `walk_in` arrival |

`on_trigger_arrival` requires `jump_peak` and `walk_in`, and cannot accompany
`speed`, `after_players` or `after_staging`. Ordinary `jump_peak` timing can
release before the jump begins; Bang's arrival-timed lift does not start
before release.

### Cold maul fields

Allowed in `cold` and `flyby` plays. The carrier, receiver and optional rear
must be distinct.

| Field | Effect / default |
| --- | --- |
| `rear` | Player behind the receiver, taking the ball after the rip |
| `support_start` | `after_catch` (default), `after_rip`, `throw_release`, `ball_passes` or `movement` |
| `support_routes` | Role -> named route; `direct` avoids an initial step away |
| `support` | Explicit distinct extra supporters; `[]` means none; omit for automatic support |
| `preserve_order` | Default `false`; preserve back-wall starting order; cannot accompany explicit `support` |
| `support_order` | `position` (default), or `listed` with explicit `support` |
| `support_targets` | Role -> named position instead of the normal maul position |
| `support_turn_while_moving` | Default `false`; turn during support approaches |
| `receiver_start_with` | Start receiver with another player's movement in the preceding move phase |
| `support_speed` | Optional common requested support ceiling |
| `support_speeds` | Role -> individual requested support ceiling |
| `rear_speed` | Optional rear approach ceiling; hooker may request up to `SPEC_HOOKER_MAUL_SPEED_MPS` |
| `rear_after_support` | Default `false`; rear arrives after support and rip; requires `rear` |
| `late_support` | Additional role -> `rear_right` or `behind_rear`; requires a rear, distinct roles/positions; cannot accompany `rear_after_support` |

Support speeds are positive and at most `PLAYER_MAX_SPEED_MPS`; a non-hooker
rear uses that same validation limit. Explicit supporters exclude carrier,
receiver and rear. With explicit support, target/speed maps must name those
supporters.
In Flyby, the throwing hooker may be named explicitly in `support` when not
part of the running pod; this does not transfer the ball to him.

`ball_passes` starts each support approach as the throw passes its X position.
`movement` begins coordinated back-wall staging during the preceding move
phase, keeping players on the attacking side before release. It preserves
their X order and requires the receiver in the middle. Release-time support
can redirect an overlapping receiver approach; the rip waits for arrival.

### Hot and Flyby follow-ups

`hot_pass` requires `play: hot`. The carrier is the catching jumper; the
receiver is the scrum-half. `followers: []` gives an unaccompanied run.
All participants must be distinct. The receiver takes the off-top pass,
runs a wide arc and passes off-screen; followers and hooker have shared
support routes. Motion continues until the preview ends, without a final hold.

`flyby_pod` requires `play: flyby` and distinct participants. Its optional fields:

| Field | Effect / default |
| --- | --- |
| `finish` | `15m` (default), `15m-tight`, `11-14m`, `18m`, `jump-relative` |
| `lead_start` | `ball_passes` (default) or `throw_release` |
| `link_approach` | `curve` (default), or `retreat` to prepare behind the carrier before running forward |
| `cleaner` | Optional separate cleaner |
| `pull` | Optional separate pull runner; otherwise the ripper follows |

Usually a `cold_maul` first supplies the ripper, who passes to the lead.
Every attacker outside the running pod must join the decoy maul: the lifting
pod already forms its core, and the remaining players need explicit `support`
assignments and, where needed, preparation moves. The ripper follows the pod
unless `pull` names a separate runner, in which case the ripper rejoins the
maul. Use distinct `support_targets`, including the outer back-wall positions
for additional players, rather than placing a third supporter on the receiver.
An inside link starts from the throw; an outside link coordinates its approach
with the lead. With a separate pull, the ripper returns to the maul. Finish
positions and formation-specific lanes are controlled by
[global parameters](parameters.md#flyby).

`finish: jump-relative` places the lead's finish
`SPEC_FLYBY_CARRY_FROM_JUMP_M` beyond the actual jumper, rather than at a fixed
touchline X. All Bang Flyby templates use it. At the default 5.8 m carry,
Split's front jump at 6.1 m finishes at 11.9 m; a middle jump at 10 m finishes
at 15.8 m. The formation-specific relative-finish profile retains the intended
running-lane shape.

`link_approach: retreat` clears the row on release, brakes any previous
overlapping approach, and retreats deeper into a preparation lane. Where
space allows, it also moves infield; for a shorter front carry it stays within
reach of the finishing pod instead of running away. The link faces forward
before joining the carrier, and does not start the forward run before the
catch. Preparation is checked against the other players' clearance. The
`flyby_link_prepared` event records when the link is ready. At the finish the
link is slightly behind the carrier to leave room for a backward pass.

## Targets and routes

X is metres from touch; Y is depth along it. The attack row is Y=-0.7 by
default. Named targets preserve geometry when global spacing changes.

| Target | Meaning |
| --- | --- |
| `TOKEN.jumper` | Jumper at the token's X |
| `TOKEN.front_lifter`, `TOKEN.back_lifter` | Pre-lift positions in front/behind |
| `TOKEN.back_lift` | Closer back-lifter position used at lift |
| `TOKEN.trailing_lifter` | Behind the staged back lifter |
| `TOKEN.receiver` | Behind the jumper, at Hot receiver depth |
| `TOKEN.maul_left`, `TOKEN.maul_right` | Back-wall maul support positions |
| `TOKEN.maul_outer_left`, `TOKEN.maul_outer_right` | One further support spacing outside the left/right back wall, keeping the Flyby lane behind the maul clear |
| `five_m_bailout`, `five_m_bailout_back` | At 5 m / immediately infield of it |
| `front_bailout` | Formation's front jumper position |
| `hot_receiver` | Formation's automatic scrum-half position |

Default token X values in metres:

| Token | `"0"` | `"1"` | `"1-"` | `"2+"` | `"2"` | `"2-"` | `"3+"` | `"3"` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| X | 5.25 | 6.1 | 7 | 8.75 | 10 | 11.25 | 12.5 | 14 |

**Exception:** 7-man Squeeze target `"1"` uses 7 m. Having a token in
configuration does not mean every call/play combination using it is supported.

| Route (`via` or a support route) | Meaning |
| --- | --- |
| `direct` | Straight to target; default |
| `arrival` | Curved approach matching arrival direction |
| `direct_arrival` | Arrival curve aligned with the direct departure heading |
| `attack_side` | Curve behind the attacking row |
| `attack_side_wide` | Wider attacking-side lane |
| `line_bypass` | Approach from behind the row |
| `sidestep` | First change depth, then move to target |
| `dummy_exit` | Curve frontwards and out of the row to an attacking-side target |
| `line_exit` | Starts frontward at 45 degrees, then curves towards a line parallel to the row; requires a compatible target at exit depth. With `overlap_next`, carries velocity into the receiver approach without stopping |
| `maul_wrap` | Wrap around the back of the maul |
| `maul_wrap_wide` | Twice the usual wrap depth to clear an adjacent outer maul supporter |

Unsupported geometry fails explicitly. These are supported routes with
tailored clearance checks, not a general collision-avoidance language.
