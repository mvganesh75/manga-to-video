"""
pipeline/thumbnail_generator.py
Generates high-CTR, YouTube-optimized 16:9 thumbnails directly from the manga's actual
character frames and story moments, following the proven YouTube anime recap formula:
- Layer 1: Darkened, blurred cinematic background panel from the chapter (30%).
- Layer 2: Expressive, enhanced main character cutout/crop on the right side (60%).
- Layer 3: High-contrast, 2-line stacked clickbait hook text on the left side.
- Layer 4: Branded Spicy Manga channel logo badge watermark.
"""

import os
import re
import math
import shutil
from pathlib import Path
from typing import Optional, Tuple, List
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
from .config import get_ffmpeg_path


class DynamicThumbnailGenerator:
    """
    Creates eye-catching 1280x720 (16:9) YouTube video thumbnails dynamically
    sourced from the chapter's best character panels and dramatic moments.
    """

    def __init__(
        self,
        chapter_dir: Path,
        width: int = 1280,
        height: int = 720,
        logo_path: Optional[Path] = None
    ):
        self.chapter_dir = Path(chapter_dir)
        self.frames_dir = self.chapter_dir / "frames"
        self.orig_frames_dir = self.chapter_dir / "frames_original"
        self.width = width
        self.height = height
        self.logo_path = Path(logo_path) if logo_path else (Path("output") / "spicy_manga_logo.jpg")

    def _score_frame_for_character(self, img_path: Path) -> float:
        """
        Scores an image frame based on visual indicators of character faces/bodies:
        - Presence of anime skin-tone hue/saturation
        - High contrast (clean line art + varied shading)
        - Non-uniform, expressive composition (not pure white or pure dark)
        """
        try:
            with Image.open(img_path) as img:
                thumb = img.convert("RGB").resize((120, 120), Image.Resampling.NEAREST)
                pixels = list(thumb.getdata())
                total = len(pixels)

                skin_count = 0
                bright_count = 0
                dark_count = 0

                for r, g, b in pixels:
                    # Anime skin tones typically have R > G > B with warm undertone
                    if r > 180 and g > 140 and b > 110 and (r > g) and (g > b) and (r - b > 35):
                        skin_count += 1
                    if r > 230 and g > 230 and b > 230:
                        bright_count += 1
                    if r < 35 and g < 35 and b < 35:
                        dark_count += 1

                # Penalize empty white or pure black scenery frames
                if bright_count > (total * 0.75) or dark_count > (total * 0.75):
                    return 0.0

                skin_ratio = skin_count / total
                contrast_score = 1.0 - (abs(bright_count - dark_count) / total)
                return (skin_ratio * 4.0) + contrast_score
        except Exception:
            return 0.0

    def select_best_character_frames(self) -> Tuple[Optional[Path], Optional[Path]]:
        """
        Scans chapter frames to find:
        1. The primary focal character frame (most expressive / character-centric)
        2. A secondary background scene frame
        """
        candidates: List[Path] = []
        for folder in [self.frames_dir, self.orig_frames_dir]:
            if folder.exists():
                for ext in ["*.jpg", "*.png", "*.jpeg", "*.webp"]:
                    candidates.extend(folder.glob(ext))

        if not candidates:
            return None, None

        # Sort and score candidates
        scored = []
        for p in candidates:
            score = self._score_frame_for_character(p)
            if score > 0.1:
                scored.append((score, p))

        scored.sort(key=lambda x: x[0], reverse=True)

        if not scored:
            # Fallback to middle frame
            mid = len(candidates) // 2
            return candidates[mid], candidates[max(0, mid - 2)]

        focal_frame = scored[0][1]
        bg_frame = scored[min(len(scored) - 1, 2)][1]
        return focal_frame, bg_frame

    def _draw_text_with_outline(
        self,
        draw: ImageDraw.Draw,
        pos: Tuple[int, int],
        text: str,
        font: ImageFont.ImageFont,
        fill_color: Tuple[int, int, int],
        stroke_color: Tuple[int, int, int] = (10, 10, 15),
        stroke_width: int = 10
    ):
        """Draws high-visibility text with thick black border and drop shadow for mobile clarity."""
        x, y = pos
        # Drop shadow
        shadow_offset = stroke_width + 4
        for sx in range(1, shadow_offset + 1):
            draw.text((x + sx, y + sx), text, font=font, fill=(0, 0, 0, 220))

        # Thick stroke
        for dx in range(-stroke_width, stroke_width + 1):
            for dy in range(-stroke_width, stroke_width + 1):
                if dx * dx + dy * dy <= stroke_width * stroke_width:
                    draw.text((x + dx, y + dy), text, font=font, fill=stroke_color)

        # Main text fill
        draw.text((x, y), text, font=font, fill=fill_color)

    def generate_thumbnail(
        self,
        output_file: Optional[Path] = None,
        top_hook: str = "FORBIDDEN",
        bottom_hook: str = "SECRET DEAL!"
    ) -> Path:
        """
        Composes the finished 1280x720 YouTube recap thumbnail.
        """
        dest_path = output_file or (self.chapter_dir / "thumbnail.jpg")
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        focal_frame_path, bg_frame_path = self.select_best_character_frames()

        # Canvas base: 1280x720
        canvas = Image.new("RGBA", (self.width, self.height), (15, 12, 22, 255))

        # 1. LAYER 1: Background Context (Darkened & Blurred)
        if bg_frame_path and bg_frame_path.exists():
            try:
                with Image.open(bg_frame_path) as bg_img:
                    bg_img = bg_img.convert("RGBA")
                    # Scale to fill canvas
                    scale = max(self.width / bg_img.width, self.height / bg_img.height)
                    nw = int(bg_img.width * scale)
                    nh = int(bg_img.height * scale)
                    bg_resized = bg_img.resize((nw, nh), Image.Resampling.LANCZOS)
                    # Center crop
                    cx = (nw - self.width) // 2
                    cy = (nh - self.height) // 2
                    bg_cropped = bg_resized.crop((cx, cy, cx + self.width, cy + self.height))
                    # Blur and darken
                    bg_blurred = bg_cropped.filter(ImageFilter.GaussianBlur(12))
                    enhancer = ImageEnhance.Brightness(bg_blurred)
                    bg_dark = enhancer.enhance(0.40)
                    canvas.paste(bg_dark, (0, 0))
            except Exception:
                pass

        # Add cinematic vignette (fiery crimson & deep violet gradient on the sides)
        vignette = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        v_draw = ImageDraw.Draw(vignette)
        for x in range(self.width):
            ratio = x / self.width
            # Left side dark for text readability, right side slightly warm
            alpha = int(210 * (1.0 - ratio * 0.6))
            v_draw.line([(x, 0), (x, self.height)], fill=(12, 8, 18, alpha))
        canvas = Image.alpha_composite(canvas, vignette)

        # 2. LAYER 2: Focal Character (Center-Right placement)
        if focal_frame_path and focal_frame_path.exists():
            try:
                with Image.open(focal_frame_path) as char_img:
                    char_img = char_img.convert("RGBA")
                    # Enhance character contrast and saturation
                    char_img = ImageEnhance.Contrast(char_img).enhance(1.25)
                    char_img = ImageEnhance.Color(char_img).enhance(1.20)
                    char_img = ImageEnhance.Sharpness(char_img).enhance(1.30)

                    # Scale character so it occupies ~80% of canvas height
                    char_h = int(self.height * 0.88)
                    char_w = int(char_img.width * (char_h / max(1, char_img.height)))
                    char_resized = char_img.resize((char_w, char_h), Image.Resampling.LANCZOS)

                    # Position on center-right
                    pos_x = int(self.width * 0.52)
                    pos_y = int(self.height * 0.08)

                    # Create character mask with soft glowing rim
                    mask = Image.new("L", (char_w, char_h), 255)
                    # Paste with subtle drop shadow
                    shadow = Image.new("RGBA", (char_w + 30, char_h + 30), (0, 0, 0, 0))
                    shadow_draw = ImageDraw.Draw(shadow)
                    shadow_draw.rectangle([10, 10, char_w + 20, char_h + 20], fill=(0, 0, 0, 160))
                    shadow = shadow.filter(ImageFilter.GaussianBlur(15))
                    canvas.paste(shadow, (pos_x - 10, pos_y - 10), shadow)

                    canvas.paste(char_resized, (pos_x, pos_y), mask)
            except Exception:
                pass

        # 3. LAYER 3: High-CTR Stacked Hook Text (Left Side)
        draw = ImageDraw.Draw(canvas)

        # Load bold impact fonts
        font_large = None
        font_accent = None
        for fn in ["impact.ttf", "arialbd.ttf", "segoeui.ttf"]:
            try:
                font_large = ImageFont.truetype(fn, 82)
                font_accent = ImageFont.truetype(fn, 68)
                break
            except Exception:
                continue

        if not font_large:
            font_large = ImageFont.load_default()
            font_accent = ImageFont.load_default()

        # Text position: Left side, vertically centered
        text_x = int(self.width * 0.05)
        text_y = int(self.height * 0.28)

        # Line 1: Accent hook (Electric Golden Yellow #FFCC00)
        self._draw_text_with_outline(
            draw=draw,
            pos=(text_x, text_y),
            text=top_hook.upper(),
            font=font_accent,
            fill_color=(255, 204, 0),      # High-CTR Yellow
            stroke_color=(15, 10, 20),
            stroke_width=11
        )

        # Line 2: Giant Punchline (Stark High-Contrast White #FFFFFF)
        self._draw_text_with_outline(
            draw=draw,
            pos=(text_x, text_y + 88),
            text=bottom_hook.upper(),
            font=font_large,
            fill_color=(255, 255, 255),    # High-CTR White
            stroke_color=(15, 10, 20),
            stroke_width=13
        )

        # 4. LAYER 4: Spicy Manga Channel Watermark Badge
        logo_file = self.logo_path if (self.logo_path and self.logo_path.exists()) else Path("output/spicy_manga_logo.jpg")
        if logo_file.exists():
            try:
                with Image.open(logo_file) as logo_img:
                    logo_img = logo_img.convert("RGBA")
                    badge_size = 110
                    logo_resized = logo_img.resize((badge_size, badge_size), Image.Resampling.LANCZOS)
                    # Circular mask for logo
                    circle_mask = Image.new("L", (badge_size, badge_size), 0)
                    mask_draw = ImageDraw.Draw(circle_mask)
                    mask_draw.ellipse((0, 0, badge_size, badge_size), fill=255)

                    # Top-left corner badge
                    canvas.paste(logo_resized, (35, 30), circle_mask)
            except Exception:
                pass

        # Final export
        canvas.convert("RGB").save(dest_path, "JPEG", quality=95)
        print(f"[Thumbnail] 🎨 Dynamic YouTube thumbnail generated from manga characters: {dest_path}")
        return dest_path
