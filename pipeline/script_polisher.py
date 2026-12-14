"""
pipeline/script_polisher.py
Cleans raw manga OCR text into natural, emotional, and grammatically smooth dialogue:
1. Strips scanlation credits, web domains, and OCR debris (e.g. '.org', 'Th', 'Tla', 'unatscai').
2. Corrects common OCR misspellings into natural English words (e.g. 'phssy' -> 'pussy', 'slper' -> 'super').
3. Injects natural conversational pauses (... , —) so dialogue sounds expressive and human.
4. Converts aggressive ALL-CAPS into Sentence Case to prevent TTS from spelling words letter-by-letter.
5. Automatically marks scanlation title/credit cards and empty noise as silent frames.
"""

import re
import json
from pathlib import Path
from typing import Dict, Any, List, Optional
from .config import DEFAULT_PADDING_PAUSE, DEFAULT_ART_PAUSE

# Patterns that indicate a frame is a pure standalone scanlation/credit title card (no story dialogue)
STANDALONE_CREDIT_PATTERNS = [
    r'(?i)\bchapter\s+staff\b',
    r'(?i)\bproofreader\b',
    r'(?i)\bauthor\b',
    r'(?i)\bartist\b',
    r'(?i)\btranslator\b',
    r'(?i)\braws?\b',
    r'(?i)\bto be continued\b',
    r'(?i)\buploaded\s+by\b',
    r'(?i)\bsupport\s+the\s+author\b',
    r'(?i)\bread\s+chapters?\s+early\b',
]

# Watermarks and scanlator stamps to strip out of dialogue without deleting the real story dialogue
WATERMARK_PATTERNS = [
    r'(?i)\bl[uv]m?ar\s*scam?s?(\.org|\.com|\.net)?\b',
    r'(?i)\bunatscai\b',
    r'(?i)\bhulk\s*hogan\b',
    r'(?i)\bho[ad]m:?\b',
    r'(?i)\bdrivers\s+jovertaki\b',
    r'(?i)\bdiscord(\.gg|\.io|\.com)?\S*\b',
    r'(?i)\bpatreon(\.com)?\S*\b',
    r'(?i)\bvisit\s+\S+\.(com|org|net)\b',
]

# Random standalone OCR noise tokens that should be completely removed
OCR_NOISE_TOKENS = {
    'th', 'tla', 'va', 'vh', 'na', 't4', 'ssr', 'aaax', 'm^', 'dt', 'rta', 'blo',
    '4-f', 'mw', 'ja', 'klz', 'fz', 's4', 'z4', 'hadboo', 'xoa', 'mlex', 'km',
    'org', 'com', 'net', 'lunarscam', 'lvnarscan', 'loading', 'somewheke', 'qhietly', 'y2', 'vaye',
    'augnter', 'ajbcfion', 'tudy', 'grov', 'sisler', 'bdiot', 'gupvog', 'nagap', 'imomsl', 'myteall'
}

# Common manga lettering OCR typos mapped to correct words
MANGA_OCR_FIXES = [
    (r'(?i)\bcarefll\b', 'careful'),
    (r'(?i)\bskinb\b', 'skin'),
    (r'(?i)\byolr\b', 'your'),
    (r'(?i)\bham\s+jidong\b', 'Jidong'),
    (r'(?i)\b(thyoteuoteved|mytealmoms|bufvod|nagafme)\b', ''),
    (r'(?i)\bfhthre\b', 'future'),
    (r'(?i)\bwoppv\b', 'worry'),
    (r'(?i)\bgoen\b', 'Goeun'),
    (r'(?i)\bphssy\b', 'pussy'),
    (r'(?i)\bslper\b', 'super'),
    (r'(?i)\btlrns\b', 'turns'),
    (r'(?i)\bmhch\b', 'much'),
    (r'(?i)\btolch\b', 'touch'),
    (r'(?i)\bahj[lh]mmas?\b', 'Ajumma'),
    (r'(?i)\bahj[lh]mma\'s\b', "Ajumma's"),
    (r'(?i)\bgoeln\b', 'Goeun'),
    (r'(?i)\bcoeun\b', 'Goeun'),
    (r'(?i)\beu?hnnam\b', 'Eunnam'),
    (r'(?i)\belnnam\b', 'Eunnam'),
    (r'(?i)\bjidonc\b', 'Jidong'),
    (r'(?i)\bjayeonc\b', 'Jayeong'),
    (r'(?i)\btnd\b', 'and'),
    (r'(?i)\bwolld\b', 'would'),
    (r'(?i)\bcold\b', 'could'),
    (r'(?i)\bcolld\b', 'could'),
    (r'(?i)\bolt\b', 'out'),
    (r'(?i)\bwolldnt\b', "wouldn't"),
    (r'(?i)\bforefinge\b', 'forefinger'),
    (r'(?i)\bmornincs\b', 'mornings'),
    (r'(?i)\bbiolocical\b', 'biological'),
    (r'(?i)\bmasturbating\b', 'masturbating'),
    (r'(?i)\bhaangh\b', 'Haah...'),
    (r'(?i)\bky[a]+ll\b', 'Kyaa!'),
    (r'(?i)\bchopl?\b', 'chop'),
    (r'(?i)\blse\b', 'use'),
    (r'(?i)\bhse\b', 'use'),
    (r'(?i)\bghed\b', "she'd"),
    (r'(?i)\bwiihuui\b', 'without'),
    (r'(?i)\bgomeone\b', 'someone'),
    (r'(?i)\bneichbors?\b', 'neighbors'),
    (r'(?i)\bsodkikgker\b', ''),
    (r'(?i)\bjvices\b', 'juices'),
    (r'(?i)\bjiuices\b', 'juices'),
    (r'(?i)\bossyt\b', ''),
    (r'(?i)\btrolblesome\b', 'troublesome'),
    (r'(?i)\bs0\b', 'so'),
    (r'(?i)\bwhoa\b', 'whoa...'),
    (r'(?i)\byoh\b', 'you'),
    (r'(?i)\byol\b', 'you'),
    (r'(?i)\byo4\b', 'you'),
    (r'(?i)\bsholl?d\b', 'should'),
    (r'(?i)\bshohld\b', 'should'),
    (r'(?i)\bfuchs\b', 'focus'),
    (r'(?i)\bfochs\b', 'focus'),
    (r'(?i)\bfocusl\b', 'focus!'),
    (r'(?i)\bbht\b', 'but'),
    (r'(?i)\bbldy\b', 'body'),
    (r'(?i)\bblt\b', 'but'),
    (r'(?i)\bhgl?y\b', 'ugly'),
    (r'(?i)\blgl?y\b', 'ugly'),
    (r'(?i)\brht\b', 'right'),
    (r'(?i)\briht\b', 'right'),
    (r'(?i)\banoey\b', 'annoy'),
    (r'(?i)\biwanna\b', 'I wanna'),
    (r'(?i)\bhher\b', 'her'),
    (r'(?i)\btolching\b', 'touching'),
    (r'(?i)\benolgh\b', 'enough'),
    (r'(?i)\bbecin\b', 'begin'),
    (r'(?i)\balgo\b', 'also'),
    (r'(?i)\bthoucht\b', 'thought'),
    (r'(?i)\bjlst\b', 'just'),
    (r'(?i)\bjhst\b', 'just'),
    (r'(?i)\bigotta\b', 'I gotta'),
    (r'(?i)\bclockl\b', "o'clock"),
    (r'(?i)\biwas\b', 'I was'),
    (r'(?i)\bbecahse\b', 'because'),
    (r'(?i)\bbecalse\b', 'because'),
    (r'(?i)\bwhta\b', ''),
    (r'(?i)\baoay entry: getst lumpl\b', ''),
    (r'(?i)\bmoml\b', 'mom'),
    (r'(?i)\babolt\b', 'about'),
    (r'(?i)\baboht\b', 'about'),
    (r'(?i)\bdiscove?revil\b', 'discovered'),
    (r'(?i)\bcllb\b', 'club'),
    (r'(?i)\bplblic\b', 'public'),
    (r'(?i)\bslrely\b', 'surely'),
    (r'(?i)\bsthff\b', 'stuff'),
    (r'(?i)\boltside\b', 'outside'),
    (r'(?i)\battacki\b', 'attack!'),
    (r'(?i)\bheyl\b', 'hey!'),
    (r'(?i)\bdiscoveredi\b', 'discovered!'),
    (r'(?i)\bchopil\b', 'chop!'),
    (r'(?i)\bqouble\b', 'double'),
    (r'(?i)\btocether\b', 'together'),
    (r'(?i)\btalkinc\b', 'talking'),
    (r'(?i)\byounc\b', 'young'),
    (r'(?i)\baco\b', 'ago'),
    (r'(?i)\bgince\b', 'since'),
    (r'(?i)\bgpecial\b', 'special'),
    (r'(?i)\bbeinc\b', 'being'),
    (r'(?i)\bfriendg\b', 'friends'),
    (r'(?i)\bgmallest\b', 'smallest'),
    (r'(?i)\bghare\b', 'share'),
    (r'(?i)\bfiglres\b', 'figures'),
    (r'(?i)\bwonderfhl\b', 'wonderful'),
    (r'(?i)\bthohgh\b', 'though'),
    (r'(?i)\btholgh\b', 'though'),
    (r'(?i)\bbealtifll\b', 'beautiful'),
    (r'(?i)\bmlst\b', 'must'),
    (r'(?i)\bstlck\b', 'stuck'),
    (r'(?i)\btrolbled\b', 'troubled'),
    (r'(?i)\b50\s+hard\b', 'so hard'),
    (r'(?i)\blnload\b', 'unload'),
    (r'(?i)\bbrolght\b', 'brought'),
    (r'(?i)\bglys\b', 'guys'),
    (r'(?i)\bghys\b', 'guys'),
    (r'(?i)\bbeforgc\b', 'before we'),
    (r'(?i)\bout\s+skin\b', 'our skin'),
    (r'(?i)\byolrself\b', 'yourself'),
    (r'(?i)\bthorolghly\b', 'thoroughly'),
    (r'(?i)\bhncomfortable\b', 'uncomfortable'),
    (r'(?i)\bmlch\b', 'much'),
    (r'(?i)\bcalse\b', 'cause'),
    (r'(?i)\bunhie\b', 'unnie'),
    (r'(?i)\bsokry\b', 'Sorry'),
    (r'(?i)\bminutes\s+about\s+j[i]?uices\b', ''),
    (r'(?i)\byear\s*\d+\s*month\s*\d+\s*day\s*\d+\b', ''),
    (r'(?i)\b10\s*0\s*,?\s*o\'clock\b', "10 o'clock"),
    (r'(?i)\bitll\b', "it'll"),
    (r'(?i)\bhes\b', "he's"),
    (r'(?i)\bcant\b', "can't"),
    (r'(?i)\bdont\b', "don't"),
    (r'(?i)\bwhata\b', 'what a'),
    (r'(?i)\blvnarscan\b', ''),
    (r'(?i)\blumarscam\b', ''),
    (r'(?i)\bhulk\s*hogan\b', ''),
]


def is_gibberish(text: str) -> bool:
    """Detects pure OCR hallucination noise that contains no pronounceable English dialogue."""
    words = re.findall(r'[a-zA-Z]+', text)
    if not words:
        return True
    vowels = set('aeiouy')
    vowel_less = [w for w in words if len(w) >= 3 and not any(v in w.lower() for v in vowels)]
    if len(words) <= 2 and len(vowel_less) == len(words):
        return True
    if vowel_less and len(vowel_less) / len(words) >= 0.60:
        return True
    return False


def clean_dialogue_line(text: str) -> str:
    """Cleans a single dialogue string, fixing typos and stripping noise."""
    if not text:
        return ""

    # Strip existing break tags to prevent corruption on re-runs, and replace with natural pause
    t = re.sub(r'<break[^>]*/>', ' ... ', text, flags=re.IGNORECASE)
    t = re.sub(r'(?i)\bbreak\s+time\b(?:\s*"?\s*\d*(?:\.\d+)?s?"?\s*/?>?)?', ' ... ', t)

    # Strip scanlator watermarks from text without deleting real story dialogue
    for pat in WATERMARK_PATTERNS:
        t = re.sub(pat, ' ', t)

    # Check if the frame is a pure standalone credit/title card with no real story dialogue
    words_count = len(re.findall(r'[a-zA-Z]+', t))
    credit_hits = sum(1 for pat in STANDALONE_CREDIT_PATTERNS if re.search(pat, t))
    if credit_hits >= 2 or (credit_hits >= 1 and words_count < 16):
        return ""

    if is_gibberish(t):
        return ""

    t = t.strip()

    # Apply word corrections
    for pat, rep in MANGA_OCR_FIXES:
        t = re.sub(pat, rep, t)

    # Strip symbols & clean weird punctuation
    t = re.sub(r'[\@\#\$\%\^\&\*\_\=\+\[\]\{\}\<\>\|\\]', ' ', t)
    t = re.sub(r'\.org|\.com|\.net', ' ', t, flags=re.IGNORECASE)

    # Convert trailing colons to periods
    t = re.sub(r':\s*$', '.', t)
    t = re.sub(r':(?=\s+)', '... ', t)

    # Convert repeated semicolons/colons/dots into natural speech pauses
    t = re.sub(r'[;:,]{2,}', '... ', t)
    t = re.sub(r';\s*', ', ', t)
    t = re.sub(r'\.\s*\.', '...', t)

    # Filter isolated noise tokens
    words = t.split()
    filtered_words = []
    valid_short_words = {
        'i', 'me', 'my', 'we', 'us', 'he', 'she', 'it', 'so', 'to', 'no', 'oh', 'ah',
        'in', 'on', 'at', 'is', 'am', 'up', 'do', 'go', 'if', 'as', 'ok', 'be',
        'of', 'or', 'by', 'an', 'ha', 'um', 'uh', 'hi', 'ya', 'yo', 'mm', 'eh',
        'hm', 'ow', 'tv'
    }

    for w in words:
        clean_w = re.sub(r'[^a-zA-Z0-9]', '', w).lower()
        if clean_w in OCR_NOISE_TOKENS:
            continue
        if len(clean_w) <= 2 and clean_w not in valid_short_words and not clean_w.isdigit():
            continue
        filtered_words.append(w)

    t = " ".join(filtered_words).strip()
    if len(t) < 2 or not re.search(r'[a-zA-Z]', t):
        return ""

    # Convert aggressive ALL CAPS into natural Sentence Case
    # This prevents ElevenLabs and TTS engines from spelling out letters
    sentences = re.split(r'([.!?]+)\s*', t)
    reconstructed = []
    for i in range(0, len(sentences) - 1, 2):
        s_text = sentences[i].strip()
        s_punct = sentences[i + 1].strip()
        if s_text:
            s_text = s_text.capitalize()
            for name in ['Goeun', 'Eunnam', 'Jidong', 'Ajumma', 'Jayeong', 'Kim', 'Park']:
                s_text = re.sub(rf'(?i)\b{name}\b', name, s_text)
            reconstructed.append(f"{s_text}{s_punct}")

    if len(sentences) % 2 == 1 and sentences[-1].strip():
        last = sentences[-1].strip().capitalize()
        for name in ['Goeun', 'Eunnam', 'Jidong', 'Ajumma', 'Jayeong', 'Kim', 'Park']:
            last = re.sub(rf'(?i)\b{name}\b', name, last)
        reconstructed.append(last)

    # Insert natural speech bubble pause (...) between distinct sentences so characters don't rush
    clean_reconstructed = [s for s in reconstructed if s and len(s) >= 2]
    if len(clean_reconstructed) > 1:
        result = ' ... '.join(clean_reconstructed)
    else:
        result = clean_reconstructed[0] if clean_reconstructed else ""

    result = re.sub(r'(\s*\.\.\.\s*)+', ' ... ', result)
    result = re.sub(r'\s+', ' ', result).strip()
    return result


def clean_for_comp(s: str) -> str:
    """Strips punctuation, spaces, and break tags for fuzzy duplicate comparison."""
    clean = re.sub(r'<break[^>]*/>|(?i)\bbreak\s+time\b|\.\.\.', '', s)
    return re.sub(r'[^a-zA-Z0-9]', '', clean).lower()


def is_bubble_duplicate(b_prev: str, b_curr: str) -> bool:
    """
    Returns True ONLY if b_curr is a genuine duplicate speech bubble from vertical slice overlap.
    Never flags new sentences or short conversational replies as duplicates.
    """
    c_prev = clean_for_comp(b_prev)
    c_curr = clean_for_comp(b_curr)
    if not c_prev or not c_curr:
        return False

    # Exact identical bubble across slice boundary
    if c_curr == c_prev:
        return True

    len_prev = len(c_prev)
    len_curr = len(c_curr)

    # Substring duplicate: only if one is a substantial portion (>= 80%) of the other
    # (e.g. slight OCR crop at the boundary), NOT when one is a short word in a new sentence
    if len_curr >= 6 and len_prev >= 6:
        if c_curr in c_prev and len_curr >= 0.80 * len_prev:
            return True
        if c_prev in c_curr and len_prev >= 0.80 * len_curr:
            return True

    # High fuzzy similarity (>= 88%) for slight OCR character mistakes on the exact same bubble
    import difflib
    ratio = difflib.SequenceMatcher(None, c_prev, c_curr).ratio()
    if ratio >= 0.88 and min(len_prev, len_curr) >= 8:
        return True

    return False


def deduplicate_consecutive_bubbles(frames: List[Dict[str, Any]]) -> int:
    """
    Eliminates speech bubbles repeated across consecutive frames due to vertical slice overlap.
    """
    dedup_count = 0
    for i in range(len(frames) - 1):
        f_prev = frames[i]
        f_curr = frames[i + 1]

        t_prev = f_prev.get("dialogue", "").strip()
        t_curr = f_curr.get("dialogue", "").strip()
        if not t_prev or not t_curr:
            continue

        prev_bubbles = [b.strip() for b in re.split(r'<break[^>]*/>|\.\.\.', t_prev) if b.strip()]
        curr_bubbles = [b.strip() for b in re.split(r'<break[^>]*/>|\.\.\.', t_curr) if b.strip()]
        if not prev_bubbles or not curr_bubbles:
            continue

        filtered_curr_bubbles = []
        dropped_any = False

        for b in curr_bubbles:
            # Check if this bubble already appeared in ANY of the bubbles of prev frame
            if any(is_bubble_duplicate(pb, b) for pb in prev_bubbles):
                dropped_any = True
                dedup_count += 1
                continue
            filtered_curr_bubbles.append(b)

        if dropped_any:
            if not filtered_curr_bubbles:
                f_curr["dialogue"] = ""
                f_curr["narration"] = ""
                f_curr["is_silent"] = True
                f_curr["art_pause_seconds"] = DEFAULT_ART_PAUSE
            else:
                new_dialogue = ' ... '.join(filtered_curr_bubbles)
                f_curr["dialogue"] = new_dialogue
                f_curr["narration"] = new_dialogue

    return dedup_count


def polish_chapter_script(script_file: Path, padding_pause: float = DEFAULT_PADDING_PAUSE) -> Dict[str, Any]:
    """
    Loads chapter_script.json, thoroughly sanitizes and humanizes all dialogue lines,
    sets natural breath pauses between speech, deduplicates overlapping bubbles across frames,
    and saves the polished script.
    """
    script_path = Path(script_file)
    if not script_path.exists():
        raise FileNotFoundError(f"Chapter script missing: {script_path}")

    with open(script_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    frames = data.get("frames", [])
    updated_count = 0
    silent_count = 0

    for frame in frames:
        old_dialogue = frame.get("dialogue") or frame.get("narration") or ""
        if not old_dialogue:
            frame["is_silent"] = True
            frame["art_pause_seconds"] = DEFAULT_ART_PAUSE
            continue

        clean_text = clean_dialogue_line(old_dialogue)
        if not clean_text or len(clean_text) < 3:
            frame["dialogue"] = ""
            frame["narration"] = ""
            frame["is_silent"] = True
            frame["art_pause_seconds"] = DEFAULT_ART_PAUSE
            silent_count += 1
        else:
            frame["dialogue"] = clean_text
            frame["narration"] = clean_text
            frame["is_silent"] = False
            # Spoken frames receive generous breath pause (e.g. 1.2s - 1.5s) after speech
            frame["art_pause_seconds"] = padding_pause
            updated_count += 1

    # Cross-frame deduplication: remove speech bubbles repeated due to vertical slice overlap
    dedup_removed = deduplicate_consecutive_bubbles(frames)

    with open(script_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"[ScriptPolisher] ✨ Polished {len(frames)} frames: {updated_count} clean spoken lines, {silent_count} noisy frames marked silent, {dedup_removed} repeated overlap bubbles eliminated.")
    return data
