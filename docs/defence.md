# Defensive setups

[Home](../README.md) | [Rendering](rendering.md) | [Global parameters](parameters.md)

## Independent of attacking calls

Attacking YAML contains only attacking roles and movement. Choose the
opposition separately:

```bash
python build.py call_specs/5man-squeeze-12-cold.yaml --defence spread
```

For a batch, use the metadata's **top-level** list:

```yaml
defences: [hinge, spread]
```

Every selected attack and Normal/Bang variant is rendered with each listed
setup. No attack file needs editing or duplicating. The defence responds to
observed attacking movement/lifts, rather than being instructed by the call
label or changing the attacking choreography.

## Presets

| Setup | Opening | One-shot decision |
| --- | --- | --- |
| `hinge` (default) | Biased towards front for Split, middle for Squeeze | Trigger's first observed post-walk movement |
| `spread` | Original evenly spaced line, middle players facing the attack | First attacking lifting pod, including a dummy |
| `stationary` | Original Spread line | No reaction |

### Hinge

The hinge faces its preferred jumper and steps closer during walk-in.
Defensive jumpers face the hooker. After walk-in, movement towards touch
selects the front; movement away selects the middle. If the trigger jumps
instead, the nearest defensive jumper is selected.

For a partial walk, observation starts when the trigger changes direction,
not during residual walk-in braking. The decision is made once; the defence
does not switch to the final throw target. Lifting starts no earlier than
the throw and can be too late to compete.

### Spread

All three inside defenders in the 5-man setup, or five in the 7-man setup,
initially face the attack. The first observed lift commits them to that pod,
even if it is a dummy. They do not react again to a later lift.
The staged dummy hop combined with Squeeze 11's sideways exit is also treated
as a dummy threat.

The defensive lift starts at least **0.2 seconds after the observed attack
lift**, using the real attacking rise duration. It therefore cannot reach
catch height first. Movement into the pod and reaction time can delay it
further. Grounded feints and ground catches do not trigger Spread.

### Extra defensive players

The unlabelled defensive hooker and scrum-half remain stationary in every
setup, 2 m behind the defensive row: hooker in the middle of the 5 m channel,
scrum-half near the 15 m line.

## Defensive tuning

Edit [src/config.py](../src/config.py), then rebuild. These settings affect
defence globally, not individual attacking specs:

| Parameter | Default | Meaning |
| --- | --- | --- |
| `DEFENCE_LINE_OFFSET_Y` | 1.4 m | Separation from attack row; `DEFENCE_LINE_Y` is derived |
| `SPEC_DEFENCE_REACTION_DELAY_S` | 0.25 s | Response delay after observation |
| `SPEC_SPREAD_LIFT_DELAY_S` | 0.2 s | Minimum Spread lift lag; enforced lower bound is 0.2 s |
| `SPEC_DEFENCE_OBSERVATION_DISTANCE_M` | 0.05 m | Movement needed to identify departure |
| `SPEC_DEFENCE_OBSERVATION_SCALE` | 0.03 | Scale change threshold for lift observation |
| `SPEC_DEFENCE_OBSERVATION_STEP_S` | 0.01 s | Observation sampling interval |
| `SPEC_HINGE_PREPARE_DISTANCE_M` | 0.4 m | Walk-in preparation step towards the preferred jumper |
| `SPEC_HINGE_PREPARE_DURATION_S` | 0.5 s | Requested duration of that preparation |
| `SPEC_DEFENCE_BACK_DEPTH_M` | 2 m | Extra defensive players' depth behind their row; positive |
| `SPEC_DEFENCE_NINE_INSET_M` | 0.5 m | Scrum-half's inset from 15 m |

Defenders also obey the shared [motion limits](parameters.md#player-motion).
These presets are deliberately one-shot, not an adaptive defensive AI or a
general contest/collision simulation.
