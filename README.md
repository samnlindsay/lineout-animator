# lineout-animator

Generate rugby lineout GIFs from editable attacking-call YAML. Choose the
defensive setup independently, and render one animation or a metadata-defined
batch of calls and variants.

## Quick start

Run these commands from the project root. Python 3.13 is the tested development
version.

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt

python build.py call_specs/5man-squeeze-12-cold.yaml
# Writes output/5man-squeeze-12-cold.gif
```

For Bang with a different defensive setup:

```bash
python build.py call_specs/5man-squeeze-12-cold.yaml --bang --defence spread
```

Edit [player_names.yaml](player_names.yaml) and add `--named` to label
attacking players by name. Named GIFs default to `output/named/`.

To check, then generate **all supplied calls**, plus representative Bang
overrides, with Hinge:

```bash
python build.py animations.yaml --batch --list
python build.py animations.yaml --batch --out-dir output/all
```

The supplied [metadata](animations.yaml) plans 32 animations. Bang is included
with the 5-man shorthand calls and once per play for 7-man Squeeze, rather
than repeated for every numbered call. Other defensive
combinations are selected in that file, not in the attacking-call YAML.

## Guides

| I want to... | Read |
| --- | --- |
| Render one GIF or a complete batch | [Rendering animations](docs/rendering.md) |
| Write or edit an attacking call | [Writing calls in YAML](docs/writing-calls.md) |
| Look up action fields, targets and routes | [YAML reference](docs/yaml-reference.md) |
| Find an existing call to copy | [Supported calls](docs/calls.md) |
| Choose or tune the opposition | [Defensive setups](docs/defence.md) |
| Adjust global speeds, timings, geometry or appearance | [Global parameters](docs/parameters.md) |
| Extend the engine or run tests | [Development](docs/development.md) |

The supported calls use role-specific speed caps, acceleration, braking and
clearance checks. Arbitrary formations and general collision avoidance are
outside the current scope; see [development limitations](docs/development.md#supported-scope).
