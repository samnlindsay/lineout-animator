# Supported attacking calls

[Home](../README.md) | [Writing YAML](writing-calls.md) | [Batch rendering](rendering.md#all-supplied-calls-and-variants)

Each linked YAML is a complete attack, not merely a label. The supplied
[animations.yaml](../animations.yaml) selects every distinct combination below.
All support **Normal and Bang**; defensive setups are selected
[independently](defence.md).
The batch renders Bang only for the shorthand calls and once per play for
7-man Squeeze, avoiding repeated formation-specific overrides.

In every Flyby, attackers outside the carrying/support pod join the decoy
maul. This includes L2 in normal and Bang Squeeze Flyby, the unused L1 in
Split/Squeeze 3, and additional seven-man forwards and scrum-half. Their
back-wall positions and approach lanes keep the running pod unobstructed.

## 5-man Split

| Call | Available specifications | Pattern |
| --- | --- | --- |
| 2 (shorthand "Split") | [Cold](../call_specs/5man-split-2-cold.yaml), [Hot](../call_specs/5man-split-2-hot.yaml), [Flyby](../call_specs/5man-split-2-flyby.yaml) | No-huddle opening and middle catch |
| 3 | [Hot](../call_specs/5man-split-3-hot.yaml), [Flyby](../call_specs/5man-split-3-flyby.yaml) | J2 moves behind J1 towards the back pod; J1 offers the front bailout |
| 20 | [Cold](../call_specs/5man-split-20-cold.yaml) | J1/J3 stage a pod without a dummy; J2 takes a front ground catch |
| 21 | [Cold](../call_specs/5man-split-21-cold.yaml) | Same staging idea, with L1/R lifting J2 at the front |

Split 20/21 move L2 out as receiver and insert R behind J2. L2 curves out
of the row and continues towards the front maul without stopping at an exit
waypoint or braking to rest when the ball is released. Support and hooker
start on release; J3 uses the wrap lane to pass J1 without crossing the
receiver. There is no additional grounded feint before mauling.

In Split 2, J1 leaves the row immediately and turns smoothly while moving
into the front-lifter approach; there is no stationary departure turn.

Split Bang Flyby has J3 approach the front maul as a decoy while L2 retreats
to support the hooker. The carrier's finish is relative to the front jump,
not fixed beyond the 15 m line.

[5man-split-cold-shorthand.yaml](../call_specs/5man-split-cold-shorthand.yaml)
is an equivalent alias of Split 2 Cold, not an additional batch call.

## 5-man Squeeze

| Call | Available specifications | Pattern |
| --- | --- | --- |
| 1 (shorthand "Squeeze") | [Cold](../call_specs/5man-squeeze-cold-shorthand.yaml), [Hot](../call_specs/5man-squeeze-1-hot.yaml) | No-huddle front jump; Hot has an unaccompanied scrum-half |
| 2+ | [Cold](../call_specs/5man-squeeze-2plus-cold.yaml), [Hot](../call_specs/5man-squeeze-2plus-hot.yaml), [Flyby](../call_specs/5man-squeeze-2plus-flyby.yaml) | L1 is the front bailout; in Flyby L1 leads and hooker links |
| 3 | [Hot](../call_specs/5man-squeeze-3-hot.yaml), [Flyby](../call_specs/5man-squeeze-3-flyby.yaml) | J2 turns out of the gap, passes behind J1; J1/L2 lift J3 at the back |
| 11 | [Cold](../call_specs/5man-squeeze-11-cold.yaml) | J1 hops sideways out of the row in one movement; J2 follows into the front lift |
| 12 | [Cold](../call_specs/5man-squeeze-12-cold.yaml), [Hot](../call_specs/5man-squeeze-12-hot.yaml), [Flyby](../call_specs/5man-squeeze-12-flyby.yaml) | Front dummy, 5 m bailout, then middle lift |

Squeeze 12 Cold is the [worked YAML example](writing-calls.md#walkthrough-5-man-squeeze-12-cold).
In its Hot version, 9 takes the off-top pass; in Flyby, J2 rips to J1 and the
hooker links.

## 7-man Squeeze

| Call | Available specifications |
| --- | --- |
| 1 | [Cold](../call_specs/7man-squeeze-1-cold.yaml) |
| 2+ | [Cold](../call_specs/7man-squeeze-2plus-cold.yaml), [Flyby](../call_specs/7man-squeeze-2plus-flyby.yaml) |
| 11 | [Cold](../call_specs/7man-squeeze-11-cold.yaml), [Flyby](../call_specs/7man-squeeze-11-flyby.yaml) |
| 12 | [Cold](../call_specs/7man-squeeze-12-cold.yaml), [Flyby](../call_specs/7man-squeeze-12-flyby.yaml) |

These retain huddle openings, including call 1. The scrum-half assembles at
the front and faces the hooker. The additional forward and scrum-half can
join as late maul support. Squeeze 11 Flyby uses the shorter `11-14m` finish.
In Squeeze 11, J1 first reaches the front jumping position in the row, then
starts the dummy hop together with a sideways exit, without turning during
the hop or sidestep. J2 follows into the vacated position. In Flyby, the unlabelled rear
forward retreats deeper and infield, faces forward and then joins the hooker's
run slightly behind him, rather than looping towards his path.

Seven-man Hot, other formation sizes and unlisted play combinations are not
implemented end-to-end. Configuration's extra slot layouts are not a support
matrix.
