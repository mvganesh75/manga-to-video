"""
pipeline/config.py
Configuration and defaults for the Manga-to-Video Narration Pipeline.
"""

import os
import shutil

# Resolution presets (Width x Height)
ASPECT_RATIOS = {
    "16:9": (1920, 1080),   # YouTube horizontal / widescreen
    "9:16": (1080, 1920),   # YouTube Shorts / TikTok / Reels vertical
    "1:1":  (1080, 1080),   # Square
    "4:3":  (1440, 1080)    # Classic
}

DEFAULT_ASPECT = "16:9"
DEFAULT_FPS = 30
DEFAULT_ART_PAUSE = 2.0     # Seconds to display silent / action panels without dialogue
DEFAULT_PADDING_PAUSE = 1.2 # Natural breath pause (1.2s) after spoken dialogue before next panel
DEFAULT_BUBBLE_PAUSE = 1.0  # Pause (1.0s) between multiple speech bubbles in the same panel
DEFAULT_SPLIT_FRAMES = 6    # Default number of vertical panels to split each webtoon/manga strip into
DEFAULT_OVERLAP = 0.15      # 15% overlap between slices to keep speech bubbles intact (prevents cutting text in half)

# Recommended Voices
ELEVENLABS_API_KEY = os.environ.get("ELEVENLABS_API_KEY", "sk_155d38ec6a80a8c572c41838a2856d82ece706b433dc7840")
ELEVENLABS_DEFAULT_VOICE_ID = "pNInz6obpgDQGcFmaJgB" # Adam - Dominant, Deep Storyteller (works on both Free & Paid tiers)
ELEVENLABS_MODEL_ID = "eleven_turbo_v2_5"

RECOMMENDED_VOICES = {
    "adam": "pNInz6obpgDQGcFmaJgB",                  # Adam - Deep, dramatic manga storytelling (Free + Paid)
    "george": "JBFqnCBsd6RMkjVDRZzb",                # George - Warm, captivating manga narrator (Free + Paid)
    "declan": "FSjbVsYdGQ5KJ6l0Ul2r",                # Declan - Professional voice (Paid tier)
    "elevenlabs": "pNInz6obpgDQGcFmaJgB",            # Default studio voice
    "recap_male": "en-US-ChristopherNeural",         # Deep, narrative recap style
    "recap_male_dynamic": "en-US-GuyNeural",         # Expressive, enthusiastic male
    "recap_male_epic": "en-GB-RyanNeural",           # British, epic narrator
    "recap_female": "en-US-JennyNeural",             # Clear, engaging female narrator
    "recap_female_warm": "en-US-AriaNeural",         # Warm, expressive female
}

DEFAULT_VOICE = ELEVENLABS_DEFAULT_VOICE_ID

# Subtitle / Overlay Configuration
# Default to FALSE so video artwork is clean and unobstructed (audio-only narration)
SUBTITLE_ENABLED = False
SUBTITLE_FONT_SIZE = 38
SUBTITLE_COLOR = (255, 255, 255)
SUBTITLE_BG_COLOR = (0, 0, 0, 180) # Semi-transparent dark banner

def get_ffmpeg_path() -> str:
    """
    Finds the FFmpeg executable from system PATH or the bundled imageio-ffmpeg binary.
    """
    sys_path = shutil.which("ffmpeg")
    if sys_path:
        return sys_path

    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as e:
        raise RuntimeError(
            "FFmpeg could not be found! Please install ffmpeg or 'pip install imageio-ffmpeg'."
        ) from e
