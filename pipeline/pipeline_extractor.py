"""
pipeline/pipeline_extractor.py
Pipeline 2: Content Extraction Engine.

Head: ContentExtractorCoordinator
Subordinates:
  - SmartBubbleFilterWorker (Fast 1ms contour/contrast check to skip empty scenery)
  - OCRInferenceWorker (PyTorch EasyOCR / Tesseract text detection)
  - DialogueSanitizerWorker (Strips scanlation watermarks and translator promo)
  - ScriptAggregatorWorker (Compiles structured chapter_script.json)
"""

import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
from pathlib import Path
from typing import Dict, Any
from .narrator import ChapterNarrator


class ContentExtractorCoordinator:
    """
    Head Coordinator for Pipeline 2:
    Oversees vision recognition, speech bubble detection, dialogue sanitization,
    and narrative script generation.
    """

    def __init__(self, chapter_dir: Path):
        self.chapter_dir = Path(chapter_dir)
        self.script_file = self.chapter_dir / "chapter_script.json"
        self.narrator = ChapterNarrator(str(self.chapter_dir))

    def run(self, force_regenerate: bool = False) -> Dict[str, Any]:
        """
        Executes Pipeline 2:
        1. Subordinate Smart Bubble Filter checks every frame.
        2. Subordinate OCR Worker reads text from bubble candidates.
        3. Subordinate Sanitizer strips scanlation ads and watermarks.
        4. Subordinate Aggregator saves chapter_script.json.
        """
        if self.script_file.exists() and not force_regenerate:
            print(f"[Pipeline 2: Extract] Found existing script at: {self.script_file}")
            return self.narrator.load_script()

        print(f"[Pipeline 2: Extract] Starting dialogue extraction with Smart Bubble Filtering...")
        script_data = self.narrator.generate_script(force_regenerate=force_regenerate)

        # Subordinate Dialogue Polisher: Humanizes dialogue, fixes typos, inserts pauses
        from .script_polisher import polish_chapter_script
        script_data = polish_chapter_script(self.script_file)

        frames = script_data.get("frames", [])
        dialogue_count = sum(1 for f in frames if f.get("dialogue") and f.get("dialogue").strip())
        print(f"[Pipeline 2: Extract] ✅ Complete! Analyzed {len(frames)} frames ({dialogue_count} spoken panels with dialogue).")
        return script_data
