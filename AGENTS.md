# AGENTS.md

Guidance for assistants working on the lineout animator.

## Architecture

Each YAML file in `call_specs/` describes one animated lineout. Keep the
interpretation general rather than special-casing individual calls:

```
YAML -> call_spec.py -> spec_choreography.py -> preview_render.py -> GIF
                            |
                       formations.py
```

- `call_spec.py` validates declarative roles, phases and actions.
- `batch.py` resolves metadata identifiers into existing call specifications
  and independent movement-variant/defence selections; it does not synthesize
  attacking choreography.
- `formations.py` defines rugby positions, routes and geometry; tunable values
  belong in `config.py`.
- `spec_choreography.py` sequences movement and produces keyframes. It should
  request positions from `formations.py`, not hardcode pitch coordinates.
- `preview_render.py` draws the timeline using shared banner and icon helpers
  from `render.py`. Rendering code should not contain rugby rules.
- Keep `build.py` a thin CLI wrapper.

## Coordinates and timelines

X is metres from the touchline: X=0 is the touchline, with reference lines
at 5 m and 15 m. Y is depth along the touchline; `ATTACK_LINE_Y` is the
attacking lineout row.

`build_call_timeline()` returns a duration, player and ball keyframes, speech,
a roster, ball-holder changes and events. `interpolate.sample()` holds edge
values outside the keyframe range. Keyframes do not need to be inserted at
every phase boundary.

## Current limitations

- Call specifications cover the variants in `call_specs/`. Other slot layouts
  in configuration do not imply end-to-end support.
- Hinge commits once to the trigger's first observed movement. Spread commits
  once to the first lifting pod, including dummies; neither reacts again.
- Routes and clearance checks are tailored to the supported actions, not a
  general collision-avoidance planner.
- Player icons are drawn and cached by the rendering helpers.

## Adding calls and testing

The README links to focused guides in `docs/`. Keep the YAML reference,
rendering commands, defensive guide and parameter guide consistent with changes.
Add new supported identifiers to `animations.yaml` when they should join the
complete batch.

Prefer adding a YAML file in `call_specs/` over a one-off code change. If a
call needs a new feature, implement it generally in the appropriate layer.

Run `python -m pytest tests/` after changing code. The timeline tests build
every call specification and check its keyframes, in addition to focused
choreography and rendering tests.
Complete normal and Bang timelines are sampled at 1 ms to enforce role speed
caps and vector acceleration limits. Keep those physical checks and player
clearance intact when changing timing or overlapping movement.

Use type hints on function signatures and dataclasses for plain data. Keep
visual and timing knobs in `config.py`.
