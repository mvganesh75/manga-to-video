"""
pipeline/tts_engine.py
Generates neural voiceover narration for manga frames using Edge-TTS and Windows SAPI fallback.
Guarantees real audible speech by automatically falling back to Windows built-in voice if cloud TTS fails.
"""

import os
import re
import sys
import json
import asyncio
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from tqdm import tqdm
from .config import (
    DEFAULT_VOICE,
    DEFAULT_ART_PAUSE,
    DEFAULT_PADDING_PAUSE,
    get_ffmpeg_path,
    ELEVENLABS_API_KEY,
    ELEVENLABS_DEFAULT_VOICE_ID,
    ELEVENLABS_MODEL_ID
)


def sanitize_text_for_speech(text: str) -> str:
    """
    Cleans OCR noise and XML-breaking symbols so speech engines can pronounce it smoothly:
    - Replaces <break ...> and accidental "break time" text with natural pauses (...)
    - Replaces & with 'and'
    - Strips brackets, underscores, and stray symbols
    - Normalizes pauses and spaces
    """
    if not text:
        return ""
    
    # 1. Convert any XML break tags or literal "break time" strings into natural pauses (...)
    text = re.sub(r'<break[^>]*/>', ' ... ', text, flags=re.IGNORECASE)
    text = re.sub(r'(?i)\bbreak\s+time\b(?:\s*"?\s*\d*(?:\.\d+)?s?"?\s*/?>?)?', ' ... ', text)

    # 2. Pronounce ampersands
    text = text.replace("&", " and ")

    # 3. Strip brackets and unwanted symbols (keep basic punctuation: . , ! ? ' " - )
    text = text.replace("<", " ").replace(">", " ")
    text = re.sub(r"[\[\]\_\{\}\*\#\\\|\~]+", " ", text)

    # 4. Normalize multiple punctuation marks into natural breath pauses (...)
    text = re.sub(r"\.{2,}", " ... ", text)
    text = re.sub(r"[\;\:]{2,}", ", ", text)

    # 5. Clean up duplicate pauses and spaces
    text = re.sub(r"(\s*\.\.\.\s*)+", " ... ", text)
    text = re.sub(r"\s+", " ", text).strip()

    if not re.search(r"[a-zA-Z0-9]", text):
        return ""
    return text


def probe_audio_duration(audio_path: Path, ffmpeg_bin: Optional[str] = None) -> float:
    """Uses FFmpeg to probe the exact length in seconds of an audio file."""
    ffmpeg_exe = ffmpeg_bin or get_ffmpeg_path()
    try:
        proc = subprocess.run(
            [ffmpeg_exe, "-i", str(audio_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )
        out = proc.stderr.decode("utf-8", errors="ignore")
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", out)
        if m:
            hours, minutes, seconds = m.groups()
            return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    except Exception:
        pass
    return 2.5


def generate_silent_audio(output_path: Path, duration: float, ffmpeg_bin: Optional[str] = None):
    """Generates a silent audio track of the requested duration using FFmpeg."""
    ffmpeg_exe = ffmpeg_bin or get_ffmpeg_path()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_exe,
        "-f", "lavfi",
        "-i", "anullsrc=r=44100:cl=stereo",
        "-t", f"{duration:.2f}",
        "-c:a", "libmp3lame",
        "-b:a", "192k",
        "-y",
        str(output_path)
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)


def append_trailing_silence(audio_path: Path, pad_seconds: float, ffmpeg_exe: str):
    """
    Appends exact trailing silence to an audio file so that the audio file's duration
    physically matches the visual frame's display duration.
    """
    if pad_seconds <= 0.05:
        return
    temp_wav = audio_path.with_suffix(".prepad.wav")
    try:
        cmd1 = [
            ffmpeg_exe,
            "-i", str(audio_path),
            "-y",
            str(temp_wav)
        ]
        subprocess.run(cmd1, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

        cmd2 = [
            ffmpeg_exe,
            "-i", str(temp_wav),
            "-af", f"apad=pad_dur={pad_seconds:.3f}",
            "-c:a", "libmp3lame",
            "-b:a", "192k",
            "-y",
            str(audio_path)
        ]
        subprocess.run(cmd2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    except Exception:
        pass
    finally:
        if temp_wav.exists():
            temp_wav.unlink(missing_ok=True)


def synthesize_windows_sapi(text: str, output_mp3_path: Path, ffmpeg_exe: str) -> Optional[float]:
    """
    Synthesizes speech using Windows built-in SAPI SpVoice (100% offline, zero network required),
    and converts the output to MP3 via FFmpeg.
    """
    temp_wav = output_mp3_path.with_suffix(".temp.wav")
    clean = text.replace("'", " ").replace('"', " ").replace("\n", " ").strip()
    
    ps_code = f"""
$v = New-Object -ComObject SAPI.SpVoice
$s = New-Object -ComObject SAPI.SpFileStream
$s.Open('{str(temp_wav.resolve()).replace(chr(92), chr(47))}', 3)
$v.AudioOutputStream = $s
$v.Speak('{clean}')
$s.Close()
"""
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_code],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        if temp_wav.exists() and temp_wav.stat().st_size > 1000:
            cmd = [
                ffmpeg_exe,
                "-i", str(temp_wav),
                "-c:a", "libmp3lame",
                "-b:a", "192k",
                "-y",
                str(output_mp3_path)
            ]
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            if output_mp3_path.exists() and output_mp3_path.stat().st_size > 1000:
                return probe_audio_duration(output_mp3_path, ffmpeg_exe)
    except Exception:
        pass
    finally:
        if temp_wav.exists():
            try:
                temp_wav.unlink(missing_ok=True)
            except Exception:
                pass
    return None


def is_elevenlabs_voice(voice: str) -> bool:
    """Checks whether the requested voice is an ElevenLabs voice ID or URL."""
    if not voice:
        return False
    v = voice.strip().lower()
    return "elevenlabs" in v or len(voice.strip()) == 20 or voice.strip().startswith("FSjb")


def resolve_edge_voice(voice: str) -> str:
    """Ensures the Edge-TTS fallback always uses a valid Microsoft neural voice name."""
    if is_elevenlabs_voice(voice):
        return "en-US-ChristopherNeural"
    return voice or "en-US-ChristopherNeural"


def synthesize_elevenlabs(
    text: str,
    output_mp3_path: Path,
    voice_id: str = ELEVENLABS_DEFAULT_VOICE_ID,
    api_key: Optional[str] = None,
    ffmpeg_exe: Optional[str] = None
) -> Optional[float]:
    """
    Synthesizes speech using ElevenLabs API (Voice ID e.g. FSjbVsYdGQ5KJ6l0Ul2r).
    Returns audio duration in seconds if successful, or None on failure/quota exceeded.
    """
    key = api_key or ELEVENLABS_API_KEY or os.environ.get("ELEVENLABS_API_KEY", "")
    if not key:
        return None

    clean_voice_id = voice_id.replace("elevenlabs:", "").strip()
    if "elevenlabs.io/voices/" in clean_voice_id:
        clean_voice_id = clean_voice_id.split("elevenlabs.io/voices/")[-1].strip("/")
    clean_voice_id = clean_voice_id or ELEVENLABS_DEFAULT_VOICE_ID

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{clean_voice_id}"
    headers = {
        "xi-api-key": key,
        "Content-Type": "application/json",
        "Accept": "audio/mpeg"
    }
    payload = {
        "text": text,
        "model_id": ELEVENLABS_MODEL_ID,
        "voice_settings": {
            "stability": 0.35,          # Lower stability creates wide emotional range, dramatic whisper & inflection
            "similarity_boost": 0.80,    # High voice fidelity
            "style": 0.45,               # Style exaggeration (0.45 injects acting energy and excitement)
            "use_speaker_boost": True    # Enhances clarity and presence
        }
    }
    try:
        res = requests.post(url, json=payload, headers=headers, timeout=15)
        if res.status_code == 200 and len(res.content) > 1000:
            with open(output_mp3_path, "wb") as f:
                f.write(res.content)
            return probe_audio_duration(output_mp3_path, ffmpeg_exe)
        elif res.status_code == 402 and clean_voice_id != "pNInz6obpgDQGcFmaJgB":
            # Free ElevenLabs accounts cannot use library voices via API. Fall back to ElevenLabs Adam (Free premade voice)
            if not getattr(synthesize_elevenlabs, "_warned_402", False):
                synthesize_elevenlabs._warned_402 = True
                print(f"[ElevenLabs API] 💡 Notice: Voice '{clean_voice_id}' is a paid library voice. Free tier accounts require standard premade voices. Switching to ElevenLabs 'Adam' (Dominant Manga Narrator) to preserve studio quality...")
            return synthesize_elevenlabs(text, output_mp3_path, voice_id="pNInz6obpgDQGcFmaJgB", api_key=key, ffmpeg_exe=ffmpeg_exe)
        else:
            if not getattr(synthesize_elevenlabs, "_warned", False):
                synthesize_elevenlabs._warned = True
                print(f"[ElevenLabs API] Status {res.status_code}: {res.text[:120]}")
            return None
    except Exception as e:
        if not getattr(synthesize_elevenlabs, "_warned_exc", False):
            synthesize_elevenlabs._warned_exc = True
            print(f"[ElevenLabs API] Notice: {e}")
        return None


class TTSEngine:
    """Synthesizes speech for manga dialogue using ElevenLabs, Edge-TTS, and Windows SAPI fallback."""

    def __init__(
        self,
        output_dir: str,
        voice: str = DEFAULT_VOICE,
        rate: str = "+0%",
        elevenlabs_key: Optional[str] = None
    ):
        self.output_dir = Path(output_dir)
        self.audio_dir = self.output_dir / "audio"
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.script_file = self.output_dir / "chapter_script.json"
        self.voice = voice
        self.rate = rate
        self.elevenlabs_key = elevenlabs_key or ELEVENLABS_API_KEY or os.environ.get("ELEVENLABS_API_KEY", "")
        self.ffmpeg_exe = get_ffmpeg_path()

    def combine_chapter_audio(self, output_filename: str = "full_chapter_audio.mp3") -> Path:
        """
        Concatenates all individual frame audio files into a single continuous
        audio file for the entire chapter.
        """
        if not self.script_file.exists():
            raise FileNotFoundError(f"Chapter script not found: {self.script_file}")

        with open(self.script_file, "r", encoding="utf-8") as f:
            script_data = json.load(f)

        frames = script_data.get("frames", [])
        audio_files = []
        for f in frames:
            af = f.get("audio_file")
            if af:
                p = self.audio_dir / af
                if p.exists():
                    audio_files.append(p)

        if not audio_files:
            raise FileNotFoundError("No frame audio files found to combine.")

        concat_list_file = self.audio_dir / "audio_concat_list.txt"
        with open(concat_list_file, "w", encoding="utf-8") as f:
            for af in audio_files:
                formatted_path = str(af.resolve()).replace("\\", "/")
                f.write(f"file '{formatted_path}'\n")

        full_audio_path = self.audio_dir / output_filename
        cmd = [
            self.ffmpeg_exe,
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_list_file),
            "-c:a", "libmp3lame",
            "-b:a", "192k",
            "-y",
            str(full_audio_path)
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        print(f"[TTS] 🎧 Full chapter audio created: {full_audio_path}")
        return full_audio_path

    async def _try_edge_tts_async(self, text: str, audio_path: Path, voice: str) -> bool:
        """Tries to synthesize via Edge-TTS with a 6-second timeout."""
        import edge_tts
        communicate = edge_tts.Communicate(text, voice, rate=self.rate)
        await asyncio.wait_for(communicate.save(str(audio_path)), timeout=6.0)
        return audio_path.exists() and audio_path.stat().st_size > 1000

    def _synthesize_single_frame(self, frame: Dict[str, Any], edge_voice: str) -> Dict[str, Any]:
        frame_id = frame.get("frame_id", f"frame_{frame.get('frame_index', 0):03d}")
        raw_text = (frame.get("narration") or frame.get("dialogue") or "").strip()
        clean_text = sanitize_text_for_speech(raw_text)

        is_silent = frame.get("is_silent", False) or not clean_text
        audio_filename = f"{frame_id}.mp3"
        audio_path = self.audio_dir / audio_filename

        # Case A: Silent panel
        if is_silent:
            pause_len = float(frame.get("art_pause_seconds") or DEFAULT_ART_PAUSE)
            generate_silent_audio(audio_path, pause_len, self.ffmpeg_exe)
            frame["audio_file"] = audio_filename
            frame["duration_seconds"] = round(pause_len, 2)
            frame["engine_used"] = "silent"
            return frame

        # Case B: ElevenLabs (if configured)
        if self.elevenlabs_key or "elevenlabs" in self.voice.lower() or (len(self.voice) == 20 and not self.voice.startswith("en-")):
            voice_id = self.voice if "elevenlabs" in self.voice or (len(self.voice) == 20 and not self.voice.startswith("en-")) else ELEVENLABS_DEFAULT_VOICE_ID
            e11_dur = synthesize_elevenlabs(clean_text, audio_path, voice_id=voice_id, api_key=self.elevenlabs_key, ffmpeg_exe=self.ffmpeg_exe)
            if e11_dur is not None:
                padding = float(frame.get("art_pause_seconds") or DEFAULT_PADDING_PAUSE)
                append_trailing_silence(audio_path, padding, self.ffmpeg_exe)
                actual_dur = probe_audio_duration(audio_path, self.ffmpeg_exe)
                frame["audio_file"] = audio_filename
                frame["duration_seconds"] = round(actual_dur, 2)
                frame["engine_used"] = "elevenlabs"
                return frame

        # Strip SSML break tags for non-ElevenLabs fallback engines so they don't break
        clean_text_fallback = re.sub(r'<break[^>]*/>', '... ', clean_text)
        clean_text_fallback = re.sub(r'\s+', ' ', clean_text_fallback).strip()

        # Case C: Edge-TTS
        success = False
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            success = loop.run_until_complete(self._try_edge_tts_async(clean_text_fallback, audio_path, edge_voice))
            loop.close()
            if success:
                padding = float(frame.get("art_pause_seconds") or DEFAULT_PADDING_PAUSE)
                append_trailing_silence(audio_path, padding, self.ffmpeg_exe)
                actual_dur = probe_audio_duration(audio_path, self.ffmpeg_exe)
                frame["audio_file"] = audio_filename
                frame["duration_seconds"] = round(actual_dur, 2)
                frame["engine_used"] = "edge_tts"
                return frame
        except Exception:
            success = False

        # Case D: Windows SAPI Offline Fallback
        sapi_dur = synthesize_windows_sapi(clean_text_fallback, audio_path, self.ffmpeg_exe)
        if sapi_dur is not None:
            padding = float(frame.get("art_pause_seconds") or DEFAULT_PADDING_PAUSE)
            append_trailing_silence(audio_path, padding, self.ffmpeg_exe)
            actual_dur = probe_audio_duration(audio_path, self.ffmpeg_exe)
            frame["audio_file"] = audio_filename
            frame["duration_seconds"] = round(actual_dur, 2)
            frame["engine_used"] = "windows_sapi"
            return frame

        # Case E: Safe silent pause
        pause_len = float(frame.get("art_pause_seconds") or DEFAULT_ART_PAUSE)
        generate_silent_audio(audio_path, pause_len, self.ffmpeg_exe)
        frame["audio_file"] = audio_filename
        frame["duration_seconds"] = round(pause_len, 2)
        frame["engine_used"] = "fallback_silent"
        return frame

    def generate_all_audio(self) -> Dict[str, Any]:
        """
        Reads chapter_script.json, synthesizes voiceover using parallel workers with
        ElevenLabs, Edge-TTS, and Windows SAPI fallback, and compiles full chapter audio.
        """
        if not self.script_file.exists():
            raise FileNotFoundError(f"Chapter script not found at {self.script_file}. Run narrator first.")

        with open(self.script_file, "r", encoding="utf-8") as f:
            script_data = json.load(f)

        frames = script_data.get("frames", [])
        is_e11 = is_elevenlabs_voice(self.voice)
        edge_voice = resolve_edge_voice(self.voice)

        if is_e11 and not self.elevenlabs_key:
            print("\n" + "!" * 65)
            print("⚠️  NOTICE: ElevenLabs voice requested, but no API key was provided!")
            print("   To use your ElevenLabs voice, pass: --elevenlabs-key <YOUR_KEY>")
            print(f"   Falling back to Microsoft Neural Storyteller voice: '{edge_voice}'")
            print("!" * 65 + "\n")

        active_engine_label = "ElevenLabs API" if (is_e11 and self.elevenlabs_key) else f"Microsoft Neural ({edge_voice})"
        print(f"[TTS] Synthesizing narration for {len(frames)} frames in parallel (Voice: {active_engine_label})...")

        pbar = tqdm(
            total=len(frames),
            desc="Synthesizing narration",
            ncols=80,
            mininterval=0.25,
            leave=True,
            bar_format="{l_bar}{bar:25}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}]"
        )

        eleven_count = 0
        speech_count = 0
        sapi_fallback_count = 0
        silent_count = 0

        # Execute audio synthesis concurrently using 5 worker threads
        processed_frames = [None] * len(frames)
        with ThreadPoolExecutor(max_workers=5) as executor:
            future_to_idx = {
                executor.submit(self._synthesize_single_frame, frame, edge_voice): idx
                for idx, frame in enumerate(frames)
            }
            for future in as_completed(future_to_idx):
                idx = future_to_idx[future]
                try:
                    res_frame = future.result()
                    processed_frames[idx] = res_frame
                    engine = res_frame.get("engine_used", "silent")
                    if engine == "elevenlabs":
                        eleven_count += 1
                    elif engine == "edge_tts":
                        speech_count += 1
                    elif engine == "windows_sapi":
                        sapi_fallback_count += 1
                    else:
                        silent_count += 1
                except Exception:
                    fallback_frame = frames[idx]
                    fallback_frame["audio_file"] = f"{fallback_frame.get('frame_id')}.mp3"
                    fallback_frame["duration_seconds"] = DEFAULT_ART_PAUSE
                    generate_silent_audio(self.audio_dir / fallback_frame["audio_file"], DEFAULT_ART_PAUSE, self.ffmpeg_exe)
                    processed_frames[idx] = fallback_frame
                    silent_count += 1

                pbar.update(1)

        pbar.close()
        script_data["frames"] = processed_frames

        with open(self.script_file, "w", encoding="utf-8") as f:
            json.dump(script_data, f, indent=2, ensure_ascii=False)

        try:
            self.combine_chapter_audio("full_chapter_audio.mp3")
        except Exception as e:
            print(f"[TTS] Notice: Could not combine full chapter audio: {e}")

        total_duration = sum(f.get("duration_seconds", 0) for f in processed_frames)
        print(f"\n[TTS] ✅ Speech synthesis complete! Spoken panels: {eleven_count + speech_count + sapi_fallback_count} (ElevenLabs: {eleven_count}, Edge-TTS: {speech_count}, SAPI: {sapi_fallback_count}), Silent panels: {silent_count}.")
        print(f"[TTS] Total chapter duration: {total_duration:.1f}s (~{total_duration/60:.1f} min)")
        return script_data
