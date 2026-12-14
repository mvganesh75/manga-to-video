"""
pipeline/downloader.py
Retrieves manga chapter frames from URLs, APIs, local directories, or PDF files.
Supports automatic discovery of all chapters for a manga series and validates
all downloaded images to filter out ads, tracking pixels, and corrupted files.
"""

import os
import re
import io
import sys
import shutil
import urllib.parse
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
import requests
from bs4 import BeautifulSoup
from PIL import Image
from tqdm import tqdm

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def natural_sort_key(s: str):
    """Sorts strings containing numbers in human natural order (1, 2, ..., 9, 10)."""
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r'(\d+)', str(s))]


def extract_chapter_number(text_or_url: str) -> float:
    """Extracts numeric chapter number for sorting (e.g. 'Chapter 12.5' -> 12.5)."""
    m = re.search(r"chapter[-_ /]*([0-9]+(\.[0-9]+)?)", text_or_url, re.IGNORECASE)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            pass
    m2 = re.search(r"\b([0-9]+(\.[0-9]+)?)\b", text_or_url)
    if m2:
        try:
            return float(m2.group(1))
        except ValueError:
            pass
    return 9999.0


def extract_series_slug(url: str) -> str:
    """Extracts a clean folder slug from a manga URL."""
    clean_url = url.rstrip("/")
    parsed = urllib.parse.urlparse(clean_url)
    parts = [p for p in parsed.path.split("/") if p]
    if parts:
        if re.search(r"chapter|chap", parts[-1], re.IGNORECASE) and len(parts) > 1:
            return parts[-2]
        return parts[-1]
    return "manga_series"


class MangaDownloader:
    """Downloader that retrieves manga chapter frames and stores them sequentially."""

    def __init__(self, output_dir: str):
        self.output_dir = Path(output_dir)
        self.frames_dir = self.output_dir / "frames"
        self.frames_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def is_series_url(url: str) -> bool:
        """Determines if a URL points to a manga series main page rather than a single chapter."""
        if not (url.startswith("http://") or url.startswith("https://")):
            return False
        clean = url.rstrip("/")
        if re.search(r"/(chapter|chap|ch)[-_ /]?[0-9a-f]+", clean, re.IGNORECASE):
            return False
        if "mangadex.org/chapter/" in clean:
            return False
        return True

    @staticmethod
    def discover_chapters(series_url: str) -> List[Dict[str, Any]]:
        """
        Discovers all available chapters from a manga series overview page.
        Returns a list of dicts sorted chronologically: Chapter 1, Chapter 2, ...
        """
        print(f"[Downloader] Discovering chapters from series page: {series_url}")

        # 1. MangaDex Series API
        if "mangadex.org" in series_url:
            match = re.search(r"title/([a-f0-9\-]+)", series_url, re.IGNORECASE)
            if match:
                manga_id = match.group(1)
                api_url = f"https://api.mangadex.org/manga/{manga_id}/feed?translatedLanguage[]=en&order[chapter]=asc&limit=100"
                res = requests.get(api_url, headers=HEADERS, timeout=20)
                res.raise_for_status()
                data = res.json()
                chapters = []
                for item in data.get("data", []):
                    ch_num = item.get("attributes", {}).get("chapter") or "1"
                    ch_id = item.get("id")
                    title = item.get("attributes", {}).get("title") or f"Chapter {ch_num}"
                    chapters.append({
                        "title": f"Chapter {ch_num}: {title}".strip(": "),
                        "number": float(ch_num) if ch_num.replace(".", "").isdigit() else 9999.0,
                        "url": f"https://mangadex.org/chapter/{ch_id}",
                        "slug": f"chapter_{int(float(ch_num)):02d}" if ch_num.replace(".", "").isdigit() else f"chapter_{ch_id[:8]}"
                    })
                chapters.sort(key=lambda x: x["number"])
                return chapters

        # 2. Generic Manga Website (HTML scraping + WordPress Madara theme support)
        res = requests.get(series_url, headers=HEADERS, timeout=25)
        res.raise_for_status()
        html = res.text

        if "wp-manga-chapter" not in html and "/ajax/chapters/" in html or len(re.findall(r"chapter[-/]", html, re.I)) < 3:
            ajax_url = series_url.rstrip("/") + "/ajax/chapters/"
            try:
                ajax_res = requests.post(ajax_url, headers=HEADERS, timeout=15)
                if ajax_res.status_code == 200 and len(ajax_res.text) > 200:
                    html += "\n" + ajax_res.text
            except Exception:
                pass

        soup = BeautifulSoup(html, "html.parser")
        chapter_links = []
        seen_urls = set()

        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            full_url = urllib.parse.urljoin(series_url, href).rstrip("/")
            text = a.get_text(strip=True)

            if re.search(r"/(chapter|chap|ch)[-_ /]?[0-9]+", full_url, re.IGNORECASE) or re.search(r"\bchapter\s*\d+", text, re.IGNORECASE):
                if full_url in seen_urls:
                    continue
                seen_urls.add(full_url)
                
                ch_num = extract_chapter_number(full_url + " " + text)
                clean_title = text if text and "chapter" in text.lower() else f"Chapter {ch_num:g}"
                
                if ch_num != 9999.0:
                    slug = f"chapter_{int(ch_num):02d}"
                else:
                    slug = f"chapter_{len(chapter_links) + 1:02d}"

                chapter_links.append({
                    "title": clean_title,
                    "number": ch_num,
                    "url": full_url,
                    "slug": slug
                })

        chapter_links.sort(key=lambda x: (x["number"], natural_sort_key(x["url"])))
        print(f"[Downloader] Discovered {len(chapter_links)} chapters.")
        return chapter_links

    def download(self, source: str) -> List[Path]:
        source = source.strip()

        if os.path.isdir(source):
            return self._import_from_local_directory(source)

        if os.path.isfile(source) and source.lower().endswith(".pdf"):
            return self._extract_from_pdf(source)

        if "mangadex.org" in source:
            return self._download_from_mangadex(source)

        if source.startswith("http://") or source.startswith("https://"):
            return self._download_from_web(source)

        raise ValueError(
            f"Unrecognized manga source: '{source}'. Must be a URL, local folder, or PDF file."
        )

    # -------------------------------------------------------------------------
    # MangaDex API Downloader
    # -------------------------------------------------------------------------
    def _download_from_mangadex(self, url: str) -> List[Path]:
        print(f"[Downloader] Fetching MangaDex chapter: {url}")
        match = re.search(r"chapter/([a-f0-9\-]+)", url, re.IGNORECASE)
        if not match:
            raise ValueError(f"Could not extract chapter UUID from MangaDex URL: {url}")

        chapter_id = match.group(1)
        api_url = f"https://api.mangadex.org/at-home/server/{chapter_id}"
        res = requests.get(api_url, headers=HEADERS, timeout=20)
        res.raise_for_status()
        data = res.json()

        base_url = data.get("baseUrl")
        chapter_hash = data.get("chapter", {}).get("hash")
        page_filenames = data.get("chapter", {}).get("data", [])

        if not base_url or not chapter_hash or not page_filenames:
            raise ValueError("MangaDex API response did not contain valid page list.")

        downloaded = []
        count = 1
        for filename in tqdm(page_filenames, desc="Downloading frames", ncols=80, bar_format="{l_bar}{bar:25}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}]"):
            page_url = f"{base_url}/data/{chapter_hash}/{filename}"
            try:
                img_res = requests.get(page_url, headers=HEADERS, timeout=30)
                img_res.raise_for_status()

                # Validate image content
                with Image.open(io.BytesIO(img_res.content)) as img:
                    ext = f".{img.format.lower()}" if img.format else ".png"
                    if ext == ".jpeg":
                        ext = ".jpg"

                dest_file = self.frames_dir / f"frame_{count:03d}{ext}"
                with open(dest_file, "wb") as f:
                    f.write(img_res.content)
                downloaded.append(dest_file)
                count += 1
            except Exception as e:
                print(f"[Downloader] Skipping invalid image {filename}: {e}")

        return downloaded

    # -------------------------------------------------------------------------
    # Generic Web Chapter Scraper with Image Verification
    # -------------------------------------------------------------------------
    def _download_from_web(self, url: str) -> List[Path]:
        print(f"[Downloader] Fetching chapter page: {url}")
        res = requests.get(url, headers=HEADERS, timeout=25)
        res.raise_for_status()

        soup = BeautifulSoup(res.text, "html.parser")

        candidate_selectors = [
            ".reading-content img",
            ".entry-content img",
            ".page-break img",
            ".chapter-images img",
            "#chapter-content img",
            ".manga-reader img",
            ".vung-doc img",
            "img.chapter-img",
            "img.wp-manga-chapter-img",
            "img"
        ]

        found_imgs = []
        for sel in candidate_selectors:
            elements = soup.select(sel)
            if len(elements) >= 3:
                found_imgs = elements
                break

        if not found_imgs:
            found_imgs = soup.find_all("img")

        image_urls = []
        for img in found_imgs:
            src = (
                img.get("data-src") or 
                img.get("data-original") or 
                img.get("data-lazy-src") or 
                img.get("src") or ""
            ).strip()
            
            if not src:
                continue

            full_src = urllib.parse.urljoin(url, src)
            lower_src = full_src.lower()
            if any(bad in lower_src for bad in ["logo", "avatar", "icon", "banner", "discord", "patreon", "share", "donation"]):
                continue

            if full_src not in image_urls:
                image_urls.append(full_src)

        if not image_urls:
            raise ValueError(f"Could not find any chapter images on page: {url}")

        print(f"[Downloader] Found {len(image_urls)} potential image URLs. Validating & downloading...")
        downloaded = []
        headers = dict(HEADERS)
        headers["Referer"] = url

        count = 1
        for img_url in tqdm(image_urls, desc="Downloading frames", ncols=80, bar_format="{l_bar}{bar:25}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}]"):
            try:
                img_res = requests.get(img_url, headers=headers, timeout=25)
                if img_res.status_code != 200 or len(img_res.content) < 3000:
                    # Skip failed responses or tiny files (<3KB, likely tracking pixels/icons)
                    continue

                # Check if response returned HTML instead of image data (e.g. anti-bot/error page)
                sample = img_res.content[:50].lower()
                if b"<!doctype" in sample or b"<html" in sample:
                    continue

                # Verify image with PIL
                with Image.open(io.BytesIO(img_res.content)) as test_img:
                    w, h = test_img.size
                    # Real manga panels are reasonably sized pages
                    if w < 180 or h < 180:
                        continue
                    fmt = (test_img.format or "PNG").lower()
                    ext = f".{fmt}"
                    if ext == ".jpeg":
                        ext = ".jpg"

                dest_file = self.frames_dir / f"frame_{count:03d}{ext}"
                with open(dest_file, "wb") as f:
                    f.write(img_res.content)
                downloaded.append(dest_file)
                count += 1
            except Exception as err:
                # Silently skip corrupted links or ads
                pass

        print(f"[Downloader] Saved {len(downloaded)} verified manga frames into {self.frames_dir}")
        return downloaded

    # -------------------------------------------------------------------------
    # Local Directory Importer
    # -------------------------------------------------------------------------
    def _import_from_local_directory(self, folder_path: str) -> List[Path]:
        print(f"[Downloader] Importing frames from local directory: {folder_path}")
        p = Path(folder_path)
        valid_exts = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
        files = [f for f in p.iterdir() if f.is_file() and f.suffix.lower() in valid_exts]
        files.sort(key=lambda x: natural_sort_key(x.name))

        if not files:
            raise ValueError(f"No valid image files found in: {folder_path}")

        downloaded = []
        count = 1
        for src_file in files:
            try:
                # Verify readability
                with Image.open(src_file) as test_img:
                    w, h = test_img.size
                    if w < 100 or h < 100:
                        continue
                dest_file = self.frames_dir / f"frame_{count:03d}{src_file.suffix.lower()}"
                shutil.copy2(src_file, dest_file)
                downloaded.append(dest_file)
                count += 1
            except Exception:
                pass

        return downloaded

    # -------------------------------------------------------------------------
    # PDF Manga Extractor
    # -------------------------------------------------------------------------
    def _extract_from_pdf(self, pdf_path: str) -> List[Path]:
        print(f"[Downloader] Extracting pages from PDF: {pdf_path}")
        downloaded = []
        try:
            import fitz
            doc = fitz.open(pdf_path)
            for idx, page in enumerate(tqdm(doc, desc="Extracting PDF pages")):
                pix = page.get_pixmap(dpi=150)
                dest_file = self.frames_dir / f"frame_{idx + 1:03d}.png"
                pix.save(str(dest_file))
                downloaded.append(dest_file)
            return downloaded
        except ImportError:
            pass

        try:
            from pypdf import PdfReader
            reader = PdfReader(pdf_path)
            count = 1
            for page in tqdm(reader.pages, desc="Extracting images"):
                for img_file in page.images:
                    ext = os.path.splitext(img_file.name)[1] or ".png"
                    dest_file = self.frames_dir / f"frame_{count:03d}{ext}"
                    with open(dest_file, "wb") as f:
                        f.write(img_file.data)
                    downloaded.append(dest_file)
                    count += 1
            if downloaded:
                return downloaded
        except Exception:
            pass

        raise RuntimeError("Install 'pymupdf' (pip install pymupdf) to extract pages from PDF files.")
