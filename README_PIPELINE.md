# 🎬 Manga-to-Video Multi-Chapter Narration Pipeline (v2)

An automated high-speed media pipeline that discovers and pulls manga chapters, extracts dialogue, synthesizes neural voice narration (ElevenLabs, Edge-TTS, and Windows SAPI), and renders synchronized **1080p MP4 videos** chapter-by-chapter and series-wide.

---

## 🏛️ Architecture: 3-Pipeline Head & Subordinate Worker Model

The system is decoupled into three independent, high-performance pipeline engines:

```
                  ┌───────────────────────────────────────────────┐
                  │      Master Controller (run_pipeline.py)       │
                  └──────┬──────────────────┬──────────────────┬──┘
                         │                  │                  │
                         ▼                  ▼                  ▼
              ┌─────────────────────┐┌─────────────────────┐┌─────────────────────┐
              │    PIPELINE 1       ││    PIPELINE 2       ││    PIPELINE 3       │
              │ Ingest & Splitting  ││ Content Extraction  ││  Audio & Video Gen  │
              └──────────┬──────────┘└──────────┬──────────┘└──────────┬──────────┘
                         │                      │                      │
                   [Head / Coord]         [Head / Coord]         [Head / Coord]
                         │                      │                      │
                 ┌───────┴───────┐      ┌───────┴───────┐      ┌───────┴───────┐
                 │ Subordinates: │      │ Subordinates: │      │ Subordinates: │
                 │ - Downloader  │      │ - Bubble Fltr │      │ - 11Labs/TTS  │
                 │ - 6-Way Slice │      │ - OCR Workers │      │ - Audio Stitch│
                 │   ThreadPool  │      │ - Ad Cleaner  │      │ - 1-Pass Video│
                 └───────────────┘      └───────────────┘      └───────────────┘
```

1. **Pipeline 1 (`ingest`)**: Downloads chapter pages and executes **parallel multi-core 6-panel vertical splitting** with 6% overlap in ~2 seconds.
2. **Pipeline 2 (`extract`)**: Uses a **1ms Smart Bubble Pre-Filter** to skip empty scenery panels (cutting OCR time by 60%), runs dialogue OCR, and strips scanlation watermarks.
3. **Pipeline 3 (`media`)**: Generates voiceover concurrently across worker pools (ElevenLabs / Edge-TTS / Windows SAPI fallback), concatenates `full_chapter_audio.mp3`, and encodes the 1080p video in a **Single-Pass FFmpeg stream in ~15–20 seconds** with zero temporary video files.

---

## 📁 Automatic Folder Organization

```
workspace/
├── manga/
│   └── <manga_series_name>/
│       ├── chapter_01/
│       │   ├── frames_original/           <- Backup of un-split raw frames
│       │   ├── frames/                    <- 6-way focused zoom panels
│       │   ├── audio/
│       │   │   ├── frame_001.mp3          <- Frame-by-frame dialogue audio
│       │   │   ├── frame_002.mp3
│       │   │   └── full_chapter_audio.mp3 <- Continuous audio for ENTIRE chapter
│       │   ├── chapter_script.json        <- Clean dialogue transcript
│       │   └── chapter_01.mp4             <- Intermediate chapter video
│       ├── chapter_02/
│       │   └── ...
├── output/
│   ├── <manga_name>_chapter_01.mp4       <- Final ready-to-watch video (Chapter 1)
│   ├── <manga_name>_chapter_02.mp4       <- Final ready-to-watch video (Chapter 2)
│   └── <manga_name>_full_series.mp4      <- All chapters stitched into 1 master video
```

---

## 🚀 How to Run

### 1. Run Complete Pipeline on a Series URL
```bash
python run_pipeline.py --input "https://hentai20.io/manga/milf-exchange-plan/" --chapters 1 --split 6 --aspect 16:9
```

### 2. Run with ElevenLabs Studio Voice (`FSjbVsYdGQ5KJ6l0Ul2r`)
```bash
python run_pipeline.py --input "./manga/milf-exchange-plan/chapter_01" --pipeline media --voice FSjbVsYdGQ5KJ6l0Ul2r --elevenlabs-key "YOUR_KEY"
```
*(If no ElevenLabs key is provided, it automatically falls back to Edge-TTS / Windows SAPI so rendering never stalls).*

### 3. Run Individual Pipeline Engines Standalone
```bash
# Pipeline 1: Only download and split frames into 6 panels
python run_pipeline.py --input "https://..." --pipeline ingest

# Pipeline 2: Only extract dialogue and generate chapter_script.json
python run_pipeline.py --input "./manga/series/chapter_01" --pipeline extract

# Pipeline 3: Only synthesize voice narration and render 1080p video
python run_pipeline.py --input "./manga/series/chapter_01" --pipeline media
```

---

## 🎙️ Voice Presets & ElevenLabs

| Voice Name / ID | Style | Engine |
| :--- | :--- | :--- |
| **`FSjbVsYdGQ5KJ6l0Ul2r`** | Ultra-realistic, expressive storytelling | ElevenLabs API |
| **`recap_male`** | Deep, documentary recap narrator | Edge-TTS (`en-US-ChristopherNeural`) |
| **`recap_male_dynamic`** | Energetic, dramatic male narrator | Edge-TTS (`en-US-GuyNeural`) |
| **`recap_male_epic`** | British, epic narrator | Edge-TTS (`en-GB-RyanNeural`) |
| **`recap_female`** | Clear, narrative recap female | Edge-TTS (`en-US-JennyNeural`) |
| **`offline`** | 100% offline Windows native system voice | Windows SAPI (`SpVoice`) |
