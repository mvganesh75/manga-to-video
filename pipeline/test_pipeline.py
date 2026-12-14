"""
pipeline/test_pipeline.py
Self-contained end-to-end verification script for the Manga-to-Video pipeline.
Generates 3 test manga panels, sets dialogue, generates audio, and compiles a video.
"""

import os
import json
import shutil
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from pipeline.config import DEFAULT_ASPECT
from pipeline.narrator import ChapterNarrator
from pipeline.tts_engine import generate_silent_audio, probe_audio_duration
from pipeline.video_renderer import VideoRenderer, get_ffmpeg_path


def create_sample_panels(dest_dir: Path):
    """Draws 3 high-contrast sample manga panels for demonstration."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = get_ffmpeg_path()

    panels_info = [
        {
            "filename": "frame_001.png",
            "bg": (28, 32, 45),
            "accent": (56, 189, 248),
            "title": "PANEL 1 • INTRODUCTION",
            "dialogue": "Welcome to our manga chapter! The grand journey has finally begun."
        },
        {
            "filename": "frame_002.png",
            "bg": (35, 25, 45),
            "accent": (244, 63, 94),
            "title": "PANEL 2 • CONFLICT",
            "dialogue": "Look out ahead! An unexpected monster is approaching the sacred gate!"
        },
        {
            "filename": "frame_003.png",
            "bg": (15, 15, 20),
            "accent": (234, 179, 8),
            "title": "PANEL 3 • SILENT ACTION",
            "dialogue": "" # Silent action panel -> Art Pause
        }
    ]

    for p in panels_info:
        img = Image.new("RGB", (800, 1100), color=p["bg"])
        draw = ImageDraw.Draw(img)

        # Header tag
        draw.rectangle([(40, 40), (760, 100)], fill=(20, 20, 30))
        draw.text((60, 58), p["title"], fill=p["accent"])

        # Artwork illustration placeholder (concentric circles / abstract character art)
        draw.ellipse([(200, 250), (600, 650)], outline=p["accent"], width=8)
        draw.line([(250, 450), (550, 450)], fill=p["accent"], width=6)

        # Speech bubble
        if p["dialogue"]:
            draw.rounded_rectangle([(60, 750), (740, 950)], radius=25, fill=(255, 255, 255), outline=(0, 0, 0), width=4)
            # Text inside bubble
            draw.text((90, 810), p["dialogue"][:38], fill=(0, 0, 0))
            if len(p["dialogue"]) > 38:
                draw.text((90, 850), p["dialogue"][38:], fill=(0, 0, 0))
        else:
            draw.text((280, 850), "* CLASH! SOUND EFFECT *", fill=(255, 204, 0))

        img.save(dest_dir / p["filename"])

    return panels_info


def run_test():
    test_dir = Path("./test_output").resolve()
    if test_dir.exists():
        shutil.rmtree(test_dir)
    test_dir.mkdir(parents=True)

    frames_dir = test_dir / "frames"
    audio_dir = test_dir / "audio"
    audio_dir.mkdir(parents=True)

    print("\n--- [Test] 1. Generating Sample Manga Panels ---")
    panels_info = create_sample_panels(frames_dir)

    print("\n--- [Test] 2. Creating Chapter Script ---")
    script_data = {
        "title": "Test Chapter",
        "total_frames": len(panels_info),
        "frames": []
    }

    for idx, p in enumerate(panels_info):
        is_silent = len(p["dialogue"]) == 0
        dur = 2.5 if is_silent else 3.5
        audio_name = f"frame_{idx + 1:03d}.mp3"
        audio_path = audio_dir / audio_name

        # Generate audio (simulated or silent for sandbox testing)
        generate_silent_audio(audio_path, dur)

        script_data["frames"].append({
            "frame_index": idx + 1,
            "frame_id": f"frame_{idx + 1:03d}",
            "image_file": p["filename"],
            "dialogue": p["dialogue"],
            "narration": p["dialogue"],
            "is_silent": is_silent,
            "art_pause_seconds": 2.5 if is_silent else 0.5,
            "audio_file": audio_name,
            "duration_seconds": dur
        })

    with open(test_dir / "chapter_script.json", "w", encoding="utf-8") as f:
        json.dump(script_data, f, indent=2)

    print("\n--- [Test] 3. Rendering Synchronized Video ---")
    renderer = VideoRenderer(str(test_dir), aspect_ratio="16:9", fps=30, subtitles=True)
    final_video = renderer.render_video("test_manga_video.mp4")

    print(f"\n🎉 Test Passed! Video rendered successfully at: {final_video}")
    return final_video


if __name__ == "__main__":
    run_test()
