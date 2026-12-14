"""
pipeline/narrator.py
Extracts dialogue from manga frames via OCR and compiles a structured chapter script.
Supports EasyOCR, Tesseract, and interactive/JSON editing.
Safely filters out corrupted images and suppresses noisy internal library output
so the progress bar remains on a clean single line.
"""

import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
import re
import sys
import json
import logging
import warnings
import threading
import contextlib
from pathlib import Path
from typing import List, Dict, Any, Optional
from PIL import Image
from tqdm import tqdm
from .config import DEFAULT_ART_PAUSE, DEFAULT_PADDING_PAUSE

# Suppress PyTorch quantization deprecation warnings
warnings.filterwarnings("ignore")
logging.getLogger("easyocr").setLevel(logging.ERROR)

# Module-level thread lock and shared OCR engine singleton
_OCR_LOCK = threading.Lock()
_GLOBAL_OCR_READER = None
_GLOBAL_OCR_TYPE = None


@contextlib.contextmanager
def suppress_library_output():
    """
    Temporarily silences noisy stdout/stderr emissions from EasyOCR, PyTorch,
    or OpenCV so they do not break the tqdm in-place progress bar.
    """
    try:
        devnull = open(os.devnull, "w")
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        sys.stdout = devnull
        sys.stderr = devnull
        try:
            yield
        finally:
            sys.stdout = old_stdout
            sys.stderr = old_stderr
            devnull.close()
    except Exception:
        yield


SCANLATION_BLACKLIST = [
    r"lunar\s*scans?",
    r"discord(\.gg|\.io|\.com)?\S*",
    r"read\s+chapters?\s+early(\s+on)?\S*",
    r"translator\s*:\s*\w+",
    r"proofreader\s*:\s*\w+",
    r"editor\s*:\s*\w+",
    r"patreon(\.com)?\S*",
    r"scanlation",
    r"support\s+the\s+author",
    r"visit\s+\S+\.(com|org|net|io|me)",
    r"uploaded\s+by",
    r"chapter\s+staff\s*:",
    r"raws?\s*:\s*\w+",
]


def clean_dialogue_text(text: str) -> str:
    """Strips scanlation watermarks, credits, Discord links, and OCR noise."""
    if not text:
        return ""
    cleaned = text
    for pattern in SCANLATION_BLACKLIST:
        cleaned = re.sub(pattern, " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[\[\]\_\{\}\*\#\<\>\\\|\~]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) < 2 or not re.search(r"[a-zA-Z]", cleaned):
        return ""
    return cleaned


def has_speech_bubble_candidate(img_path: Path) -> bool:
    """
    Fast 1ms heuristic check to see if an image panel could contain text/speech bubbles:
    - Checks for presence of speech bubble contrast (white/bright background with dark text).
    - Returns False for pure dark, uniform, or low-contrast scenery panels,
      sparing heavy PyTorch OCR from processing them.
    """
    try:
        with Image.open(img_path) as img:
            thumb = img.convert("L").resize((100, 100), Image.Resampling.NEAREST)
            pixels = list(thumb.getdata())
            bright_count = sum(1 for p in pixels if p >= 220)
            dark_count = sum(1 for p in pixels if p <= 40)
            total = len(pixels) # 10000

            # Manga dialogue bubbles: white background (>2.5%) + dark text strokes (>0.8%)
            if bright_count > (total * 0.025) and dark_count > (total * 0.008):
                return True
            # Inverted manga panels: dark background + bright white text
            if dark_count > (total * 0.035) and bright_count > (total * 0.012):
                return True
            return False
    except Exception:
        return True


def is_dialogue_text(text: str) -> bool:
    """Filters out noise, standalone page numbers, single characters, or watermark artifacts."""
    if not text:
        return False
    clean = clean_dialogue_text(text)
    if len(clean) < 2:
        return False
    if re.match(r"^(page\s*)?\d+(\s*/\s*\d+)?$", clean, re.IGNORECASE):
        return False
    if not re.search(r"[a-zA-Z]", clean):
        return False
    return True


class ChapterNarrator:
    """Manages dialogue extraction, script generation, and transcript editing."""

    def __init__(self, output_dir: str):
        self.output_dir = Path(output_dir)
        self.frames_dir = self.output_dir / "frames"
        self.script_file = self.output_dir / "chapter_script.json"
        self._ocr_engine = None
        self._ocr_type = None
        self._init_ocr()

    def _init_ocr(self):
        """Initializes the best available OCR backend as a thread-safe singleton."""
        global _GLOBAL_OCR_READER, _GLOBAL_OCR_TYPE
        with _OCR_LOCK:
            if _GLOBAL_OCR_READER is not None:
                self._ocr_engine = _GLOBAL_OCR_READER
                self._ocr_type = _GLOBAL_OCR_TYPE
                return

            # 1. Try EasyOCR
            try:
                import easyocr
                print("[Narrator] 🔍 Initializing EasyOCR engine (PyTorch CPU singleton)...")
                _GLOBAL_OCR_READER = easyocr.Reader(["en"], gpu=False, verbose=False)
                _GLOBAL_OCR_TYPE = "easyocr"
                self._ocr_engine = _GLOBAL_OCR_READER
                self._ocr_type = _GLOBAL_OCR_TYPE
                print("[Narrator] ✅ EasyOCR initialized successfully. Shared across all workers.")
                return
            except (ImportError, Exception):
                pass

            # 2. Try PyTesseract
            try:
                import pytesseract
                pytesseract.get_tesseract_version()
                _GLOBAL_OCR_READER = pytesseract
                _GLOBAL_OCR_TYPE = "tesseract"
                self._ocr_engine = _GLOBAL_OCR_READER
                self._ocr_type = _GLOBAL_OCR_TYPE
                print("[Narrator] ✅ PyTesseract initialized successfully. Dialogue recognition is ACTIVE.")
                return
            except (ImportError, Exception):
                pass

            # 3. Fallback when neither OCR engine is installed
            print("\n" + "!" * 65)
            print("⚠️  WARNING: No OCR engine detected (EasyOCR or Tesseract).")
            print("   The script cannot read speech bubbles from images without OCR!")
            print("   To enable automatic voice reading, please run:")
            print("       pip install easyocr")
            print("   Without OCR, dialogue will be empty and audio will be silent pause.")
            print("   (You can also edit chapter_script.json manually to add narration).")
            print("!" * 65 + "\n")
            self._ocr_type = "manual_template"
            _GLOBAL_OCR_TYPE = "manual_template"

    def run_ocr_on_image(self, img_path: Path) -> List[str]:
        """Performs thread-safe OCR recognition on a single frame image and returns extracted lines."""
        if self._ocr_type == "easyocr":
            try:
                with _OCR_LOCK:
                    results = self._ocr_engine.readtext(str(img_path), canvas_size=1280, mag_ratio=1.0)
                # Sort detections top-to-bottom so multi-bubble panels are read in natural chronological order
                results = sorted(results, key=lambda r: (r[0][0][1], r[0][0][0]))
                lines = []
                for _, text, prob in results:
                    clean = text.strip()
                    if prob > 0.15 and is_dialogue_text(clean):
                        lines.append(clean)
                return lines
            except Exception:
                return []

        elif self._ocr_type == "tesseract":
            try:
                with Image.open(img_path) as img:
                    with _OCR_LOCK:
                        raw_text = self._ocr_engine.image_to_string(img)
                    lines = [l.strip() for l in raw_text.splitlines() if is_dialogue_text(l)]
                    return lines
            except Exception:
                return []

        return []

    def generate_script(self, force_regenerate: bool = False) -> Dict[str, Any]:
        """
        Processes all verified frames in output_dir/frames and generates chapter_script.json.
        """
        if self.script_file.exists() and not force_regenerate:
            print(f"[Narrator] Existing script found at: {self.script_file}")
            with open(self.script_file, "r", encoding="utf-8") as f:
                return json.load(f)

        valid_exts = {".png", ".jpg", ".jpeg", ".webp"}
        all_candidates = sorted(
            [f for f in self.frames_dir.iterdir() if f.is_file() and f.suffix.lower() in valid_exts],
            key=lambda x: [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', x.stem)]
        )

        # Deduplicate by stem: frame_001.png and frame_001.jpg must NEVER be processed twice
        unique_by_stem = {}
        for f in all_candidates:
            stem = f.stem
            if stem not in unique_by_stem or f.suffix.lower() == ".png":
                unique_by_stem[stem] = f

        frame_files = []
        for f in unique_by_stem.values():
            try:
                with Image.open(f) as img:
                    w, h = img.size
                    if w >= 150 and h >= 150:
                        frame_files.append(f)
            except Exception:
                pass

        if not frame_files:
            raise FileNotFoundError(f"No valid frame images found in: {self.frames_dir}")

        ch_name = self.output_dir.name
        print(f"[Narrator] Analyzing {len(frame_files)} frames for '{ch_name}' to generate chapter script...")
        script_frames = []

        pbar = tqdm(
            frame_files,
            desc=f"[{ch_name}] OCR Dialogue",
            ncols=80,
            mininterval=0.5,
            leave=False,
            bar_format="{l_bar}{bar:25}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}]"
        )

        for idx, frame_path in enumerate(pbar):
            # Run OCR on all verified frames to guarantee no speech bubbles are missed
            extracted_lines = self.run_ocr_on_image(frame_path)

            raw_dialogue = " ".join(extracted_lines).strip()
            full_dialogue = clean_dialogue_text(raw_dialogue)
            is_silent = len(full_dialogue) == 0

            frame_entry = {
                "frame_index": idx + 1,
                "frame_id": f"frame_{idx + 1:03d}",
                "image_file": frame_path.name,
                "dialogue": full_dialogue,
                "narration": full_dialogue,
                "is_silent": is_silent,
                "art_pause_seconds": DEFAULT_ART_PAUSE if is_silent else DEFAULT_PADDING_PAUSE,
                "audio_file": None,
                "duration_seconds": None
            }
            script_frames.append(frame_entry)

        script_data = {
            "title": self.output_dir.name,
            "total_frames": len(script_frames),
            "ocr_backend": self._ocr_type,
            "frames": script_frames
        }

        with open(self.script_file, "w", encoding="utf-8") as f:
            json.dump(script_data, f, indent=2, ensure_ascii=False)

        print(f"[Narrator] Script generated and saved to: {self.script_file}")
        return script_data

    def load_script(self) -> Dict[str, Any]:
        """Loads the current chapter_script.json."""
        if not self.script_file.exists():
            return self.generate_script()
        with open(self.script_file, "r", encoding="utf-8") as f:
            return json.load(f)

    def save_script(self, script_data: Dict[str, Any]):
        """Saves modifications back to chapter_script.json."""
        with open(self.script_file, "w", encoding="utf-8") as f:
            json.dump(script_data, f, indent=2, ensure_ascii=False)
