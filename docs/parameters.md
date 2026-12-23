# Global parameters

[Home](../README.md) | [YAML reference](yaml-reference.md) | [Defensive tuning](defence.md#defensive-tuning)

Jump to [motion](#player-motion), [ball/jumps](#ball-jumps-and-rip),
[opening](#formation-and-opening), [maul/clearance](#clearance-and-maul),
[Hot](#hot), [Flyby](#flyby), or [appearance](#rendering-and-appearance).

## How to tune

Edit [src/config.py](../src/config.py), save, then rerun the build command.
There is no separate configuration YAML or CLI override for these constants.
They apply globally; a call's optional speed/route fields provide local choices
within the engine's constraints.

Names ending `_M` / positions use **metres**, `_S` seconds, `_MPS` m/s,
`_MPS2` m/s squared, `_PX` pixels, `_DEG` degrees. Fractions/scales are
dimensionless. Preserve expressions for derived values such as
`DEFENCE_LINE_Y`, `HUDDLE_POS`, `RECEIVER_FORMATION_POS` and `PREVIEW_FPS`.

Start with one change and rebuild a representative call. Physical changes
can alter coordination or make a sequence infeasible; do not relax clearance
or acceleration tests merely to make a preview pass.

### Common adjustments

| Goal | Start with |
| --- | --- |
| Faster/slower roles | Role caps and `PLAYER_ACCELERATION_MPS2` |
| Hooker joins maul sooner | `SPEC_HOOKER_MAUL_SPEED_MPS` (still capped at front-row maximum) |
| Quicker opening | Assembly speeds and opening pauses |
| More visible lifted catch | `SPEC_COLD_FLYBY_JUMP_HOLD_S` |
| Wider running lanes / different finish | `SPEC_HOT_*`, `SPEC_FLYBY_*` geometry |
| Change defensive reactions | [Defensive tuning](defence.md#defensive-tuning) |
| Smaller file / larger icons / different framing | `PREVIEW_*` settings |

## Player motion

| Parameter | Default | Effect |
| --- | --- | --- |
| `PLAYER_MAX_SPEED_MPS` | 3 | Default/requested move ceiling and most YAML speed-validation limits; **not** the hard role cap |
| `FRONT_ROW_MAX_SPEED_MPS` | 4 | Hard maximum for L1/L2/hooker |
| `LOOSE_FORWARD_MAX_SPEED_MPS` | 5 | Hard maximum for J1/J2/J3/R/F |
| `SCRUM_HALF_MAX_SPEED_MPS` | 6 | Hard maximum for 9 |
| `PLAYER_ACCELERATION_MPS2` | 4 | Acceleration and braking limit |
| `PLAYER_BACKWARDS_SPEED_FRACTION` | 0.6 | Backward cap as a fraction of the role's forward cap |
| `TURN_STEP_DEFAULT_DURATION_S` | 0.35 | Default stationary turn duration |
| `SPEC_MOVING_TURN_DURATION_S` | 0.4 | Moving turn duration |

Requested speed is a ceiling, not an instantaneous velocity. Curved lanes
also spend acceleration on changing direction; interrupted approaches brake
before redirecting. Overlapping runners retain continuous motion through
handoffs where possible. Higher role caps alone will not speed a move whose
requested ceiling or clearance constraint is lower.

## Ball, jumps and rip

| Parameter | Default | Effect |
| --- | --- | --- |
| `BALL_MIN_SPEED_MPS`, `BALL_MAX_SPEED_MPS` | 5, 10 | Allowed throw-speed range |
| `SPEC_THROW_SPEED_MPS` | 6 | Nominal throw flight speed |
| `SPEC_JUMP_RISE_S`, `SPEC_JUMP_DESCENT_S` | 1, 0.8 | Real lift rise/descent |
| `SPEC_COLD_FLYBY_JUMP_HOLD_S` | 0.35 | Full-height catch hold for lifted Cold/Flyby, including Bang |
| `JUMP_SCALE`, `DUMMY_JUMP_SCALE` | 1.5, 1.25 | Visual scale at real/dummy lift |
| `DUMMY_JUMP_RISE_S`, `DUMMY_JUMP_FALL_S` | 0.3, 0.3 | Dummy lift timing |
| `SPEC_MOVING_DUMMY_PEAK_FRACTION` | 0.75 | Fraction of the continuous dummy approach at which the hop reaches its peak |
| `DUMMY_JUMP_OFFSET_Y` | -1 | Dummy pod displacement from the row |
| `SPEC_GROUNDED_FEINT_STEP_M`, `SPEC_GROUNDED_FEINT_DURATION_S` | 0.12, 0.25 | Maximum requested grounded step and duration; acceleration makes the actual short step smaller |
| `SPEC_SHOULDER_TRANSFER_S` | 0.75 | Across-shoulder transfer during descent |
| `BALL_PRESENT_DURATION_S` | 1 | Ball presentation / rip timing |
| `SPEC_BALL_THROW_OFFSET_M`, `SPEC_BALL_PRESENT_OFFSET_M` | 0.45, 0.45 | Ball's offset from player centres |
| `SPEC_BALL_PICKUP_X`, `SPEC_BALL_PICKUP_Y_OFFSET` | -0.65, 0.2 | Waiting ball position |
| `SPEC_BALL_PICKUP_FACING_DEG` | 30 | Waiting ball tilt |

During the Cold/Flyby hold the ball remains at the catching shoulder; descent
and transfer then begin together. Hot, dummies and ground catches have no
added hold. Throw timing and coordinated arrival can stretch player movement.

## Formation and opening

| Parameter / map | Default | Effect |
| --- | --- | --- |
| `ATTACK_LINE_Y` | -0.7 | Attacking row depth |
| `HOOKER_THROW_POS` | `(0, 0)` | Throw anchor; leave derived from touchline |
| `CALL_TOKEN_X` | See [token table](yaml-reference.md#targets-and-routes) | Jump target X positions |
| `SPEC_POD_PRE_JUMP_HALF_SPACING`, `SPEC_POD_LIFT_HALF_SPACING` | 0.85, 0.68 | Jumper-to-lifter distance before/during lift |
| `SPEC_7MAN_SQUEEZE_FRONT_X`, `SPEC_7MAN_SQUEEZE_BACK_X` | 6.15, 14 | Seven-man formation anchors |
| `SPEC_7MAN_FRONT_JUMP_X` | 7 | Seven-man target 1 |
| `SPEC_FORMATION_PAUSE_S` | 1 | Pause with the formation assembled |
| `SPEC_TRIGGER_START_X` | Split 8; Squeeze 10 | Trigger's walk-in start by formation |
| `SPEC_TRIGGER_WALK_DELAY_S` | 0.5 | Preparation before trigger walks |
| `SPEC_TRIGGER_WALK_ALIGN_FRACTION` | 0.25 | Fraction used to align during walk-in |
| `SPEC_TRIGGER_WALK_TURN_FRACTION` | 0.7 | Start of final walk-in turn |
| `SPEC_TRIGGER_WALK_TANGENT_M` | 0.4 | Curved walk-in tangent length |
| `SPEC_JUMPER_STANDBY_CENTER_X`, `SPEC_JUMPER_STANDBY_SPACING_M` | 10, 2.5 | Scattered standby jumper positions |
| `CALLER_STANDBY_OFFSET_Y` | -1 | Standby depth relative to row |
| `SPEC_JUMPER_STANDBY_FACING_DEG` | 120 | **Internal maths angle**, equivalent to 30 degrees left of defence |
| `SPEC_HUDDLE_CALL_DELAY_S` | 0.5 | Pause before huddle speech |
| `SPEC_HUDDLE_CALL_BUBBLE_S`, `SPEC_CALL_BUBBLE_S` | 2, 2 | Speech visibility |
| `SPEC_HUDDLE_GATHER_SPEED_MPS` | 3 | Requested gather speed |
| `SPEC_HOOKER_ASSEMBLY_SPEED_MPS`, `SPEC_JUMPER_ASSEMBLY_SPEED_MPS` | 3, 2 | Requested assembly speeds |
| `SPEC_SPLIT_RECEIVER_ASSEMBLY_SPEED_MPS` | 2 | Forward receiver assembly |
| `SPEC_SPLIT_RECEIVER_WALK_IN_SPEED_MPS`, `SPEC_SPLIT_RECEIVER_FORMATION_X` | 1.6, 7.5 | Split receiver's walk-in |
| `SPEC_7MAN_NINE_ASSEMBLY_SPEED_MPS`, `SPEC_7MAN_NINE_ARRIVAL_TURN_S` | 4.5, 0.8 | Seven-man scrum-half assembly |
| `SPEC_LINE_EXIT_DEPTH_M` | 2 | Depth of a supported `line_exit` route |

Fine opening geometry uses `HUDDLE_CENTER_OFFSET`,
`RECEIVER_FORMATION_OFFSET`, `SPEC_HUDDLE_ANGLES_DEG`,
`SPEC_7MAN_HUDDLE_ANGLES_DEG`, `SPEC_SCATTER_OFFSETS` and
`SPEC_7MAN_NINE_ASSEMBLY_CONTROL_OFFSETS`. These are metres/angle maps in
configuration; preserve their relationships rather than replacing derived
positions.

`SLOT_FACING_DEG` stores **internal** angles: 0 is +X, counterclockwise
positive. YAML `formation_facings` instead uses 0 towards defence and clockwise
positive; conversion is `internal = 90 - user`. Extra layouts in `LINE_SLOTS`
and slot-facing maps are not automatically supported attacking formations.

## Clearance and maul

| Parameter | Default | Effect |
| --- | --- | --- |
| `SPEC_PLAYER_CLEARANCE_M` | 0.75 | Route clearance / staging spacing |
| `SPEC_MIN_SEPARATION_M` | 0.68 | Minimum physical separation |
| `SPEC_CLEARANCE_SAMPLE_S`, `SPEC_STAGGER_STEP_S` | 0.01, 0.02 | Clearance sampling and stagger increments |
| `SPEC_CURVE_SAMPLES` | 48 | Geometry sampling for curves; not GIF frame rate |
| `ATTACK_SIDE_ROUTE_DISTANCE_M`, `WIDE_ATTACK_SIDE_ROUTE_DISTANCE_M` | 0.85, 1.5 | Attacking-side route geometry |
| `MAUL_WRAP_DEPTH_M`, `MAUL_WRAP_INFIELD_M` | 1.5, 2 | Wrap lane depth/control distance; `maul_wrap_wide` uses twice the depth |
| `MAUL_RECEIVER_DISTANCE_M` | 0.8 | Receiver behind carrier |
| `SPEC_MAUL_SUPPORT_SPACING_M`, `SPEC_MAUL_REAR_DISTANCE_M` | 0.8, 0.8 | Back-wall spacing and rear depth; outer back-wall targets use two support spacings from the jumper |
| `SPEC_HOOKER_MAUL_SPEED_MPS` | 4 | Hooker's requested maul approach speed |
| `SPEC_MAUL_LATE_SUPPORT_SPEED_MPS` | 4.5 | Late supporters' requested speed, clamped by role |
| `SPEC_MAUL_RECEIVER_LINE_SPEED_MPS` | 2 | Pre-throw receiver speed ceiling along the row |
| `SPEC_MAUL_RECEIVER_APPROACH_DEPTH_M`, `SPEC_MAUL_RECEIVER_START_TANGENT_M` | 1.5, 0.5 | Receiver approach geometry |
| `SPEC_MAUL_STAGE_HORIZONTAL_DELAY_FRACTION` | 0.08 | Shared horizontal staging start |
| `SPEC_MAUL_STAGE_VERTICAL_ACCELERATION_FRACTION` | 0.9 | Vertical staging acceleration allocation |
| `SPEC_MAUL_STAGE_VERTICAL_BRAKING_FRACTION` | 0.73 | Vertical staging braking allocation |
| `SPEC_MAUL_LIFTER_TURN_DEG` | 75 | Lifter turn adjustment at maul formation |

Coordinated back-wall staging keeps starting order; players remain in the row
until release, then approach their binding positions. An infeasibly low
receiver line-speed ceiling is rejected, not silently ignored.

## Hot

| Parameter | Default | Effect |
| --- | --- | --- |
| `SPEC_HOT_RECEIVER_START_X`, `SPEC_HOT_RECEIVER_STANDBY_X` | 16, 10 | Scrum-half starting/standby X |
| `SPEC_HOT_SQUEEZE_RECEIVER_X`, `SPEC_HOT_RECEIVER_DEPTH_M` | 7, 2 | Squeeze automatic joining X and depth |
| `SPEC_HOT_RECEIVER_ASSEMBLY_SPEED_MPS`, `SPEC_HOT_RECEIVER_SPEED_MPS` | 2.2, 4 | Requested assembly/run speed; latter also bounds YAML moves for 9 |
| `SPEC_HOT_RUN_INFIELD_M`, `SPEC_HOT_RUN_FORWARD_M` | 4, 1.5 | Run-arc displacement |
| `SPEC_HOT_ARC_DEPTH_M`, `SPEC_HOT_ARC_END_FACING_DEG` | 1, 35 | Arc depth and internal finish facing |
| `SPEC_HOT_OFF_TOP_DELAY_S`, `SPEC_HOT_CARRY_S` | 0.12, 0.8 | Catch/pass coordination and carry time |
| `SPEC_HOT_FOLLOWER_SPACING_M`, `SPEC_HOT_FOLLOWER_RUN_ON_M` | 0.9, 5 | Follower lane spacing and run-on |
| `SPEC_HOT_HOOKER_TARGET_X`, `SPEC_HOT_HOOKER_SPEED_MPS` | 10, 2 | Hooker support approach |
| `SPEC_HOT_OFFSCREEN_MARGIN_M` | 5 | Final pass travel beyond the view |
| `SPEC_RUN_COORDINATION_LIMIT_S` | 12 | Maximum coordinated continuous-run duration |

Arc timing can be slowed to fit the catch, carry and pass without changing
lane geometry. Timing settings must be finite and feasible; invalid values
raise errors rather than leaving coordination unbounded.

## Flyby

| Parameter / map | Default | Effect |
| --- | --- | --- |
| `SPEC_FLYBY_LEAD_SPEED_MPS`, `SPEC_FLYBY_LEAD_RUN_SPEED_MPS` | 1.6, 3 | Requested lead approach/post-catch speeds |
| `SPEC_FLYBY_LINK_SPEED_MPS` | 4.5 | Requested link speed |
| `SPEC_FLYBY_LINK_SPEED_BY_FORMATION_MPS` | 5-man Squeeze 4.2; 7-man 4.35 | Formation-specific link overrides |
| `SPEC_FLYBY_PULL_SPEED_MPS` | 3 | Pull runner's requested speed |
| `SPEC_FLYBY_POD_SPACING_M`, `SPEC_FLYBY_POD_SPACING_TOLERANCE_M` | 2, 0.3 | Lead/link finish spacing and tolerance |
| `SPEC_FLYBY_CARRY_FROM_JUMP_M` | 5.8 | Lead's finish beyond the jumper for `finish: jump-relative`; used by Bang |
| `SPEC_FLYBY_RELATIVE_FINISH_PROFILE` | Split: `18m`; 5-man Squeeze: `15m-tight`; 7-man Squeeze: `15m` | Running-lane profile used with the relative endpoint, not a fixed finish X |
| `SPEC_FLYBY_LINK_RETREAT_DEPTH_M` | 3 | Preparation depth behind the attack row for `link_approach: retreat` |
| `SPEC_FLYBY_LINK_RETREAT_INFIELD_M` | 0.75 | Requested infield retreat step, limited by the lead's finish X |
| `SPEC_FLYBY_LINK_PASS_SETBACK_M` | 0.6 | Depth behind the lead at the retreating link's finish, leaving room for a backward pass |
| `SPEC_FLYBY_LEAD_ARC_DEPTH_M`, `SPEC_FLYBY_LINK_ARC_DEPTH_M` | 2.4, 5.45 | Main running lanes |
| `SPEC_FLYBY_OUTSIDE_LINK_APPROACH_M` | 3 | Maximum outside-link run-in distance |
| `SPEC_FLYBY_OUTSIDE_LINK_DEPARTURE_GAP_M` | 4 | Departure spacing from approaching lead |
| `SPEC_FLYBY_OUTSIDE_LINK_DEPTH_M`, `SPEC_FLYBY_OUTSIDE_LINK_FINISH_DEPTH_M` | 3, 4 | Outside-link approach/finish lanes |
| `SPEC_FLYBY_DETACH_DISTANCE_M`, `SPEC_FLYBY_DETACH_SPEED_MPS` | 0.3, 2 | Ripper's retreat |
| `SPEC_FLYBY_TURN_DURATION_S`, `SPEC_FLYBY_PASS_DISTANCE_M` | 1.1, 1 | Turn duration and backward pass distance |
| `SPEC_FLYBY_FINISH_X` | `15m`: 15.8; `15m-tight`: 16.4; `11-14m`: 12; `18m`: 18.5 | Lead's finish X |

More specialized maps in configuration tune lead arcs by formation/finish,
recessed lead/link lanes, and `SPEC_FLYBY_FINISH_ROUTE_OVERRIDES`. Cleaner and
extra-pull constants tune their separate lanes. These overrides take precedence
over the corresponding base geometry/speed.

`SPEC_FLYBY_LINK_ACCELERATION_S` and `SPEC_FLYBY_FOLLOWER_SPEED_MPS` are retained
legacy constants, **not active tuning controls** for the current timeline.

## Rendering and appearance

| Parameter / group | Default | Effect |
| --- | --- | --- |
| `FPS`, `PREVIEW_FPS` | 20 | Output frame rate; preview inherits FPS at import time |
| `PREVIEW_WIDTH_PX` | 1200 | Output width; height follows pitch/header geometry |
| `PREVIEW_MARGIN_PX`, `PREVIEW_HEADER_PX` | 32, 180 | Pitch margin and header space |
| `PREVIEW_PITCH_X_MIN`, `PREVIEW_PITCH_X_MAX` | -1, 17 | Standard horizontal framing in metres |
| `PREVIEW_PITCH_Y_MIN`, `PREVIEW_PITCH_Y_MAX` | -8, 3.5 | Standard vertical framing |
| `PREVIEW_PLAYER_RADIUS_M`, `PREVIEW_BALL_RADIUS_M` | 0.4, 0.21 | Drawn sizes, not physical clearance |
| `PREVIEW_LINE_DASH_M`, `PREVIEW_LINE_GAP_M` | 1.25, 1.25 | Reference-line dash/gap lengths |
| `PREVIEW_PLAYER_LABEL_FONT_SIZE` | 32 | Player labels |
| `PREVIEW_PLAYER_NAME_FONT_SIZE` | 22 | Fixed font size for player names up to five characters |
| `PREVIEW_END_HOLD_S` | 1 | Default ending hold; Hot omits it |
| `PITCH_COLOR` | `#4f9a3a` | Grass colour |
| `TEAM_COLORS` | Red jumpers, blue lifters, black defence | Player group colours |
| `PREVIEW_SPEECH_*` | See configuration | Bubble padding, gap and layout |
| `BANNER_*` | See configuration | Banner size, colours, fonts, sections and arrows |
| `BANNER_HIGHLIGHT_COLOR`, `BANNER_PLAY_HIGHLIGHT_COLORS` | Red; Hot red, Cold blue, Flyby purple | Active text colours |
| `BANNER_HIGHLIGHT_OUTLINE_COLOR`, `BANNER_HIGHLIGHT_OUTLINE_PX` | White, 2 | Outline around active text |
| `BANNER_HIGHLIGHT_DURATION_S` | 1 | Minimum duration for a formation or dummy/staging highlight; duration of throw and play highlights |
| `PLAYER_ICON_*`, `BALL_ASPECT_RATIO_Y` | See configuration | Cached icon geometry/detail and ball shape |

Lower frame rate/width reduces rendering work and usually GIF size, not the
underlying physical precision. Larger icons can overlap visually without
changing player positions. Rebuild to see changes; running processes retain
the configuration they already imported.
