import sys
from pathlib import Path

import pytest
import yaml
from PIL import Image

import build
from src import config
from src.batch import plan_batch
from src.call_spec import load_call_spec


ROOT = Path(__file__).resolve().parents[1]
SPEC_DIR = ROOT / "call_specs"


def metadata(tmp_path: Path, **overrides: object) -> Path:
    data: dict[str, object] = {
        "spec_dir": str(SPEC_DIR),
        "calls": [{"formation": "5-man-squeeze", "call": "12", "plays": ["cold", "hot"]}],
    }
    data.update(overrides)
    path = tmp_path / "batch.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def test_batch_combines_plays_variants_and_independent_defences(tmp_path):
    path = metadata(tmp_path, defences=["hinge", "spread", "stationary"])
    jobs = plan_batch(path, tmp_path / "gifs")

    assert {
        (job.spec_path.stem, job.bang, job.defence) for job in jobs
    } == {
        (f"5man-squeeze-12-{play}", bang, defence)
        for play in ("cold", "hot")
        for bang in (False, True)
        for defence in ("hinge", "spread", "stationary")
    }
    assert len(jobs) == len({job.output_path for job in jobs}) == 12
    assert jobs[0].output_path == tmp_path / "gifs" / "5man-squeeze-12-cold-hinge.gif"
    assert jobs[-1].output_path.name == "5man-squeeze-12-hot-bang-stationary.gif"
    assert not (tmp_path / "gifs").exists()


def test_shipped_metadata_covers_catalogue_once(tmp_path):
    jobs = plan_batch(ROOT / "animations.yaml", tmp_path)
    keys = {
        (spec.formation, spec.call, spec.play)
        for path in SPEC_DIR.glob("*.yaml")
        for spec in [load_call_spec(path)]
    }
    expected_bang = {
        ("5-man-split", "2", play) for play in ("cold", "hot", "flyby")
    } | {
        ("5-man-squeeze", "1", play) for play in ("cold", "hot")
    } | {("7-man-squeeze", "1", "cold"), ("7-man-squeeze", "2+", "flyby")}
    assert len(jobs) == len(keys) + len(expected_bang) == 32
    for bang in (False, True):
        assert {
            (spec.formation, spec.call, spec.play)
            for job in jobs if job.bang == bang
            for spec in [load_call_spec(job.spec_path)]
        } == (expected_bang if bang else keys)
    assert not any(job.spec_path.name == "5man-split-cold-shorthand.yaml" for job in jobs)


def test_entry_variants_override_batch_default(tmp_path):
    jobs = plan_batch(metadata(tmp_path, variants=["normal"], calls=[
        {"formation": "5-man-split", "call": "2", "plays": ["cold"], "variants": ["normal", "bang"]},
        {"formation": "5-man-split", "call": "20", "plays": ["cold"]},
    ]))
    assert [(job.spec_path.stem, job.bang) for job in jobs] == [
        ("5man-split-2-cold", False), ("5man-split-2-cold", True),
        ("5man-split-20-cold", False),
    ]


def test_relative_spec_directory_is_resolved_from_metadata(tmp_path, monkeypatch):
    directory = tmp_path / "specs"
    directory.mkdir()
    source = SPEC_DIR / "5man-squeeze-12-cold.yaml"
    (directory / source.name).write_text(source.read_text(), encoding="utf-8")
    path = metadata(tmp_path, spec_dir="specs", calls=[
        {"formation": "5-man-squeeze", "call": "12", "plays": ["cold"]},
    ])
    monkeypatch.chdir(ROOT)

    assert plan_batch(path)[0].spec_path == directory / source.name


@pytest.mark.parametrize(("changes", "message"), [
    ({"calls": []}, "non-empty list"),
    ({"calls": [{"formation": "5-man-squeeze", "call": 12, "plays": ["cold"]}]}, "quote numeric"),
    ({"calls": [{"formation": "7-man-squeeze", "call": "12", "plays": ["hot"]}]}, "no call specification"),
    ({"defences": ["unknown"]}, "expected one of"),
    ({"defences": ["hinge", "hinge"]}, "duplicate option"),
    ({"variants": []}, "non-empty list"),
    ({"variants": ["normal", "other"]}, "expected one of"),
    ({"calls": [{"formation": "5-man-split", "call": "2", "plays": ["cold"], "variants": []}]}, "non-empty list"),
    ({"calls": [{"formation": "5-man-squeeze", "call": "12", "plays": ["cold", "cold"]}]}, "duplicate option"),
    ({"defence": "spread"}, "unknown fields"),
])
def test_invalid_metadata_is_rejected(tmp_path, changes, message):
    with pytest.raises(ValueError, match=message):
        plan_batch(metadata(tmp_path, **changes))


def test_duplicate_selections_are_rejected(tmp_path):
    call = {"formation": "5-man-squeeze", "call": "12", "plays": ["cold"]}
    with pytest.raises(ValueError, match="duplicate call selection"):
        plan_batch(metadata(tmp_path, calls=[call, call]))


def test_differing_specs_with_same_identifier_are_rejected(tmp_path):
    directory = tmp_path / "specs"
    directory.mkdir()
    source = yaml.safe_load((SPEC_DIR / "5man-squeeze-12-cold.yaml").read_text())
    (directory / "a.yaml").write_text(yaml.safe_dump(source), encoding="utf-8")
    source["formation_offsets"] = {"L1": 0.1}
    (directory / "b.yaml").write_text(yaml.safe_dump(source), encoding="utf-8")

    with pytest.raises(ValueError, match="Ambiguous call"):
        plan_batch(metadata(tmp_path, spec_dir="specs"))


def test_output_collisions_between_source_extensions_are_rejected(tmp_path):
    directory = tmp_path / "specs"
    directory.mkdir()
    for extension, play in (("yaml", "cold"), ("yml", "hot")):
        source = SPEC_DIR / f"5man-squeeze-12-{play}.yaml"
        (directory / f"same.{extension}").write_text(source.read_text(), encoding="utf-8")

    with pytest.raises(ValueError, match="filenames collide"):
        plan_batch(metadata(tmp_path, spec_dir="specs"))


def test_list_cli_does_not_render(tmp_path, monkeypatch, capsys):
    path = metadata(tmp_path)
    monkeypatch.setattr(sys, "argv", ["build.py", str(path), "--batch", "--list"])
    monkeypatch.setattr(build, "build", lambda *args: pytest.fail("list must not render"))

    build.main()

    output = capsys.readouterr().out
    assert "[normal, hinge]" in output
    assert "[bang, hinge]" in output
    assert "Planned 4 animations" in output


def test_bad_later_selection_fails_before_rendering(tmp_path, monkeypatch, capsys):
    path = metadata(tmp_path, calls=[
        {"formation": "5-man-squeeze", "call": "12", "plays": ["cold"]},
        {"formation": "7-man-squeeze", "call": "12", "plays": ["hot"]},
    ])
    monkeypatch.setattr(sys, "argv", ["build.py", str(path), "--batch"])
    monkeypatch.setattr(build, "build", lambda *args: pytest.fail("invalid batch must not render"))

    with pytest.raises(SystemExit) as exc:
        build.main()

    assert exc.value.code == 1
    assert "no call specification" in capsys.readouterr().err


@pytest.mark.parametrize("extra", [
    ["--batch", "--out", "x.gif"],
    ["--batch", "--bang"],
    ["--batch", "--defence", "spread"],
    ["--list"],
    ["--out-dir", "gifs"],
])
def test_cli_rejects_incompatible_modes(tmp_path, monkeypatch, extra):
    monkeypatch.setattr(sys, "argv", ["build.py", str(metadata(tmp_path)), *extra])
    with pytest.raises(SystemExit) as exc:
        build.main()
    assert exc.value.code == 2


def test_batch_cli_renders_separate_normal_and_bang_gifs(tmp_path, monkeypatch, capsys):
    path = metadata(tmp_path, calls=[
        {"formation": "5-man-squeeze", "call": "1", "plays": ["hot"]},
    ])
    output = tmp_path / "gifs"
    monkeypatch.setattr(config, "PREVIEW_FPS", 3)
    monkeypatch.setattr(config, "PREVIEW_WIDTH_PX", 500)
    monkeypatch.setattr(sys, "argv", ["build.py", str(path), "--batch", "--out-dir", str(output)])

    build.main()

    assert "Built 2 animations" in capsys.readouterr().out
    assert {path.name for path in output.iterdir()} == {
        "5man-squeeze-1-hot-hinge.gif", "5man-squeeze-1-hot-bang-hinge.gif",
    }
    for path in output.iterdir():
        with Image.open(path) as gif:
            assert gif.format == "GIF"
            assert gif.n_frames > 1


def test_named_batch_validates_all_roles_before_rendering(tmp_path, monkeypatch, capsys):
    path = metadata(tmp_path, calls=[
        {"formation": "5-man-squeeze", "call": "1", "plays": ["hot"]},
        {"formation": "7-man-squeeze", "call": "1", "plays": ["cold"]},
    ])
    names = tmp_path / "names.yaml"
    names.write_text('hooker: A\nL1: B\nL2: C\nJ1: D\nJ2: E\nJ3: F\n"9": G\n', encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["build.py", str(path), "--batch", "--named", "--names", str(names)])
    monkeypatch.setattr(build, "build", lambda *args: pytest.fail("incomplete batch must not render"))

    with pytest.raises(SystemExit) as exc:
        build.main()
    assert exc.value.code == 1
    assert "F, R" in capsys.readouterr().err


def test_named_batch_list_defaults_to_separate_directory(tmp_path, monkeypatch, capsys):
    path = metadata(tmp_path, variants=["normal"], calls=[
        {"formation": "7-man-squeeze", "call": "1", "plays": ["cold"]},
    ])
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [
        "build.py", str(path), "--batch", "--named", "--names", str(ROOT / "player_names.yaml"), "--list",
    ])

    build.main()

    assert "output/named/7man-squeeze-1-cold-hinge.gif" in capsys.readouterr().out
    assert not (tmp_path / "output").exists()


def test_named_batch_renders_with_selected_names_file(tmp_path, monkeypatch):
    path = metadata(tmp_path, variants=["normal"], calls=[
        {"formation": "7-man-squeeze", "call": "1", "plays": ["cold"]},
    ])
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, "PREVIEW_FPS", 2)
    monkeypatch.setattr(config, "PREVIEW_WIDTH_PX", 480)
    monkeypatch.setattr(sys, "argv", [
        "build.py", str(path), "--batch", "--named", "--names", str(ROOT / "player_names.yaml"),
    ])
    actual_render = build.render_preview
    labels = []

    def capture_names(timeline, output, banner, names):
        labels.append(names)
        return actual_render(timeline, output, banner, names)

    monkeypatch.setattr(build, "render_preview", capture_names)
    build.main()

    assert labels[0]["F"] == "Josh W"
    assert labels[0]["9"] == "Will L"
    with Image.open(tmp_path / "output" / "named" / "7man-squeeze-1-cold-hinge.gif") as gif:
        assert gif.format == "GIF"
        assert gif.n_frames > 1
