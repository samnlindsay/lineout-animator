# Development

[Home](../README.md) | [Authoring calls](writing-calls.md) | [Global parameters](parameters.md)

## Architecture

```text
Attacking YAML -> call_spec.py -> spec_choreography.py -> preview_render.py -> GIF
                                       |
                                  formations.py

Batch metadata -> batch.py -> selected call-spec paths + variant/defence options
                        -> build.py -> same animation pipeline for each job
```

| File / folder | Responsibility |
| --- | --- |
| [build.py](../build.py) | Thin public build API and single/batch CLI |
| [preview.py](../preview.py) | Single-preview entry point |
| [animations.yaml](../animations.yaml) | Editable batch catalogue, not choreography |
| [call_specs/](../call_specs/) | One complete attack per YAML file |
| [bang_specs/](../bang_specs/) | Shared formation/play-specific Bang overrides |
| [src/batch.py](../src/batch.py) | Strict metadata validation, identifier resolution and collision-free jobs |
| [src/call_spec.py](../src/call_spec.py) | Attack validation and Bang transformation |
| [src/formations.py](../src/formations.py) | Formation, target and route geometry |
| [src/spec_choreography.py](../src/spec_choreography.py) | Movement sequencing, observed defensive reactions and timeline |
| [src/config.py](../src/config.py) | Global tuning constants |
| [src/models.py](../src/models.py), [src/interpolate.py](../src/interpolate.py) | Data and keyframe sampling |
| [src/preview_render.py](../src/preview_render.py), [src/render.py](../src/render.py) | Timeline drawing, shared banners and cached player icons |
| [assets/](../assets/) | Fonts and speech-bubble reference asset |

Keep rugby rules out of rendering. Request positions from formation helpers
rather than hardcoding coordinates in choreography. Add general features to
the appropriate layer; prefer a YAML call over special-casing its label.
Defensive selection is independent of attacking YAML; reactions observe its
timeline rather than use the final call label.

X is metres from touch; Y is depth along touch. `build_call_timeline()` returns
duration, player/ball keyframes, speech, roster, ball-holder changes, events and
timed banner highlights.
`interpolate.sample()` holds endpoint values outside a keyframe range; not every
phase boundary needs an extra keyframe.

## Testing

With the virtual environment activated:

```bash
python -m pytest tests/
```

The suite validates every supplied attack and its Normal/Bang timeline,
focused choreography/clearance behavior, rendering, and the single/batch CLIs.
Complete Normal/Bang trajectories are sampled at **1 ms** to enforce
role-specific speed and vector acceleration limits. Keep these checks intact
when changing timing or overlapping movement; the full suite can take many
minutes.

For a batch/CLI-only edit, start with the focused checks:

```bash
python -m pytest tests/test_batch.py tests/test_build.py
```

The batch tests cover identifier resolution, aliases, independent combinations,
invalid selections, filenames and actual GIF rendering.

## Supported scope

* The [call catalogue](calls.md) is the end-to-end support matrix. Extra slot
  layouts or target tokens in configuration do not imply extra supported calls.
* Hinge commits to the first observed trigger departure; Spread commits to the
  first lift, including a dummy. Neither reselects.
* Supported routes have tailored clearance checks, not general collision
  avoidance.
* Hot and Flyby coordinate continuous curved runs within physical limits;
  arbitrary routes/participants are not automatically interchangeable.
* Batch metadata selects existing supported attack specs. It does not synthesize
  new play choreography.

See [AGENTS.md](../AGENTS.md) for contributor guidance.
