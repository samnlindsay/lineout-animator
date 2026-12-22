import sys
from pathlib import Path

import pytest
from PIL import Image

import build
import preview
from src import config


ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "call_specs" / "5man-squeeze-1-hot.yaml"


@pytest.mark.parametrize("explicit_output", [False, True])
def test_cli_renders_call_spec(tmp_path, monkeypatch, capsys, explicit_output):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, "PREVIEW_FPS", 3)
    monkeypatch.setattr(config, "PREVIEW_WIDTH_PX", 500)
    output = (
        tmp_path / "nested" / "call.gif"
        if explicit_output else tmp_path / "output" / f"{SPEC.stem}.gif"
    )
    args = ["build.py", str(SPEC)]
    if explicit_output:
        args += ["--out", str(output)]
    monkeypatch.setattr(sys, "argv", args)

    build.main()

    assert str(output if explicit_output else output.relative_to(tmp_path)) in capsys.readouterr().out
    with Image.open(output) as gif:
        assert gif.format == "GIF"
        assert gif.n_frames > 1


@pytest.mark.parametrize("content", ["- not\n- a mapping\n", "formation: [\n"])
def test_invalid_yaml_is_rejected(tmp_path, content):
    path = tmp_path / "invalid.yaml"
    path.write_text(content)

    with pytest.raises((ValueError, build.yaml.YAMLError)):
        build.build(str(path))


def test_invalid_call_spec_reports_missing_fields(tmp_path):
    path = tmp_path / "invalid.yaml"
    path.write_text("formation: 5-man-squeeze\n")

    with pytest.raises(ValueError, match="missing fields"):
        build.build(str(path))


def test_cli_rejects_removed_override(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["build.py", str(SPEC), "--call", "1"])

    with pytest.raises(SystemExit) as exc:
        build.main()

    assert exc.value.code == 2
    assert "--call" in capsys.readouterr().err


def test_cli_bang_writes_a_separate_preview(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, "PREVIEW_FPS", 3)
    monkeypatch.setattr(config, "PREVIEW_WIDTH_PX", 500)
    monkeypatch.setattr(sys, "argv", ["build.py", str(SPEC), "--bang"])

    build.main()

    with Image.open(tmp_path / "output" / f"{SPEC.stem}-bang.gif") as gif:
        assert gif.format == "GIF"
        assert gif.n_frames > 1


def test_cli_accepts_stationary_defence(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, "PREVIEW_FPS", 3)
    monkeypatch.setattr(config, "PREVIEW_WIDTH_PX", 500)
    monkeypatch.setattr(sys, "argv", ["build.py", str(SPEC), "--defence", "stationary"])

    build.main()

    assert (tmp_path / "output" / f"{SPEC.stem}.gif").is_file()


def test_cli_spread_writes_a_separate_preview(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, "PREVIEW_FPS", 3)
    monkeypatch.setattr(config, "PREVIEW_WIDTH_PX", 500)
    monkeypatch.setattr(sys, "argv", ["build.py", str(SPEC), "--defence", "spread"])

    build.main()

    with Image.open(tmp_path / "output" / f"{SPEC.stem}-spread.gif") as gif:
        assert gif.format == "GIF"
        assert gif.n_frames > 1


def test_preview_cli_accepts_spread(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PREVIEW_FPS", 3)
    monkeypatch.setattr(config, "PREVIEW_WIDTH_PX", 500)
    output = tmp_path / "spread.gif"
    monkeypatch.setattr(sys, "argv", ["preview.py", str(SPEC), "--defence", "spread", "--out", str(output)])

    preview.main()

    with Image.open(output) as gif:
        assert gif.format == "GIF"
        assert gif.n_frames > 1
