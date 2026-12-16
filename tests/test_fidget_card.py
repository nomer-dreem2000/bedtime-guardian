from __future__ import annotations

import inspect
import sys
import unittest
from dataclasses import fields
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageStat

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fidget_card as fc  # noqa: E402


def sample_content() -> fc.CardContent:
    return fc.CardContent(
        title="Bedtime in 5 minutes",
        body=(
            "Your laptop will shut down automatically at 10:00 PM.\n"
            "Save your work now."
        ),
        countdown="Shuts down in 04:58",
    )


def preview_content() -> fc.CardContent:
    return fc.CardContent(
        title="Bedtime warning preview",
        body=(
            "At 9:55 PM this card warns you before the 10:00 PM shutdown.\n"
            "No shutdown is scheduled by this preview."
        ),
        countdown="Fidget as long as you like",
        primary_label="Close",
        secondary_label=None,
        eyebrow="BEDTIME GUARDIAN  /  TEST PREVIEW",
    )


class FidgetCardRenderingTests(unittest.TestCase):
    def test_hd_output_size_and_rounded_mask(self) -> None:
        image, layout = fc.render_card(sample_content(), output_size=(645, 420))
        self.assertEqual(image.size, (645, 420))
        self.assertEqual(image.mode, "RGB")
        self.assertIsNotNone(layout["primary"])
        self.assertIsNotNone(layout["secondary"])

        # Outside the rounded corners is the exact transparency key.
        for corner in ((0, 0), (644, 0), (0, 419), (644, 419)):
            self.assertEqual(image.getpixel(corner), fc.KEY_RGB)
        self.assertNotEqual(image.getpixel((322, 210)), fc.KEY_RGB)

        mask = fc._rounded_mask((645, 420))
        histogram = mask.histogram()
        self.assertEqual(histogram[0] > 0, True)
        self.assertEqual(histogram[255] > 100000, True)
        # LANCZOS + 3x supersampling produce a genuine antialiased edge.
        self.assertGreater(sum(histogram[1:255]), 100)

    def test_background_and_supersampling_are_high_resolution(self) -> None:
        self.assertGreaterEqual(fc.SCALE, 3)
        background = fc._background_hi()
        self.assertEqual(
            background.size,
            (fc.CARD_WIDTH * fc.SCALE, fc.CARD_HEIGHT * fc.SCALE),
        )

    def test_micro_button_field_is_dense_and_palette_is_cool(self) -> None:
        self.assertGreaterEqual(fc.GRID_COLUMNS * fc.GRID_ROWS, 6000)
        width_hi = fc.CARD_WIDTH * fc.SCALE
        height_hi = fc.CARD_HEIGHT * fc.SCALE
        for spans, total in (
            (fc._tile_spans(width_hi, fc.GRID_COLUMNS), width_hi),
            (fc._tile_spans(height_hi, fc.GRID_ROWS), height_hi),
        ):
            self.assertEqual(spans[0][0], 0)
            self.assertEqual(spans[-1][1], total - 1)
            for previous, current in zip(spans, spans[1:]):
                self.assertEqual(previous[1] + 1, current[0])
        # Both ends of the pointer accent are cool: blue leads, not warm red.
        self.assertGreater(fc.VIOLET[2], fc.VIOLET[1])
        self.assertGreater(fc.CYAN[2], fc.CYAN[0])

    def test_micro_buttons_are_transparent_until_lit(self) -> None:
        layer = Image.new(
            "RGBA",
            (fc.CARD_WIDTH * fc.SCALE, fc.CARD_HEIGHT * fc.SCALE),
            (0, 0, 0, 0),
        )
        draw = ImageDraw.Draw(layer)
        fc._draw_fidget_grid(draw, None, [], 100.0)
        self.assertEqual(layer.getchannel("A").getextrema(), (0, 0))

        lit = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        fc._draw_fidget_grid(ImageDraw.Draw(lit), (305.0, 205.0), [], 100.0)
        low, high = lit.getchannel("A").getextrema()
        self.assertEqual(low, 0)
        self.assertGreater(high, 100)

    def test_stars_twinkle_and_crescent_moon_exists(self) -> None:
        self.assertGreaterEqual(len(fc.FIELD_STARS), 12)
        first, _ = fc.render_card(
            sample_content(), now=100.0, include_sheep=False
        )
        later, _ = fc.render_card(
            sample_content(), now=101.1, include_sheep=False
        )
        difference = ImageChops.difference(first, later)
        self.assertGreater(sum(ImageStat.Stat(difference).sum), 100)

    def test_sheep_strip_sits_between_countdown_and_close_button(self) -> None:
        warning_rect = fc._sheep_rect(sample_content())
        preview_rect = fc._sheep_rect(preview_content())
        self.assertIsNotNone(warning_rect)
        self.assertIsNotNone(preview_rect)
        assert warning_rect is not None and preview_rect is not None
        self.assertGreater(warning_rect[2] - warning_rect[0], 90.0)
        self.assertGreater(preview_rect[2] - preview_rect[0], 150.0)
        # Both the real warning card and the interactive preview are enlarged.
        self.assertAlmostEqual(
            warning_rect[3] - warning_rect[1],
            fc.SHEEP_ENLARGED_HEIGHT,
            places=3,
        )
        self.assertAlmostEqual(
            preview_rect[3] - preview_rect[1],
            fc.SHEEP_ENLARGED_HEIGHT,
            places=3,
        )
        self.assertGreater(warning_rect[0], preview_rect[0] + 100.0)
        self.assertLess(preview_rect[1], warning_rect[1])
        # The preview strip starts at the first letter (the F in "Fidget").
        self.assertLessEqual(preview_rect[0], fc.PADDING_X + 15.0)
        self.assertGreater(preview_rect[3] - preview_rect[1], 60.0)
        # It is centred vertically between the message above and the F below.
        probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        preview = preview_content()
        body_box = probe.multiline_textbbox(
            (fc.PADDING_X * fc.SCALE, 108 * fc.SCALE),
            preview.body,
            font=fc._font("segoeui.ttf", 13.2),
            spacing=5 * fc.SCALE,
        )
        glyph_box = probe.textbbox(
            (
                (fc.PADDING_X + 15.0) * fc.SCALE,
                (fc.CARD_HEIGHT - 22 - 40 + 20) * fc.SCALE,
            ),
            "F",
            font=fc._font("seguisb.ttf", 12.4),
            anchor="lm",
        )
        expected_middle = (
            body_box[3] / fc.SCALE + glyph_box[1] / fc.SCALE
        ) / 2.0
        self.assertAlmostEqual(
            (preview_rect[1] + preview_rect[3]) / 2.0,
            expected_middle,
            places=3,
        )
        self.assertGreater(preview_rect[1], body_box[3] / fc.SCALE)
        self.assertLess(preview_rect[3], glyph_box[1] / fc.SCALE)
        self.assertLessEqual(preview_rect[3], 290.5)
        layout = fc._cached_layout(preview_content())
        close_rect = layout["primary"]
        assert close_rect is not None
        self.assertLess(preview_rect[2], close_rect[0])
        self.assertGreaterEqual(preview_rect[1], 0.0)
        self.assertLessEqual(preview_rect[3], fc.CARD_HEIGHT)

    def test_sheep_frames_have_transparent_background_and_move(self) -> None:
        before = fc._render_sheep_layer(160.0, 48.0, 200, 60, 0.5)
        after = fc._render_sheep_layer(160.0, 48.0, 200, 60, 1.2)
        self.assertEqual(before.mode, "RGBA")
        self.assertEqual(before.size, (200, 60))
        self.assertEqual(before.getpixel((0, 0))[3], 0)
        low, high = before.getchannel("A").getextrema()
        self.assertEqual(low, 0)
        self.assertGreater(high, 200)
        difference = ImageChops.difference(before.convert("RGB"), after.convert("RGB"))
        self.assertGreater(sum(ImageStat.Stat(difference).sum), 1000)

    def test_sheep_is_overlaid_only_inside_its_footer_strip(self) -> None:
        plain, _ = fc.render_card(
            preview_content(), now=1.2, include_sheep=False
        )
        with_sheep, _ = fc.render_card(preview_content(), now=1.2)
        box = fc._sheep_box(preview_content(), plain.width, plain.height)
        self.assertIsNotNone(box)
        assert box is not None
        difference = ImageChops.difference(plain, with_sheep)
        self.assertIsNotNone(difference.getbbox())
        bbox = difference.getbbox()
        assert bbox is not None
        self.assertGreater(sum(ImageStat.Stat(difference).sum), 500)
        self.assertGreaterEqual(bbox[0], box[0])
        self.assertGreaterEqual(bbox[1], box[1])
        self.assertLessEqual(bbox[2], box[2])
        self.assertLessEqual(bbox[3], box[3])

        moon = fc._crescent_tile(18.0, (246, 238, 212))
        self.assertEqual(moon.size, (54, 54))
        alpha = moon.getchannel("A")
        self.assertEqual(alpha.getextrema(), (0, 255))
        self.assertGreater(alpha.histogram()[255], 100)

    def test_pointer_glow_brightens_locally_not_the_whole_card(self) -> None:
        output_size = (645, 420)
        plain, _ = fc.render_card(
            sample_content(), now=100.0, output_size=output_size
        )
        hovered, _ = fc.render_card(
            sample_content(),
            pointer=(305, 205),
            now=100.0,
            output_size=output_size,
        )
        x = round(305 * output_size[0] / fc.CARD_WIDTH)
        y = round(205 * output_size[1] / fc.CARD_HEIGHT)
        near_box = (x - 32, y - 32, x + 32, y + 32)
        far_box = (570, 155, 630, 215)

        plain_gray = plain.convert("L")
        hovered_gray = hovered.convert("L")
        near_before = ImageStat.Stat(plain_gray.crop(near_box)).mean[0]
        near_after = ImageStat.Stat(hovered_gray.crop(near_box)).mean[0]
        far_before = ImageStat.Stat(plain_gray.crop(far_box)).mean[0]
        far_after = ImageStat.Stat(hovered_gray.crop(far_box)).mean[0]

        self.assertGreater(near_after - near_before, 10.0)
        self.assertLess(abs(far_after - far_before), 1.0)

    def test_glow_strength_supports_a_smooth_fade(self) -> None:
        output_size = (645, 420)
        pointer = (305, 205)
        plain, _ = fc.render_card(
            sample_content(), now=100.0, output_size=output_size
        )
        zero, _ = fc.render_card(
            sample_content(),
            pointer=pointer,
            glow_strength=0.0,
            now=100.0,
            output_size=output_size,
        )
        half, _ = fc.render_card(
            sample_content(),
            pointer=pointer,
            glow_strength=0.5,
            now=100.0,
            output_size=output_size,
        )
        full, _ = fc.render_card(
            sample_content(),
            pointer=pointer,
            glow_strength=1.0,
            now=100.0,
            output_size=output_size,
        )
        self.assertEqual(plain.tobytes(), zero.tobytes())
        x = round(pointer[0] * output_size[0] / fc.CARD_WIDTH)
        y = round(pointer[1] * output_size[1] / fc.CARD_HEIGHT)
        box = (x - 30, y - 30, x + 30, y + 30)
        levels = [
            ImageStat.Stat(image.convert("L").crop(box)).mean[0]
            for image in (zero, half, full)
        ]
        self.assertLess(levels[0], levels[1])
        self.assertLess(levels[1], levels[2])

    def test_clicking_the_field_creates_a_visible_ripple(self) -> None:
        plain, _ = fc.render_card(sample_content(), now=100.0)
        rippled, _ = fc.render_card(
            sample_content(),
            ripples=[(280.0, 200.0, 99.8)],
            now=100.0,
        )
        difference = ImageChops.difference(plain, rippled)
        self.assertGreater(sum(ImageStat.Stat(difference).sum), 1000)

    def test_small_instruction_text_was_removed(self) -> None:
        source = inspect.getsource(fc)
        self.assertNotIn("HOVER THE FIELD", source)
        self.assertNotIn("CLICK FOR RIPPLES", source)
        self.assertNotIn("hint", {field.name for field in fields(fc.CardContent)})

    def test_fidget_copy_uses_the_configured_clock_labels(self) -> None:
        card = object.__new__(fc.FidgetCard)
        card.mode = "countdown"
        card.preview = True
        card.preview_until_close = True
        card.deadline_epoch = 10**12
        card.warning_label = "9:30 PM"
        card.shutdown_label = "10:15 PM"
        card.title = ""
        card.body = ""
        card.countdown = ""
        card.primary_label = "Close"
        card.secondary_label = None
        card.eyebrow = "BEDTIME GUARDIAN  /  TEST PREVIEW"
        card.accent = fc.CYAN
        card.disabled_primary = False
        card.alert_fired = False
        card.on_alert = None

        self.assertTrue(card._update_copy())
        self.assertIn("9:30 PM", card.body)
        self.assertIn("10:15 PM", card.body)
        self.assertEqual(card.countdown, fc.PERSISTENT_PREVIEW_COUNTDOWN)
        self.assertEqual(card._content().time_label, "10:15 PM")

        card.preview = False
        card.preview_until_close = False
        self.assertTrue(card._update_copy())
        self.assertIn("10:15 PM", card.body)

    def test_preview_content_has_close_button_and_no_shutdown_action(self) -> None:
        _, layout = fc.render_card(preview_content(), output_size=(645, 420))
        self.assertIsNone(layout["secondary"])
        self.assertIsNotNone(layout["primary"])


if __name__ == "__main__":
    unittest.main()
