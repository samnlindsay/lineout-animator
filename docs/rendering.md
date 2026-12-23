# Rendering animations

[Home](../README.md) | [Writing calls](writing-calls.md) | [Defence](defence.md)

Use an activated virtual environment and run commands from the project root.
See the [installation commands](../README.md#quick-start).

## One specific animation

Pass the **attacking call-spec file**, not a call name:

```bash
python build.py call_specs/5man-squeeze-12-cold.yaml
```

This creates `output/5man-squeeze-12-cold.gif`, including missing directories.
Choose an output **file** with `--out`:

```bash
python build.py call_specs/5man-squeeze-12-cold.yaml --out output/my-call.gif
```

The banner highlights the formation name while the jumpers join the line,
each call number during its dummy or staging movement and the throw, and the
play as the ball leaves the jumper. Bang highlights `Bang` instead of the
overridden numbers. Highlights use a white outline; formation and call use
red, while Hot is red, Cold blue and Flyby purple. Event highlights are
temporary, and their duration and colours can be adjusted in
[global parameters](parameters.md#rendering-and-appearance).

Choose Bang and defence independently:

```bash
python build.py call_specs/5man-squeeze-12-cold.yaml --bang
python build.py call_specs/5man-squeeze-12-cold.yaml --defence spread
python build.py call_specs/5man-squeeze-12-cold.yaml --bang --defence spread
python build.py call_specs/5man-squeeze-12-cold.yaml --defence stationary --out output/my-stationary.gif
```

| Option | Meaning |
| --- | --- |
| `--bang` | Replace the called movement with Bang; retain its opening and Cold/Hot/Flyby play |
| `--defence hinge` | Default reactive Hinge setup |
| `--defence spread` | Spread setup reacting to the first lift, including a dummy |
| `--defence stationary` | Non-reactive Spread line |
| `--out FILE.gif` | Explicit output filename, not a directory |

Default single-call names use the source filename plus `-bang` and/or
`-spread`. For compatibility, Stationary has no default suffix: use `--out`
when keeping both Hinge and Stationary versions. Existing output files are
overwritten on reruns.

### Player names

Edit [player_names.yaml](../player_names.yaml) for the game or training session,
then use `--named` for either single or batch builds:

```bash
python build.py call_specs/5man-squeeze-12-cold.yaml --named
# Writes output/named/5man-squeeze-12-cold.gif
python build.py animations.yaml --batch --named --list
python build.py animations.yaml --batch --named
```

The YAML maps attacking role IDs to names. Quote `"9"` as a YAML key;
`hooker` is the hooker and `F` is the eighth forward. A names file must supply
every attacking role used by the selected calls; unused roles are allowed.
Defenders remain unlabelled. Names of up to five characters use a fixed font
size; longer names are sized to fit the player icon. Short names may extend
beyond smaller icons.

Use `--named --names path/to/names.yaml` to select another names file. Paths are
relative to the working directory. Named builds default to `output/named`
instead of `output`; explicit `--out` and `--out-dir` override that location,
so choose a separate path if you want to preserve generic GIFs. Batch `--list`
also validates the names file and required roles.

The older preview entry point renders the same timeline, but requires `--out`:

```bash
python preview.py call_specs/5man-squeeze-12-cold.yaml --bang --defence spread --out output/preview.gif
```

## All supplied calls and variants

[animations.yaml](../animations.yaml) is the editable list of supported calls.
It currently selects all **25 distinct attacking formation/call/play
combinations** as Normal, plus **7 representative Bang overrides**, using
Hinge defence: **32 GIFs**.

Bang is a formation-specific override, not a different movement for every
numbered call. The supplied batch includes it only with 5-man Split 2 and
Squeeze 1 (the shorthand calls), plus once per play for 7-man Squeeze:
call 1 Cold and call 2+ Flyby. There is no 7-man call 1 Flyby specification.
Individual `--bang` renders remain available for all supported calls.

First validate and list the planned jobs without creating GIFs:

```bash
python build.py animations.yaml --batch --list
```

Then render them:

```bash
python build.py animations.yaml --batch --out-dir output/all
```

Batch rendering is sequential and prints progress after each GIF. A complete
batch can take substantially longer than a single preview.

### Editing the metadata

A small batch selecting just Squeeze 12 Cold and Flyby looks like this:

```yaml
spec_dir: call_specs
variants: [normal, bang]
defences: [hinge]

calls:
  - formation: 5-man-squeeze
    call: "12"
    plays: [cold, flyby]
```

Save this as `my-animations.yaml` in the project root, then:

```bash
python build.py my-animations.yaml --batch --list
python build.py my-animations.yaml --batch --out-dir output/my-set
```

| Field | Meaning / default |
| --- | --- |
| `calls` | Required non-empty list of selections |
| `calls[].formation` | Exact identifier, e.g. `5-man-squeeze` |
| `calls[].call` | Quoted label, e.g. `"12"` or `"2+"` |
| `calls[].plays` | Non-empty list from `cold`, `hot`, `flyby` |
| `calls[].variants` | Optional per-entry override of the top-level movement variants |
| `spec_dir` | Folder containing call-spec `.yaml` / `.yml` files; default `call_specs` |
| `variants` | Non-empty list from `normal`, `bang`; default both |
| `defences` | Non-empty list from `hinge`, `spread`, `stationary`; default `[hinge]` |

`spec_dir` is resolved relative to the **metadata file**, not the shell's
working directory. An absolute path also works. `--out-dir` is relative to the
working directory, and defaults to `output`.
With `--named`, the default is `output/named`.

Entries inherit top-level `variants` unless they supply their own list.
The supplied catalogue defaults to `[normal]` and uses
`variants: [normal, bang]` only on the representative entries. To produce
only called movements, remove those entry overrides as well as setting the
top-level list to `[normal]`. This changes selection only, not Bang support.

To include all defensive setups, set:

```yaml
defences: [hinge, spread, stationary]
```

With the supplied representative Bang selections, that produces **96 GIFs**.
Defence selection belongs here, never inside an attacking call.

### How selections resolve

The planner reads the specifications in `spec_dir` and matches their
`formation`, `call` and `play` fields. **Filenames are not identifiers.** For
example, Squeeze `"1"` / `cold` resolves to the supplied shorthand file.

Metadata selects existing choreography; it does not invent a missing Hot or
Flyby sequence by changing the play label. The [supported-call list](calls.md)
shows which combinations exist. In particular, 7-man Hot is not supported.

Equivalent aliases with the same identifiers are rendered once, using the
alphabetically first filename. Different specifications sharing an identifier
are an ambiguity error. Duplicate selections/options are errors too.

Hinge is the default defence, so batch filenames omit its suffix. Other defences
are included in the filename:

```text
5man-squeeze-12-cold.gif
5man-squeeze-12-cold-bang.gif
5man-squeeze-12-cold-spread.gif
5man-squeeze-12-cold-bang-stationary.gif
```

The source file's stem supplies the prefix. Output-name collisions are rejected.
Use metadata `variants` / `defences` and `--out-dir` for batches; single-call
`--bang`, `--defence` and `--out` cannot be combined with `--batch`.

## Validation and failures

The planner checks the entire catalogue's YAML, selected identifiers, Bang
compatibility and output names **before rendering any GIF**. `--list` performs
those checks, but does not build timelines or test their physical feasibility.

Invalid YAML, missing files and unsupported selections produce an error on
stderr and a non-zero exit status. If timeline construction or rendering fails
partway through a valid batch, it stops at that job; earlier GIFs are retained.
Correct the problem and rerun, or reduce the metadata to the outstanding jobs.
