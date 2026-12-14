"""
pipeline/pipeline_media.py
Pipeline 3: Audio & Video Media Engine.

Head: MediaCoordinator
Subordinates:
  - VoiceSynthesizerWorkerPool (Async/Parallel ElevenLabs + Edge-TTS + Windows SAPI fallback)
  - AudioConcatWorker (Produces full_chapter_audio.mp3 via FFmpeg)
  - CanvasCompositorWorkerPool (Multi-core 1080p canvas generator)
  - SinglePassVideoWorker (High-speed single-pass FFmpeg stream encoder)
"""

import shutil
from pathlib import Path
from typing import Optional
from .tts_engine import TTSEngine
from .video_renderer import VideoRenderer
from .config import DEFAULT_VOICE, DEFAULT_ASPECT, ELEVENLABS_API_KEY


class MediaCoordinator:
    """
    Head Coordinator for Pipeline 3:
    Oversees parallel voice synthesis (ElevenLabs / Edge-TTS / Windows SAPI)
    and high-speed single-pass 1080p FFmpeg video composition.
    """

    def __init__(
        self,
        chapter_dir: Path,
        voice: str = DEFAULT_VOICE,
        aspect: str = DEFAULT_ASPECT,
        subtitles: bool = False,
        elevenlabs_key: Optional[str] = None,
        intro_clip: Optional[Path] = None
    ):
        self.chapter_dir = Path(chapter_dir)
        self.voice = voice
        self.aspect = aspect
        self.subtitles = subtitles
        self.elevenlabs_key = elevenlabs_key or ELEVENLABS_API_KEY
        self.intro_clip = intro_clip

        self.tts = TTSEngine(
            str(self.chapter_dir),
            voice=self.voice,
            elevenlabs_key=self.elevenlabs_key
        )
        self.renderer = VideoRenderer(
            str(self.chapter_dir),
            aspect_ratio=self.aspect,
            subtitles=self.subtitles,
            intro_clip=self.intro_clip
        )

    def generate_audio(self) -> Path:
        """Runs the audio synthesis subordinates."""
        print(f"\n[Pipeline 3: Media] 🎙️ Synthesizing voiceover (Voice: '{self.voice}')...")
        self.tts.generate_all_audio()
        audio_path = self.chapter_dir / "audio" / "full_chapter_audio.mp3"
        print(f"[Pipeline 3: Media] 🎧 Chapter audio ready: {audio_path}")
        return audio_path

    def render_video(self, output_name: Optional[str] = None) -> Path:
        """Runs the parallel canvas & single-pass video encoding subordinates."""
        name = output_name or f"{self.chapter_dir.name}.mp4"
        print(f"\n[Pipeline 3: Media] 🎬 Rendering 1080p video ({self.aspect}, Subtitles={'ON' if self.subtitles else 'OFF'})...")
        video_path = self.renderer.render_video(name)
        return video_path

    def run(self, output_dir: Optional[Path] = None, output_name: Optional[str] = None) -> Path:
        """
        Executes full Media Pipeline:
        1. Subordinate Voice Synthesizers generate speech clips.
        2. Subordinate Audio Concat merges full chapter track.
        3. Subordinate Video Compositor encodes 1080p video in a single pass.
        4. Subordinate Relocator copies ready video to global output folder.
        """
        self.generate_audio()
        video_path = self.render_video(output_name)

        if output_dir:
            out_p = Path(output_dir)
            out_p.mkdir(parents=True, exist_ok=True)
            dest = out_p / (output_name or video_path.name)
            shutil.copy2(video_path, dest)
            print(f"[Pipeline 3: Media] 📦 Copied final video to: {dest}")
            return dest

        return video_path
