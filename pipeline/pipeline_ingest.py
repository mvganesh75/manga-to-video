"""
pipeline/pipeline_ingest.py
Pipeline 1: Ingestion & Splitting Engine.

Head: IngestCoordinator
Subordinates:
  - PageDownloaderWorker (HTTP / MangaDex / PDF / Local reader)
  - ParallelSliceWorker (Multi-core 6-panel vertical image slicing)
"""

import os
from pathlib import Path
from typing import List, Optional
from .downloader import MangaDownloader
from .frame_splitter import split_chapter_frames


class IngestCoordinator:
    """
    Head Coordinator for Pipeline 1:
    Oversees chapter ingestion, page downloading, image validation,
    and multi-threaded vertical frame splitting into 6 zoomed panels.
    """

    def __init__(self, chapter_dir: Path):
        self.chapter_dir = Path(chapter_dir)
        self.frames_dir = self.chapter_dir / "frames"
        self.frames_original_dir = self.chapter_dir / "frames_original"

    def run(
        self,
        source: str,
        split_frames: int = 6,
        overlap: float = 0.06,
        force: bool = False
    ) -> Path:
        """
        Executes Pipeline 1:
        1. Subordinate Downloader retrieves raw manga pages.
        2. Subordinate Parallel Slice Workers slice pages into 6 panels.
        """
        self.chapter_dir.mkdir(parents=True, exist_ok=True)
        self.frames_dir.mkdir(parents=True, exist_ok=True)

        existing_frames = list(self.frames_dir.glob("frame_*.*")) if self.frames_dir.exists() else []
        orig_frames = list(self.frames_original_dir.glob("*.*")) if self.frames_original_dir.exists() else []
        raw_backup_exists = len(orig_frames) > 0
        already_split = raw_backup_exists and len(existing_frames) > len(orig_frames)

        # If already ingested and split, skip completely!
        if not force and already_split:
            print(f"[Pipeline 1: Ingest] ⏩ Frames already downloaded & split ({len(existing_frames)} panels ready). Skipping download.")
            return self.frames_dir

        if not force and existing_frames and not source.startswith("http"):
            print(f"[Pipeline 1: Ingest] Using existing {len(existing_frames)} frames in {self.frames_dir}")
        else:
            # Clean frames_dir first so we never mix old and new frames!
            for f in self.frames_dir.glob("frame_*.*"):
                try:
                    f.unlink()
                except Exception:
                    pass
            print(f"[Pipeline 1: Ingest] Downloading raw manga pages from: {source}")
            downloader = MangaDownloader(str(self.chapter_dir))
            downloader.download(source)

        # Subordinate 2: Parallel Slicer
        if split_frames > 1:
            if force or not already_split:
                print(f"[Pipeline 1: Ingest] Slicing manga pages into {split_frames} vertical panels (Parallel)...")
                split_chapter_frames(self.frames_dir, num_splits=split_frames, overlap_pct=overlap)
            else:
                print(f"[Pipeline 1: Ingest] Frames already split in {self.frames_dir} (original backup preserved).")

        final_count = len(list(self.frames_dir.glob("frame_*.*")))
        print(f"[Pipeline 1: Ingest] ✅ Complete! {final_count} panels ready in {self.frames_dir}")
        return self.frames_dir
