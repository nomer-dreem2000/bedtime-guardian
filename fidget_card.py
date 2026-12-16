"""The playful, animated-lighting warning card for Bedtime Guardian.

The card is drawn with Pillow for antialiased gradients, rounded corners and
soft radial light, then shown in a small, borderless, always-on-top Tk window.
The little dot-grid buttons are just for fidgeting: hovering lights them up and
clicking anywhere in the field sends out a ripple.
"""

from __future__ import annotations

import functools
import math
import os
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps


CARD_WIDTH = 516
CARD_HEIGHT = 336
CORNER_RADIUS = 27
# 3x supersampling gives the gradient, glow, pills and rounded corners very
# clean edges before the final LANCZOS pass to the card's display resolution.
SCALE = 3
KEY_COLOR = "#010203"
KEY_RGB = (1, 2, 3)
PADDING_X = 28
RIPPLE_LIFETIME = 0.8
GLOW_RADIUS = 108.0
GRID_COLUMNS = 96
GRID_ROWS = 64
HOVER_FOLLOW_TAU = 0.045
HOVER_FADE_IN_TAU = 0.09
HOVER_FADE_OUT_TAU = 0.11
HOVER_FRAME_MS = 16
HOVER_EPSILON = 0.015
SHEEP_CYCLE_SECONDS = 2.4
SHEEP_FRAME_MS = 40
PERSISTENT_PREVIEW_COUNTDOWN = "Fidget as long as you like"
SHEEP_STRIP_LEFT = 20.0
SHEEP_ENLARGED_HEIGHT = 70.0
SHEEP_STRIP_BOTTOM = 314.0
# The warning card uses the same enlarged 70-unit stage as the preview, just
# moved into the compact gap beside the countdown.
SHEEP_COMPACT_TOP = SHEEP_STRIP_BOTTOM - SHEEP_ENLARGED_HEIGHT
SHEEP_MIN_WIDTH = 76.0

# A cool night-sky palette: violet fades into icy blue across the card.
VIOLET = (189, 147, 255)
CYAN = (132, 213, 255)
WHITE = (250, 252, 255)
TEXT = (249, 251, 255)
BODY = (224, 235, 255)
MUTED = (195, 213, 243)
WARNING = (255, 199, 106)

# Sleepy sky decorations.  Positions are in 516 x 336 design units and stay in
# the open space below the message, around the footer gap, or near the moon.
# (x, y, radius, twinkle phase, pale star colour)
FIELD_STARS = (
    (82.0, 186.0, 3.0, 0.3, (225, 231, 255)),
    (143.0, 225.0, 2.1, 1.7, (190, 215, 255)),
    (63.0, 253.0, 2.6, 2.5, (255, 241, 208)),
    (204.0, 184.0, 3.1, 4.1, (222, 230, 255)),
    (266.0, 174.0, 2.1, 5.0, (187, 214, 255)),
    (321.0, 204.0, 2.6, 0.9, (233, 236, 255)),
    (380.0, 170.0, 2.0, 2.2, (255, 241, 208)),
    (441.0, 188.0, 3.4, 3.3, (225, 232, 255)),
    (472.0, 247.0, 2.4, 5.4, (187, 214, 255)),
    (368.0, 249.0, 2.1, 1.2, (235, 237, 255)),
    (202.0, 246.0, 2.3, 4.4, (190, 215, 255)),
    (298.0, 244.0, 1.8, 2.9, (255, 241, 208)),
    (458.0, 143.0, 2.7, 1.4, (225, 231, 255)),
    (421.0, 155.0, 1.8, 3.8, (187, 214, 255)),
    (224.0, 292.0, 2.3, 3.1, (233, 236, 255)),
)

_FONT_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"


def _font(filename: str, logical_size: float) -> ImageFont.FreeTypeFont:
    return _load_font(filename, int(round(logical_size * SCALE)))


@functools.lru_cache(maxsize=64)
def _load_font(filename: str, pixel_size: int) -> ImageFont.FreeTypeFont:
    path = _FONT_DIR / filename
    try:
        return ImageFont.truetype(str(path), pixel_size)
    except OSError:
        return ImageFont.load_default()


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(a[0] + (b[0] - a[0]) * t)),
        int(round(a[1] + (b[1] - a[1]) * t)),
        int(round(a[2] + (b[2] - a[2]) * t)),
    )


@functools.lru_cache(maxsize=1)
def _background_hi() -> Image.Image:
    """Build the high-resolution four-corner aurora background.

    The colour field is sampled on a 320x208 grid (double the detail of the
    original card), upscaled with bicubic filtering to 3x supersampling, and
    finished with a tiny amount of fine grain to stop 8-bit gradient banding.
    """

    small_w, small_h = 320, 208
    small = Image.new("RGB", (small_w, small_h))
    pixels = small.load()
    top_left = (27, 15, 70)
    top_right = (14, 27, 91)
    bottom_left = (52, 26, 108)
    bottom_right = (21, 41, 112)
    for y in range(small_h):
        v = y / (small_h - 1)
        for x in range(small_w):
            u = x / (small_w - 1)
            top = _mix(top_left, top_right, u)
            bottom = _mix(bottom_left, bottom_right, u)
            color = _mix(top, bottom, v)

            # Soft, cool blooms layered over the violet-to-indigo base.
            violet_bloom = math.exp(
                -(((u - 0.02) / 0.40) ** 2 + ((v - 0.00) / 0.58) ** 2)
            )
            color = _mix(color, (100, 68, 218), 0.26 * violet_bloom)
            periwinkle_bloom = math.exp(
                -(((u - 0.98) / 0.44) ** 2 + ((v - 0.02) / 0.40) ** 2)
            )
            color = _mix(color, (66, 90, 214), 0.24 * periwinkle_bloom)
            ice_bloom = math.exp(
                -(((u - 0.99) / 0.42) ** 2 + ((v - 0.98) / 0.55) ** 2)
            )
            color = _mix(color, (59, 112, 205), 0.17 * ice_bloom)
            orchid_bloom = math.exp(
                -(((u - 0.01) / 0.34) ** 2 + ((v - 0.92) / 0.40) ** 2)
            )
            color = _mix(color, (110, 63, 186), 0.14 * orchid_bloom)
            pixels[x, y] = color

    base = small.resize(
        (CARD_WIDTH * SCALE, CARD_HEIGHT * SCALE), Image.Resampling.BICUBIC
    ).convert("RGB")
    grain = Image.effect_noise(base.size, 4.0).convert("RGB")
    base = ImageChops.add(base, grain, scale=1.0, offset=-128)
    return base.convert("RGBA")


@functools.lru_cache(maxsize=8)
def _rounded_mask(size: tuple[int, int]) -> Image.Image:
    """Antialiased rounded-rectangle alpha mask at the requested output size."""

    mask_hi = Image.new("L", (CARD_WIDTH * SCALE, CARD_HEIGHT * SCALE), 0)
    draw = ImageDraw.Draw(mask_hi)
    draw.rounded_rectangle(
        (0, 0, CARD_WIDTH * SCALE - 1, CARD_HEIGHT * SCALE - 1),
        radius=CORNER_RADIUS * SCALE,
        fill=255,
    )
    mask = mask_hi.resize(size, Image.Resampling.LANCZOS)
    # LANCZOS can ring by a tiny amount at the outer edge.  Keep outside exact
    # so Windows' transparency key removes the corner cleanly.
    return mask.point([0 if value < 2 else value for value in range(256)])


@functools.lru_cache(maxsize=16)
def _radial_mask(diameter: int, power: float) -> Image.Image:
    radial = Image.radial_gradient("L")
    inverted = ImageOps.invert(radial)
    curve = [int(255 * ((value / 255.0) ** power)) for value in range(256)]
    return inverted.point(curve).resize(
        (diameter, diameter), Image.Resampling.LANCZOS
    )


def _add_pointer_glow(
    frame: Image.Image,
    pointer: tuple[float, float],
    accent: tuple[int, int, int],
    strength: float = 1.0,
) -> Image.Image:
    px, py = pointer
    center_x = int(round(px * SCALE))
    center_y = int(round(py * SCALE))
    layers = (
        (166.0, 74.0, 2.2, 0.0),   # wide coloured halo
        (78.0, 66.0, 2.0, 0.44),   # brighter warm core
    )
    for radius, layer_strength, power, white_mix in layers:
        diameter = int(radius * 2 * SCALE)
        alpha = _radial_mask(diameter, power).point(
            lambda value: int(value * layer_strength * strength / 255.0)
        )
        color = _mix(accent, WHITE, white_mix)
        tile = Image.new("RGBA", (diameter, diameter), color + (0,))
        tile.putalpha(alpha)
        frame.alpha_composite(
            tile, (center_x - diameter // 2, center_y - diameter // 2)
        )
    return frame


def _accent_at(x: float) -> tuple[int, int, int]:
    return _mix(VIOLET, CYAN, max(0.0, min(1.0, x / CARD_WIDTH)))


def _sparkle_points(
    cx: float, cy: float, radius: float, core: float = 0.23, rotation: float = 0.0
) -> list[tuple[float, float]]:
    """Return an eight-point outline for a soft four-point star."""

    points: list[tuple[float, float]] = []
    for index in range(8):
        angle = rotation - math.pi / 2.0 + index * math.pi / 4.0
        distance = radius if index % 2 == 0 else radius * core
        points.append(
            (
                (cx + math.cos(angle) * distance) * SCALE,
                (cy + math.sin(angle) * distance) * SCALE,
            )
        )
    return points


def _draw_stars(draw: ImageDraw.ImageDraw, now: float) -> None:
    """Add a small field of pastel four-point stars with gentle twinkling."""

    for x, y, radius, phase, color in FIELD_STARS:
        twinkle = 0.74 + 0.26 * math.sin(now * 1.35 + phase)
        breathe = radius * (0.90 + 0.14 * twinkle)
        # Translucent four-point aura, then the bright little core star.
        draw.polygon(
            _sparkle_points(x, y, breathe * 2.25, core=0.19),
            fill=_mix(color, (145, 161, 255), 0.25)
            + (int(32 * twinkle),),
        )
        draw.polygon(
            _sparkle_points(x, y, breathe, core=0.23),
            fill=color + (int(242 * (0.65 + 0.35 * twinkle)),),
        )
        dot = max(1.0, breathe * 0.24) * SCALE
        draw.ellipse(
            (
                x * SCALE - dot,
                y * SCALE - dot,
                x * SCALE + dot,
                y * SCALE + dot,
            ),
            fill=(252, 252, 255, 238),
        )


@functools.lru_cache(maxsize=8)
def _crescent_tile(size: float, color: tuple[int, int, int]) -> Image.Image:
    """Render an antialiased crescent moon as a small transparent RGBA tile."""

    diameter = int(round(size * SCALE))
    mask = Image.new("L", (diameter, diameter), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, diameter - 1, diameter - 1), fill=255)
    cut = Image.new("L", (diameter, diameter), 0)
    cut_size = int(round(diameter * 0.86))
    cut_x = int(round(diameter * 0.30))
    cut_y = -int(round(diameter * 0.10))
    ImageDraw.Draw(cut).ellipse(
        (cut_x, cut_y, cut_x + cut_size, cut_y + cut_size), fill=255
    )
    crescent_mask = ImageChops.subtract(mask, cut)
    moon = Image.new("RGBA", (diameter, diameter), color + (0,))
    moon.putalpha(crescent_mask)
    return moon


@functools.lru_cache(maxsize=8)
def _tile_spans(total_pixels: int, count: int) -> tuple[tuple[int, int], ...]:
    """Partition ``total_pixels`` into contiguous inclusive spans.

    Every rendered row has start = previous end + 1, so the buttons touch
    exactly and leave no hairlines even before the LANCZOS downscale.
    """

    boundaries = [round(index * total_pixels / count) for index in range(count + 1)]
    return tuple(
        (boundaries[index], boundaries[index + 1] - 1) for index in range(count)
    )


def _draw_fidget_grid(
    draw: ImageDraw.ImageDraw,
    pointer: tuple[float, float] | None,
    ripples: list[tuple[float, float, float]],
    now: float,
    pointer_strength: float = 1.0,
) -> None:
    """Draw an edge-to-edge, gapless mosaic of 96 x 64 tiny buttons.

    The buttons tile the whole card but are fully transparent at rest, so they
    leave the dark gradient uninterrupted. The pointer or a ripple gives each
    tile colour and brightness in a smooth falloff, revealing a lit mosaic
    that makes the background itself seem to respond.
    """

    columns = []
    for column, (left, right) in enumerate(
        _tile_spans(CARD_WIDTH * SCALE, GRID_COLUMNS)
    ):
        cx = (left + right + 1) / (2.0 * SCALE)
        accent = _accent_at(cx)
        hot_base = _mix(accent, WHITE, 0.24)
        columns.append((left, right, cx, hot_base))
    rows = [
        (
            top,
            bottom,
            (top + bottom + 1) / (2.0 * SCALE),
            row * 11,
        )
        for row, (top, bottom) in enumerate(
            _tile_spans(CARD_HEIGHT * SCALE, GRID_ROWS)
        )
    ]

    # Resolve the active ripple geometry once instead of for every tile.
    bands: list[tuple[float, float, float, float]] = []
    for ripple_x, ripple_y, started in ripples:
        age = now - started
        if not 0.0 <= age < RIPPLE_LIFETIME:
            continue
        progress = age / RIPPLE_LIFETIME
        ring_radius = 18.0 + 168.0 * (1.0 - (1.0 - progress) ** 2)
        bands.append(
            (ripple_x, ripple_y, ring_radius, (1.0 - progress) ** 1.25)
        )

    hypot = math.hypot
    exponential = math.exp
    px, py = pointer if pointer is not None else (0.0, 0.0)
    for top, bottom, cy, row_mod in rows:
        for column, (left, right, cx, hot_base) in enumerate(columns):
            boost = 0.0
            if pointer is not None:
                near = 1.0 - hypot(cx - px, cy - py) / GLOW_RADIUS
                if near > 0.0:
                    boost = (near**1.65) * pointer_strength
            for ripple_x, ripple_y, ring_radius, band_strength in bands:
                distance = hypot(cx - ripple_x, cy - ripple_y)
                band = exponential(-(((distance - ring_radius) / 11.0) ** 2))
                band_boost = 0.95 * band * band_strength
                if band_boost > boost:
                    boost = band_boost

            # Completely transparent at rest: the gradient is uninterrupted
            # until the pointer or a ripple gives these buttons some light.
            quiet = ((column * 7 + row_mod) % 5 - 2) * 5
            alpha = max(0, min(220, int((164 + quiet) * boost)))
            if alpha <= 0:
                continue
            color = _mix(hot_base, WHITE, 0.34 * boost)
            draw.rectangle(
                (left, top, right, bottom),
                fill=color + (alpha,),
            )


def _draw_ripples(
    draw: ImageDraw.ImageDraw,
    ripples: list[tuple[float, float, float]],
    now: float,
) -> None:
    for ripple_x, ripple_y, started in ripples:
        age = now - started
        if not 0.0 <= age < RIPPLE_LIFETIME:
            continue
        progress = age / RIPPLE_LIFETIME
        ease = 1.0 - (1.0 - progress) ** 2
        radius = 18.0 + 168.0 * ease
        fade = (1.0 - progress) ** 1.7
        bbox = (
            int((ripple_x - radius) * SCALE),
            int((ripple_y - radius) * SCALE),
            int((ripple_x + radius) * SCALE),
            int((ripple_y + radius) * SCALE),
        )
        draw.ellipse(
            bbox,
            outline=(211, 226, 255, int(165 * fade)),
            width=max(1, int((2.4 + 1.4 * fade) * SCALE)),
        )
        outer = (
            bbox[0] - 4 * SCALE,
            bbox[1] - 4 * SCALE,
            bbox[2] + 4 * SCALE,
            bbox[3] + 4 * SCALE,
        )
        draw.ellipse(
            outer,
            outline=(154, 169, 255, int(46 * fade)),
            width=max(1, int(4.0 * SCALE * fade + 1)),
        )


@functools.lru_cache(maxsize=64)
def _primary_pill(width: int, height: int, state: str) -> Image.Image:
    width_2x, height_2x = width * SCALE, height * SCALE
    if state == "disabled":
        start, end = (112, 131, 176), (81, 103, 155)
    elif state == "hover":
        start, end = (207, 190, 255), (150, 205, 255)
    elif state == "pressed":
        start, end = (139, 100, 246), (82, 138, 246)
    else:
        start, end = (177, 151, 255), (112, 172, 255)

    gradient = Image.new("RGB", (width_2x, 1))
    gradient_pixels = gradient.load()
    for x in range(width_2x):
        gradient_pixels[x, 0] = _mix(start, end, x / max(1, width_2x - 1))
    gradient = gradient.resize((width_2x, height_2x))
    mask = Image.new("L", (width_2x, height_2x), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, width_2x - 1, height_2x - 1),
        radius=height_2x // 2,
        fill=255,
    )
    pill = Image.new("RGBA", (width_2x, height_2x), (0, 0, 0, 0))
    pill.paste(gradient, (0, 0), mask)

    # A little glossy top edge makes the primary action feel tactile.
    gloss = Image.new("RGBA", (width_2x, height_2x), (0, 0, 0, 0))
    gloss_draw = ImageDraw.Draw(gloss)
    for y in range(height_2x // 2):
        alpha = int((1.0 - y / (height_2x / 2.0)) * 32)
        gloss_draw.line((0, y, width_2x, y), fill=(255, 255, 255, alpha))
    gloss_alpha = ImageChops.multiply(gloss.getchannel("A"), mask)
    gloss.putalpha(gloss_alpha)
    return Image.alpha_composite(pill, gloss)


@functools.lru_cache(maxsize=16)
def _secondary_pill(width: int, height: int, state: str) -> Image.Image:
    width_2x, height_2x = width * SCALE, height * SCALE
    if state == "pressed":
        fill, outline = (255, 255, 255, 68), (197, 247, 255, 165)
    elif state == "hover":
        fill, outline = (255, 255, 255, 48), (190, 244, 255, 145)
    else:
        fill, outline = (255, 255, 255, 22), (218, 233, 255, 82)
    pill = Image.new("RGBA", (width_2x, height_2x), (0, 0, 0, 0))
    ImageDraw.Draw(pill).rounded_rectangle(
        (1, 1, width_2x - 2, height_2x - 2),
        radius=height_2x // 2,
        fill=fill,
        outline=outline,
        width=max(1, int(1.2 * SCALE)),
    )
    return pill


@dataclass(frozen=True)
class CardContent:
    title: str
    body: str
    countdown: str
    primary_label: str = "Shut down now"
    secondary_label: str | None = "Hide"
    eyebrow: str = "BEDTIME GUARDIAN  /  AFTER DARK"
    time_label: str = "10:00 PM"
    accent: tuple[int, int, int] = CYAN
    disabled_primary: bool = False


def _draw_tracked_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int, int],
    tracking: float,
) -> None:
    x, y = xy
    for character in text:
        draw.text((x, y), character, font=font, fill=fill, anchor="la")
        x += draw.textlength(character, font=font) + tracking


def _pill_layout(
    draw: ImageDraw.ImageDraw, content: CardContent
) -> dict[str, tuple[int, int, int, int] | None]:
    button_height = 40
    button_top = CARD_HEIGHT - 22 - button_height
    button_font = _font("seguisb.ttf", 11.5)
    primary_text_width = draw.textlength(content.primary_label, font=button_font) / SCALE
    primary_width = max(106, int(math.ceil(primary_text_width + 42)))
    primary_right = CARD_WIDTH - PADDING_X
    primary_left = primary_right - primary_width
    primary = (primary_left, button_top, primary_right, button_top + button_height)
    secondary: tuple[int, int, int, int] | None = None
    if content.secondary_label:
        secondary_text_width = draw.textlength(content.secondary_label, font=button_font) / SCALE
        secondary_width = max(65, int(math.ceil(secondary_text_width + 34)))
        secondary_right = primary_left - 10
        secondary = (
            secondary_right - secondary_width,
            button_top,
            secondary_right,
            button_top + button_height,
        )
    return {"primary": primary, "secondary": secondary}


@functools.lru_cache(maxsize=64)
def _cached_layout(content: CardContent) -> dict[str, tuple[int, int, int, int] | None]:
    probe = Image.new("RGB", (1, 1))
    return _pill_layout(ImageDraw.Draw(probe), content)


@functools.lru_cache(maxsize=64)
def _sheep_rect(
    content: CardContent,
) -> tuple[float, float, float, float] | None:
    """Return the sheep stage for this card variant.

    The roomy persistent preview aligns the enlarged stage with the first F
    horizontally, then centres it vertically in the open sky between the
    message text above and the top of the F glyph below. Compact warnings and
    timed previews use only the free gap after the countdown so its text and
    numbers stay fully readable.
    """

    layout = _cached_layout(content)
    button_lefts = [rect[0] for rect in layout.values() if rect is not None]
    if not button_lefts:
        return None
    button_left = min(button_lefts)
    right = button_left - 13.0
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    if content.countdown == PERSISTENT_PREVIEW_COUNTDOWN:
        left = SHEEP_STRIP_LEFT
        body_box = probe.multiline_textbbox(
            (PADDING_X * SCALE, 108 * SCALE),
            content.body,
            font=_font("segoeui.ttf", 13.2),
            spacing=5 * SCALE,
        )
        message_bottom = body_box[3] / SCALE
        countdown_font = _font("seguisb.ttf", 12.4)
        anchor_x = (PADDING_X + 15.0) * SCALE
        footer_center_y = (CARD_HEIGHT - 22 - 40 + 20) * SCALE
        glyph_box = probe.textbbox(
            (anchor_x, footer_center_y),
            content.countdown[0],
            font=countdown_font,
            anchor="lm",
        )
        glyph_top = glyph_box[1] / SCALE
        middle = (message_bottom + glyph_top) / 2.0
        top = middle - SHEEP_ENLARGED_HEIGHT / 2.0
        bottom = middle + SHEEP_ENLARGED_HEIGHT / 2.0
    else:
        text_width = (
            probe.textlength(content.countdown, font=_font("seguisb.ttf", 12.4))
            / SCALE
        )
        left = PADDING_X + 15.0 + text_width + 13.0
        top = SHEEP_COMPACT_TOP
        bottom = SHEEP_STRIP_BOTTOM
    if right - left < SHEEP_MIN_WIDTH:
        return None
    return (left, top, right, bottom)


def _render_sheep_layer(
    width_design: float,
    height_design: float,
    width_px: int,
    height_px: int,
    now: float,
) -> Image.Image:
    """Render one transparent frame of a sheep hopping over a fence.

    The animation lives only in this small RGBA layer.  Its background is
    genuinely transparent; every shape is drawn at the same 3x supersampling
    as the rest of the card and then reduced to the physical strip size.
    """

    s = SCALE
    # Lay out the scene in its original, comfortable 48-unit height, then let
    # the higher footer strip scale every shape uniformly.  That keeps the
    # leap geometry simple while making the sheep and fence larger together.
    natural_height = 48.0
    enlarge = height_design / natural_height
    draw_width = width_design / enlarge
    hi_width = max(1, int(round(draw_width * s)))
    hi_height = max(1, int(round(natural_height * s)))
    layer = Image.new("RGBA", (hi_width, hi_height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    # Put the shadow's lower edge exactly on the strip bottom, so the strip
    # bottom doubles as the bottom of the visible sheep animation.
    ground = natural_height - 2.2
    fence_x = draw_width / 2.0

    phase = (now / SHEEP_CYCLE_SECONDS) % 1.0
    if phase < 0.06:
        fade = phase / 0.06
    elif phase > 0.90:
        fade = max(0.0, (1.0 - phase) / 0.10)
    else:
        fade = 1.0
    progress = max(0.0, min(1.0, (phase - 0.06) / 0.76))
    arc = max(0.0, math.sin(math.pi * progress))
    jump = 15.0 * arc
    start_x = 18.0
    end_x = max(start_x + 8.0, draw_width - 23.0)
    sheep_x = start_x + (end_x - start_x) * progress
    sheep_y = ground - 10.5 - jump

    def tint(color: tuple[int, int, int], alpha: float = 255.0) -> tuple[int, int, int, int]:
        return color + (max(0, min(255, int(round(alpha * fade)))),)

    wool = (248, 249, 255)
    wool_shade = (207, 220, 255)
    face = (216, 211, 248)
    ear = (188, 180, 243)
    leg = (121, 128, 204)
    eye = (38, 31, 78)

    # A little midnight meadow: a mint-grass strip with varied blades and a
    # few tiny moonlit flowers.  It is transparent outside the blades, so the
    # purple sky shows straight through the stage.
    grass_colors = (
        (111, 224, 168),
        (153, 240, 187),
        (78, 188, 158),
        (189, 247, 203),
    )
    draw.line(
        ((3.0) * s, (ground + 0.65) * s, (draw_width - 3.0) * s, (ground + 0.65) * s),
        fill=(91, 196, 159, 175),
        width=max(1, int(round(0.8 * s))),
    )
    blade_x = 4.2
    blade_index = 0
    while blade_x < draw_width - 4.2:
        height = 1.9 + ((blade_index * 37 + 11) % 17) / 17.0 * 2.9
        lean = (((blade_index * 53 + 7) % 15) / 15.0 - 0.5) * 2.2
        color = grass_colors[blade_index % len(grass_colors)]
        alpha = 208 + ((blade_index * 13) % 3) * 13
        draw.polygon(
            (
                (blade_x - 0.55) * s,
                (ground + 0.72) * s,
                (blade_x + 0.55) * s,
                (ground + 0.72) * s,
                (blade_x + lean) * s,
                (ground - height) * s,
            ),
            fill=color + (alpha,),
        )
        if blade_index % 3 == 0:
            second_height = 1.4 + ((blade_index * 19 + 3) % 11) / 11.0 * 2.1
            second_lean = (((blade_index * 41 + 9) % 13) / 13.0 - 0.5) * 2.1
            draw.polygon(
                (
                    (blade_x + 0.75 - 0.42) * s,
                    (ground + 0.72) * s,
                    (blade_x + 0.75 + 0.42) * s,
                    (ground + 0.72) * s,
                    (blade_x + 0.75 + second_lean) * s,
                    (ground - second_height) * s,
                ),
                fill=grass_colors[(blade_index + 1) % len(grass_colors)] + (alpha,),
            )
        if blade_index % 11 == 4 and blade_index > 10:
            flower_x = blade_x + lean
            flower_y = ground - height - 0.1
            petal = (251, 240, 198) if blade_index % 22 == 4 else (229, 223, 255)
            for dx, dy in ((-0.62, 0.0), (0.62, 0.0), (0.0, -0.62), (0.0, 0.62)):
                draw.ellipse(
                    (
                        (flower_x + dx - 0.58) * s,
                        (flower_y + dy - 0.58) * s,
                        (flower_x + dx + 0.58) * s,
                        (flower_y + dy + 0.58) * s,
                    ),
                    fill=petal + (226,),
                )
            draw.ellipse(
                (
                    (flower_x - 0.55) * s,
                    (flower_y - 0.55) * s,
                    (flower_x + 0.55) * s,
                    (flower_y + 0.55) * s,
                ),
                fill=(255, 205, 133, 240),
            )
        blade_x += 2.7 + ((blade_index * 29 + 5) % 9) / 9.0 * 1.25
        blade_index += 1

    # Soft ground shadow, drawn first so fence and sheep sit neatly above it.
    if fade > 0.01:
        shadow_alpha = 70.0 * fade * (1.0 - 0.55 * arc)
        draw.ellipse(
            (
                (sheep_x - 10.0) * s,
                (ground - 0.7) * s,
                (sheep_x + 10.0) * s,
                (ground + 2.2) * s,
            ),
            fill=(8, 10, 43, int(shadow_alpha)),
        )

    # A little moonlit fence: glow pass, rails, then posts.
    for alpha, width_factor, color in (
        (34, 4.8, (126, 140, 255)),
        (222, 1.9, (189, 199, 255)),
    ):
        draw.line(
            ((fence_x - 13.0) * s, (ground - 8.0) * s, (fence_x + 13.0) * s, (ground - 8.0) * s),
            fill=color + (alpha,),
            width=max(1, int(round(width_factor * s))),
        )
        draw.line(
            ((fence_x - 13.0) * s, (ground - 4.0) * s, (fence_x + 13.0) * s, (ground - 4.0) * s),
            fill=color + (alpha,),
            width=max(1, int(round(width_factor * s))),
        )
        for post_x in (fence_x - 9.0, fence_x + 9.0):
            draw.line(
                (post_x * s, (ground - 12.0) * s, post_x * s, ground * s),
                fill=color + (alpha,),
                width=max(1, int(round(width_factor * s))),
            )
    for post_x in (fence_x - 9.0, fence_x + 9.0):
        draw.ellipse(
            (
                (post_x - 1.6) * s,
                (ground - 13.5) * s,
                (post_x + 1.6) * s,
                (ground - 10.3) * s,
            ),
            fill=(228, 235, 255, 228),
        )

    if fade > 0.01:
        # Four little legs in a leaping pose, swinging further apart in the air.
        swing = 3.4 * arc
        for offset, direction in ((-6.3, -1.0), (-2.6, -0.65), (2.6, 0.65), (6.0, 1.0)):
            foot_x = sheep_x + offset + direction * swing
            foot_y = sheep_y + 10.2
            draw.line(
                (
                    (sheep_x + offset) * s,
                    (sheep_y + 4.4) * s,
                    foot_x * s,
                    foot_y * s,
                ),
                fill=tint(leg, 248),
                width=max(1, int(round(1.8 * s))),
            )
            draw.ellipse(
                (
                    (foot_x - 1.15) * s,
                    (foot_y - 0.9) * s,
                    (foot_x + 1.15) * s,
                    (foot_y + 1.1) * s,
                ),
                fill=tint((86, 91, 169), 245),
            )

        # Fluffy tail and a cloud-like body made of overlapping wool circles.
        draw.ellipse(
            (
                (sheep_x - 14.8) * s,
                (sheep_y - 3.8) * s,
                (sheep_x - 8.2) * s,
                (sheep_y + 2.8) * s,
            ),
            fill=tint(wool, 255),
        )
        draw.ellipse(
            (
                (sheep_x - 10.0) * s,
                (sheep_y - 2.0) * s,
                (sheep_x + 9.0) * s,
                (sheep_y + 8.5) * s,
            ),
            fill=tint(wool_shade, 255),
        )
        for dx, dy, radius in (
            (-8.0, -2.0, 5.0),
            (-4.2, -5.2, 5.4),
            (1.0, -5.8, 6.0),
            (6.0, -4.4, 5.5),
            (9.2, -1.2, 4.5),
            (-1.5, 0.4, 6.7),
            (3.8, 1.4, 5.4),
        ):
            draw.ellipse(
                (
                    (sheep_x + dx - radius) * s,
                    (sheep_y + dy - radius) * s,
                    (sheep_x + dx + radius) * s,
                    (sheep_y + dy + radius) * s,
                ),
                fill=tint(wool, 255),
            )
        # Soft blue fleece dimples for a bit of hand-drawn texture.
        for dx, dy, radius in ((-4.2, -1.0, 0.85), (2.2, -1.8, 0.95), (6.6, 1.6, 0.8)):
            draw.ellipse(
                (
                    (sheep_x + dx - radius) * s,
                    (sheep_y + dy - radius) * s,
                    (sheep_x + dx + radius) * s,
                    (sheep_y + dy + radius) * s,
                ),
                fill=tint((196, 211, 251), 200),
            )

        # Ear, face, eye, snout, rosy cheek and a woolly forelock.
        draw.ellipse(
            (
                (sheep_x + 5.7) * s,
                (sheep_y - 11.3) * s,
                (sheep_x + 12.0) * s,
                (sheep_y - 5.8) * s,
            ),
            fill=tint(ear, 255),
        )
        draw.ellipse(
            (
                (sheep_x + 7.4) * s,
                (sheep_y - 8.8) * s,
                (sheep_x + 18.0) * s,
                (sheep_y + 0.8) * s,
            ),
            fill=tint(face, 255),
        )
        draw.ellipse(
            (
                (sheep_x + 13.5) * s,
                (sheep_y - 5.8) * s,
                (sheep_x + 15.2) * s,
                (sheep_y - 4.0) * s,
            ),
            fill=tint(eye, 255),
        )
        draw.ellipse(
            (
                (sheep_x + 14.25) * s,
                (sheep_y - 5.55) * s,
                (sheep_x + 14.9) * s,
                (sheep_y - 4.9) * s,
            ),
            fill=tint((252, 252, 255), 245),
        )
        draw.ellipse(
            (
                (sheep_x + 15.7) * s,
                (sheep_y - 3.5) * s,
                (sheep_x + 18.0) * s,
                (sheep_y - 1.6) * s,
            ),
            fill=tint((125, 111, 166), 238),
        )
        draw.ellipse(
            (
                (sheep_x + 12.2) * s,
                (sheep_y - 2.3) * s,
                (sheep_x + 15.0) * s,
                (sheep_y + 0.3) * s,
            ),
            fill=tint((236, 190, 227), 155),
        )
        for dx, dy, radius in ((6.7, -8.0, 3.7), (10.5, -9.0, 3.4), (12.3, -7.2, 2.6)):
            draw.ellipse(
                (
                    (sheep_x + dx - radius) * s,
                    (sheep_y + dy - radius) * s,
                    (sheep_x + dx + radius) * s,
                    (sheep_y + dy + radius) * s,
                ),
                fill=tint(wool, 255),
            )

        # A few tiny lavender sparkle motes trail the leap.
        if 0.16 < progress < 0.84:
            for dx, dy, radius, sparkle_phase in (
                (-17.0, 2.0, 1.7, 0.6),
                (-21.0, -2.5, 1.25, 2.2),
                (-16.0, -5.0, 1.0, 4.1),
            ):
                twinkle = 0.62 + 0.38 * math.sin(now * 5.2 + sparkle_phase)
                draw.polygon(
                    _sparkle_points(
                        sheep_x + dx,
                        sheep_y + dy,
                        radius * twinkle,
                        core=0.24,
                    ),
                    fill=(225, 234, 255, int(210 * fade * arc * twinkle)),
                )

    return layer.resize((width_px, height_px), Image.Resampling.LANCZOS)


def _sheep_box(
    content: CardContent,
    width_px: int,
    height_px: int,
) -> tuple[int, int, int, int] | None:
    rect = _sheep_rect(content)
    if rect is None:
        return None
    scale_x = width_px / CARD_WIDTH
    scale_y = height_px / CARD_HEIGHT
    x0 = max(0, int(round(rect[0] * scale_x)))
    y0 = max(0, int(round(rect[1] * scale_y)))
    x1 = min(width_px, int(round(rect[2] * scale_x)))
    y1 = min(height_px, int(round(rect[3] * scale_y)))
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    return (x0, y0, x1, y1)


def _overlay_sheep(
    frame: Image.Image,
    content: CardContent,
    now: float,
) -> Image.Image:
    """Return a copy of a rendered RGB card with the current sheep frame."""

    box = _sheep_box(content, frame.width, frame.height)
    if box is None:
        return frame
    x0, y0, x1, y1 = box
    width_px, height_px = x1 - x0, y1 - y0
    layer = _render_sheep_layer(
        width_px / (frame.width / CARD_WIDTH),
        height_px / (frame.height / CARD_HEIGHT),
        width_px,
        height_px,
        now,
    )
    under = frame.crop(box).convert("RGBA")
    strip = Image.alpha_composite(under, layer).convert("RGB")
    result = frame.copy()
    result.paste(strip, (x0, y0))
    return result


def _button_state(name: str, hovered: str | None, pressed: str | None) -> str:
    if pressed == name:
        return "pressed"
    if hovered == name:
        return "hover"
    return "normal"


@functools.lru_cache(maxsize=16)
def _ui_layer(
    content: CardContent,
    hover_button: str | None,
    pressed_button: str | None,
) -> Image.Image:
    """Draw text, pills and border once per content/hover state.

    The pointer glow and fidget grid sit underneath this transparent layer, so
    caching it keeps the pointer-follow animation fast without sacrificing the
    3x supersampled artwork.
    """

    ui = Image.new("RGBA", (CARD_WIDTH * SCALE, CARD_HEIGHT * SCALE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ui)
    left = PADDING_X * SCALE
    right = (CARD_WIDTH - PADDING_X) * SCALE

    # Soft rounded border inside the mask.
    draw.rounded_rectangle(
        (SCALE, SCALE, CARD_WIDTH * SCALE - SCALE - 1, CARD_HEIGHT * SCALE - SCALE - 1),
        radius=(CORNER_RADIUS - 1) * SCALE,
        outline=(191, 220, 255, 48),
        width=SCALE,
    )

    eyebrow_font = _font("segoeuib.ttf", 8.6)
    clock_font = _font("seguisb.ttf", 10.5)
    title_font = _font("segoeuib.ttf", 29.0)
    body_font = _font("segoeui.ttf", 13.2)
    countdown_font = _font("seguisb.ttf", 12.4)
    button_font = _font("seguisb.ttf", 11.5)

    header_top = 23 * SCALE
    _draw_tracked_text(
        draw,
        (left, header_top),
        content.eyebrow,
        eyebrow_font,
        (199, 188, 255, 255),
        tracking=1.15 * SCALE,
    )
    clock_width = draw.textlength(content.time_label, font=clock_font)
    # A little crescent moon sits between the title eyebrow and the clock, with
    # a tiny star resting in its open side.
    moon_size = 18.0
    moon_tile = int(round(moon_size * SCALE))
    moon_left = int(right - clock_width - 8 * SCALE - moon_tile)
    moon_top = int(header_top - 2 * SCALE)
    halo_radius = moon_tile * 0.68
    moon_center_x = moon_left + moon_tile / 2.0
    moon_center_y = moon_top + moon_tile / 2.0
    draw.ellipse(
        (
            moon_center_x - halo_radius,
            moon_center_y - halo_radius,
            moon_center_x + halo_radius,
            moon_center_y + halo_radius,
        ),
        fill=(168, 186, 255, 24),
    )
    ui.alpha_composite(
        _crescent_tile(moon_size, (246, 238, 212)), (moon_left, moon_top)
    )
    draw.polygon(
        _sparkle_points(
            (moon_left + moon_tile * 0.98) / SCALE,
            (moon_top - 1 * SCALE) / SCALE,
            2.0,
            core=0.23,
        ),
        fill=(252, 240, 202, 236),
    )
    draw.text(
        (right - clock_width, header_top - 1 * SCALE),
        content.time_label,
        font=clock_font,
        fill=(227, 237, 255, 242),
    )

    title_top = 56 * SCALE
    draw.text(
        (left + 1 * SCALE, title_top + 2 * SCALE),
        content.title,
        font=title_font,
        fill=(4, 9, 28, 165),
    )
    draw.text(
        (left, title_top),
        content.title,
        font=title_font,
        fill=TEXT + (255,),
    )

    body_top = 108 * SCALE
    draw.multiline_text(
        (left + 1 * SCALE, body_top + 2 * SCALE),
        content.body,
        font=body_font,
        fill=(4, 9, 28, 120),
        spacing=5 * SCALE,
    )
    draw.multiline_text(
        (left, body_top),
        content.body,
        font=body_font,
        fill=BODY + (246,),
        spacing=5 * SCALE,
    )

    layout = _pill_layout(draw, content)
    button_top = CARD_HEIGHT - 22 - 40
    for name, label in (
        ("secondary", content.secondary_label),
        ("primary", content.primary_label),
    ):
        rect = layout[name]
        if rect is None or label is None:
            continue
        x0, y0, x1, y1 = rect
        width, height = x1 - x0, y1 - y0
        state = _button_state(name, hover_button, pressed_button)
        if name == "primary" and content.disabled_primary:
            state = "disabled"

        # Subtle shadow under each pill.
        draw.rounded_rectangle(
            (x0 * SCALE, (y0 + 2) * SCALE, x1 * SCALE, (y1 + 2) * SCALE),
            radius=(height // 2) * SCALE,
            fill=(1, 4, 16, 86),
        )
        if name == "primary":
            pill = _primary_pill(width, height, state)
        else:
            pill = _secondary_pill(width, height, state)
        offset_y = SCALE if state == "pressed" else 0
        ui.alpha_composite(pill, (x0 * SCALE, y0 * SCALE + offset_y))
        if name == "primary":
            label_color = (
                (225, 240, 250, 180) if state == "disabled" else (5, 19, 33, 255)
            )
        else:
            label_color = (225, 237, 255, 245)
        draw.text(
            ((x0 + x1) * SCALE / 2, (y0 + y1) * SCALE / 2 + offset_y),
            label,
            font=button_font,
            fill=label_color,
            anchor="mm",
        )

    # Countdown label + a little glowing status dot.
    footer_center_y = (button_top + 20) * SCALE
    dot_color = content.accent
    dot_radius = 3.0 * SCALE
    draw.ellipse(
        (
            left - dot_radius,
            footer_center_y - dot_radius,
            left + dot_radius,
            footer_center_y + dot_radius,
        ),
        fill=dot_color + (255,),
    )
    draw.ellipse(
        (
            left - dot_radius - 4 * SCALE,
            footer_center_y - dot_radius - 4 * SCALE,
            left + dot_radius + 4 * SCALE,
            footer_center_y + dot_radius + 4 * SCALE,
        ),
        outline=dot_color + (46,),
        width=max(1, SCALE),
    )
    draw.text(
        (left + 15 * SCALE, footer_center_y),
        content.countdown,
        font=countdown_font,
        fill=content.accent + (255,),
        anchor="lm",
    )
    return ui


def render_card(
    content: CardContent,
    *,
    pointer: tuple[float, float] | None = None,
    hover_button: str | None = None,
    pressed_button: str | None = None,
    ripples: list[tuple[float, float, float]] | None = None,
    now: float | None = None,
    output_size: tuple[int, int] | None = None,
    glow_strength: float = 1.0,
    include_sheep: bool = True,
    sheep_now: float | None = None,
) -> tuple[Image.Image, dict[str, tuple[int, int, int, int] | None]]:
    """Render the complete warning card as an RGB image.

    Geometry is expressed in 516 x 336 design units.  ``output_size`` lets the
    window render directly at its physical pixel size (for example 645 x 420
    at 125% Windows scaling) so no OS bitmap stretching is needed.

    The pointer glow and fidget field are part of the same image, so the mouse
    does not need to be over a real Tk button for light to follow it.
    """

    if ripples is None:
        ripples = []
    if now is None:
        now = time.monotonic()
    target_size = output_size or (CARD_WIDTH, CARD_HEIGHT)
    if target_size[0] <= 0 or target_size[1] <= 0:
        raise ValueError("output_size must contain positive integers")
    glow_strength = max(0.0, min(1.0, float(glow_strength)))

    frame = _background_hi().copy()
    accent = _accent_at(pointer[0]) if pointer is not None else CYAN
    if pointer is not None and glow_strength > 0.0:
        frame = _add_pointer_glow(frame, pointer, accent, glow_strength)

    fx = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    fx_draw = ImageDraw.Draw(fx)
    _draw_fidget_grid(fx_draw, pointer, ripples, now, glow_strength)
    _draw_stars(fx_draw, now)
    if ripples:
        _draw_ripples(fx_draw, ripples, now)
    frame = Image.alpha_composite(frame, fx)

    frame = Image.alpha_composite(
        frame, _ui_layer(content, hover_button, pressed_button)
    )
    # Opaque RGB needs one fewer channel through the costly LANCZOS pass.  A
    # final mask composite gives the same antialiased rounded corners.
    resized = frame.convert("RGB").resize(
        target_size, Image.Resampling.LANCZOS, reducing_gap=1.0
    )
    key = Image.new("RGB", target_size, KEY_RGB)
    final = Image.composite(resized, key, _rounded_mask(target_size))
    if include_sheep:
        final = _overlay_sheep(
            final, content, now if sheep_now is None else sheep_now
        )
    return final, _cached_layout(content)


def _primary_work_area() -> tuple[int, int, int, int] | None:
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        rect = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(
            0x0030, 0, ctypes.byref(rect), 0
        ):
            return (
                int(rect.left),
                int(rect.top),
                int(rect.right - rect.left),
                int(rect.bottom - rect.top),
            )
    except Exception:
        pass
    return None


def _enable_dpi_awareness() -> None:
    """Let Tk size the window in real pixels on the high-DPI primary display."""

    if os.name != "nt":
        return
    try:
        import ctypes

        # PROCESS_PER_MONITOR_DPI_AWARE.  If Tk already set an awareness value,
        # Windows refuses this call harmlessly and the window still works.
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            import ctypes

            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _display_scale(root: Any) -> float:
    if os.name == "nt":
        try:
            import ctypes

            dpi = int(ctypes.windll.user32.GetDpiForSystem())
            if dpi > 0:
                return max(1.0, dpi / 96.0)
        except Exception:
            pass
    try:
        return max(1.0, float(root.winfo_fpixels("1i")) / 96.0)
    except Exception:
        return 1.0


class FidgetCard:
    """Tk window + event handling for the custom drawn card."""

    def __init__(
        self,
        *,
        deadline_epoch: float,
        preview: bool = False,
        preview_until_close: bool = False,
        grace_seconds: float = 600.0,
        warning_label: str = "9:55 PM",
        shutdown_label: str = "10:00 PM",
        on_shutdown: Callable[[], bool] | None = None,
        on_alert: Callable[[], None] | None = None,
    ) -> None:
        import tkinter as tk
        from PIL import ImageTk

        self.tk = tk
        self._ImageTk = ImageTk
        self.deadline_epoch = float(deadline_epoch)
        self.preview = preview
        self.preview_until_close = preview_until_close
        self.grace_seconds = float(grace_seconds)
        self.warning_label = warning_label
        self.shutdown_label = shutdown_label
        self.on_shutdown = on_shutdown
        self.on_alert = on_alert
        self.target_pointer: tuple[float, float] | None = None
        self.pointer: tuple[float, float] | None = None
        self.glow_strength = 0.0
        self.hover_button: str | None = None
        self.pressed_button: str | None = None
        self.ripples: list[tuple[float, float, float]] = []
        self.layout: dict[str, tuple[int, int, int, int] | None] = {
            "primary": None,
            "secondary": None,
        }
        self.mode = "preview" if preview else "countdown"
        self.alert_fired = False
        self._photo: Any = None
        self._image_item: int | None = None
        self._base_frame: Image.Image | None = None
        self._sheep_photo: Any = None
        self._sheep_item: int | None = None
        self._sheep_job: str | None = None
        self._render_job: str | None = None
        self._ripple_job: str | None = None
        self._hover_job: str | None = None
        self._hover_last_tick: float | None = None
        self._tick_job: str | None = None

        _enable_dpi_awareness()
        self.root = tk.Tk()
        self.display_scale = _display_scale(self.root)
        self.pixel_width = max(1, int(round(CARD_WIDTH * self.display_scale)))
        self.pixel_height = max(1, int(round(CARD_HEIGHT * self.display_scale)))
        self.scale_x = self.pixel_width / CARD_WIDTH
        self.scale_y = self.pixel_height / CARD_HEIGHT
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.configure(background=KEY_COLOR)
        self.root.attributes("-topmost", True)
        try:
            self.root.attributes("-toolwindow", True)
        except tk.TclError:
            pass
        try:
            self.root.attributes("-transparentcolor", KEY_COLOR)
        except tk.TclError:
            pass

        area = _primary_work_area()
        if area is None:
            area = (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        left, top, area_width, area_height = area
        margin = int(round(18 * self.display_scale))
        x = left + max(0, area_width - self.pixel_width - margin)
        y = top + max(0, area_height - self.pixel_height - margin)
        self.root.geometry(
            f"{self.pixel_width}x{self.pixel_height}+{x}+{y}"
        )

        self.canvas = tk.Canvas(
            self.root,
            width=self.pixel_width,
            height=self.pixel_height,
            background=KEY_COLOR,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", self._on_leave)
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.root.bind("<Escape>", lambda _event: self.close())

        self.title = ""
        self.body = ""
        self.countdown = ""
        self.primary_label = "Close" if preview else "Shut down now"
        self.secondary_label = None if preview else "Hide"
        self.eyebrow = (
            "BEDTIME GUARDIAN  /  TEST PREVIEW"
            if preview
            else "BEDTIME GUARDIAN  /  AFTER DARK"
        )
        self.accent = CYAN
        self.disabled_primary = False
        self._update_copy()
        self._render_now()
        self.root.deiconify()
        self.root.update_idletasks()
        self.canvas.configure(cursor="arrow")
        self.root.lift()
        if self.on_alert is not None:
            self.on_alert()
        self._schedule_tick()
        self._schedule_sheep()

    # ------------------------------------------------------------------ copy
    def _update_copy(self) -> bool:
        """Update the text for the current time.  Returns True if changed."""

        if self.mode in ("shutting", "shutdown_failed"):
            return False
        old = (self.title, self.body, self.countdown)
        wall_now = time.time()
        remaining = self.deadline_epoch - wall_now
        if self.preview:
            self.mode = "preview"
            self.title = "Bedtime warning preview"
            self.body = (
                f"At {self.warning_label} this card warns you before the "
                f"{self.shutdown_label} shutdown.\n"
                "No shutdown is scheduled by this preview."
            )
            if self.preview_until_close:
                self.countdown = PERSISTENT_PREVIEW_COUNTDOWN
            else:
                if remaining <= 0:
                    self.close()
                    return False
                seconds = max(0, int(math.ceil(remaining)))
                minutes_part, seconds_part = divmod(seconds, 60)
                self.countdown = (
                    f"Preview closes in {minutes_part:02d}:{seconds_part:02d}"
                )
            self.accent = CYAN
            return old != (self.title, self.body, self.countdown)

        if remaining <= 0:
            if wall_now > self.deadline_epoch + self.grace_seconds:
                # Matches the daemon: a sleep that lasts past the catch-up
                # window must not leave a stale "shutting down" card all day.
                self.close()
                return False
            self.mode = "expired"
            self.title = f"It's {self.shutdown_label}"
            self.body = (
                "Your laptop should be shutting down now.\n"
                "If it is still on, save your work and shut it down."
            )
            self.countdown = "Time to shut down"
            self.accent = WARNING
            if not self.alert_fired:
                self.alert_fired = True
                if self.on_alert is not None:
                    self.on_alert()
        else:
            seconds = max(0, int(math.ceil(remaining)))
            minutes_part, seconds_part = divmod(seconds, 60)
            self.mode = "countdown"
            minutes_left = max(1, math.ceil(remaining / 60.0))
            minute_word = "minute" if minutes_left == 1 else "minutes"
            self.title = f"Bedtime in {minutes_left} {minute_word}"
            self.body = (
                f"Your laptop will shut down automatically at "
                f"{self.shutdown_label}.\n"
                "Save your work now."
            )
            self.countdown = f"Shuts down in {minutes_part:02d}:{seconds_part:02d}"
            self.accent = CYAN
        return old != (self.title, self.body, self.countdown)

    def _schedule_tick(self) -> None:
        self._tick_job = self.root.after(160, self._tick)

    def _tick(self) -> None:
        self._tick_job = None
        try:
            if not self.root.winfo_exists():
                return
            changed = self._update_copy()
            if changed:
                self._render_now()
            self._schedule_tick()
        except self.tk.TclError:
            pass

    # -------------------------------------------------------------- rendering
    def _content(self) -> CardContent:
        return CardContent(
            title=self.title,
            body=self.body,
            countdown=self.countdown,
            primary_label=self.primary_label,
            secondary_label=self.secondary_label,
            eyebrow=self.eyebrow,
            time_label=self.shutdown_label,
            accent=self.accent,
            disabled_primary=self.disabled_primary,
        )

    def _render_now(self) -> None:
        try:
            image, layout = render_card(
                self._content(),
                pointer=self.pointer,
                hover_button=self.hover_button,
                pressed_button=self.pressed_button,
                ripples=self.ripples,
                output_size=(self.pixel_width, self.pixel_height),
                glow_strength=self.glow_strength,
                include_sheep=False,
            )
            self.layout = layout
            self._base_frame = image
            self._photo = self._ImageTk.PhotoImage(image, master=self.root)
            if self._image_item is None:
                self._image_item = self.canvas.create_image(
                    0, 0, anchor="nw", image=self._photo
                )
            else:
                self.canvas.itemconfigure(self._image_item, image=self._photo)
            self._refresh_sheep_overlay(time.monotonic())
            # Animation callbacks can otherwise keep Tk's timer queue busy
            # enough that its lower-priority idle redraw never runs between
            # frames.  Present each rendered frame before scheduling the next.
            self.root.update_idletasks()
        except self.tk.TclError:
            pass

    def _schedule_sheep(self) -> None:
        if self._sheep_job is not None:
            return
        try:
            self._sheep_job = self.root.after(SHEEP_FRAME_MS, self._sheep_tick)
        except self.tk.TclError:
            self._sheep_job = None

    def _refresh_sheep_overlay(self, now: float) -> None:
        """Update only the small sheep strip PhotoImage above the base card."""

        if self._base_frame is None:
            return
        content = self._content()
        box = _sheep_box(content, self._base_frame.width, self._base_frame.height)
        if box is None:
            if self._sheep_item is not None:
                self.canvas.itemconfigure(self._sheep_item, state="hidden")
            return
        x0, y0, x1, y1 = box
        width_px, height_px = x1 - x0, y1 - y0
        layer = _render_sheep_layer(
            width_px / (self._base_frame.width / CARD_WIDTH),
            height_px / (self._base_frame.height / CARD_HEIGHT),
            width_px,
            height_px,
            now,
        )
        under = self._base_frame.crop(box).convert("RGBA")
        strip = Image.alpha_composite(under, layer).convert("RGB")
        self._sheep_photo = self._ImageTk.PhotoImage(strip, master=self.root)
        if self._sheep_item is None:
            self._sheep_item = self.canvas.create_image(
                x0, y0, anchor="nw", image=self._sheep_photo
            )
        else:
            self.canvas.coords(self._sheep_item, x0, y0)
            self.canvas.itemconfigure(
                self._sheep_item, image=self._sheep_photo, state="normal"
            )

    def _sheep_tick(self) -> None:
        self._sheep_job = None
        try:
            if not self.root.winfo_exists():
                return
            self._refresh_sheep_overlay(time.monotonic())
            self.root.update_idletasks()
            self._sheep_job = self.root.after(SHEEP_FRAME_MS, self._sheep_tick)
        except self.tk.TclError:
            self._sheep_job = None

    def _request_render(self, delay_ms: int = 18) -> None:
        if self._render_job is not None:
            return
        try:
            self._render_job = self.root.after(delay_ms, self._deferred_render)
        except self.tk.TclError:
            self._render_job = None

    def _deferred_render(self) -> None:
        self._render_job = None
        self._render_now()

    # ---------------------------------------------------------------- pointer
    def _inside(self, name: str, point: tuple[float, float]) -> bool:
        rect = self.layout.get(name)
        if rect is None:
            return False
        x, y = point
        x0, y0, x1, y1 = rect
        return x0 <= x <= x1 and y0 <= y <= y1

    def _button_at(self, point: tuple[float, float]) -> str | None:
        for name in ("primary", "secondary"):
            if self._inside(name, point):
                return name
        return None

    def _update_cursor(self) -> None:
        if self.pointer is None:
            cursor = "arrow"
        elif self.hover_button is not None:
            cursor = "hand2"
        else:
            cursor = "spraycan"
        try:
            self.canvas.configure(cursor=cursor)
        except self.tk.TclError:
            pass

    def _to_design(self, event: Any) -> tuple[float, float]:
        return (float(event.x) / self.scale_x, float(event.y) / self.scale_y)

    def _ensure_hover_animation(self) -> None:
        if self._hover_job is not None:
            return
        self._hover_last_tick = time.monotonic()
        try:
            self._hover_job = self.root.after(HOVER_FRAME_MS, self._hover_tick)
        except self.tk.TclError:
            self._hover_job = None

    def _hover_tick(self) -> None:
        """Ease the light toward the pointer, then fade it out on leave."""

        self._hover_job = None
        try:
            if not self.root.winfo_exists():
                return
        except self.tk.TclError:
            return
        now = time.monotonic()
        previous = self._hover_last_tick
        self._hover_last_tick = now
        dt = 0.016 if previous is None else max(0.001, min(0.12, now - previous))

        if self.target_pointer is not None:
            if self.pointer is None:
                self.pointer = self.target_pointer
            else:
                follow = 1.0 - math.exp(-dt / HOVER_FOLLOW_TAU)
                self.pointer = (
                    self.pointer[0]
                    + (self.target_pointer[0] - self.pointer[0]) * follow,
                    self.pointer[1]
                    + (self.target_pointer[1] - self.pointer[1]) * follow,
                )
            fade = 1.0 - math.exp(-dt / HOVER_FADE_IN_TAU)
            self.glow_strength += (1.0 - self.glow_strength) * fade
            distance = math.hypot(
                self.pointer[0] - self.target_pointer[0],
                self.pointer[1] - self.target_pointer[1],
            )
            settled = self.glow_strength >= 0.985 and distance <= 0.35
            if settled:
                self.pointer = self.target_pointer
                self.glow_strength = 1.0
        else:
            fade = 1.0 - math.exp(-dt / HOVER_FADE_OUT_TAU)
            self.glow_strength -= self.glow_strength * fade
            settled = self.glow_strength <= HOVER_EPSILON
            if settled:
                self.pointer = None
                self.glow_strength = 0.0

        self._render_now()
        if not settled:
            try:
                self._hover_job = self.root.after(HOVER_FRAME_MS, self._hover_tick)
            except self.tk.TclError:
                self._hover_job = None

    def _on_motion(self, event: Any) -> None:
        self.target_pointer = self._to_design(event)
        if self.pointer is None:
            self.pointer = self.target_pointer
        new_hover = self._button_at(self.target_pointer)
        if new_hover != self.hover_button:
            self.hover_button = new_hover
        self._update_cursor()
        self._ensure_hover_animation()

    def _on_leave(self, _event: Any) -> None:
        self.target_pointer = None
        self.hover_button = None
        self._update_cursor()
        self._ensure_hover_animation()

    def _on_press(self, event: Any) -> None:
        point = self._to_design(event)
        self.target_pointer = point
        if self.pointer is None:
            self.pointer = point
        button = self._button_at(point)
        if button is not None:
            self.pressed_button = button
            self.hover_button = button
            self._ensure_hover_animation()
            self._request_render(1)
            return
        self.pressed_button = None
        self._ensure_hover_animation()
        self._start_ripple(point[0], point[1])
        self._request_render(1)

    def _on_release(self, event: Any) -> None:
        point = self._to_design(event)
        self.target_pointer = point
        if self.pointer is None:
            self.pointer = point
        button = self.pressed_button
        self.pressed_button = None
        self.hover_button = self._button_at(point)
        self._ensure_hover_animation()
        self._request_render(1)
        if button is not None and self.hover_button == button:
            if button == "primary":
                self._primary_action()
            else:
                self.close()

    # -------------------------------------------------------------- fidgeting
    def _start_ripple(self, x: float, y: float) -> None:
        self.ripples.append((x, y, time.monotonic()))
        if self._ripple_job is None:
            self._ripple_tick()

    def _ripple_tick(self) -> None:
        self._ripple_job = None
        now = time.monotonic()
        self.ripples = [
            ripple
            for ripple in self.ripples
            if now - ripple[2] < RIPPLE_LIFETIME
        ]
        self._render_now()
        if self.ripples:
            try:
                self._ripple_job = self.root.after(16, self._ripple_tick)
            except self.tk.TclError:
                self._ripple_job = None

    # ---------------------------------------------------------------- actions
    def _primary_action(self) -> None:
        if self.preview:
            self.close()
            return
        self.mode = "shutting"
        self.hover_button = None
        self.pressed_button = None
        self.disabled_primary = True
        self.primary_label = "Shutting down..."
        self._update_cursor()
        self._render_now()
        try:
            self.root.update_idletasks()
        except self.tk.TclError:
            return
        accepted = self.on_shutdown() if self.on_shutdown is not None else False
        if accepted:
            self.title = "Shutting down now"
            self.body = "Your laptop is shutting down. Good night."
            self.countdown = f"Next reminder tomorrow at {self.warning_label}"
            self.accent = CYAN
            self.primary_label = "Good night"
            self._render_now()
        else:
            self.mode = "shutdown_failed"
            self.disabled_primary = False
            self.primary_label = "Try again"
            self.title = "Shutdown could not start"
            self.body = "Please save your work and shut down manually now."
            self.countdown = "Windows did not accept the shutdown command"
            self.accent = WARNING
            self._render_now()

    def close(self) -> None:
        for job in (
            self._render_job,
            self._ripple_job,
            self._hover_job,
            self._tick_job,
            self._sheep_job,
        ):
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except self.tk.TclError:
                    pass
        self._render_job = self._ripple_job = self._hover_job = self._tick_job = None
        self._sheep_job = None
        try:
            self.root.destroy()
        except self.tk.TclError:
            pass

    def run(self) -> None:
        self.root.mainloop()


def show_warning_window(
    *,
    deadline_epoch: float,
    preview: bool = False,
    preview_until_close: bool = False,
    grace_seconds: float | None = None,
    warning_label: str = "9:55 PM",
    shutdown_label: str = "10:00 PM",
    on_shutdown: Callable[[], bool] | None = None,
    on_alert: Callable[[], None] | None = None,
) -> None:
    card = FidgetCard(
        deadline_epoch=deadline_epoch,
        preview=preview,
        preview_until_close=preview_until_close,
        grace_seconds=600.0 if grace_seconds is None else grace_seconds,
        warning_label=warning_label,
        shutdown_label=shutdown_label,
        on_shutdown=on_shutdown,
        on_alert=on_alert,
    )
    card.run()
