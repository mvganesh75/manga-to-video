"""
pipeline/intro_generator.py
Generates a branded YouTube intro segment with channel logo and story explanation hook
for the "Spicy Manga" YouTube channel.
"""

import os
import subprocess
from pathlib import Path
from typing import Optional
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from .config import get_ffmpeg_path, ASPECT_RATIOS, DEFAULT_ASPECT, ELEVENLABS_DEFAULT_VOICE_ID
from .tts_engine import TTSEngine

DEFAULT_INTRO_TEXT = (
    "Welcome to Spicy Manga! Today, we are diving into the first chapter of Milf Exchange Plan. "
    "When quiet neighborly encounters ignite forbidden desires, a scandalous secret is set into motion. "
    "Make sure to like and subscribe, and let's get right into the story!"
)


class IntroGenerator:
    """
    Creates a branded 1080p YouTube intro clip featuring the channel logo,
    animated background branding, and an engaging voiceover hook.
    """

    def __init__(
        self,
        output_dir: Path,
        channel_name: str = "Spicy Manga",
        logo_path: Optional[Path] = None,
        voice: Optional[str] = None,
        aspect: str = DEFAULT_ASPECT,
        fps: int = 30,
        elevenlabs_key: Optional[str] = None
    ):
        self.output_dir = Path(output_dir)
        self.channel_name = channel_name
        self.logo_path = Path(logo_path) if logo_path else None
        self.voice = voice
        self.aspect = aspect
        self.width, self.height = ASPECT_RATIOS.get(aspect, (1920, 1080))
        self.fps = fps
        self.ffmpeg_exe = get_ffmpeg_path()
        self.elevenlabs_key = elevenlabs_key

    def create_intro_card(self, output_image_path: Path) -> Path:
        """Draws a cinematic 1080p channel intro card."""
        output_image_path.parent.mkdir(parents=True, exist_ok=True)
        card = Image.new("RGBA", (self.width, self.height), (12, 12, 18, 255))
        draw = ImageDraw.Draw(card)

        # Draw deep fiery gradient background
        for y in range(self.height):
            ratio = y / self.height
            r = int(22 + 40 * ratio)
            g = int(8 + 5 * ratio)
            b = int(14 + 10 * ratio)
            draw.line([(0, y), (self.width, y)], fill=(r, g, b, 255))

        # Paste logo if available
        logo_placed = False
        if self.logo_path and self.logo_path.exists():
            try:
                with Image.open(self.logo_path) as logo_img:
                    logo_img = logo_img.convert("RGBA")
                    target_h = int(self.height * 0.45)
                    target_w = int(logo_img.width * (target_h / max(1, logo_img.height)))
                    resized_logo = logo_img.resize((target_w, target_h), Image.Resampling.LANCZOS)
                    
                    pos_x = (self.width - target_w) // 2
                    pos_y = int(self.height * 0.16)
                    card.paste(resized_logo, (pos_x, pos_y), resized_logo)
                    logo_placed = True
            except Exception:
                pass

        # Load fonts
        title_font = None
        sub_font = None
        for fn in ["impact.ttf", "arialbd.ttf", "segoeui.ttf", "calibri.ttf"]:
            try:
                title_font = ImageFont.truetype(fn, 88)
                sub_font = ImageFont.truetype(fn, 34)
                break
            except Exception:
                continue

        if not title_font:
            title_font = ImageFont.load_default()
            sub_font = ImageFont.load_default()

        # Channel Title Text
        text_y = int(self.height * 0.68) if logo_placed else int(self.height * 0.40)
        draw.text(
            (self.width // 2, text_y),
            self.channel_name.upper(),
            font=title_font,
            fill=(255, 68, 68),
            anchor="mm"
        )

        # Tagline / Subtitle
        draw.text(
            (self.width // 2, text_y + 70),
            "MANGA RECAPS & STORYTELLING",
            font=sub_font,
            fill=(240, 240, 240),
            anchor="mm"
        )

        card.convert("RGB").save(output_image_path, "PNG", quality=95)
        return output_image_path

    def generate_intro_clip(
        self,
        intro_text: Optional[str] = None,
        output_clip_name: str = "intro_clip.mp4"
    ) -> Path:
        """
        Synthesizes the intro hook voiceover and encodes intro_clip.mp4.
        Dynamically derives chapter-specific hook narrative from chapter_script.json.
        """
        self.output_dir.mkdir(parents=True, exist_ok=True)
        intro_card_png = self.output_dir / "intro_card.png"
        self.create_intro_card(intro_card_png)

        # Dynamically generate chapter-specific recap hook if not explicitly overridden
        spoken_text = intro_text
        if not spoken_text or spoken_text == DEFAULT_INTRO_TEXT:
            try:
                from .summary_generator import ChapterSummaryGenerator
                summary_data = ChapterSummaryGenerator(self.output_dir).analyze_script()
                spoken_text = summary_data.get("intro_hook_speech") or DEFAULT_INTRO_TEXT
            except Exception:
                spoken_text = DEFAULT_INTRO_TEXT

        print(f"[Intro] 🎙️ Dynamic chapter hook: \"{spoken_text[:85]}...\"")

        # Synthesize intro speech
        tts = TTSEngine(
            str(self.output_dir),
            voice=self.voice or ELEVENLABS_DEFAULT_VOICE_ID,
            elevenlabs_key=self.elevenlabs_key
        )
        dummy_frame = {
            "frame_id": "intro_narration",
            "dialogue": spoken_text,
            "narration": spoken_text,
            "art_pause_seconds": 0.8
        }
        res = tts._synthesize_single_frame(dummy_frame, edge_voice="en-US-ChristopherNeural")
        intro_duration = float(res.get("duration_seconds") or 8.0)

        audio_fname = res.get("audio_file", "intro_narration.mp3")
        intro_audio_mp3 = tts.audio_dir / audio_fname
        if not intro_audio_mp3.exists():
            intro_audio_mp3 = self.output_dir / audio_fname

        intro_clip_path = self.output_dir / output_clip_name

        cmd = [
            self.ffmpeg_exe,
            "-loop", "1",
            "-i", str(intro_card_png),
            "-i", str(intro_audio_mp3),
            "-af", "apad",
            "-t", f"{intro_duration:.3f}",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-tune", "stillimage",
            "-r", str(self.fps),
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", "44100",
            "-ac", "2",
            "-pix_fmt", "yuv420p",
            "-y",
            str(intro_clip_path)
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        print(f"[Intro] 🎬 Branded intro video generated: {intro_clip_path} ({intro_duration:.1f}s)")
        return intro_clip_path
