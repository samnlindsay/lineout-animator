import math
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageColor

from preview import formation_label
from src import config, interpolate, render
from src.call_spec import load_call_spec, with_bang
from src.models import BannerHighlight, Team
from src.player_names import load_player_names
from src.preview_render import _ball_sprite, _font, _name_font, _speech_sprite, render_preview
from src.spec_choreography import build_call_timeline


SPEC_PATH = Path(__file__).resolve().parents[1] / "call_specs" / "5man-split-2-cold.yaml"
HOT_PATH = SPEC_PATH.with_name("5man-split-2-hot.yaml")
FLYBY_PATH = SPEC_PATH.with_name("5man-split-2-flyby.yaml")
SPLIT_3_HOT_PATH = SPEC_PATH.with_name("5man-split-3-hot.yaml")
SPLIT_3_FLYBY_PATH = SPEC_PATH.with_name("5man-split-3-flyby.yaml")


def test_named_render_draws_all_attacking_names(tmp_path, monkeypatch):
    from PIL import ImageDraw

    names = load_player_names(SPEC_PATH.parents[1] / "player_names.yaml")
    timeline = build_call_timeline(load_call_spec(SPEC_PATH.with_name("7man-squeeze-1-cold.yaml")))
    monkeypatch.setattr(config, "PREVIEW_WIDTH_PX", 480)
    monkeypatch.setattr(config, "PREVIEW_FPS", 1)
    drawn = []
    original = ImageDraw.ImageDraw.text

    def record_text(self, xy, text, *args, **kwargs):
        drawn.append((text, kwargs["font"].size))
        return original(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", record_text)
    render_preview(timeline, tmp_path / "named.gif", {"formation": "Squeeze", "call": "1", "play": "Cold"}, names)

    drawn_names = {text for text, _ in drawn}
    assert set(names.values()).issubset(drawn_names)
    assert "2" not in drawn_names and "F" not in drawn_names
    assert all(size == config.PREVIEW_PLAYER_NAME_FONT_SIZE
               for text, size in drawn if text in names.values() and len(text) <= 5)


def test_player_name_font_size_is_fixed_through_five_characters():
    for name in ("I", "Guy", "Peaty", "WWWWW"):
        for width in (10, 46, 100):
            assert _name_font(name, width).size == config.PREVIEW_PLAYER_NAME_FONT_SIZE
    assert _name_font("Josh W", 20).getlength("Josh W") <= 20


def test_attacking_jumpers_share_blue_protrusions_and_keep_red_bodies():
    jumper = render.player_surface(Team.ATTACK_JUMPER, 90, 1)
    lifter = render.player_surface(Team.ATTACK_LIFTER, 90, 1)
    defence = render.player_surface(Team.DEFENCE, 90, 1)
    center = render._svg_to_surface_point((0, 0))
    assert tuple(jumper.get_at(center))[:3] == ImageColor.getrgb(config.TEAM_COLORS[Team.ATTACK_JUMPER.value])
    for point in ((0, -12), (-11, 0), (11, 0)):
        pixel = render._svg_to_surface_point(point)
        assert jumper.get_at(pixel) == lifter.get_at(pixel)
        assert defence.get_at(pixel) != jumper.get_at(pixel)


def test_preview_is_animated_and_includes_final_frame(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PREVIEW_WIDTH_PX", 480)
    monkeypatch.setattr(config, "PREVIEW_FPS", 4)
    monkeypatch.setattr(config, "PREVIEW_LINE_DASH_M", 0.8)
    monkeypatch.setattr(config, "PREVIEW_LINE_GAP_M", 0.8)
    timeline = build_call_timeline(load_call_spec(SPEC_PATH))
    path = render_preview(timeline, tmp_path / "preview.gif", {"formation": "Split", "call": "2", "play": "Cold"})

    with Image.open(path) as gif:
        assert gif.format == "GIF"
        assert gif.n_frames > 2
        scale = (config.PREVIEW_WIDTH_PX - 2 * config.PREVIEW_MARGIN_PX) / (
            config.PREVIEW_PITCH_X_MAX - config.PREVIEW_PITCH_X_MIN
        )
        assert gif.height == config.PREVIEW_HEADER_PX + round(
            (config.PREVIEW_PITCH_Y_MAX - config.PREVIEW_PITCH_Y_MIN) * scale
        )
        gif.seek(0)
        first = gif.convert("RGB")
        assert first.getpixel((0, 0)) == ImageColor.getrgb(config.BANNER_BG_COLOR)
        assert first.getpixel((300, config.PREVIEW_HEADER_PX + 10)) == ImageColor.getrgb(config.PITCH_COLOR)
        ball_x = round(config.PREVIEW_MARGIN_PX + (config.SPEC_BALL_PICKUP_X - config.PREVIEW_PITCH_X_MIN) * scale)
        ball_y = round(config.PREVIEW_HEADER_PX + (
            config.PREVIEW_PITCH_Y_MAX - config.HOOKER_THROW_POS[1] - config.SPEC_BALL_PICKUP_Y_OFFSET
        ) * scale)
        assert first.getpixel((ball_x, ball_y)) == (255, 255, 255)
        for line in (5, 15):
            line_x = round(config.PREVIEW_MARGIN_PX + (line - config.PREVIEW_PITCH_X_MIN) * scale)
            for offset, expected in ((0.3, (255, 255, 255)), (1.1, ImageColor.getrgb(config.PITCH_COLOR)),
                                     (1.7, (255, 255, 255))):
                y = round(config.PREVIEW_HEADER_PX + offset * scale)
                assert first.getpixel((line_x, y)) == expected
        gif.seek(gif.n_frames - 1)
        last = gif.convert("RGB")
        assert ImageChops.difference(first, last).getbbox() is not None
        assert gif.info["duration"] >= config.PREVIEW_END_HOLD_S * 1000


def test_hot_preview_ends_on_ball_exit_with_players_still_running(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PREVIEW_WIDTH_PX", 480)
    timeline = build_call_timeline(load_call_spec(HOT_PATH))
    path = render_preview(timeline, tmp_path / "hot.gif", {"formation": "Split", "call": "2", "play": "Hot"})
    with Image.open(path) as gif:
        durations = []
        for i in range(gif.n_frames):
            gif.seek(i)
            durations.append(gif.info["duration"])
        assert durations[-1] == round(1000 / config.PREVIEW_FPS)
    end = sum(durations[:-1]) / 1000
    scale = (config.PREVIEW_WIDTH_PX - 2 * config.PREVIEW_MARGIN_PX) / (
        config.PREVIEW_PITCH_X_MAX - config.PREVIEW_PITCH_X_MIN
    )

    def ball_left_edge(time):
        pos, _ = interpolate.sample(timeline["ball"], time)
        sprite = _ball_sprite(config.PREVIEW_BALL_RADIUS_M * scale, pos.facing_deg)
        center = config.PREVIEW_MARGIN_PX + (pos.x - config.PREVIEW_PITCH_X_MIN) * scale
        bounds = sprite.getbbox()
        assert bounds is not None
        return round(center - sprite.width / 2) + bounds[0]

    assert ball_left_edge(end - 1 / config.PREVIEW_FPS) < config.PREVIEW_WIDTH_PX
    assert ball_left_edge(end) >= config.PREVIEW_WIDTH_PX
    for role in ("9", "J2", "L1", "hooker"):
        frames = timeline["players"][role]
        for i in range(10):
            t = end - 0.5 + i * 0.05
            before, _ = interpolate.sample(frames, t)
            after, _ = interpolate.sample(frames, t + 0.05)
            assert math.dist(before.as_tuple(), after.as_tuple()) > 0.01


def test_flyby_preview_ends_at_15m_without_a_hold(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PREVIEW_WIDTH_PX", 480)
    monkeypatch.setattr(config, "PREVIEW_FPS", 4)
    timeline = build_call_timeline(load_call_spec(FLYBY_PATH))
    path = render_preview(timeline, tmp_path / "flyby.gif", {"formation": "Split", "call": "2", "play": "Flyby"})
    with Image.open(path) as gif:
        durations = []
        for i in range(gif.n_frames):
            gif.seek(i)
            durations.append(gif.info["duration"])
        last = gif.convert("RGB")
    assert durations[-1] == round(1000 / config.PREVIEW_FPS)
    assert sum(durations[:-1]) / 1000 == pytest.approx(timeline["duration"], abs=1 / config.PREVIEW_FPS)
    hooker, _ = interpolate.sample(timeline["players"]["hooker"], timeline["duration"])
    pitch_x_max = max(config.PREVIEW_PITCH_X_MAX, hooker.x + 2 * config.PREVIEW_PLAYER_RADIUS_M)
    scale = (config.PREVIEW_WIDTH_PX - 2 * config.PREVIEW_MARGIN_PX) / (pitch_x_max - config.PREVIEW_PITCH_X_MIN)
    x = round(config.PREVIEW_MARGIN_PX + (hooker.x - config.PREVIEW_PITCH_X_MIN) * scale)
    y = round(config.PREVIEW_HEADER_PX + (config.PREVIEW_PITCH_Y_MAX - hooker.y) * scale)
    radius = config.PREVIEW_PLAYER_RADIUS_M * scale
    sprite = render.player_surface(
        Team.ATTACK_LIFTER, hooker.facing_deg,
        radius / (config.PLAYER_ICON_BODY_RADIUS_UNITS * config.PLAYER_ICON_SVG_SCALE),
    )
    assert round(x - sprite.get_width() / 2) + sprite.get_width() <= last.width
    color = ImageColor.getrgb(config.TEAM_COLORS[Team.ATTACK_LIFTER.value])
    pixels = last.crop((x - round(radius), y - round(radius), x + round(radius), y + round(radius))).getcolors()
    assert pixels is not None and any(pixel == color for _, pixel in pixels)


def test_split_3_flyby_uses_the_same_pitch_scale_as_hot(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PREVIEW_WIDTH_PX", 480)
    monkeypatch.setattr(config, "PREVIEW_FPS", 4)
    sizes = []
    pitch_lines = []
    for path in (SPLIT_3_HOT_PATH, SPLIT_3_FLYBY_PATH):
        timeline = build_call_timeline(load_call_spec(path))
        preview = render_preview(timeline, tmp_path / f"{path.stem}.gif",
                                 {"formation": "Split", "call": "3", "play": path.stem.rsplit("-", 1)[-1]})
        with Image.open(preview) as gif:
            sizes.append(gif.size)
            frame = gif.convert("RGB")
            pitch_lines.append([x for x in range(gif.width)
                                if frame.getpixel((x, config.PREVIEW_HEADER_PX + 1)) == (255, 255, 255)])
            if path == SPLIT_3_FLYBY_PATH:
                gif.seek(gif.n_frames - 1)
                last = gif.convert("RGB")
                lead, _ = interpolate.sample(timeline["players"]["J1"], timeline["duration"])
                scale = ((config.PREVIEW_WIDTH_PX - 2 * config.PREVIEW_MARGIN_PX)
                         / (config.PREVIEW_PITCH_X_MAX - config.PREVIEW_PITCH_X_MIN))
                x = round(config.PREVIEW_MARGIN_PX + (lead.x - config.PREVIEW_PITCH_X_MIN) * scale)
                y = round(config.PREVIEW_HEADER_PX + (config.PREVIEW_PITCH_Y_MAX - lead.y) * scale)
                radius = config.PREVIEW_PLAYER_RADIUS_M * scale
                sprite = render.player_surface(
                    Team.ATTACK_JUMPER, lead.facing_deg,
                    radius / (config.PLAYER_ICON_BODY_RADIUS_UNITS * config.PLAYER_ICON_SVG_SCALE),
                )
                assert round(x - sprite.get_width() / 2) + sprite.get_width() <= last.width
                color = ImageColor.getrgb(config.TEAM_COLORS[Team.ATTACK_JUMPER.value])
                pixels = last.crop((x - round(radius), y - round(radius),
                                    x + round(radius), y + round(radius))).getcolors()
                assert pixels is not None and any(pixel == color for _, pixel in pixels)
    assert sizes[0] == sizes[1]
    assert len(pitch_lines[0]) >= 9
    assert pitch_lines[0] == pitch_lines[1]


def test_formation_heading_keeps_man_hyphenated():
    assert formation_label("5-man-split") == "5-man Split"


@pytest.mark.parametrize("filename", ["5man-squeeze-12-cold.yaml", "5man-squeeze-11-cold.yaml"])
def test_banner_highlights_follow_formation_dummy_throw_and_rip(filename):
    spec = load_call_spec(SPEC_PATH.with_name(filename))
    timeline = build_call_timeline(spec)
    highlights = timeline["banner_highlights"]
    formation = next(item for item in highlights if item.section == "formation")
    calls = [item for item in highlights if item.section == "call"]
    play = next(item for item in highlights if item.section == "play")
    events = {event["type"]: event["time"] for event in timeline["events"]}
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > 0 and holder is None)

    label = formation_label(spec.formation)
    assert label[formation.text_start:formation.text_end] == "Squeeze"
    assert formation.start == events["assembly_ready"]
    assert formation.end >= events["trigger_arrival"]
    assert [(item.text_start, item.text_end) for item in calls] == [(0, 1), (1, 2)]
    assert calls[0].start == events["dummy_jump_start"]
    assert calls[0].end >= events["dummy_jump_end"]
    assert calls[1].start == release
    assert play.start == events["rip_start"]


@pytest.mark.parametrize("number", ["20", "21"])
def test_banner_highlights_staging_then_throw_for_split_calls(number):
    spec = load_call_spec(SPEC_PATH.with_name(f"5man-split-{number}-cold.yaml"))
    timeline = build_call_timeline(spec)
    calls = [item for item in timeline["banner_highlights"] if item.section == "call"]
    release = next(time for time, holder in timeline["ball_holder_changes"] if time > 0 and holder is None)
    assert [(item.text_start, item.text_end) for item in calls] == [(0, 1), (1, 2)]
    assert calls[0].start < calls[0].end <= release
    assert calls[1].start == release


def test_bang_highlights_only_bang_and_not_original_number():
    spec = with_bang(load_call_spec(SPEC_PATH.with_name("5man-squeeze-12-cold.yaml")))
    timeline = build_call_timeline(spec)
    calls = [item for item in timeline["banner_highlights"] if item.section == "call"]
    label = f"{spec.call} / Bang"
    assert len(calls) == 1
    assert label[calls[0].text_start:calls[0].text_end] == "Bang"
    assert calls[0].start == next(time for time, holder in timeline["ball_holder_changes"] if time > 0 and holder is None)


def test_call_modifier_highlights_with_its_number():
    spec = load_call_spec(SPEC_PATH.with_name("5man-squeeze-2plus-cold.yaml"))
    timeline = build_call_timeline(spec)
    highlight = next(item for item in timeline["banner_highlights"] if item.section == "call")
    assert spec.call[highlight.text_start:highlight.text_end] == "2+"


@pytest.mark.parametrize(("path", "event_type"), [
    (HOT_PATH, "hot_pass_start"),
    (FLYBY_PATH, "jump_descent_start"),
])
def test_play_highlight_follows_ball_transfer(path, event_type):
    timeline = build_call_timeline(load_call_spec(path))
    highlight = next(item for item in timeline["banner_highlights"] if item.section == "play")
    event = next(event for event in timeline["events"] if event["type"] == event_type)
    assert highlight.start == event["time"]
    assert highlight.end == pytest.approx(highlight.start + config.BANNER_HIGHLIGHT_DURATION_S)


def test_banner_draws_only_selected_digits_and_play_colours():
    summary = {"formation": "5-man Squeeze", "call": "12", "play": "Cold"}
    baseline = render.surface_to_image(render.build_banner_surface(1200, summary)).convert("RGB")
    first = render.surface_to_image(render.build_banner_surface(
        1200, summary, (BannerHighlight("call", 0, 1, 0, 1),),
    )).convert("RGB")
    second = render.surface_to_image(render.build_banner_surface(
        1200, summary, (BannerHighlight("call", 0, 1, 1, 2),),
    )).convert("RGB")
    first_box = ImageChops.difference(baseline, first).getbbox()
    second_box = ImageChops.difference(baseline, second).getbbox()
    assert first_box is not None and second_box is not None
    assert first_box[2] <= second_box[0] + 4
    assert any(color == ImageColor.getrgb(config.BANNER_HIGHLIGHT_COLOR) for _, color in first.getcolors(1200 * 180))
    for play in ("Hot", "Cold", "Flyby"):
        summary["play"] = play
        play_image = render.surface_to_image(render.build_banner_surface(
            1200, summary, (BannerHighlight("play", 0, 1),),
        )).convert("RGB")
        assert any(color == ImageColor.getrgb(config.BANNER_PLAY_HIGHLIGHT_COLORS[play.lower()])
                   for _, color in play_image.getcolors(1200 * 180)), play


def test_rendered_gif_highlights_only_during_the_scheduled_event(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PREVIEW_WIDTH_PX", 480)
    monkeypatch.setattr(config, "PREVIEW_FPS", 4)
    timeline = build_call_timeline(load_call_spec(SPEC_PATH.with_name("5man-squeeze-12-cold.yaml")))
    path = render_preview(
        timeline, tmp_path / "highlight.gif",
        {"formation": "Squeeze", "call": "12", "play": "Cold"},
    )
    dummy = next(item for item in timeline["banner_highlights"] if item.section == "call")
    with Image.open(path) as gif:
        gif.seek(0)
        first = gif.convert("RGB").crop((0, 0, gif.width, config.BANNER_HEIGHT_PX))
        gif.seek(math.ceil(dummy.start * config.PREVIEW_FPS))
        during = gif.convert("RGB").crop((0, 0, gif.width, config.BANNER_HEIGHT_PX))
        gif.seek(math.ceil(dummy.end * config.PREVIEW_FPS))
        after = gif.convert("RGB").crop((0, 0, gif.width, config.BANNER_HEIGHT_PX))
    def red_pixels(image):
        return sum(count for count, (red, green, blue) in image.getcolors(480 * 180)
                   if red > 150 and green < 130 and blue < 130)

    assert red_pixels(first) == 0
    assert red_pixels(during) > 0
    assert red_pixels(after) == 0


def test_defenders_start_opposite_the_attack_and_remain_stationary():
    timeline = build_call_timeline(load_call_spec(SPEC_PATH), defence="stationary")
    positions = []
    for role in ("D1", "D2", "D3", "D4", "D5"):
        frames = timeline["players"][role]
        assert len(frames) == 1
        assert frames[0].pos.y - config.ATTACK_LINE_Y == 1.4
        positions.append(frames[0].pos)
    assert [pos.x for pos in positions] == [5.25, 7.625, 10.0, 12.375, 14.75]
    assert [pos.facing_deg for pos in positions] == [0, 270, 270, 270, 180]


def test_defensive_hooker_and_scrum_half_are_visible_in_preview(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PREVIEW_WIDTH_PX", 480)
    monkeypatch.setattr(config, "PREVIEW_FPS", 3)
    timeline = build_call_timeline(load_call_spec(SPEC_PATH))
    path = render_preview(timeline, tmp_path / "backs.gif", {"formation": "Split", "call": "2", "play": "Cold"})
    with Image.open(path) as gif:
        image = gif.convert("RGB")
        scale = (config.PREVIEW_WIDTH_PX - 2 * config.PREVIEW_MARGIN_PX) / (
            config.PREVIEW_PITCH_X_MAX - config.PREVIEW_PITCH_X_MIN
        )
        for role in ("D_hooker", "D_scrum_half"):
            pos = timeline["roster"][role].pos
            x = round(config.PREVIEW_MARGIN_PX + (pos.x - config.PREVIEW_PITCH_X_MIN) * scale)
            y = round(config.PREVIEW_HEADER_PX + (config.PREVIEW_PITCH_Y_MAX - pos.y) * scale)
            assert image.getpixel((x, y)) == ImageColor.getrgb(config.TEAM_COLORS[Team.DEFENCE.value])


def test_ball_sprite_is_tilted_anticlockwise():
    sprite = _ball_sprite(40, 30)
    pixels = [
        (x, y) for y in range(sprite.height) for x in range(sprite.width)
        if sprite.getpixel((x, y))[0:3] == (255, 255, 255) and sprite.getpixel((x, y))[3] == 255
    ]
    mean_x = sum(x for x, _ in pixels) / len(pixels)
    mean_y = sum(y for _, y in pixels) / len(pixels)
    xx = sum((x - mean_x) ** 2 for x, _ in pixels)
    yy = sum((y - mean_y) ** 2 for _, y in pixels)
    xy = sum((x - mean_x) * (y - mean_y) for x, y in pixels)
    angle = -math.degrees(math.atan2(2 * xy, xx - yy)) / 2
    assert abs(angle - 30) < 2


def test_speech_bubble_has_padding_on_all_sides():
    sprite = _speech_sprite("Split Cold", _font(config.PREVIEW_PLAYER_LABEL_FONT_SIZE, True))
    text_pixels = [
        (x, y) for y in range(sprite.height) for x in range(sprite.width)
        if sprite.getpixel((x, y))[:3] == (23, 56, 44) and sprite.getpixel((x, y))[3] == 255
    ]
    assert text_pixels
    assert min(x for x, _ in text_pixels) >= config.PREVIEW_SPEECH_PADDING_X - 1
    assert sprite.width - 1 - max(x for x, _ in text_pixels) >= config.PREVIEW_SPEECH_PADDING_X - 1
    assert min(y for _, y in text_pixels) >= config.PREVIEW_SPEECH_PADDING_Y - 1
    assert sprite.height - 1 - max(y for _, y in text_pixels) >= config.PREVIEW_SPEECH_PADDING_Y - 1
