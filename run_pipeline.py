#!/usr/bin/env python3
"""
run_pipeline.py
Main Command-Line Interface for the Manga-to-Video Multi-Chapter Narration Pipeline.

Folder Structure Created:
  manga/
  └── <series_name>/
      ├── chapter_01/
      │   ├── frames_original/        <- Backup of original un-split frames
      │   ├── frames/                 <- Sequential 6-way zoomed panels
      │   ├── audio/                  <- Frame audio + full_chapter_audio.mp3
      │   ├── chapter_script.json     <- Extracted dialogue & script
      │   └── chapter_01.mp4          <- Chapter video
      ├── chapter_02/
      │   └── ...
  output/
  ├── <series_name>_chapter_01.mp4    <- Final ready-to-watch videos (clean artwork, voice narration)
  ├── <series_name>_chapter_02.mp4
  └── <series_name>_full_manga.mp4    <- Full combined series video

Examples:
  1. Process Chapter 1 (clean video without subtitles, voiceover audio):
     python run_pipeline.py --input "https://.../chapter-1/" --aspect 16:9

  2. Process all chapters of a series:
     python run_pipeline.py --input "https://.../manga/series-name/" --split 6 --aspect 16:9

  3. Process specific chapters (e.g. chapters 1 to 3):
     python run_pipeline.py --input "https://.../manga/series-name/" --chapters 1-3
"""

import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
import re
import sys
import shutil
import argparse
import traceback
from pathlib import Path
from typing import List, Optional, Dict, Any
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    import colorama
    colorama.init(autoreset=True)
except Exception:
    pass

from pipeline.config import (
    ASPECT_RATIOS,
    DEFAULT_ASPECT,
    DEFAULT_VOICE,
    DEFAULT_SPLIT_FRAMES,
    DEFAULT_OVERLAP,
    DEFAULT_PADDING_PAUSE,
    SUBTITLE_ENABLED,
    RECOMMENDED_VOICES
)
from pipeline.downloader import MangaDownloader, extract_series_slug, natural_sort_key
from pipeline.pipeline_ingest import IngestCoordinator
from pipeline.pipeline_extractor import ContentExtractorCoordinator
from pipeline.pipeline_media import MediaCoordinator
from pipeline.video_renderer import VideoRenderer


def parse_chapter_range(range_str: str, max_count: int) -> List[int]:
    """Parses '1-3' or '1,2,5' or 'all' into zero-based indices."""
    if not range_str or range_str.lower() == "all":
        return list(range(max_count))

    indices = []
    parts = range_str.split(",")
    for p in parts:
        p = p.strip()
        if "-" in p:
            start_s, end_s = p.split("-", 1)
            start = max(1, int(start_s)) - 1
            end = min(max_count, int(end_s))
            indices.extend(range(start, end))
        elif p.isdigit():
            idx = int(p) - 1
            if 0 <= idx < max_count:
                indices.append(idx)
    return sorted(list(set(indices)))


def process_single_chapter(
    source_url_or_dir: str,
    chapter_dir: Path,
    voice: str,
    aspect: str,
    subtitles: bool = False,
    split_frames: int = DEFAULT_SPLIT_FRAMES,
    overlap: float = DEFAULT_OVERLAP,
    pipeline_mode: str = "all",
    elevenlabs_key: Optional[str] = None,
    intro: bool = False,
    intro_text: Optional[str] = None,
    logo_path: Optional[str] = None,
    force: bool = False
) -> Path:
    """
    Executes the 3-Pipeline Head & Subordinate Worker architecture for a single chapter:
    - Pipeline 1: IngestCoordinator (Download & Parallel 6-panel slicers)
    - Pipeline 2: ContentExtractorCoordinator (Smart bubble pre-filter & OCR dialogue extraction)
    - Pipeline 3: MediaCoordinator (ElevenLabs/Edge-TTS/SAPI voiceover & Single-pass 1080p FFmpeg video)
    """
    chapter_dir.mkdir(parents=True, exist_ok=True)
    ch_name = chapter_dir.name
    series_slug = chapter_dir.parent.name if chapter_dir.parent.name not in ["manga", "test"] else chapter_dir.name
    out_video_dest = Path("output") / f"{series_slug}_{ch_name}.mp4"
    ch_video_local = chapter_dir / f"{ch_name}.mp4"

    # Fast Skip check: If chapter already exists and complete (only during automated 'all' batch runs without --force)
    if pipeline_mode == "all" and not force:
        if out_video_dest.exists() and out_video_dest.stat().st_size > 1000000:
            print(f"\n[Pipeline] ⏩ Chapter '{ch_name}' is already completed ({round(out_video_dest.stat().st_size / (1024*1024), 1)} MB). Skipping to next chapter!")
            return out_video_dest
        elif ch_video_local.exists() and ch_video_local.stat().st_size > 1000000:
            Path("output").mkdir(parents=True, exist_ok=True)
            shutil.copy2(ch_video_local, out_video_dest)
            print(f"\n[Pipeline] ⏩ Chapter '{ch_name}' completed locally ({round(out_video_dest.stat().st_size / (1024*1024), 1)} MB). Copied to output folder!")
            return out_video_dest

    print("\n" + "=" * 55)
    print(f"📖 Chapter: {ch_name}")
    print(f"📁 Folder : {chapter_dir}")
    print("=" * 55)

    # 1. Pipeline 1: Ingestion & Splitting Engine
    if pipeline_mode in ["all", "ingest", "download", "split"]:
        ingest = IngestCoordinator(chapter_dir)
        ingest.run(source=source_url_or_dir, split_frames=split_frames, overlap=overlap)
        if pipeline_mode in ["ingest", "download", "split"]:
            return chapter_dir

    # 2. Pipeline 2: Content Extraction Engine (Smart Vision & OCR)
    if pipeline_mode in ["all", "extract", "script"]:
        extractor = ContentExtractorCoordinator(chapter_dir)
        extractor.run(force_regenerate=True if (force or pipeline_mode in ["extract", "script"]) else False)
        if pipeline_mode in ["extract", "script"]:
            return chapter_dir

    # 3. Pipeline 3: Audio & Video Media Engine
    if pipeline_mode in ["all", "media", "voice", "render"]:
        intro_clip = None
        if intro:
            try:
                from pipeline.intro_generator import IntroGenerator, DEFAULT_INTRO_TEXT
                logo_file = Path(logo_path).resolve() if logo_path else (Path("output") / "spicy_manga_logo.jpg")
                if not logo_file.exists():
                    logo_file = None
                intro_gen = IntroGenerator(
                    output_dir=chapter_dir,
                    channel_name="Spicy Manga",
                    logo_path=logo_file,
                    voice=voice,
                    aspect=aspect,
                    elevenlabs_key=elevenlabs_key
                )
                intro_clip = intro_gen.generate_intro_clip(
                    intro_text=intro_text
                )
            except Exception as e:
                print(f"[Pipeline] ⚠️ Intro generation notice: {e}")
                intro_clip = None

        media = MediaCoordinator(
            chapter_dir=chapter_dir,
            voice=voice,
            aspect=aspect,
            subtitles=subtitles,
            elevenlabs_key=elevenlabs_key,
            intro_clip=intro_clip
        )
        if pipeline_mode == "voice":
            media.generate_audio()
            return chapter_dir
        elif pipeline_mode == "render":
            video_file = media.render_video(f"{ch_name}.mp4")
            if video_file and video_file.exists():
                shutil.copy2(video_file, out_video_dest)
                print(f"[Pipeline] 📦 Immediately saved to output: {out_video_dest}")
            return video_file
        else:
            # Full media pipeline
            video_file = media.run(output_name=f"{ch_name}.mp4")
            if video_file and video_file.exists():
                shutil.copy2(video_file, out_video_dest)
                print(f"[Pipeline] 📦 Immediately saved to output: {out_video_dest}")
            if pipeline_mode == "media":
                return video_file

    # 4. Pipeline 4: Summary Video & Final Thumbnail Generation
    if pipeline_mode in ["all", "summary"]:
        try:
            from pipeline.thumbnail_generator import DynamicThumbnailGenerator
            from pipeline.summary_generator import ChapterSummaryGenerator
            summary_info = ChapterSummaryGenerator(chapter_dir).analyze_script()
            top_h = summary_info.get("thumbnail_hook", {}).get("top_line", "FORBIDDEN")
            bot_h = summary_info.get("thumbnail_hook", {}).get("bottom_line", "SECRET DEAL!")
            logo_f = Path(logo_path).resolve() if logo_path else (Path("output") / "spicy_manga_logo.jpg")
            thumb_gen = DynamicThumbnailGenerator(chapter_dir, logo_path=logo_f)
            thumb_path = thumb_gen.generate_thumbnail(top_hook=top_h, bottom_hook=bot_h)

            # Copy chapter thumbnail to output folder
            Path("output").mkdir(parents=True, exist_ok=True)
            out_thumb = Path("output") / f"{series_slug}_{ch_name}_thumbnail.jpg"
            shutil.copy2(thumb_path, out_thumb)
            print(f"[Pipeline] 🖼️  Dynamic YouTube thumbnail saved: {out_thumb}")

            # Save clean YouTube metadata text file for copying
            out_summary_txt = Path("output") / f"{series_slug}_{ch_name}_youtube_summary.txt"
            with open(out_summary_txt, "w", encoding="utf-8") as f:
                f.write(f"=== {series_slug.replace('-', ' ').title()} - {ch_name.replace('_', ' ').title()} ===\n\n")
                f.write("--- YOUTUBE TITLE OPTIONS (HIGH CTR) ---\n")
                for t in summary_info.get("youtube_titles", []):
                    f.write(f"• {t}\n")
                f.write("\n--- YOUTUBE DESCRIPTION ---\n")
                f.write(summary_info.get("youtube_description", ""))
            print(f"[Pipeline] 📝 YouTube metadata & titles saved: {out_summary_txt}")
        except Exception as e:
            print(f"[Pipeline] ⚠️ Thumbnail/Summary notice: {e}")

        if pipeline_mode == "summary":
            return out_video_dest if out_video_dest.exists() else (chapter_dir / f"{ch_name}.mp4")

    return chapter_dir / f"{ch_name}.mp4"


def main():
    parser = argparse.ArgumentParser(
        description="Manga-to-Video Multi-Chapter Narration Pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )

    parser.add_argument(
        "-i", "--input",
        type=str,
        required=True,
        help="Input: Manga series URL, single chapter URL, local folder, or PDF file."
    )
    parser.add_argument(
        "-m", "--manga-dir",
        type=str,
        default="./manga",
        help="Base folder to store chapter-wise frames, audio, and intermediate videos (default: ./manga)."
    )
    parser.add_argument(
        "-o", "--output",
        type=str,
        default="./output",
        help="Global output folder where final rendered videos will be stored (default: ./output)."
    )
    parser.add_argument(
        "-c", "--chapters",
        type=str,
        default="all",
        help="Chapters to process when given a series URL (e.g. '1', '1-3', '1,3,5' or 'all'). Default: all."
    )
    parser.add_argument(
        "--split", "--split-frames",
        type=int,
        default=DEFAULT_SPLIT_FRAMES,
        help=f"Split each frame into N vertical sub-panels (default: {DEFAULT_SPLIT_FRAMES} panels for optimal zoom/framing)."
    )
    parser.add_argument(
        "--overlap",
        type=float,
        default=DEFAULT_OVERLAP,
        help=f"Overlap percentage between vertical splits to preserve speech bubbles (default: {DEFAULT_OVERLAP})."
    )
    parser.add_argument(
        "-p", "--pipeline",
        choices=["all", "ingest", "extract", "media", "summary"],
        default=None,
        help="Pipeline engine to execute: 'ingest' (frames), 'extract' (dialogues), 'media' (voice & video), 'summary' (summary video & thumbnail), or 'all' (default: all)."
    )
    parser.add_argument(
        "-s", "--step",
        choices=["all", "download", "split", "script", "voice", "render", "summary"],
        default=None,
        help="Sub-step to execute: 'download', 'split', 'script', 'voice', 'render', or 'summary'."
    )
    parser.add_argument(
        "-v", "--voice",
        type=str,
        default=DEFAULT_VOICE,
        help=f"Voice identifier, preset, or ElevenLabs ID (e.g. 'FSjbVsYdGQ5KJ6l0Ul2r', 'recap_male'). Default: {DEFAULT_VOICE}"
    )
    parser.add_argument(
        "--elevenlabs-key",
        type=str,
        default=None,
        help="ElevenLabs API key for ultra-realistic studio voice synthesis."
    )
    parser.add_argument(
        "-a", "--aspect",
        choices=list(ASPECT_RATIOS.keys()),
        default=DEFAULT_ASPECT,
        help=f"Video aspect ratio (default: {DEFAULT_ASPECT})."
    )
    parser.add_argument(
        "--subtitles",
        action="store_true",
        default=False,
        help="Burn dialogue subtitle cards onto the video (default: False - clean video with no subtitles)."
    )
    parser.add_argument(
        "--combine-all",
        action="store_true",
        default=True,
        help="When processing multiple chapters, combine them into a single master video in the output folder."
    )
    parser.add_argument(
        "--intro",
        action="store_true",
        default=False,
        help="Generate and prepend a branded 'Spicy Manga' intro hook card and voiceover to chapter videos."
    )
    parser.add_argument(
        "--intro-text",
        type=str,
        default=None,
        help="Custom voiceover hook script to read during the intro segment."
    )
    parser.add_argument(
        "--logo",
        type=str,
        default="output/spicy_manga_logo.jpg",
        help="Path to YouTube channel logo image (default: output/spicy_manga_logo.jpg)."
    )
    parser.add_argument(
        "--pause", "--pause-duration",
        type=float,
        default=DEFAULT_PADDING_PAUSE,
        help=f"Pause duration in seconds after spoken dialogue before transitioning to the next frame (default: {DEFAULT_PADDING_PAUSE}s)."
    )
    parser.add_argument(
        "-w", "--workers",
        type=int,
        default=2,
        help="Number of concurrent chapter workers to run in parallel (default: 2 for multi-tasking across chapters)."
    )
    parser.add_argument(
        "--force",
        action="store_true",
        default=False,
        help="Force re-generation of all chapters even if output videos already exist."
    )

    args = parser.parse_args()

    # Determine pipeline mode (support both --pipeline and --step)
    pipeline_mode = args.pipeline or args.step or "all"

    # Resolve voice
    raw_voice = args.voice.strip()
    if "elevenlabs.io/voices/" in raw_voice:
        raw_voice = raw_voice.split("elevenlabs.io/voices/")[-1].strip("/")
    if raw_voice == "elevenlabs":
        raw_voice = "FSjbVsYdGQ5KJ6l0Ul2r"
    voice_name = RECOMMENDED_VOICES.get(raw_voice, raw_voice)

    manga_base_dir = Path(args.manga_dir).resolve()
    global_output_dir = Path(args.output).resolve()
    global_output_dir.mkdir(parents=True, exist_ok=True)

    input_source = args.input.strip()

    print("\n" + "=" * 60)
    print("🎬 Manga-to-Video Multi-Chapter Narration Pipeline")
    print(f"📁 Manga Workspace : {manga_base_dir}")
    print(f"📤 Output Directory : {global_output_dir}")
    print(f"🎙️  Voice            : {voice_name}")
    print(f"📐 Aspect Ratio     : {args.aspect} ({ASPECT_RATIOS[args.aspect][0]}x{ASPECT_RATIOS[args.aspect][1]})")
    print(f"💬 Subtitles        : {'ON' if args.subtitles else 'OFF (Clean video, audio narration only)'}")
    if args.split > 1:
        print(f"✂️  Frame Splitting  : 1 frame ➔ {args.split} vertical panels (overlap: {int(args.overlap*100)}%)")
    print("=" * 60 + "\n")

    # Case 1: Series URL with multiple chapters
    if MangaDownloader.is_series_url(input_source):
        series_slug = extract_series_slug(input_source)
        series_dir = manga_base_dir / series_slug
        series_dir.mkdir(parents=True, exist_ok=True)

        print(f"[Pipeline] Detected series URL for: '{series_slug}'")
        discovered = MangaDownloader.discover_chapters(input_source)

        if not discovered:
            print("[Pipeline] No chapters detected via direct scraping. Treating as single chapter...")
            discovered = [{"title": "Chapter 1", "number": 1.0, "url": input_source, "slug": "chapter_01"}]

        print(f"[Pipeline] Found {len(discovered)} total chapters:")
        for idx, ch in enumerate(discovered[:10]):
            print(f"  [{idx + 1:02d}] {ch['title']} -> {ch['url']}")
        if len(discovered) > 10:
            print(f"  ... and {len(discovered) - 10} more chapters.")

        selected_indices = parse_chapter_range(args.chapters, len(discovered))
        selected_chapters = [discovered[i] for i in selected_indices]
        print(f"\n[Pipeline] Will process {len(selected_chapters)} chapter(s): {[c['slug'] for c in selected_chapters]}")

        rendered_chapter_videos = []

        def _process_chapter_task(ch_item):
            ch_dir = series_dir / ch_item["slug"]
            try:
                v_path = process_single_chapter(
                    source_url_or_dir=ch_item["url"],
                    chapter_dir=ch_dir,
                    voice=voice_name,
                    aspect=args.aspect,
                    subtitles=args.subtitles,
                    split_frames=args.split,
                    overlap=args.overlap,
                    pipeline_mode=pipeline_mode,
                    elevenlabs_key=args.elevenlabs_key,
                    intro=args.intro,
                    intro_text=args.intro_text,
                    logo_path=args.logo,
                    force=args.force
                )
                return ch_item, ch_dir, v_path
            except Exception as e:
                print(f"\n[Pipeline] ❌ Error processing chapter '{ch_item.get('slug')}': {e}")
                traceback.print_exc()
                return ch_item, ch_dir, None

        if args.workers > 1 and len(selected_chapters) > 1:
            print(f"[Pipeline] 🚀 Multi-Tasking ACTIVE: Processing {len(selected_chapters)} chapters with {args.workers} concurrent workers in parallel...")
            with ThreadPoolExecutor(max_workers=args.workers) as executor:
                futures = {executor.submit(_process_chapter_task, ch): ch for ch in selected_chapters}
                for fut in as_completed(futures):
                    try:
                        ch_item, ch_dir, video_path = fut.result()
                        if pipeline_mode in ["all", "media", "render"] and video_path and video_path.exists() and video_path.is_file():
                            dest_video = global_output_dir / f"{series_slug}_{ch_item['slug']}.mp4"
                            if not dest_video.exists():
                                shutil.copy2(video_path, dest_video)
                            print(f"[Pipeline] 📦 Copied chapter video to output folder: {dest_video}")
                            rendered_chapter_videos.append(dest_video)
                    except Exception as e:
                        print(f"[Pipeline] ⚠️ Error collecting chapter result: {e}")
        else:
            for ch in selected_chapters:
                ch_dir = series_dir / ch["slug"]
                video_path = process_single_chapter(
                    source_url_or_dir=ch["url"],
                    chapter_dir=ch_dir,
                    voice=voice_name,
                    aspect=args.aspect,
                    subtitles=args.subtitles,
                    split_frames=args.split,
                    overlap=args.overlap,
                    pipeline_mode=pipeline_mode,
                    elevenlabs_key=args.elevenlabs_key,
                    intro=args.intro,
                    intro_text=args.intro_text,
                    logo_path=args.logo,
                    force=args.force
                )

                if pipeline_mode in ["all", "media", "render"] and video_path and video_path.exists() and video_path.is_file():
                    dest_video = global_output_dir / f"{series_slug}_{ch['slug']}.mp4"
                    if not dest_video.exists():
                        shutil.copy2(video_path, dest_video)
                    print(f"[Pipeline] 📦 Copied chapter video to output folder: {dest_video}")
                    rendered_chapter_videos.append(dest_video)

        if pipeline_mode in ["all", "media", "render", "summary"] and args.combine_all:
            # Always discover ALL available chapter videos for this series from output folder
            available_vids = sorted(
                list(global_output_dir.glob(f"{series_slug}_chapter_*.mp4")),
                key=lambda x: natural_sort_key(x.name)
            )
            vids_to_combine = available_vids if available_vids else rendered_chapter_videos

            if len(vids_to_combine) > 1:
                combined_dest = global_output_dir / f"{series_slug}_full_series.mp4"
                print(f"\n[Pipeline] 🎬 Merging {len(vids_to_combine)} chapters into full series video ({[v.name for v in vids_to_combine]})...")
                VideoRenderer.combine_videos(vids_to_combine, combined_dest)
            elif len(vids_to_combine) == 1:
                combined_dest = global_output_dir / f"{series_slug}_full_series.mp4"
                shutil.copy2(vids_to_combine[0], combined_dest)
                print(f"\n[Pipeline] 🎬 Saved full series master video: {combined_dest}")

            # Generate Master Final Series Thumbnail
            all_thumbs = sorted(
                list(global_output_dir.glob(f"{series_slug}_chapter_*_thumbnail.jpg")),
                key=lambda x: natural_sort_key(x.name)
            )
            if all_thumbs:
                master_thumb = global_output_dir / f"{series_slug}_final_thumbnail.jpg"
                shutil.copy2(all_thumbs[0], master_thumb)
                print(f"[Pipeline] 🖼️  Master series final thumbnail saved: {master_thumb}")

            # Generate Master Final YouTube Summary text file
            all_summaries = sorted(
                list(global_output_dir.glob(f"{series_slug}_chapter_*_youtube_summary.txt")),
                key=lambda x: natural_sort_key(x.name)
            )
            if all_summaries:
                master_summary = global_output_dir / f"{series_slug}_final_summary.txt"
                clean_sname = series_slug.replace("-", " ").title()
                with open(master_summary, "w", encoding="utf-8") as out_f:
                    out_f.write(f"====================================================\n")
                    out_f.write(f"  {clean_sname} - FULL SERIES / SUMMARY MANGA RECAP\n")
                    out_f.write(f"====================================================\n\n")
                    out_f.write(f"🔥 YOUTUBE TITLE SUGGESTIONS:\n")
                    out_f.write(f"1. He Made A Scandalous Deal With His Neighbor... | {clean_sname} (Full Story Recap)\n")
                    out_f.write(f"2. When A Dangerous Agreement Goes Too Far! | {clean_sname} [All Chapters Recap]\n")
                    out_f.write(f"3. A Forbidden Secret Unfolds... | {clean_sname} Full Manga Summary\n\n")
                    out_f.write(f"📝 CHAPTER BREAKDOWNS:\n\n")
                    for s_file in all_summaries:
                        out_f.write(s_file.read_text(encoding="utf-8"))
                        out_f.write("\n" + "-" * 50 + "\n\n")
                print(f"[Pipeline] 📋 Master series YouTube final summary saved: {master_summary}")

        print("\n" + "=" * 60)
        print("🎉 ALL CHAPTERS PROCESSED SUCCESSFULLY!")
        print(f"📂 Chapter folders with audio & frames : {series_dir}")
        print(f"🎥 Final Videos in Output folder     : {global_output_dir}")
        print("=" * 60 + "\n")

    # Case 2: Single chapter URL, local folder, or PDF
    else:
        if os.path.isdir(input_source):
            input_path = Path(input_source).resolve()

            # Check if this directory contains chapter subdirectories (e.g. manga/milf-exchange-plan)
            chapter_subdirs = sorted([
                d for d in input_path.iterdir()
                if d.is_dir() and (
                    d.name.lower().startswith("chapter") or
                    (d / "chapter_script.json").exists() or
                    (d / "frames").exists()
                )
            ], key=lambda x: natural_sort_key(x.name))

            if chapter_subdirs:
                # User passed a series directory containing multiple chapters!
                series_slug = input_path.name
                print(f"[Pipeline] Found {len(chapter_subdirs)} local chapter folder(s) in {input_path}")
                selected_indices = parse_chapter_range(args.chapters, len(chapter_subdirs))
                selected_chapters = [chapter_subdirs[i] for i in selected_indices]
                print(f"[Pipeline] Will process {len(selected_chapters)} chapter(s): {[c.name for c in selected_chapters]}")

                rendered_chapter_videos = []

                def _process_local_chapter_task(ch_dir_item):
                    try:
                        v_path = process_single_chapter(
                            source_url_or_dir=str(ch_dir_item),
                            chapter_dir=ch_dir_item,
                            voice=voice_name,
                            aspect=args.aspect,
                            subtitles=args.subtitles,
                            split_frames=args.split,
                            overlap=args.overlap,
                            pipeline_mode=pipeline_mode,
                            elevenlabs_key=args.elevenlabs_key,
                            intro=args.intro,
                            intro_text=args.intro_text,
                            logo_path=args.logo,
                            force=args.force
                        )
                        return ch_dir_item, v_path
                    except Exception as e:
                        print(f"\n[Pipeline] ❌ Error processing local chapter '{ch_dir_item.name}': {e}")
                        traceback.print_exc()
                        return ch_dir_item, None

                if args.workers > 1 and len(selected_chapters) > 1:
                    print(f"[Pipeline] 🚀 Multi-Tasking ACTIVE: Processing {len(selected_chapters)} local chapters with {args.workers} concurrent workers in parallel...")
                    with ThreadPoolExecutor(max_workers=args.workers) as executor:
                        futures = {executor.submit(_process_local_chapter_task, d): d for d in selected_chapters}
                        for fut in as_completed(futures):
                            try:
                                ch_dir_item, video_path = fut.result()
                                if pipeline_mode in ["all", "media", "render"] and video_path and video_path.exists() and video_path.is_file():
                                    dest_video = global_output_dir / f"{series_slug}_{ch_dir_item.name}.mp4"
                                    if not dest_video.exists():
                                        shutil.copy2(video_path, dest_video)
                                    print(f"[Pipeline] 📦 Copied chapter video to output folder: {dest_video}")
                                    rendered_chapter_videos.append(dest_video)
                            except Exception as e:
                                print(f"[Pipeline] ⚠️ Error processing local chapter: {e}")
                else:
                    for ch_dir in selected_chapters:
                        video_path = process_single_chapter(
                            source_url_or_dir=str(ch_dir),
                            chapter_dir=ch_dir,
                            voice=voice_name,
                            aspect=args.aspect,
                            subtitles=args.subtitles,
                            split_frames=args.split,
                            overlap=args.overlap,
                            pipeline_mode=pipeline_mode,
                            elevenlabs_key=args.elevenlabs_key,
                            intro=args.intro,
                            intro_text=args.intro_text,
                            logo_path=args.logo,
                            force=args.force
                        )
                        if pipeline_mode in ["all", "media", "render"] and video_path and video_path.exists() and video_path.is_file():
                            dest_video = global_output_dir / f"{series_slug}_{ch_dir.name}.mp4"
                            if not dest_video.exists():
                                shutil.copy2(video_path, dest_video)
                            print(f"[Pipeline] 📦 Copied chapter video to output folder: {dest_video}")
                            rendered_chapter_videos.append(dest_video)

                if pipeline_mode in ["all", "media", "render", "summary"] and args.combine_all:
                    # Always discover ALL available chapter videos for this series from output folder
                    available_vids = sorted(
                        list(global_output_dir.glob(f"{series_slug}_chapter_*.mp4")),
                        key=lambda x: natural_sort_key(x.name)
                    )
                    vids_to_combine = available_vids if available_vids else rendered_chapter_videos

                    if len(vids_to_combine) > 1:
                        combined_dest = global_output_dir / f"{series_slug}_full_series.mp4"
                        print(f"\n[Pipeline] 🎬 Merging {len(vids_to_combine)} chapters into full series video ({[v.name for v in vids_to_combine]})...")
                        VideoRenderer.combine_videos(vids_to_combine, combined_dest)
                    elif len(vids_to_combine) == 1:
                        combined_dest = global_output_dir / f"{series_slug}_full_series.mp4"
                        shutil.copy2(vids_to_combine[0], combined_dest)
                        print(f"\n[Pipeline] 🎬 Saved full series master video: {combined_dest}")

                    # Generate Master Final Series Thumbnail
                    all_thumbs = sorted(
                        list(global_output_dir.glob(f"{series_slug}_chapter_*_thumbnail.jpg")),
                        key=lambda x: natural_sort_key(x.name)
                    )
                    if all_thumbs:
                        master_thumb = global_output_dir / f"{series_slug}_final_thumbnail.jpg"
                        shutil.copy2(all_thumbs[0], master_thumb)
                        print(f"[Pipeline] 🖼️  Master series final thumbnail saved: {master_thumb}")

                    # Generate Master Final YouTube Summary text file
                    all_summaries = sorted(
                        list(global_output_dir.glob(f"{series_slug}_chapter_*_youtube_summary.txt")),
                        key=lambda x: natural_sort_key(x.name)
                    )
                    if all_summaries:
                        master_summary = global_output_dir / f"{series_slug}_final_summary.txt"
                        clean_sname = series_slug.replace("-", " ").title()
                        with open(master_summary, "w", encoding="utf-8") as out_f:
                            out_f.write(f"====================================================\n")
                            out_f.write(f"  {clean_sname} - FULL SERIES / SUMMARY MANGA RECAP\n")
                            out_f.write(f"====================================================\n\n")
                            out_f.write(f"🔥 YOUTUBE TITLE SUGGESTIONS:\n")
                            out_f.write(f"1. He Made A Scandalous Deal With His Neighbor... | {clean_sname} (Full Story Recap)\n")
                            out_f.write(f"2. When A Dangerous Agreement Goes Too Far! | {clean_sname} [All Chapters Recap]\n")
                            out_f.write(f"3. A Forbidden Secret Unfolds... | {clean_sname} Full Manga Summary\n\n")
                            out_f.write(f"📝 CHAPTER BREAKDOWNS:\n\n")
                            for s_file in all_summaries:
                                out_f.write(s_file.read_text(encoding="utf-8"))
                                out_f.write("\n" + "-" * 50 + "\n\n")
                        print(f"[Pipeline] 📋 Master series YouTube final summary saved: {master_summary}")

                print("\n" + "=" * 60)
                print("🎉 ALL CHAPTERS PROCESSED SUCCESSFULLY!")
                print(f"📂 Chapter folders : {input_path}")
                print(f"🎥 Final Videos in Output folder : {global_output_dir}")
                print("=" * 60 + "\n")
                return

            # Otherwise, it's an individual chapter folder!
            if (input_path / "chapter_script.json").exists() or (input_path / "frames").exists() or manga_base_dir.resolve() in input_path.parents:
                chapter_dir = input_path
            else:
                chapter_dir = manga_base_dir / input_path.name

            if chapter_dir.parent.name and chapter_dir.parent.resolve() != manga_base_dir.resolve() and chapter_dir.resolve() != manga_base_dir.resolve():
                ch_slug = f"{chapter_dir.parent.name}_{chapter_dir.name}"
            else:
                ch_slug = chapter_dir.name

        elif os.path.isfile(input_source):
            ch_slug = Path(input_source).stem
            chapter_dir = manga_base_dir / ch_slug
        else:
            s_slug = extract_series_slug(input_source)
            ch_num_match = re.search(r"chapter[-_ /]*([0-9]+)", input_source, re.IGNORECASE)
            if ch_num_match:
                ch_num = int(ch_num_match.group(1))
                ch_slug = f"chapter_{ch_num:02d}"
                chapter_dir = manga_base_dir / s_slug / ch_slug
                dest_slug = f"{s_slug}_{ch_slug}"
            else:
                ch_slug = f"chapter_{s_slug}"
                chapter_dir = manga_base_dir / ch_slug
                dest_slug = ch_slug

        video_path = process_single_chapter(
            source_url_or_dir=input_source,
            chapter_dir=chapter_dir,
            voice=voice_name,
            aspect=args.aspect,
            subtitles=args.subtitles,
            split_frames=args.split,
            overlap=args.overlap,
            pipeline_mode=pipeline_mode,
            elevenlabs_key=args.elevenlabs_key,
            intro=args.intro,
            intro_text=args.intro_text,
            logo_path=args.logo,
            force=args.force
        )

        if pipeline_mode in ["all", "media", "render"] and video_path and video_path.exists() and video_path.is_file():
            dest_video = global_output_dir / f"{dest_slug}.mp4"
            if not dest_video.exists():
                shutil.copy2(video_path, dest_video)
            print(f"\n[Pipeline] 📦 Copied final video to output folder: {dest_video}")

        print("\n" + "=" * 60)
        print("🎉 SINGLE CHAPTER PROCESSED SUCCESSFULLY!")
        print(f"📂 Chapter folder : {chapter_dir}")
        if pipeline_mode in ["all", "media", "render"] and (global_output_dir / f'{ch_slug}.mp4').exists():
            print(f"🎥 Final Video    : {global_output_dir / f'{ch_slug}.mp4'}")
        elif pipeline_mode in ["media", "voice"]:
            print(f"🎧 Spoken Audio   : {chapter_dir / 'audio' / 'full_chapter_audio.mp3'}")
        print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
