"""Plan animation batches without mixing catalogue metadata into choreography."""

from dataclasses import dataclass
from pathlib import Path

import yaml

from src.call_spec import CallSpec, load_call_spec, with_bang


DEFENCE_CHOICES = ("hinge", "spread", "stationary")
CallKey = tuple[str, str, str]


@dataclass(frozen=True)
class RenderJob:
    spec_path: Path
    output_path: Path
    bang: bool
    defence: str


def _fields(
    value: object, path: str, required: set[str], optional: set[str],
) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected a mapping")
    if any(not isinstance(key, str) for key in value):
        raise ValueError(f"{path}: field names must be strings")
    missing = required - value.keys()
    extra = value.keys() - required - optional
    if missing:
        raise ValueError(f"{path}: missing fields: {', '.join(sorted(missing))}")
    if extra:
        raise ValueError(f"{path}: unknown fields: {', '.join(sorted(extra))}")
    return value


def _text(value: object, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{path}: expected a non-empty string (quote numeric call labels)")
    return value


def _options(value: object, path: str, choices: tuple[str, ...]) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{path}: expected a non-empty list")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or item not in choices:
            raise ValueError(f"{path}: expected one of {', '.join(choices)}")
        if item in result:
            raise ValueError(f"{path}: duplicate option {item!r}")
        result.append(item)
    return tuple(result)


def _catalogue(directory: Path) -> dict[CallKey, tuple[Path, CallSpec]]:
    catalogue: dict[CallKey, tuple[Path, CallSpec]] = {}
    paths = sorted(
        path for path in directory.iterdir()
        if path.is_file() and path.suffix in {".yaml", ".yml"}
    )
    if not paths:
        raise ValueError(f"No call specifications found in {directory}")
    for path in paths:
        try:
            spec = load_call_spec(path)
        except (ValueError, yaml.YAMLError) as exc:
            raise ValueError(f"{path}: {exc}") from exc
        key = (spec.formation, spec.call, spec.play)
        if key in catalogue:
            previous_path, previous_spec = catalogue[key]
            if spec != previous_spec:
                raise ValueError(
                    f"Ambiguous call {key}: {previous_path} and {path} differ"
                )
        else:
            catalogue[key] = (path, spec)
    return catalogue


def plan_batch(path: str | Path, output_dir: str | Path = "output") -> tuple[RenderJob, ...]:
    """Validate all selections and output names before any rendering starts."""
    metadata_path = Path(path).resolve()
    with metadata_path.open(encoding="utf-8") as file:
        data = _fields(
            yaml.safe_load(file), "batch", {"calls"}, {"spec_dir", "variants", "defences"},
        )
    variants = _options(data.get("variants", ["normal", "bang"]), "variants", ("normal", "bang"))
    defences = _options(data.get("defences", ["hinge"]), "defences", DEFENCE_CHOICES)
    calls = data["calls"]
    if not isinstance(calls, list) or not calls:
        raise ValueError("calls: expected a non-empty list")
    directory = Path(_text(data.get("spec_dir", "call_specs"), "spec_dir"))
    if not directory.is_absolute():
        directory = metadata_path.parent / directory
    catalogue = _catalogue(directory.resolve())
    jobs: list[RenderJob] = []
    selected: set[CallKey] = set()
    filenames: set[str] = set()
    for index, raw in enumerate(calls):
        location = f"calls[{index}]"
        call = _fields(raw, location, {"formation", "call", "plays"}, {"variants"})
        formation = _text(call["formation"], f"{location}.formation")
        label = _text(call["call"], f"{location}.call")
        plays = _options(call["plays"], f"{location}.plays", ("cold", "hot", "flyby"))
        call_variants = (
            _options(call["variants"], f"{location}.variants", ("normal", "bang"))
            if "variants" in call else variants
        )
        for play in plays:
            key = (formation, label, play)
            if key in selected:
                raise ValueError(f"{location}: duplicate call selection {key}")
            selected.add(key)
            if key not in catalogue:
                raise ValueError(f"{location}: no call specification for {key} in {directory}")
            spec_path, spec = catalogue[key]
            if "bang" in call_variants:
                with_bang(spec)
            for variant in call_variants:
                bang = variant == "bang"
                for defence in defences:
                    suffix = ("-bang" if bang else "") + (
                        f"-{defence}" if defence != "hinge" else ""
                    )
                    filename = f"{spec_path.stem}{suffix}.gif"
                    if filename.casefold() in filenames:
                        raise ValueError(f"Batch output filenames collide: {filename}")
                    filenames.add(filename.casefold())
                    jobs.append(RenderJob(spec_path, Path(output_dir) / filename, bang, defence))
    return tuple(jobs)
