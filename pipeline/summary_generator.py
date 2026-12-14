"""
pipeline/summary_generator.py
Analyzes chapter dialogue and visual script to dynamically generate:
1. High-retention video intro hook voiceover scripts tailored to that specific chapter.
2. High-CTR YouTube titles tailored to the chapter's actual characters and scandalous moments.
3. YouTube video descriptions with synopsis, timestamps, and hashtags.
4. Thumbnail 2-line punchy hook text for the dynamic thumbnail generator.
"""

import re
import json
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple


# Known common series tropes and themes mapped to punchy thumbnail hooks
DRAMA_HOOK_PRESETS = [
    (["secret", "masturbat", "bedroom", "touch", "body", "look"], ("FORBIDDEN", "SECRET DEAL!")),
    (["beach", "oil", "lather", "swap", "swimsuit", "sunbathe"], ("HE ASKED", "TO SWAP?!")),
    (["confiscate", "game", "brat", "friend", "club"], ("CAUGHT IN", "THE ACT!")),
    (["virgin", "recording", "practice", "slide", "wish"], ("A SCANDALOUS", "PROPOSAL!")),
    (["mom", "stepmom", "neighbor", "hard", "watching"], ("SHE CAUGHT", "HIM WATCHING!")),
]


class ChapterSummaryGenerator:
    """
    Dynamically analyzes chapter script and dialogue to craft
    chapter-specific intro hooks, YouTube titles, and thumbnail slogans.
    """

    def __init__(self, chapter_dir: Path):
        self.chapter_dir = Path(chapter_dir)
        self.script_file = self.chapter_dir / "chapter_script.json"
        self.metadata_file = self.chapter_dir / "youtube_metadata.json"

    def _extract_series_and_chapter_names(self) -> Tuple[str, str]:
        """Resolves clean human-readable series title and chapter number."""
        parent_name = self.chapter_dir.parent.name
        ch_name = self.chapter_dir.name

        # Clean series name
        if parent_name and parent_name.lower() not in {"manga", "test", "output", "temp"}:
            clean_series = parent_name.replace("-", " ").replace("_", " ").title()
        else:
            clean_series = ch_name.replace("-", " ").replace("_", " ").title()

        # Clean chapter name
        m = re.search(r'(?:chapter|ch)[_\s-]*0*(\d+)', ch_name, re.IGNORECASE)
        if m:
            clean_ch = f"Chapter {m.group(1)}"
        else:
            clean_ch = ch_name.replace("_", " ").title()

        return clean_series, clean_ch

    def analyze_script(self) -> Dict[str, Any]:
        """
        Parses chapter dialogue to discover characters, dramatic themes, and story climax.
        """
        series_name, ch_name = self._extract_series_and_chapter_names()

        dialogue_lines: List[str] = []
        if self.script_file.exists():
            try:
                with open(self.script_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                for f in data.get("frames", []):
                    d = f.get("dialogue") or f.get("narration") or ""
                    clean = re.sub(r'<break[^>]*/>|(?i)\bbreak\s+time\b(?:\s*"?\s*\d*(?:\.\d+)?s?"?\s*/?>?)?', '', d)
                    clean = re.sub(r'\.{2,}', ' ', clean).strip()
                    if clean and len(clean) > 3:
                        dialogue_lines.append(clean)
            except Exception:
                pass

        full_text = " ".join(dialogue_lines).lower()

        # 1. Detect Character Names
        detected_characters = []
        for name in ["Goeun", "Eunnam", "Jidong", "Jayeong", "Hayoung", "Sora"]:
            if name.lower() in full_text:
                detected_characters.append(name)

        # 2. Select Dynamic Thumbnail Hook Text (2-line punch)
        selected_hook_top = "FORBIDDEN"
        selected_hook_bottom = "SECRET DEAL!"

        for keywords, (top_text, bottom_text) in DRAMA_HOOK_PRESETS:
            match_score = sum(1 for kw in keywords if kw in full_text)
            if match_score >= 2:
                selected_hook_top = top_text
                selected_hook_bottom = bottom_text
                break

        # 3. Formulate Dynamic Intro Hook Script (Spoken in Video)
        if detected_characters:
            char_str = " and ".join(detected_characters[:2])
            story_context = f"When {char_str} cross paths in a private encounter, hidden desires and dangerous agreements begin to unfold."
        else:
            story_context = "When quiet neighborly encounters ignite forbidden desires, a scandalous secret is set into motion."

        # Specific tailored touches based on dialogue keywords
        if "beach" in full_text or "oil" in full_text:
            story_context = "When a summer beach getaway turns up the heat, an innocent friendship spirals into a scandalous arrangement."
        elif "recording" in full_text or "practice" in full_text:
            story_context = "When private curiosity crosses the line into a secret agreement, a scandalous game begins."

        intro_speech = (
            f"Welcome to Spicy Manga! Today, we are diving into {ch_name} of {series_name}. "
            f"{story_context} "
            f"Make sure to like and subscribe for more spicy recaps, and let's get right into the story!"
        )

        # 4. Formulate Clickable YouTube Titles (High CTR)
        title_options = [
            f"He Made A Scandalous Deal With His Neighbor... | {series_name} - {ch_name} (Manga Recap)",
            f"When Neighborly Encounters Go Too Far! | {series_name} [{ch_name}] Story Recap",
            f"A Dangerous Arrangement Begins... | {series_name} {ch_name} Explained",
        ]

        # 5. Formulate Full YouTube Description
        description = (
            f"What happens when a seemingly harmless secret agreement spirals out of control? "
            f"In {ch_name} of {series_name}, unexpected encounters ignite hidden desires and set a dramatic chain of events in motion!\n\n"
            f"Make sure to LIKE 👍 and SUBSCRIBE 🔔 for the next chapter and more exciting manga recaps!\n\n"
            f"⏱️ Timestamps:\n"
            f"0:00 - Introduction & Story Hook\n"
            f"0:15 - {ch_name}: The Secret Begins\n"
            f"3:00 - The Tension Rises\n"
            f"6:00 - Outro & Next Chapter Preview\n\n"
            f"📖 Series: {series_name}\n"
            f"📚 Chapter: {ch_name}\n"
            f"🎙️ Narrator: Spicy Manga AI Recaps\n\n"
            f"⚠️ Disclaimer:\n"
            f"All manga artwork and story rights belong to their respective original authors and publishers. "
            f"This channel provides transformative commentary, educational summary, and story recap under Fair Use guidelines.\n\n"
            f"#MangaRecap #ManhwaRecap #SpicyManga #Webtoon #MangaExplained #AnimeRecap"
        )

        summary_data = {
            "series_name": series_name,
            "chapter_name": ch_name,
            "characters_detected": detected_characters,
            "intro_hook_speech": intro_speech,
            "thumbnail_hook": {
                "top_line": selected_hook_top,
                "bottom_line": selected_hook_bottom
            },
            "youtube_titles": title_options,
            "youtube_description": description
        }

        # Save metadata to chapter folder
        try:
            with open(self.metadata_file, "w", encoding="utf-8") as f:
                json.dump(summary_data, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

        return summary_data
