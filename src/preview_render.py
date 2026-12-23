"""Render timeline keyframes to a simple aerial GIF."""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from src import config, interpolate, render
from src.models import Team


FONT_DIR = Path(__file__).resolve().parents[1] / "assets" / "fonts"


def formation_label(formation: str) -> str:
    count, separator, name = formation.partition("-man-")
    if separator:
        return f"{count}-man {name.replace('-', ' ').title()}"
    return formation.replace("-", " ").title()


@lru_cache(maxsize=64)
def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    filename = "PTSansNarrow-Bold.ttf" if bold else "PTSansNarrow-Regular.ttf"
    return ImageFont.truetype(str(FONT_DIR / filename), size)


def _ball_sprite(radius: float, facing_deg: float) -> Image.Image:
    x_radius = math.ceil(radius)
    y_radius = math.ceil(radius * config.BALL_ASPECT_RATIO_Y)
    image = Image.new("RGBA", (2 * x_radius + 3, 2 * y_radius + 3))
    draw = ImageDraw.Draw(image)
    draw.ellipse((1, 1, 2 * x_radius + 1, 2 * y_radius + 1), fill="white", outline="black")
    return image.rotate(facing_deg, resample=Image.Resampling.BICUBIC, expand=True)


def _speech_sprite(text: str, font: ImageFont.FreeTypeFont) -> Image.Image:
    bounds = font.getbbox(text, anchor="lt")
    width = math.ceil(font.getlength(text)) + 2 * config.PREVIEW_SPEECH_PADDING_X
    height = bounds[3] - bounds[1] + 2 * config.PREVIEW_SPEECH_PADDING_Y
    image = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, width - 1, height - 1), radius=9, fill="white", outline="#264b35", width=2)
    draw.text((config.PREVIEW_SPEECH_PADDING_X, config.PREVIEW_SPEECH_PADDING_Y), text, font=font, fill="#17382c", anchor="lt")
    return image


@lru_cache(maxsize=512)
def _name_font(text: str, max_width: int) -> ImageFont.FreeTypeFont:
    if len(text) <= 5:
        return _font(config.PREVIEW_PLAYER_NAME_FONT_SIZE, True)
    for size in range(config.PREVIEW_PLAYER_LABEL_FONT_SIZE, 1, -1):
        font = _font(size, True)
        if font.getlength(text) <= max_width:
            return font
    return _font(1, True)


def render_preview(timeline: dict, out_path: str | Path, banner_summary: dict[str, str],
                   names: dict[str, str] | None = None) -> Path:
    width = config.PREVIEW_WIDTH_PX
    margin = config.PREVIEW_MARGIN_PX
    pitch_x_max = config.PREVIEW_PITCH_X_MAX
    if timeline.get("fit_players_at_end", False):
        pitch_x_max = max(
            pitch_x_max,
            *(interpolate.sample(frames, timeline["duration"])[0].x + config.PREVIEW_PLAYER_RADIUS_M * 2
              for frames in timeline["players"].values()),
        )
    scale = (width - 2 * margin) / (pitch_x_max - config.PREVIEW_PITCH_X_MIN)
    pitch_height = round((config.PREVIEW_PITCH_Y_MAX - config.PREVIEW_PITCH_Y_MIN) * scale)
    height = config.PREVIEW_HEADER_PX + pitch_height
    fps = config.PREVIEW_FPS
    if (fps <= 0 or scale <= 0 or pitch_height <= 0 or timeline["duration"] <= 0
            or config.PREVIEW_LINE_DASH_M <= 0 or config.PREVIEW_LINE_GAP_M <= 0):
        raise ValueError("Preview dimensions, frame rate and duration must be positive")

    def point(x: float, y: float) -> tuple[float, float]:
        return (
            margin + (x - config.PREVIEW_PITCH_X_MIN) * scale,
            config.PREVIEW_HEADER_PX + (config.PREVIEW_PITCH_Y_MAX - y) * scale,
        )

    label_font = _font(config.PREVIEW_PLAYER_LABEL_FONT_SIZE, True)
    banners = {}
    highlights = timeline.get("banner_highlights", ())
    pitch_color = config.PITCH_COLOR
    frames = []
    exit_after = timeline.get("end_on_ball_exit_after")
    ball_exited = False
    count = math.ceil(timeline["duration"] * fps)
    times = [index / fps for index in range(count)] + [timeline["duration"]]

    for t in times:
        image = Image.new("RGB", (width, height), "#f4f4eb")
        active = tuple(highlight for highlight in highlights if highlight.start <= t < highlight.end)
        if active not in banners:
            banners[active] = render.surface_to_image(render.build_banner_surface(width, banner_summary, active)).convert("RGB")
        image.paste(banners[active], (0, 0))
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, config.PREVIEW_HEADER_PX, width, config.PREVIEW_HEADER_PX + pitch_height), fill=pitch_color)
        for x in (config.TOUCHLINE_X, config.FIVE_M_LINE, config.FIFTEEN_M_LINE):
            px, top = point(x, config.PREVIEW_PITCH_Y_MAX)
            _, bottom = point(x, config.PREVIEW_PITCH_Y_MIN)
            if x == config.TOUCHLINE_X:
                draw.line((px, top, px, bottom), fill="white", width=3)
            else:
                dash = max(1, round(scale * config.PREVIEW_LINE_DASH_M))
                gap = max(1, round(scale * config.PREVIEW_LINE_GAP_M))
                for y in range(round(top), round(bottom), dash + gap):
                    draw.line((px, y, px, min(y + dash, bottom)), fill="white", width=3)

        sampled = []
        for role, player in timeline["roster"].items():
            pos, player_scale = interpolate.sample(timeline["players"][role], t)
            sampled.append((player_scale, role, player, pos))
        for player_scale, role, player, pos in sorted(sampled, key=lambda item: item[0]):
            px, py = point(pos.x, pos.y)
            radius = config.PREVIEW_PLAYER_RADIUS_M * scale * player_scale
            icon_scale = radius / (config.PLAYER_ICON_BODY_RADIUS_UNITS * config.PLAYER_ICON_SVG_SCALE)
            sprite = render.surface_to_image(render.player_surface(player.team, pos.facing_deg, icon_scale))
            image.paste(sprite, (round(px - sprite.width / 2), round(py - sprite.height / 2)), sprite)
            if names is not None and role in names and player.team != Team.DEFENCE:
                name = names[role]
                draw.text((px, py), name, font=_name_font(name, max(1, int(radius * 1.8))),
                          fill="white", anchor="mm")
            else:
                draw.text((px, py), player.label, font=label_font, fill="white", anchor="mm")

        ball_pos, _ = interpolate.sample(timeline["ball"], t)
        bx, by = point(ball_pos.x, ball_pos.y)
        ball_radius = config.PREVIEW_BALL_RADIUS_M * scale
        sprite = _ball_sprite(ball_radius, ball_pos.facing_deg)
        ball_left = round(bx - sprite.width / 2)
        ball_top = round(by - sprite.height / 2)
        image.paste(sprite, (ball_left, ball_top), sprite)
        bounds = sprite.getbbox()
        if exit_after is not None and t >= exit_after and bounds is not None:
            ball_exited = (ball_left + bounds[0] >= width or ball_left + bounds[2] <= 0
                           or ball_top + bounds[1] >= height or ball_top + bounds[3] <= 0)

        for speech in timeline["speech"]:
            if speech["t"] <= t < speech["t"] + speech["duration"]:
                pos, _ = interpolate.sample(timeline["players"][speech["role"]], t)
                sx, sy = point(pos.x, pos.y)
                sprite = _speech_sprite(speech["text"], label_font)
                image.paste(sprite, (round(sx - sprite.width / 2), round(sy - config.PREVIEW_SPEECH_GAP_PX - sprite.height)), sprite)
                break

        frames.append(image.convert("P", palette=Image.Palette.ADAPTIVE))
        if ball_exited:
            break

    if exit_after is not None and not ball_exited:
        raise ValueError("The ball does not leave the preview frame before the timeline ends")

    durations = [round(1000 / fps)] * len(frames)
    if exit_after is None and timeline.get("hold_final_frame", True):
        durations[-1] = round(config.PREVIEW_END_HOLD_S * 1000)
    path = Path(out_path)
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=False)
    return path
