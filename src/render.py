"""Shared Pygame drawing helpers for banners and player icons."""

import os
from functools import lru_cache
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame
from pygame import gfxdraw
from PIL import Image

from src import config
from src.models import BannerHighlight, Team


pygame.font.init()


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FONTS_DIR = PROJECT_ROOT / "assets" / "fonts"
BASE_ICON_SURFACE_SIZE = config.PLAYER_ICON_SURFACE_SIZE
BASE_ICON_HALF_SIZE = BASE_ICON_SURFACE_SIZE // 2
BASE_ICON_SVG_SCALE = config.PLAYER_ICON_SVG_SCALE


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _blend_rgb(fg: pygame.Color, bg: pygame.Color, alpha_255: int) -> pygame.Color:
    a = _clamp(alpha_255 / 255.0, 0.0, 1.0)
    r = int(round(bg.r * (1.0 - a) + fg.r * a))
    g = int(round(bg.g * (1.0 - a) + fg.g * a))
    b = int(round(bg.b * (1.0 - a) + fg.b * a))
    return pygame.Color(r, g, b)


def _font_path(name: str) -> str | None:
    path = FONTS_DIR / name
    if path.exists():
        return str(path)
    return None


@lru_cache(maxsize=48)
def _resolve_banner_font(size: int, bold: bool, prefer_narrow: bool) -> pygame.font.Font:
    candidates: list[str | None] = []
    if prefer_narrow:
        candidates.extend([
            _font_path("PTSansNarrow-Bold.ttf"),
            _font_path("PTSansNarrow-Regular.ttf"),
            pygame.font.match_font("PT Sans Narrow"),
            pygame.font.match_font("Lato"),
        ])
    else:
        candidates.extend([
            pygame.font.match_font("Lato"),
            _font_path("PTSansNarrow-Bold.ttf"),
            _font_path("PTSansNarrow-Regular.ttf"),
            pygame.font.match_font("PT Sans Narrow"),
        ])
    candidates.append(pygame.font.match_font("DejaVu Sans"))

    for candidate in candidates:
        if not candidate:
            continue
        try:
            font = pygame.font.Font(candidate, size)
            font.set_bold(bold)
            font.render("A", True, pygame.Color("white"))
            return font
        except Exception:
            continue

    fallback = pygame.font.Font(None, size)
    fallback.set_bold(bold)
    fallback.render("A", True, pygame.Color("white"))
    return fallback


def _bezier_points(start: tuple[float, float], ctrl1: tuple[float, float],
                   ctrl2: tuple[float, float], end: tuple[float, float],
                   segments: int = config.PLAYER_ICON_BEZIER_SEGMENTS) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    for step in range(segments + 1):
        t = step / segments
        u = 1.0 - t
        x = (
            u**3 * start[0]
            + 3 * u**2 * t * ctrl1[0]
            + 3 * u * t**2 * ctrl2[0]
            + t**3 * end[0]
        )
        y = (
            u**3 * start[1]
            + 3 * u**2 * t * ctrl1[1]
            + 3 * u * t**2 * ctrl2[1]
            + t**3 * end[1]
        )
        points.append((x, y))
    return points


def _svg_to_surface_point(point: tuple[float, float]) -> tuple[int, int]:
    x, y = point
    return (
        int(round(BASE_ICON_HALF_SIZE + x * BASE_ICON_SVG_SCALE)),
        int(round(BASE_ICON_HALF_SIZE + y * BASE_ICON_SVG_SCALE)),
    )


def _draw_filled_polygon(surface: pygame.Surface, points: list[tuple[float, float]],
                         color: pygame.Color):
    pixel_points = [_svg_to_surface_point(point) for point in points]
    if len(pixel_points) >= 3:
        gfxdraw.filled_polygon(surface, pixel_points, color)
        gfxdraw.aapolygon(surface, pixel_points, color)


@lru_cache(maxsize=16)
def _player_base_surface(color: str, accent_color: str | None = None) -> pygame.Surface:
    surface = pygame.Surface((BASE_ICON_SURFACE_SIZE, BASE_ICON_SURFACE_SIZE), pygame.SRCALPHA)
    rgba = pygame.Color(color)

    accent = pygame.Color(accent_color if accent_color is not None else color)
    lighter = pygame.Color(
        min(255, accent.r + config.PLAYER_ICON_LIGHTER_DELTA),
        min(255, accent.g + config.PLAYER_ICON_LIGHTER_DELTA),
        min(255, accent.b + config.PLAYER_ICON_LIGHTER_DELTA),
    )

    left_shoulder = _bezier_points(
        (-8.0, -6.0), (-15.0, -2.0), (-15.0, 2.0), (-8.0, 6.0)
    )
    right_shoulder = _bezier_points(
        (8.0, 6.0), (15.0, 2.0), (15.0, -2.0), (8.0, -6.0)
    )
    _draw_filled_polygon(surface, left_shoulder, lighter)
    _draw_filled_polygon(surface, right_shoulder, lighter)

    nose_points = [
        (0.0, -10.0),
        (-4.0, -9.0),
        (0.0, -13.0),
        (4.0, -9.0),
    ]
    _draw_filled_polygon(surface, nose_points, lighter)

    body_center = _svg_to_surface_point((0.0, 0.0))
    body_radius = int(round(config.PLAYER_ICON_BODY_RADIUS_UNITS * BASE_ICON_SVG_SCALE))
    gfxdraw.filled_circle(surface, body_center[0], body_center[1], body_radius, rgba)
    gfxdraw.aacircle(surface, body_center[0], body_center[1], body_radius, rgba)

    return surface


def _rotated_player_surface(
    color: str, facing_deg: float, scale: float, accent_color: str | None = None,
) -> pygame.Surface:
    base = _player_base_surface(color, accent_color)
    # SVG icon points along -Y by default; world facing 0 points +X, so rotate clockwise.
    rotation = facing_deg - 90.0
    return pygame.transform.rotozoom(base, rotation, scale)


def player_surface(team: Team, facing_deg: float, scale: float) -> pygame.Surface:
    accent = config.TEAM_COLORS[Team.ATTACK_LIFTER.value] if team == Team.ATTACK_JUMPER else None
    return _rotated_player_surface(config.TEAM_COLORS[team.value], facing_deg, scale, accent)


def _fit_banner_value_font(
    text: str,
    max_width: int,
    max_height: int,
    max_size: int | None = None,
) -> pygame.font.Font:
    size = max_size if max_size is not None else config.BANNER_VALUE_FONT_SIZE
    min_size = config.BANNER_MIN_VALUE_FONT_SIZE
    while size >= min_size:
        font = _resolve_banner_font(size, bold=True, prefer_narrow=config.BANNER_FONT_PREFER_NARROW)
        if font.size(text)[0] <= max_width and font.get_height() <= max_height:
            return font
        size -= 2
    return _resolve_banner_font(min_size, bold=True, prefer_narrow=config.BANNER_FONT_PREFER_NARROW)


def _draw_gap_arrows(
    surface: pygame.Surface,
    left: int,
    right: int,
    top: int,
    bottom: int,
    vertical_bias: float = 0.5,
):
    if right - left < 12:
        return

    count = max(1, int(config.BANNER_ARROW_COUNT))
    span = max(1, right - left)
    spacing = span / (count + 1)
    bias = _clamp(vertical_bias, 0.0, 1.0)
    center_y = int(round(top + (bottom - top) * bias))

    head_w = max(6, int(config.BANNER_ARROW_HEAD_WIDTH))
    head_h = max(6, int(config.BANNER_ARROW_HEAD_HEIGHT))

    base = pygame.Color(config.BANNER_ARROW_COLOR)
    bg = pygame.Color(config.BANNER_BG_COLOR)
    alpha_255 = max(0, min(255, int(config.BANNER_ARROW_ALPHA)))
    # Blend into the banner background so opacity remains predictable after GIF palette conversion.
    arrow_color = _blend_rgb(base, bg, alpha_255)

    for i in range(count):
        cx = int(round(left + spacing * (i + 1)))
        points = [
            (cx - head_w // 2, center_y - head_h // 2),
            (cx - head_w // 2, center_y + head_h // 2),
            (cx + head_w // 2, center_y),
        ]
        pygame.draw.polygon(surface, arrow_color, points)


def build_banner_surface(
    width: int, summary: dict | None, highlights: tuple[BannerHighlight, ...] = (),
) -> pygame.Surface:
    height = max(1, int(config.BANNER_HEIGHT_PX))
    surface = pygame.Surface((width, height), pygame.SRCALPHA)
    surface.fill(pygame.Color(config.BANNER_BG_COLOR))

    text_values = {
        "Formation": str((summary or {}).get("formation", "-")).strip() or "-",
        "Call": str((summary or {}).get("call", "-")).strip() or "-",
        "Play": str((summary or {}).get("play", "-")).strip() or "-",
    }

    side_padding = config.BANNER_SIDE_PADDING_X
    content_left = side_padding
    content_right = max(content_left + 1, width - side_padding)
    content_width = max(1, content_right - content_left)

    title_font = _resolve_banner_font(
        config.BANNER_TITLE_FONT_SIZE,
        bold=False,
        prefer_narrow=True,
    )

    title_y = config.BANNER_TOP_PADDING_Y
    value_y = title_y + title_font.get_height() + config.BANNER_TITLE_VALUE_GAP
    value_max_height = max(1, height - value_y - config.BANNER_BOTTOM_PADDING_Y)

    gap = config.BANNER_SECTION_GAP
    section_order = ("Formation", "Call", "Play")

    selected_size = config.BANNER_MIN_VALUE_FONT_SIZE
    section_layout: list[dict] = []
    for cap_size in range(config.BANNER_VALUE_FONT_SIZE, config.BANNER_MIN_VALUE_FONT_SIZE - 1, -2):
        candidate: list[dict] = []
        required_width = 0
        for idx, title in enumerate(section_order):
            value_text = text_values[title]
            value_font = _fit_banner_value_font(
                value_text,
                max_width=content_width,
                max_height=value_max_height,
                max_size=cap_size,
            )
            title_w = title_font.size(title)[0]
            value_w = value_font.size(value_text)[0]
            section_w = max(title_w, value_w)
            required_width += section_w
            if idx > 0:
                required_width += gap
            candidate.append(
                {
                    "title": title,
                    "value": value_text,
                    "font": value_font,
                    "width": section_w,
                }
            )

        if required_width <= content_width:
            selected_size = cap_size
            section_layout = candidate
            break

    if not section_layout:
        section_layout = []
        for title in section_order:
            value_text = text_values[title]
            value_font = _fit_banner_value_font(
                value_text,
                max_width=content_width,
                max_height=value_max_height,
                max_size=selected_size,
            )
            title_w = title_font.size(title)[0]
            value_w = value_font.size(value_text)[0]
            section_layout.append(
                {
                    "title": title,
                    "value": value_text,
                    "font": value_font,
                    "width": max(title_w, value_w),
                }
            )

    bounds: list[tuple[int, int]] = []
    cursor_x = content_left
    for idx, section in enumerate(section_layout):
        if idx > 0:
            cursor_x += gap

        section_left = cursor_x
        section_right = section_left + section["width"]
        bounds.append((section_left, section_right))

        title_surface = title_font.render(section["title"], True, pygame.Color(config.BANNER_TITLE_COLOR))
        title_surface.set_alpha(max(0, min(255, int(config.BANNER_TITLE_ALPHA))))
        title_rect = title_surface.get_rect(left=section_left, y=title_y)
        surface.blit(title_surface, title_rect)

        value_surface = section["font"].render(section["value"], True, pygame.Color(config.BANNER_VALUE_COLOR))
        value_rect = value_surface.get_rect(left=section_left, y=value_y)
        surface.blit(value_surface, value_rect)

        for highlight in highlights:
            if highlight.section != section["title"].lower():
                continue
            text = section["value"]
            start, end, _ = slice(highlight.text_start, highlight.text_end).indices(len(text))
            if start >= end:
                raise ValueError(f"Invalid banner highlight range for {section['title']}: {highlight}")
            color = config.BANNER_HIGHLIGHT_COLOR
            if highlight.section == "play":
                color = config.BANNER_PLAY_HIGHLIGHT_COLORS.get(text.lower())
                if color is None:
                    raise ValueError(f"No banner highlight colour for play {text!r}")
            outline = config.BANNER_HIGHLIGHT_OUTLINE_PX
            if outline < 0:
                raise ValueError("Banner highlight outline width cannot be negative")
            font = section["font"]
            fragment = text[start:end]
            x = section_left + font.size(text[:start])[0]
            border = font.render(fragment, True, pygame.Color(config.BANNER_HIGHLIGHT_OUTLINE_COLOR))
            for dx in range(-outline, outline + 1):
                for dy in range(-outline, outline + 1):
                    if dx * dx + dy * dy <= outline * outline:
                        surface.blit(border, (x + dx, value_y + dy))
            surface.blit(font.render(fragment, True, pygame.Color(color)), (x, value_y))

        cursor_x = section_right

    if len(bounds) >= 2:
        gap_top = max(0, title_y - 2)
        gap_bottom = min(height, height - config.BANNER_BOTTOM_PADDING_Y)
        for idx in range(len(bounds) - 1):
            gap_left = bounds[idx][1]
            gap_right = bounds[idx + 1][0]
            _draw_gap_arrows(
                surface,
                gap_left,
                gap_right,
                gap_top,
                gap_bottom,
                vertical_bias=float(config.BANNER_ARROW_VERTICAL_BIAS),
            )

    return surface


def surface_to_image(surface: pygame.Surface) -> Image.Image:
    raw = pygame.image.tostring(surface, "RGBA")
    return Image.frombytes("RGBA", surface.get_size(), raw)
