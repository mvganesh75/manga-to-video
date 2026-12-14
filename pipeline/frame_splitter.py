"""
pipeline/frame_splitter.py
Splits tall manga/webtoon frames into N sequential sub-frames (e.g., 1 frame into 6 vertical panels)
with smooth overlap to prevent speech bubbles or character art from being cut off.
"""

import os
import sys
import shutil
from pathlib import Path
from typing import List, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
from PIL import Image
from tqdm import tqdm


def split_image_vertical(
    img_path: Path,
    num_splits: int = 6,
    overlap_pct: float = 0.15
) -> List[Image.Image]:
    """
    Splits a single image vertically into `num_splits` sub-images (top to bottom)
    with a small overlap percentage to preserve dialogue bubbles near borders.
    """
    with Image.open(img_path) as img:
        img = img.convert("RGB")
        w, h = img.size

        if num_splits <= 1:
            return [img.copy()]

        slice_h = h / num_splits
        overlap_px = int(slice_h * overlap_pct)
        slices = []

        for i in range(num_splits):
            y_start = max(0, int(i * slice_h - (overlap_px if i > 0 else 0)))
            y_end = min(h, int((i + 1) * slice_h + (overlap_px if i < num_splits - 1 else 0)))
            
            cropped = img.crop((0, y_start, w, y_end))
            slices.append(cropped)

        return slices


def split_chapter_frames(
    frames_dir: Path,
    num_splits: int = 6,
    overlap_pct: float = 0.15,
    min_aspect_ratio: float = 1.3
) -> List[Path]:
    """
    Processes all frames in frames_dir:
    - Automatically detects tall frames (height/width >= min_aspect_ratio).
    - Splits each tall frame into `num_splits` (default: 6) vertical panels.
    - Preserves original un-split images in `frames_original/`.
    - Rewrites frames_dir with sequential frames: frame_001.png, frame_002.png, ...
    """
    frames_dir = Path(frames_dir)
    valid_exts = {".png", ".jpg", ".jpeg", ".webp"}
    raw_files = sorted(
        [f for f in frames_dir.iterdir() if f.is_file() and f.suffix.lower() in valid_exts],
        key=lambda x: x.name
    )

    if not raw_files:
        return []

    backup_dir = frames_dir.parent / "frames_original"
    backup_dir.mkdir(parents=True, exist_ok=True)
    for f in raw_files:
        shutil.copy2(f, backup_dir / f.name)

    print(f"[Splitter] Splitting frames into {num_splits} panels (overlap: {int(overlap_pct*100)}%)...")

    for f in raw_files:
        try:
            f.unlink()
        except Exception:
            pass

    new_frame_paths = []

    def _slice_worker(args: Tuple[int, Path]):
        idx, src_path = args
        try:
            with Image.open(src_path) as img:
                w, h = img.size
                ratio = h / max(1, w)
            if ratio >= min_aspect_ratio and num_splits > 1:
                return (idx, split_image_vertical(src_path, num_splits=num_splits, overlap_pct=overlap_pct))
            else:
                return (idx, [Image.open(src_path).convert("RGB")])
        except Exception as e:
            return (idx, [])

    tasks = [(i, backup_dir / f.name) for i, f in enumerate(raw_files)]
    results = [None] * len(raw_files)

    pbar = tqdm(
        total=len(raw_files),
        desc="Splitting panels",
        ncols=80,
        mininterval=0.25,
        leave=True,
        bar_format="{l_bar}{bar:25}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}]"
    )

    max_workers = min(8, os.cpu_count() or 4)
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(_slice_worker, task): task[0] for task in tasks}
        for future in as_completed(futures):
            idx = futures[future]
            try:
                res_idx, slices = future.result()
                results[res_idx] = slices
            except Exception:
                results[idx] = []
            pbar.update(1)

    pbar.close()

    global_index = 1
    for slices in results:
        if not slices:
            continue
        for s in slices:
            dest_file = frames_dir / f"frame_{global_index:03d}.png"
            s.save(dest_file, "PNG", quality=95)
            new_frame_paths.append(dest_file)
            global_index += 1

    print(f"[Splitter] ✅ Frame splitting complete! {len(raw_files)} original frames -> {len(new_frame_paths)} zoomed panels.")
    return new_frame_paths
