#!/usr/bin/env python3
"""Hybrid AI Corpus Builder.

Keeps the original project paths and core features while adding:
- safer/reproducible text normalization and chunking
- more robust extraction fallbacks and bounded web downloads
- incremental processing with provenance-aware reuse
- document/chunk hashes, quality diagnostics, and corpus statistics
- atomic output writes (avoids half-written corpus/manifest files)
- CLI controls for chunking and conservative quality filtering
- clearer per-source logging and a JSON report

Expected layout (unchanged):
  project_root/2._Your_Documents/
  0._Docs_n_Output/1._Sources-n-manifest/sources_manifest.csv
  0._Docs_n_Output/2._Corpus/corpus.jsonl

Supports text extraction, Tesseract OCR (via pytesseract and Pillow),
and local image analysis (visual/EXIF inspection plus optional AI vision
captioning via transformers) for standalone images, PDFs, and DOCX files.
Source code is read as-is (indentation kept). Audio and video files are
transcribed locally with OpenAI Whisper (via transformers; audio decoded with PyAV).
"""
from __future__ import annotations


from pathlib import Path
from urllib.parse import urlparse
from datetime import datetime, timezone
import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import sys
import traceback
import urllib.error
import urllib.request
import warnings

# Check website certificates the way Windows does (like your browser), instead of
# only against certificates already saved on this PC. Without this, some HTTPS
# sites fail with CERTIFICATE_VERIFY_FAILED. Sites with bad certificates still fail.
try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

# Harmless notice from a library about optional proxy support; hide it.
warnings.filterwarnings("ignore", message=".*SOCKS support in urllib3.*")
# Hugging Face's "symlinks need Developer Mode on Windows" notice: downloads work fine without.
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

ROOT = Path(__file__).resolve().parents[2]
DOCS_OUT = ROOT / "0._Docs_n_Output"
DOCS = DOCS_OUT / "0._Your_Documents"
MANIFEST_DIR = DOCS_OUT / "1._Sources-n-manifest"
MANIFEST = MANIFEST_DIR / "sources_manifest.csv"
OUTPUT_DIR = DOCS_OUT / "2._Corpus"
CORPUS_FILE = OUTPUT_DIR / "corpus.jsonl"
REPORT_FILE = OUTPUT_DIR / "corpus_report.json"


CONFIG_FILE = DOCS_OUT / "3._Fine-tuning-n-Training" / "training_config.json"


def _config_value(key: str) -> str:
    """A setting from training_config.json, or "" if it's missing/blank/unreadable."""
    try:
        return str(json.loads(CONFIG_FILE.read_text(encoding="utf-8")).get(key) or "").strip()
    except Exception:
        return ""


def _use_hf_token_from_config() -> None:
    """Optional Hugging Face token from training_config.json ("hf_token"; blank is fine
    for public models). Hugging Face's libraries read it from HF_TOKEN when downloading."""
    token = _config_value("hf_token")
    if token:
        os.environ["HF_TOKEN"] = token


def whisper_model_from_config() -> str | None:
    """"whisper_model" in training_config.json. "auto" or blank = pick for this PC.
    A short name like "small" or "large-v3-turbo" means openai/whisper-<name>;
    anything with a "/" is used as-is (any Whisper model on Hugging Face, or a local folder)."""
    value = _config_value("whisper_model")
    if not value or value.lower() == "auto":
        return None
    if "/" in value or "\\" in value:
        return value
    return "openai/whisper-" + value.lower().removeprefix("whisper-")


_use_hf_token_from_config()
CHUNK_SIZE = 1200
OVERLAP = 200
WEB_TIMEOUT_SECONDS = 30
WEB_MAX_BYTES = 20 * 1024 * 1024  # 20 MB per fetched page
OCR_DEFAULT_LANG = "eng"
OCR_DEFAULT_DPI = 300
VISION_DEFAULT_MODEL = "Salesforce/blip-image-captioning-base"
EMBEDDED_IMAGE_MIN_PX = 64
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".gif"}
# Source code: read as text, indentation kept. Value = language name shown to the AI.
CODE_LANGUAGES = {
    ".py": "Python", ".pyw": "Python", ".ipynb": "Jupyter notebook",
    ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript", ".jsx": "JavaScript (React)",
    ".ts": "TypeScript", ".tsx": "TypeScript (React)", ".vue": "Vue", ".svelte": "Svelte",
    ".java": "Java", ".kt": "Kotlin", ".kts": "Kotlin", ".scala": "Scala", ".groovy": "Groovy",
    ".c": "C", ".h": "C header", ".cpp": "C++", ".cc": "C++", ".cxx": "C++", ".hpp": "C++ header", ".hh": "C++ header",
    ".cs": "C#", ".fs": "F#", ".vb": "Visual Basic", ".go": "Go", ".rs": "Rust", ".swift": "Swift",
    ".rb": "Ruby", ".php": "PHP", ".pl": "Perl", ".lua": "Lua", ".r": "R", ".jl": "Julia", ".dart": "Dart",
    ".hs": "Haskell", ".ex": "Elixir", ".exs": "Elixir", ".erl": "Erlang", ".clj": "Clojure", ".zig": "Zig",
    ".sh": "Shell", ".bash": "Bash", ".zsh": "Zsh", ".ps1": "PowerShell", ".psm1": "PowerShell",
    ".bat": "Batch", ".cmd": "Batch", ".sql": "SQL",
    ".css": "CSS", ".scss": "SCSS", ".sass": "Sass", ".less": "Less",
    ".xml": "XML", ".yaml": "YAML", ".yml": "YAML", ".toml": "TOML", ".ini": "INI", ".cfg": "Config",
    ".gradle": "Gradle", ".cmake": "CMake", ".proto": "Protocol Buffers", ".graphql": "GraphQL",
}
CODE_EXTENSIONS = set(CODE_LANGUAGES)
CODE_MAX_BYTES = 2 * 1024 * 1024  # bigger "code" files are almost always generated/bundled
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".oga", ".opus", ".aac", ".wma", ".aiff", ".aif"}
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".m4v", ".flv", ".mpg", ".mpeg", ".3gp"}
MEDIA_EXTENSIONS = AUDIO_EXTENSIONS | VIDEO_EXTENSIONS
# Whisper model: "whisper_model" in training_config.json. With "auto" (the default):
#   NVIDIA graphics card -> whisper-small (~970 MB, more accurate, still fast on a GPU)
#   CPU only             -> whisper-base  (~290 MB, about 20 min per hour of audio)
WHISPER_GPU_MODEL = "openai/whisper-small"
WHISPER_CPU_MODEL = "openai/whisper-base"
SUPPORTED = {".txt", ".md", ".markdown", ".json", ".jsonl", ".csv", ".html", ".htm", ".pdf", ".docx", ".url",
             *IMAGE_EXTENSIONS, *CODE_EXTENSIONS, *MEDIA_EXTENSIONS}
# Folders full of downloaded/generated files, not your own work.
SKIP_DIRS = {".git", ".svn", ".hg", "node_modules", "__pycache__", ".venv", "venv", "env",
             ".idea", ".vscode", "dist", "build", "target", "bin", "obj", ".next", ".cache", ".tox"}


def skip_path(path: Path, base: Path) -> bool:
    """True for files we never read: ones inside SKIP_DIRS and minified bundles like app.min.js."""
    parts = path.relative_to(base).parts[:-1]
    if any(part.lower() in SKIP_DIRS for part in parts):
        return True
    return ".min." in path.name.lower()
URL_LIST_NAMES = {"urls.txt", "url_list.txt", "url-list.txt", "websites.txt", "websites_list.txt"}
FIELDS = [
    "source_id", "source_type", "source_path", "filename", "url",
    "date_discovered", "date_processed", "content_hash", "status",
    "chunks_generated", "error_message", "tags",
    # Added fields; old manifest columns are retained and older manifests migrate automatically.
    "document_hash", "char_count", "word_count", "quality_flags", "extraction_method",
]


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def source_id_for(key: str) -> str:
    return "SRC_" + sha(key)[:16].upper()


def parse_tags(value) -> list[str]:
    """Accept manually entered comma- or semicolon-separated manifest tags."""
    if isinstance(value, (list, tuple, set)):
        pieces = [str(v) for v in value]
    else:
        pieces = re.split(r"[,;]", str(value or ""))
    tags, seen = [], set()
    for piece in pieces:
        tag = clean_text(piece)
        key = tag.casefold()
        if tag and key not in seen:
            tags.append(tag)
            seen.add(key)
    return tags


def refresh_record_tags(records, tags):
    """Apply current manifest tags to reused records for a source."""
    parsed = parse_tags(tags)
    for record in records:
        record.setdefault("metadata", {})["tags"] = parsed
    return records


def clean_text(text, keep_indent: bool = False) -> str:
    """Normalize common text artifacts without flattening paragraph structure.
    keep_indent=True (source code): leave spaces/indentation alone, only trim line ends."""
    text = str(text or "").replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    # Remove non-printing control characters except tabs/newlines.
    text = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    if keep_indent:
        text = "\n".join(line.rstrip() for line in text.split("\n"))
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip("\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def normalize_for_hash(text: str) -> str:
    return re.sub(r"\s+", " ", clean_text(text)).strip().casefold()


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = OVERLAP, keep_indent: bool = False):
    if size <= 0 or overlap < 0 or overlap >= size:
        raise ValueError("Chunk size must be positive and overlap must be between 0 and chunk size.")
    text = clean_text(text, keep_indent=keep_indent)
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            # Prefer paragraph, then sentence, then word boundaries, but do not
            # choose a boundary too early and create tiny chunks.
            candidates = [
                text.rfind("\n\n", start, end),
                text.rfind("\n", start, end),
                text.rfind(". ", start, end),
                text.rfind("? ", start, end),
                text.rfind("! ", start, end),
                text.rfind("; ", start, end),
                text.rfind(" ", start, end),
            ]
            threshold = start + int(size * 0.45)
            boundary = next((b for b in candidates if b >= threshold), -1)
            if boundary > start:
                # Include punctuation or the newline separator when appropriate.
                end = boundary + (2 if text[boundary:boundary + 2] in {". ", "? ", "! ", "; "} else 1)
                end = min(end, len(text))
        # Code keeps the indentation of its first line; prose is trimmed both sides.
        part = text[start:end].rstrip().lstrip("\n") if keep_indent else text[start:end].strip()
        if part:
            chunks.append(part)
        if end >= len(text):
            break
        next_start = end - overlap
        # Keep progress guaranteed, even if a boundary adjustment was unusual.
        start = max(next_start, start + 1)
    return chunks


def quality_flags(text: str, min_chars: int = 0) -> list[str]:
    """Conservative diagnostics; only min_chars can reject by CLI, other checks flag."""
    flags = []
    if len(text) < min_chars:
        flags.append("below_min_chars")
    if not text.strip():
        flags.append("empty")
        return flags
    words = re.findall(r"\b\w+\b", text, flags=re.UNICODE)
    if len(words) < 8:
        flags.append("very_few_words")
    if len(text) and sum(ch.isalpha() for ch in text) / max(1, len(text)) < 0.35:
        flags.append("low_letter_ratio")
    # Repeated lines can indicate boilerplate or extraction artifacts.
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if lines:
        repeated = len(lines) - len(set(lines))
        if repeated / len(lines) >= 0.25 and len(lines) >= 8:
            flags.append("repeated_lines")
    # A simple diagnostic, not a classifier: flag extreme repeated n-gram patterns.
    tokens = re.findall(r"\w+", text.casefold())
    if len(tokens) >= 40:
        unique_ratio = len(set(tokens)) / len(tokens)
        if unique_ratio < 0.18:
            flags.append("low_token_diversity")
    return flags


def _registry_tesseract_paths() -> list[str]:
    """Query standard Windows Registry locations for a local/system Tesseract install."""
    if os.name != "nt":
        return []
    try:
        import winreg
    except ImportError:
        return []

    found: list[str] = []
    registry_targets = [
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Tesseract-OCR"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Tesseract-OCR"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Tesseract-OCR"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Tesseract-OCR"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Tesseract-OCR"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Tesseract-OCR"),
    ]
    for hive, subkey in registry_targets:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                for value_name in ("InstallDir", "Path", None, "DisplayIcon"):
                    try:
                        val, _ = winreg.QueryValueEx(key, value_name)
                    except OSError:
                        continue
                    if not isinstance(val, str) or not val.strip():
                        continue
                    cleaned = val.strip().strip('"')
                    p = Path(cleaned)
                    if p.is_file() and p.name.lower() == "tesseract.exe":
                        found.append(str(p))
                    else:
                        exe = (p.parent if p.is_file() else p) / "tesseract.exe"
                        found.append(str(exe))
        except OSError:
            continue
    return found


def find_tesseract_cmd(explicit_cmd: str | None = None) -> str | None:
    """Locate the Tesseract executable from CLI config, env, PATH, Windows paths, or Registry."""
    candidates: list[str] = []
    if explicit_cmd:
        candidates.append(explicit_cmd)
    env_cmd = os.environ.get("TESSERACT_CMD", "").strip()
    if env_cmd:
        candidates.append(env_cmd)
    which_cmd = shutil.which("tesseract")
    if which_cmd:
        candidates.append(which_cmd)

    local_app = os.environ.get("LOCALAPPDATA", "")
    user_profile = os.environ.get("USERPROFILE", "")
    prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    prog_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    prog_data = os.environ.get("ProgramData", r"C:\ProgramData")

    dir_candidates = [
        Path(local_app) / "Tesseract-OCR" if local_app else None,
        Path(local_app) / "Programs" / "Tesseract-OCR" if local_app else None,
        Path(prog_files) / "Tesseract-OCR" if prog_files else None,
        Path(prog_files_x86) / "Tesseract-OCR" if prog_files_x86 else None,
        Path(r"C:\Tesseract-OCR"),
        Path(user_profile) / "Tesseract-OCR" if user_profile else None,
        Path(user_profile) / "scoop" / "shims" if user_profile else None,
        Path(user_profile) / "scoop" / "apps" / "tesseract" / "current" if user_profile else None,
        Path(prog_data) / "chocolatey" / "bin" if prog_data else None,
        Path(local_app) / "Microsoft" / "WinGet" / "Links" if local_app else None,
    ]
    for base in dir_candidates:
        if base is not None:
            candidates.append(str(base / "tesseract.exe"))

    candidates.extend(_registry_tesseract_paths())

    for candidate in candidates:
        if not candidate:
            continue
        resolved = shutil.which(candidate) or (candidate if Path(candidate).is_file() else None)
        if resolved:
            return str(resolved)
    return None


def configure_tesseract(explicit_cmd: str | None = None) -> str | None:
    """Configure pytesseract.tesseract_cmd if the Tesseract binary is found."""
    resolved = find_tesseract_cmd(explicit_cmd)
    if resolved:
        try:
            import pytesseract
            pytesseract.pytesseract.tesseract_cmd = resolved
        except ImportError:
            pass
    return resolved


def check_dependencies(ocr_enabled: bool = True):
    required = {"pymupdf": "PyMuPDF", "trafilatura": "trafilatura", "bs4": "beautifulsoup4", "docx": "python-docx"}
    if ocr_enabled:
        required.update({"PIL": "pillow", "pytesseract": "pytesseract"})
    missing = []
    for module, package in required.items():
        try:
            __import__(module)
        except ImportError:
            missing.append(package)
    if missing:
        print("Missing packages:", ", ".join(missing))
        print("Install with: python -m pip install -r requirements.txt")
        sys.exit(1)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def read_json(path: Path) -> str:
    return json.dumps(json.loads(read_text(path)), ensure_ascii=False, indent=2)


def read_jsonl(path: Path) -> str:
    """One JSON record per line; each record is indented and separated by a blank line.
    Lines that aren't valid JSON are kept as plain text instead of failing the whole file."""
    records = []
    bad = 0
    for line in read_text(path).splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.dumps(json.loads(line), ensure_ascii=False, indent=2))
        except json.JSONDecodeError:
            bad += 1
            records.append(line)
    if bad:
        print(f"  Note: {path.name} has {bad} line(s) that aren't valid JSON; kept them as plain text.")
    return "\n\n".join(records)


def read_csv(path: Path) -> str:
    # Avoid making pandas a mandatory extraction dependency; preserve table content.
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        return ""
    return "\n".join(" | ".join(str(cell).strip() for cell in row) for row in rows)


def read_html(path: Path) -> str:
    from bs4 import BeautifulSoup
    html = read_text(path)
    try:
        import trafilatura
        extracted = trafilatura.extract(html, include_comments=False, include_tables=True, include_links=False, include_images=False, output_format="txt")
        if extracted and len(extracted.strip()) >= 100:
            return extracted
    except Exception:
        pass
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "iframe", "nav", "footer", "header", "aside"]):
        tag.decompose()
    return soup.get_text(separator="\n", strip=True)


def prepare_image_for_ocr(image):
    """Normalize orientation, color mode, and scale small images for better OCR."""
    from PIL import Image, ImageOps

    prepared = ImageOps.exif_transpose(image)
    if prepared.mode not in {"RGB", "L"}:
        prepared = prepared.convert("RGB")
    width, height = prepared.size
    if min(width, height) > 0 and min(width, height) < 800 and max(width, height) < 1600:
        prepared = prepared.resize((width * 2, height * 2), Image.Resampling.LANCZOS)
    return prepared


def ocr_pil_image(image, ocr_lang: str = OCR_DEFAULT_LANG, tesseract_cmd: str | None = None) -> str:
    """Run Tesseract OCR on a Pillow image with contrast/dark-mode fallback if needed."""
    from PIL import ImageOps, ImageStat
    import pytesseract

    resolved = configure_tesseract(tesseract_cmd)
    if not resolved:
        raise RuntimeError(
            "Tesseract OCR executable not found. Run option 0 (Install Dependencies) in run2.bat "
            "or install Tesseract and set TESSERACT_CMD / pass --tesseract-cmd."
        )
    prepared = prepare_image_for_ocr(image)
    primary = (pytesseract.image_to_string(prepared, lang=ocr_lang) or "").strip()
    if len(re.findall(r"\w+", primary)) >= 5:
        return primary

    gray = ImageOps.autocontrast(prepared.convert("L"))
    if ImageStat.Stat(gray).mean[0] < 90:
        gray = ImageOps.invert(gray)
    retry = (pytesseract.image_to_string(gray, lang=ocr_lang) or "").strip()
    return retry if len(retry) > len(primary) else primary


def extract_image_metadata(image, raw_bytes: bytes | None = None) -> dict[str, str]:
    """Extract readable EXIF and container metadata from a Pillow image."""
    meta: dict[str, str] = {}
    info = getattr(image, "info", {}) or {}
    for key in ("Title", "Author", "Subject", "Description", "Software", "Comment", "Creation Time"):
        val = info.get(key) or info.get(key.lower())
        if isinstance(val, str) and val.strip():
            meta[key] = clean_text(val)[:200]

    if raw_bytes:
        try:
            import exifread
            tags = exifread.process_file(io.BytesIO(raw_bytes), details=False)
            exif_map = {
                "Image Make": "Camera Make",
                "Image Model": "Camera Model",
                "EXIF DateTimeOriginal": "Captured",
                "Image DateTime": "Modified",
                "Image ImageDescription": "EXIF Description",
                "Image Software": "Software",
            }
            for tag_key, label in exif_map.items():
                if tag_key in tags and label not in meta:
                    val = clean_text(str(tags[tag_key]))
                    if val:
                        meta[label] = val[:200]
        except Exception:
            pass
    return meta


def analyze_image_properties(image, raw_bytes: bytes | None = None, fmt_hint: str | None = None) -> str:
    """Compute visual statistics, dominant colors, style hint, and EXIF summary."""
    from PIL import Image, ImageOps, ImageStat

    img = ImageOps.exif_transpose(image)
    width, height = img.size
    if width <= 0 or height <= 0:
        return ""
    orientation = "landscape" if width > height else ("portrait" if height > width else "square")
    fmt = getattr(image, "format", None) or fmt_hint or "IMAGE"
    frames = getattr(image, "n_frames", 1)

    rgb = img.convert("RGB")
    small = rgb.copy()
    small.thumbnail((128, 128), Image.Resampling.BILINEAR)
    gray = small.convert("L")
    stat_l = ImageStat.Stat(gray)
    mean_l = stat_l.mean[0]
    std_l = stat_l.stddev[0]

    brightness = "dark" if mean_l < 85 else ("bright" if mean_l > 175 else "balanced")
    contrast = "low" if std_l < 32 else ("high" if std_l > 68 else "medium")

    color_profile = "grayscale/monochrome"
    style_hint = "graphic or photo"
    try:
        import numpy as np
        arr = np.asarray(small, dtype=np.float32)
        spread = np.mean(np.max(arr, axis=2) - np.min(arr, axis=2))
        if spread < 12:
            color_profile = "grayscale/monochrome"
        elif spread < 45:
            color_profile = "muted color"
        else:
            color_profile = "vibrant color"
        lum = np.asarray(gray, dtype=np.float32)
        extreme_ratio = float(np.mean((lum < 30) | (lum > 225)))
        if (extreme_ratio > 0.55 and std_l > 45) or (spread < 18 and std_l > 50):
            style_hint = "document, scan, or text screenshot"
        else:
            style_hint = "photograph, chart, or rich graphic"
    except Exception:
        stat_rgb = ImageStat.Stat(small)
        spread = max(stat_rgb.mean) - min(stat_rgb.mean)
        if spread >= 15:
            color_profile = "color"

    palette_hex: list[str] = []
    try:
        quantized = small.quantize(colors=5, method=Image.Quantize.MEDIANCUT).convert("RGB")
        colors = quantized.getcolors(maxcolors=16) or []
        for _, (r, g, b) in sorted(colors, key=lambda item: item[0], reverse=True)[:3]:
            palette_hex.append(f"#{r:02x}{g:02x}{b:02x}")
    except Exception:
        pass

    parts = [
        f"Format: {fmt}",
        f"Size: {width}x{height} ({orientation})",
        f"Mode: {img.mode}" + (f" ({frames} frames)" if frames > 1 else ""),
        f"Style: {style_hint}",
        f"Tone: {brightness} brightness, {contrast} contrast, {color_profile}",
    ]
    if palette_hex:
        parts.append("Dominant colors: " + ", ".join(palette_hex))

    meta = extract_image_metadata(image, raw_bytes=raw_bytes)
    if meta:
        parts.append("Metadata: " + "; ".join(f"{k}={v}" for k, v in meta.items()))
    return " | ".join(parts)


class VisionAnalyzer:
    """Lazy-loaded local HuggingFace vision captioner with graceful offline fallback."""

    def __init__(self, model_name: str = VISION_DEFAULT_MODEL, enabled: bool = True):
        self.model_name = model_name
        self.enabled = enabled
        self._processor = None
        self._model = None
        self._torch = None
        self._device = "cpu"
        self._failed = False

    def _ensure_loaded(self) -> bool:
        if not self.enabled or self._failed:
            return False
        if self._model is not None:
            return True
        try:
            import torch
            import transformers

            print(f"Loading local vision model ({self.model_name}) for image analysis...")
            try:
                processor = transformers.AutoProcessor.from_pretrained(self.model_name, use_fast=False)
            except TypeError:
                processor = transformers.AutoProcessor.from_pretrained(self.model_name)

            model_cls = (
                getattr(transformers, "AutoModelForImageTextToText", None)
                or getattr(transformers, "AutoModelForVision2Seq", None)
                or getattr(transformers, "BlipForConditionalGeneration", None)
            )
            if model_cls is None:
                raise RuntimeError("Installed transformers version has no supported image-to-text model class.")

            device = "cuda" if torch.cuda.is_available() else "cpu"
            dtype = torch.float16 if device == "cuda" else torch.float32
            try:
                model = model_cls.from_pretrained(self.model_name, dtype=dtype)
            except TypeError:
                model = model_cls.from_pretrained(self.model_name, torch_dtype=dtype)
            model.to(device)
            model.eval()

            self._torch = torch
            self._processor = processor
            self._model = model
            self._device = device
            return True
        except Exception as e:
            self._failed = True
            print(f"Warning: AI vision captioning unavailable ({e}); continuing with OCR and visual metadata analysis.")
            return False

    def describe(self, image) -> str:
        if not self._ensure_loaded():
            return ""
        try:
            from PIL import ImageOps
            rgb = ImageOps.exif_transpose(image).convert("RGB")
            inputs = self._processor(images=rgb, return_tensors="pt")
            inputs = {k: v.to(self._device) for k, v in inputs.items()}
            with self._torch.no_grad():
                output_ids = self._model.generate(**inputs, max_new_tokens=64)
            caption = self._processor.decode(output_ids[0], skip_special_tokens=True)
            return clean_text(caption)
        except Exception as e:
            print(f"  Vision caption warning: {e}")
            return ""


def process_pil_image(
    image,
    ocr_enabled: bool = True,
    ocr_lang: str = OCR_DEFAULT_LANG,
    tesseract_cmd: str | None = None,
    vision_analyzer: VisionAnalyzer | None = None,
    raw_bytes: bytes | None = None,
    fmt_hint: str | None = None,
    raise_on_ocr_error: bool = True,
) -> tuple[str, str, str]:
    """Extract OCR text, AI vision description, and visual/EXIF analysis from an image."""
    ocr_text = ""
    if ocr_enabled:
        try:
            ocr_text = ocr_pil_image(image, ocr_lang=ocr_lang, tesseract_cmd=tesseract_cmd).strip()
        except Exception:
            if raise_on_ocr_error:
                raise

    description = vision_analyzer.describe(image).strip() if vision_analyzer is not None else ""
    analysis = analyze_image_properties(image, raw_bytes=raw_bytes, fmt_hint=fmt_hint).strip()
    return description, ocr_text, analysis


def format_image_sections(description: str, ocr_text: str, analysis: str, heading: str | None = None) -> str:
    blocks: list[str] = []
    if heading:
        blocks.append(heading)
    if description:
        blocks.append(f"[Image Description]\n{description}")
    if ocr_text:
        blocks.append(f"[OCR Text]\n{ocr_text}")
    if analysis:
        blocks.append(f"[Image Analysis]\n{analysis}")
    return "\n\n".join(blocks)


def read_docx(
    path: Path,
    ocr_enabled: bool = True,
    ocr_lang: str = OCR_DEFAULT_LANG,
    tesseract_cmd: str | None = None,
    vision_analyzer: VisionAnalyzer | None = None,
    extract_embedded_images: bool = True,
) -> tuple[str, str]:
    from docx import Document
    doc = Document(path)
    parts = []
    for p in doc.paragraphs:
        if p.text.strip():
            parts.append(p.text.strip())
    for ti, table in enumerate(doc.tables, 1):
        parts.append(f"\n[TABLE {ti}]")
        for row in table.rows:
            parts.append(" | ".join(cell.text.strip().replace("\n", " ") for cell in row.cells))

    used_images = False
    if extract_embedded_images and (ocr_enabled or (vision_analyzer is not None and vision_analyzer.enabled)):
        from PIL import Image
        seen_hashes: set[str] = set()
        img_index = 0
        for part in doc.part.related_parts.values():
            content_type = getattr(part, "content_type", "") or ""
            if not content_type.startswith("image/"):
                continue
            blob = getattr(part, "blob", None)
            if not blob:
                continue
            digest = hashlib.sha256(blob).hexdigest()
            if digest in seen_hashes:
                continue
            seen_hashes.add(digest)
            try:
                with Image.open(io.BytesIO(blob)) as img:
                    if min(img.size) < EMBEDDED_IMAGE_MIN_PX:
                        continue
                    img_index += 1
                    name = Path(str(getattr(part, "partname", f"image_{img_index}"))).name
                    desc, ocr_txt, analysis = process_pil_image(
                        img,
                        ocr_enabled=ocr_enabled,
                        ocr_lang=ocr_lang,
                        tesseract_cmd=tesseract_cmd,
                        vision_analyzer=vision_analyzer,
                        raw_bytes=blob,
                        fmt_hint=img.format,
                        raise_on_ocr_error=False,
                    )
                    section = format_image_sections(desc, ocr_txt, analysis, heading=f"[EMBEDDED IMAGE {img_index}: {name}]")
                    if section:
                        parts.append(section)
                        used_images = True
            except Exception as e:
                print(f"  DOCX embedded image warning: {e}")

    return "\n".join(parts), ("docx_with_images" if used_images else "docx")


def read_image(
    path: Path,
    ocr_enabled: bool = True,
    ocr_lang: str = OCR_DEFAULT_LANG,
    tesseract_cmd: str | None = None,
    vision_analyzer: VisionAnalyzer | None = None,
) -> tuple[str, str]:
    """Extract OCR text, AI vision description, and visual/EXIF analysis from an image file."""
    from PIL import Image, ImageSequence

    raw_bytes = path.read_bytes()
    with Image.open(io.BytesIO(raw_bytes)) as img:
        frame_count = getattr(img, "n_frames", 1)
        fmt_hint = img.format or path.suffix.lstrip(".").upper()
        analysis = analyze_image_properties(img, raw_bytes=raw_bytes, fmt_hint=fmt_hint)

        ocr_pages: list[str] = []
        description = ""
        for i, frame in enumerate(ImageSequence.Iterator(img)):
            if i == 0 and vision_analyzer is not None:
                description = vision_analyzer.describe(frame).strip()
            if ocr_enabled:
                page_text = ocr_pil_image(frame, ocr_lang=ocr_lang, tesseract_cmd=tesseract_cmd).strip()
                if page_text:
                    if frame_count > 1:
                        ocr_pages.append(f"[Page {i + 1}]\n{page_text}")
                    else:
                        ocr_pages.append(page_text)

    ocr_text = "\n".join(ocr_pages).strip()
    combined = format_image_sections(description, ocr_text, analysis)
    if not combined.strip():
        raise RuntimeError("Image extraction produced no text or analysis.")

    if ocr_text and description:
        method = "image_ocr_and_vision"
    elif ocr_text:
        method = "image_ocr_and_analysis"
    elif description:
        method = "image_vision_and_analysis"
    else:
        method = "image_analysis_only"
    return combined, method


def read_pdf(
    path: Path,
    ocr_enabled: bool = True,
    ocr_lang: str = OCR_DEFAULT_LANG,
    ocr_dpi: int = OCR_DEFAULT_DPI,
    tesseract_cmd: str | None = None,
    vision_analyzer: VisionAnalyzer | None = None,
    extract_embedded_images: bool = True,
) -> tuple[str, str]:
    try:
        import pymupdf as fitz  # newer PyMuPDF name; avoids the "fitz API is deprecated" warning
    except ImportError:
        import fitz

    fitz_pages: list[str] = []
    pages_with_images: list[bool] = []
    fitz_failed = False

    try:
        with fitz.open(path) as doc:
            for page in doc:
                fitz_pages.append((page.get_text("text") or "").strip())
                pages_with_images.append(bool(page.get_images(full=True)))
    except Exception as e:
        fitz_failed = True
        print(f"  PyMuPDF warning: {e}")

    total_fitz_chars = sum(len(t) for t in fitz_pages)
    if total_fitz_chars < 30:
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            pypdf_pages = [(p.extract_text() or "").strip() for p in reader.pages]
            if sum(len(t) for t in pypdf_pages) >= 30 and sum(len(t) for t in pypdf_pages) > total_fitz_chars:
                formatted = "\n".join(f"\n[Page {i + 1}]\n{t}" for i, t in enumerate(pypdf_pages) if t)
                return formatted, "pdf_text"
        except Exception as e:
            print(f"  pypdf fallback warning: {e}")

    if fitz_failed:
        raise RuntimeError("Could not extract text from PDF.")

    pages_needing_ocr = {
        i for i, page_text in enumerate(fitz_pages)
        if ocr_enabled and len(page_text) < 20 and (total_fitz_chars < 30 or pages_with_images[i])
    }
    has_embedded_images = extract_embedded_images and any(pages_with_images) and (
        ocr_enabled or (vision_analyzer is not None and vision_analyzer.enabled)
    )

    used_text = False
    used_ocr = False
    used_embedded = False
    final_pages: list[str] = []

    if pages_needing_ocr or has_embedded_images:
        from PIL import Image
        seen_xrefs: set[int] = set()
        seen_img_hashes: set[str] = set()

        with fitz.open(path) as doc:
            for i, page in enumerate(doc):
                page_text = fitz_pages[i]
                page_blocks: list[str] = []

                if i in pages_needing_ocr:
                    pix = page.get_pixmap(dpi=ocr_dpi, colorspace=fitz.csRGB, alpha=False)
                    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                    ocr_text = ocr_pil_image(img, ocr_lang=ocr_lang, tesseract_cmd=tesseract_cmd).strip()
                    if len(ocr_text) > len(page_text):
                        page_text = ocr_text
                        used_ocr = True
                    elif page_text:
                        used_text = True
                    if len(page_text) < 20 and vision_analyzer is not None:
                        caption = vision_analyzer.describe(img).strip()
                        if caption:
                            page_blocks.append(f"[Page Image Description]\n{caption}")
                elif page_text:
                    used_text = True

                if page_text:
                    page_blocks.insert(0, page_text)

                # Extract & analyze unique non-trivial embedded images on digital pages.
                if has_embedded_images and i not in pages_needing_ocr and pages_with_images[i]:
                    img_num = 0
                    for img_info in page.get_images(full=True):
                        xref = img_info[0]
                        if xref in seen_xrefs:
                            continue
                        seen_xrefs.add(xref)
                        try:
                            extracted = doc.extract_image(xref)
                            blob = extracted.get("image")
                            if not blob:
                                continue
                            digest = hashlib.sha256(blob).hexdigest()
                            if digest in seen_img_hashes:
                                continue
                            seen_img_hashes.add(digest)
                            with Image.open(io.BytesIO(blob)) as emb_img:
                                if min(emb_img.size) < max(EMBEDDED_IMAGE_MIN_PX, 100):
                                    continue
                                img_num += 1
                                desc, emb_ocr, emb_analysis = process_pil_image(
                                    emb_img,
                                    ocr_enabled=ocr_enabled,
                                    ocr_lang=ocr_lang,
                                    tesseract_cmd=tesseract_cmd,
                                    vision_analyzer=vision_analyzer,
                                    raw_bytes=blob,
                                    fmt_hint=extracted.get("ext", "").upper() or emb_img.format,
                                    raise_on_ocr_error=False,
                                )
                                section = format_image_sections(
                                    desc,
                                    emb_ocr,
                                    emb_analysis,
                                    heading=f"[Embedded Image p{i + 1}.{img_num}]",
                                )
                                if section:
                                    page_blocks.append(section)
                                    used_embedded = True
                        except Exception as e:
                            print(f"  PDF embedded image warning (p{i + 1}): {e}")

                if page_blocks:
                    final_pages.append(f"\n[Page {i + 1}]\n" + "\n\n".join(page_blocks))
    else:
        for i, page_text in enumerate(fitz_pages):
            if page_text:
                used_text = True
                final_pages.append(f"\n[Page {i + 1}]\n{page_text}")

    text = "\n".join(final_pages)
    if len(text.strip()) >= 30 or ((used_ocr or used_embedded) and text.strip()):
        if used_text and used_ocr:
            return text, "pdf_mixed_ocr"
        if used_ocr:
            return text, "pdf_ocr"
        if used_embedded:
            return text, "pdf_with_images"
        return text, "pdf_text"

    if not ocr_enabled:
        raise RuntimeError("PDF has little/no extractable text; likely scanned and OCR is disabled (--no-ocr).")
    raise RuntimeError("PDF has little/no extractable text even after OCR.")


def read_code(path: Path) -> str:
    """Source code, read as-is (indentation kept), labelled with file name and language."""
    size = path.stat().st_size
    if size > CODE_MAX_BYTES:
        raise RuntimeError(f"Code file is {size / 1024 / 1024:.1f} MB - over {CODE_MAX_BYTES // 1024 // 1024} MB, "
                           "probably generated or bundled, so it was skipped")
    raw = path.read_bytes()
    if b"\x00" in raw[:8192]:
        raise RuntimeError("Looks like a binary file, not source code")
    text = raw.decode("utf-8-sig", errors="replace")
    language = CODE_LANGUAGES.get(path.suffix.lower(), "code")
    if path.suffix.lower() == ".ipynb":
        text = notebook_to_text(text)
    return f"File: {path.name}\nLanguage: {language}\n\n{text}"


def notebook_to_text(raw: str) -> str:
    """Jupyter notebook -> its markdown and code cells in order (outputs left out)."""
    nb = json.loads(raw)
    parts = []
    for cell in nb.get("cells", []):
        source = cell.get("source", "")
        source = "".join(source) if isinstance(source, list) else str(source)
        if not source.strip():
            continue
        kind = cell.get("cell_type", "")
        parts.append(f"# [code cell]\n{source}" if kind == "code" else source)
    return "\n\n".join(parts)


def _fmt_time(seconds: float) -> str:
    seconds = int(max(0, seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


class Transcriber:
    """Speech-to-text for audio and video files with OpenAI Whisper (via transformers).
    Lazy-loaded: the model only downloads/loads when the first audio or video file shows up.
    Audio is decoded with PyAV, which ships its own FFmpeg, so nothing else needs installing."""

    SAMPLE_RATE = 16000
    BLOCK_SECONDS = 600  # transcribe 10 minutes at a time: steady memory use + progress updates

    def __init__(self, model_name: str | None = None, enabled: bool = True):
        self.model_name = model_name
        self.enabled = enabled
        self._pipe = None
        self._error = None

    def _ensure_loaded(self):
        if self._pipe is not None:
            return
        if self._error:
            raise RuntimeError(self._error)
        try:
            import torch
            import transformers
            device = 0 if torch.cuda.is_available() else -1
            dtype = torch.float16 if device == 0 else torch.float32
            if not self.model_name:
                self.model_name = WHISPER_GPU_MODEL if device == 0 else WHISPER_CPU_MODEL
            # Library deprecation notices aren't useful here; real errors still show.
            transformers.logging.set_verbosity_error()
            print(f"Loading speech-to-text model ({self.model_name}) - the first time it downloads it...")
            self._pipe = transformers.pipeline(
                "automatic-speech-recognition", model=self.model_name, device=device, dtype=dtype,
            )
        except Exception as e:
            self._error = f"Speech-to-text model unavailable ({e})"
            raise RuntimeError(self._error) from e

    def _audio_blocks(self, path: Path):
        """Yield (start_seconds, float32 mono 16 kHz numpy array) blocks of BLOCK_SECONDS."""
        try:
            import av
            import numpy as np
        except ImportError as e:
            raise RuntimeError("Audio/video needs the 'av' package - run option 0 (Install Dependencies) again") from e
        block_len = self.SAMPLE_RATE * self.BLOCK_SECONDS
        with av.open(str(path)) as container:
            if not container.streams.audio:
                raise RuntimeError("This file has no audio track, so there is nothing to transcribe")
            stream = container.streams.audio[0]
            resampler = av.AudioResampler(format="flt", layout="mono", rate=self.SAMPLE_RATE)
            pending, pending_len, emitted = [], 0, 0

            def take(frames):
                nonlocal pending_len
                for out in frames:
                    arr = out.to_ndarray().reshape(-1).astype(np.float32, copy=False)
                    pending.append(arr)
                    pending_len += arr.size

            for frame in container.decode(stream):
                take(resampler.resample(frame))
                while pending_len >= block_len:
                    data = np.concatenate(pending)
                    yield emitted / self.SAMPLE_RATE, data[:block_len]
                    emitted += block_len
                    rest = data[block_len:]
                    pending, pending_len = ([rest] if rest.size else []), rest.size
            take(resampler.resample(None))
            if pending_len:
                yield emitted / self.SAMPLE_RATE, np.concatenate(pending)

    @staticmethod
    def _probe(path: Path) -> float | None:
        """Length in seconds (None if unknown). Fails early for files with no sound."""
        try:
            import av
        except ImportError as e:
            raise RuntimeError("Audio/video needs the 'av' package - run option 0 (Install Dependencies) again") from e
        with av.open(str(path)) as container:
            if not container.streams.audio:
                raise RuntimeError("This file has no audio track, so there is nothing to transcribe")
            return container.duration / 1_000_000 if container.duration else None

    def transcribe(self, path: Path) -> str:
        if not self.enabled:
            raise RuntimeError("Audio/video transcription is turned off (--no-transcribe)")
        total = self._probe(path)
        self._ensure_loaded()
        kind = "video" if path.suffix.lower() in VIDEO_EXTENSIONS else "audio"
        on_cpu = str(getattr(self._pipe, "device", "cpu")).startswith("cpu")
        print(f"  Transcribing {kind}{' (' + _fmt_time(total) + ' long)' if total else ''}"
              + (" - this takes a while on a CPU..." if on_cpu else "..."))
        paragraphs, current, current_start = [], [], None
        for offset, samples in self._audio_blocks(path):
            # No chunk_length_s: Whisper's own long-form mode handles audio over 30 s best.
            result = self._pipe(
                {"raw": samples, "sampling_rate": self.SAMPLE_RATE},
                return_timestamps=True,
                generate_kwargs={"task": "transcribe"},
            )
            for piece in result.get("chunks") or [{"text": result.get("text", ""), "timestamp": (0.0, None)}]:
                text = clean_text(piece.get("text", ""))
                if not text:
                    continue
                start = offset + float((piece.get("timestamp") or (0.0,))[0] or 0.0)
                if current_start is None:
                    current_start = start
                current.append(text)
                # New timestamped paragraph about every 30 seconds.
                if start - current_start >= 30:
                    paragraphs.append(f"[{_fmt_time(current_start)}] " + " ".join(current))
                    current, current_start = [], None
            done = offset + samples.size / self.SAMPLE_RATE
            print(f"    transcribed {_fmt_time(done)}" + (f" / {_fmt_time(total)}" if total else ""))
        if current:
            paragraphs.append(f"[{_fmt_time(current_start or 0)}] " + " ".join(current))
        if not paragraphs:
            raise RuntimeError("No speech found in this file")
        header = f"Transcript of {kind} file: {path.name}" + (f" (length {_fmt_time(total)})" if total else "")
        return header + "\n\n" + "\n\n".join(paragraphs)


def valid_url(url: str) -> bool:
    try:
        p = urlparse(url.strip())
        return p.scheme in {"http", "https"} and bool(p.netloc)
    except Exception:
        return False


def parse_url_file(path: Path):
    urls = []
    for line in read_text(path).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("url="):
            line = line[4:].strip()
        if valid_url(line):
            urls.append(line)
    return list(dict.fromkeys(urls))


def download_url(url: str, timeout: int = WEB_TIMEOUT_SECONDS, max_bytes: int = WEB_MAX_BYTES) -> str:
    """Fetch a public web page with a timeout and response-size cap."""
    if not valid_url(url):
        raise ValueError(f"Invalid URL: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "CorpusBuilder/1.0 (text extraction; contact not provided)"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        content_type = response.headers.get("Content-Type", "")
        if "text/html" not in content_type.lower() and "application/xhtml" not in content_type.lower():
            raise RuntimeError(f"URL did not return HTML (Content-Type: {content_type or 'unknown'})")
        body = response.read(max_bytes + 1)
        if len(body) > max_bytes:
            raise RuntimeError(f"Web page exceeds maximum download size ({max_bytes} bytes)")
        # Let BeautifulSoup/trafilatura handle the page encoding when possible.
        charset = response.headers.get_content_charset() or "utf-8"
    return body.decode(charset, errors="replace")


def extract_url(url: str) -> str:
    import trafilatura
    from bs4 import BeautifulSoup
    downloaded = download_url(url)
    extracted = trafilatura.extract(downloaded, include_comments=False, include_tables=True, include_links=False, include_images=False, favor_precision=False, output_format="txt")
    if extracted and len(extracted.strip()) >= 100:
        return extracted
    soup = BeautifulSoup(downloaded, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "iframe", "nav", "footer", "header", "aside"]):
        tag.decompose()
    fallback = soup.get_text(separator="\n", strip=True)
    if len(fallback.strip()) >= 30:
        return fallback
    if extracted and extracted.strip():
        return extracted
    raise RuntimeError("Web extraction produced little/no text")


def extract_file(
    path: Path,
    ocr_enabled: bool = True,
    ocr_lang: str = OCR_DEFAULT_LANG,
    ocr_dpi: int = OCR_DEFAULT_DPI,
    tesseract_cmd: str | None = None,
    vision_analyzer: VisionAnalyzer | None = None,
    extract_embedded_images: bool = True,
    transcriber: Transcriber | None = None,
) -> tuple[str, str]:
    ext = path.suffix.lower()
    if ext in CODE_EXTENSIONS:
        return read_code(path), "source_code"
    if ext in MEDIA_EXTENSIONS:
        transcriber = transcriber or Transcriber()
        return transcriber.transcribe(path), "speech_to_text_whisper"
    if ext in {".txt", ".md", ".markdown"}:
        return read_text(path), "plain_text"
    if ext == ".json":
        return read_json(path), "json"
    if ext == ".jsonl":
        return read_jsonl(path), "jsonl"
    if ext == ".csv":
        return read_csv(path), "csv"
    if ext in {".html", ".htm"}:
        return read_html(path), "html"
    if ext == ".pdf":
        return read_pdf(
            path,
            ocr_enabled=ocr_enabled,
            ocr_lang=ocr_lang,
            ocr_dpi=ocr_dpi,
            tesseract_cmd=tesseract_cmd,
            vision_analyzer=vision_analyzer,
            extract_embedded_images=extract_embedded_images,
        )
    if ext == ".docx":
        return read_docx(
            path,
            ocr_enabled=ocr_enabled,
            ocr_lang=ocr_lang,
            tesseract_cmd=tesseract_cmd,
            vision_analyzer=vision_analyzer,
            extract_embedded_images=extract_embedded_images,
        )
    if ext in IMAGE_EXTENSIONS:
        return read_image(
            path,
            ocr_enabled=ocr_enabled,
            ocr_lang=ocr_lang,
            tesseract_cmd=tesseract_cmd,
            vision_analyzer=vision_analyzer,
        )
    raise RuntimeError(f"Unsupported file type: {ext}")


def load_manifest():
    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    if not MANIFEST.exists():
        with MANIFEST.open("w", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=FIELDS).writeheader()
        return []
    with MANIFEST.open("r", newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    # Normalize older manifest schemas, preserving existing values.
    for row in rows:
        for field in FIELDS:
            row.setdefault(field, "")
    return rows


def atomic_write_text(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


def save_manifest(rows):
    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    temp = MANIFEST.with_suffix(MANIFEST.suffix + ".tmp")
    with temp.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(MANIFEST)


def discover_sources(existing_rows):
    """Auto-discover local docs/URL lists and retain manifest-only sources."""
    by_key = {}
    for row in existing_rows:
        key = (row.get("url", "").strip() or row.get("source_path", "").strip())
        if key:
            by_key[key] = row
    discovered = []
    if DOCS.exists():
        for path in sorted(DOCS.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in SUPPORTED or skip_path(path, DOCS):
                continue
            rel = path.relative_to(ROOT).as_posix()
            if path.suffix.lower() == ".url" or path.name.lower() in URL_LIST_NAMES:
                try:
                    urls = parse_url_file(path)
                except Exception as e:
                    discovered.append({"key": rel, "source_path": rel, "filename": path.name, "source_type": path.suffix.lower(), "url": "", "error_message": str(e)})
                    continue
                for url in urls:
                    discovered.append({"key": url, "source_path": rel, "filename": path.name, "source_type": "webpage", "url": url})
            else:
                discovered.append({"key": rel, "source_path": rel, "filename": path.name, "source_type": path.suffix.lower(), "url": ""})
    discovered_keys = {item["key"] for item in discovered}
    for row in existing_rows:
        key = row.get("url", "").strip() or row.get("source_path", "").strip()
        if key and key not in discovered_keys:
            discovered.append({"key": key, "source_path": row.get("source_path", ""), "filename": row.get("filename", ""), "source_type": row.get("source_type", ""), "url": row.get("url", "")})
    rows = []
    for item in discovered:
        old = by_key.get(item["key"], {})
        row = {field: old.get(field, "") for field in FIELDS}
        row.update({"source_path": item["source_path"], "filename": item["filename"], "source_type": item["source_type"], "url": item["url"]})
        row["source_id"] = old.get("source_id") or source_id_for(item["key"])
        row["date_discovered"] = old.get("date_discovered") or now()
        if item.get("error_message"):
            row["error_message"] = item["error_message"]
        rows.append(row)
    return rows


def load_existing_corpus():
    records = []
    if CORPUS_FILE.exists():
        with CORPUS_FILE.open("r", encoding="utf-8") as f:
            for line_no, line in enumerate(f, 1):
                try:
                    record = json.loads(line)
                    if isinstance(record, dict):
                        records.append(record)
                except json.JSONDecodeError:
                    print(f"Warning: skipping malformed corpus line {line_no}")
    return records


def source_records(text: str, row: dict, chunk_size: int = CHUNK_SIZE, overlap: int = OVERLAP, extraction_method: str = "unknown"):
    chunks = chunk_text(text, chunk_size, overlap, keep_indent=extraction_method == "source_code")
    document_hash = sha(normalize_for_hash(text))
    out = []
    for i, chunk in enumerate(chunks):
        normalized = normalize_for_hash(chunk)
        cid = sha(normalized)[:24]
        out.append({
            "id": cid,
            "text": chunk,
            "metadata": {
                "source_id": row["source_id"],
                "source": row.get("url") or row.get("source_path"),
                "filename": row.get("filename", ""),
                "file_type": row.get("source_type", ""),
                "chunk_index": i,
                "total_chunks": len(chunks),
                "url": row.get("url", "") or None,
                "document_hash": document_hash,
                "chunk_hash": sha(normalized),
                "char_count": len(chunk),
                "word_count": len(re.findall(r"\b\w+\b", chunk, flags=re.UNICODE)),
                "extraction_method": extraction_method,
                "tags": parse_tags(row.get("tags", "")),
            },
        })
    return out


def expand_old_provenance(records):
    """Recreate source-specific records from prior merged corpus for incremental reuse.

    Older corpus rows may have metadata.sources containing multiple sources after
    deduplication. Expand those references so an unchanged source can be reused
    without carrying stale/missing provenance from a different source.
    """
    expanded = []
    for rec in records:
        meta = rec.get("metadata", {})
        refs = meta.get("sources") or [{"source_id": meta.get("source_id"), "source": meta.get("source"), "filename": meta.get("filename"), "url": meta.get("url"), "tags": meta.get("tags", [])}]
        for ref in refs:
            sid = ref.get("source_id")
            if not sid:
                continue
            clone = json.loads(json.dumps(rec))
            clone_meta = clone.setdefault("metadata", {})
            clone_meta.pop("sources", None)
            clone_meta.update({
                "source_id": sid,
                "source": ref.get("source") or meta.get("source"),
                "filename": ref.get("filename") or meta.get("filename", ""),
                "url": ref.get("url") or meta.get("url"),
                "tags": parse_tags(ref.get("tags", meta.get("tags", []))),
            })
            expanded.append(clone)
    return expanded


def merge_corpus(records):
    """Deduplicate chunks by normalized text and merge all source provenance."""
    merged = {}
    for record in records:
        text = record.get("text", "")
        key = sha(normalize_for_hash(text))
        if not key:
            continue
        if key not in merged:
            merged[key] = record
            meta = record.setdefault("metadata", {})
            meta["tags"] = parse_tags(meta.get("tags", []))
            meta["sources"] = [{"source_id": meta.get("source_id"), "source": meta.get("source"), "filename": meta.get("filename"), "url": meta.get("url"), "tags": meta.get("tags", [])}]
        else:
            target = merged[key]
            meta = target.setdefault("metadata", {})
            incoming = record.get("metadata", {})
            ref = {"source_id": incoming.get("source_id"), "source": incoming.get("source"), "filename": incoming.get("filename"), "url": incoming.get("url"), "tags": parse_tags(incoming.get("tags", []))}
            refs = meta.setdefault("sources", [])
            if ref not in refs:
                refs.append(ref)
            # Retain a combined tag list on the merged chunk, without losing
            # per-source tags in metadata.sources.
            merged_tags = parse_tags(meta.get("tags", [])) + parse_tags(incoming.get("tags", []))
            meta["tags"] = parse_tags(merged_tags)
    return list(merged.values())


def estimate_tokens(text: str) -> int:
    # Rough estimate only; exact counts require the target model tokenizer.
    # 1 token ~= 4 characters is a coarse English-text heuristic.
    return max(0, math.ceil(len(text) / 4))


def corpus_stats(records, source_rows, counts, chunk_size, overlap):
    texts = [r.get("text", "") for r in records]
    total_chars = sum(len(t) for t in texts)
    total_words = sum(len(re.findall(r"\b\w+\b", t, flags=re.UNICODE)) for t in texts)
    source_types = {}
    statuses = {}
    for row in source_rows:
        source_types[row.get("source_type", "unknown")] = source_types.get(row.get("source_type", "unknown"), 0) + 1
        statuses[row.get("status", "unknown")] = statuses.get(row.get("status", "unknown"), 0) + 1
    return {
        "generated_at": now(),
        "paths": {"corpus": str(CORPUS_FILE), "manifest": str(MANIFEST), "documents_root": str(DOCS)},
        "settings": {"chunk_size_chars": chunk_size, "overlap_chars": overlap},
        "sources": {"count": len(source_rows), "types": source_types, "statuses": statuses},
        "corpus": {
            "unique_chunks": len(records), "total_chunk_characters": total_chars,
            "total_chunk_words": total_words, "estimated_tokens_approx": estimate_tokens("\n".join(texts)),
            "average_chunk_chars": round(total_chars / max(1, len(records)), 2),
        },
        "run": counts,
    }


def build_arg_parser():
    parser = argparse.ArgumentParser(description="Build/update the hybrid corpus without changing project paths.")
    parser.add_argument("--chunk-size", type=int, default=CHUNK_SIZE, help=f"Chunk length in characters (default {CHUNK_SIZE})")
    parser.add_argument("--overlap", type=int, default=OVERLAP, help=f"Chunk overlap in characters (default {OVERLAP})")
    parser.add_argument("--min-chars", type=int, default=0, help="Reject extracted documents shorter than this (default: 0, disabled)")
    parser.add_argument("--skip-web", action="store_true", help="Skip web sources this run; retain prior indexed records")
    parser.add_argument("--no-ocr", action="store_true", help="Disable Tesseract OCR for scanned PDFs and image files")
    parser.add_argument("--ocr-lang", default=OCR_DEFAULT_LANG, help=f"Tesseract OCR language code(s) (default {OCR_DEFAULT_LANG})")
    parser.add_argument("--ocr-dpi", type=int, default=OCR_DEFAULT_DPI, help=f"DPI for rendering PDF pages during OCR (default {OCR_DEFAULT_DPI})")
    parser.add_argument("--tesseract-cmd", default=None, help="Explicit path to tesseract executable (optional)")
    parser.add_argument("--no-vision", action="store_true", help="Disable local AI vision image captioning (keeps OCR + visual/EXIF analysis)")
    parser.add_argument("--vision-model", default=VISION_DEFAULT_MODEL, help=f"HuggingFace vision-language model for image descriptions (default {VISION_DEFAULT_MODEL})")
    parser.add_argument("--no-transcribe", action="store_true", help="Skip audio and video files (no speech-to-text)")
    parser.add_argument("--no-embedded-images", action="store_true", help="Skip extracting/analyzing embedded images inside PDFs and DOCX files")
    parser.add_argument("--no-tracebacks", action="store_true", help="Print concise errors instead of full tracebacks")
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    if args.chunk_size <= 0 or args.overlap < 0 or args.overlap >= args.chunk_size:
        raise SystemExit("Invalid chunk settings: chunk-size must be positive and overlap smaller than chunk-size.")
    if args.ocr_dpi < 72:
        raise SystemExit("Invalid OCR DPI: --ocr-dpi must be at least 72.")
    ocr_enabled = not args.no_ocr
    vision_enabled = not args.no_vision
    extract_embedded_images = not args.no_embedded_images
    check_dependencies(ocr_enabled=ocr_enabled)
    if ocr_enabled:
        tesseract_path = configure_tesseract(args.tesseract_cmd)
        if tesseract_path:
            print(f"Tesseract OCR enabled: {tesseract_path} (lang={args.ocr_lang}, dpi={args.ocr_dpi})")
        else:
            print("Warning: Tesseract OCR executable not found; scanned PDFs and image files will fail OCR until Tesseract is installed.")
    vision_analyzer = VisionAnalyzer(model_name=args.vision_model, enabled=vision_enabled)
    transcriber = Transcriber(model_name=whisper_model_from_config(), enabled=not args.no_transcribe)
    DOCS.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest()
    existing = load_existing_corpus()
    sources = discover_sources(manifest)
    rows_by_id = {row["source_id"]: row for row in sources}

    old_expanded = expand_old_provenance(existing)
    old_by_source = {}
    for rec in old_expanded:
        sid = rec.get("metadata", {}).get("source_id")
        if sid:
            old_by_source.setdefault(sid, []).append(rec)

    corpus = []
    processed = unchanged = errors = doc_duplicates = rejected = 0
    seen_document_hashes = set()
    for row in sources:
        sid = row["source_id"]
        url = row.get("url", "").strip()
        rel = row.get("source_path", "")
        path = ROOT / rel
        if args.skip_web and url:
            corpus.extend(refresh_record_tags(old_by_source.get(sid, []), row.get("tags", "")))
            row["status"] = row.get("status") or "skipped_web"
            print(f"Skipped web source: {url}")
            continue
        try:
            if url:
                raw = extract_url(url)
                text = clean_text(raw)
                digest = sha(text)
                extraction_method = "web_trafilatura_or_html_fallback"
                if row.get("content_hash") == digest and old_by_source.get(sid):
                    corpus.extend(refresh_record_tags(old_by_source.get(sid, []), row.get("tags", "")))
                    unchanged += 1
                    print(f"Unchanged webpage: {url}")
                    continue
            else:
                if not path.exists():
                    row.update(status="missing", error_message="Source file not found", chunks_generated="0", date_processed=now())
                    errors += 1
                    corpus.extend(refresh_record_tags(old_by_source.get(sid, []), row.get("tags", "")))
                    print(f"MISSING: {row.get('filename')}")
                    continue
                digest = file_sha(path)
                if row.get("content_hash") == digest and old_by_source.get(sid):
                    corpus.extend(old_by_source[sid])
                    unchanged += 1
                    print(f"Unchanged: {row.get('filename')}")
                    continue
                text, extraction_method = extract_file(
                    path,
                    ocr_enabled=ocr_enabled,
                    ocr_lang=args.ocr_lang,
                    ocr_dpi=args.ocr_dpi,
                    tesseract_cmd=args.tesseract_cmd,
                    vision_analyzer=vision_analyzer,
                    extract_embedded_images=extract_embedded_images,
                    transcriber=transcriber,
                )
                text = clean_text(text, keep_indent=extraction_method == "source_code")
            if not text:
                raise RuntimeError("No text extracted")
            flags = quality_flags(text, args.min_chars)
            if args.min_chars and len(text) < args.min_chars:
                rejected += 1
                row.update(status="rejected_quality", date_processed=now(), content_hash=digest, chunks_generated="0", error_message=f"Below --min-chars ({len(text)} < {args.min_chars})", document_hash=sha(normalize_for_hash(text)), char_count=str(len(text)), word_count=str(len(re.findall(r"\b\w+\b", text))), quality_flags=";".join(flags), extraction_method=extraction_method)
                # Keep old indexed content if the newly extracted version is rejected.
                corpus.extend(refresh_record_tags(old_by_source.get(sid, []), row.get("tags", "")))
                print(f"REJECTED {row.get('filename')}: {len(text)} characters")
                continue
            doc_hash = sha(normalize_for_hash(text))
            if doc_hash in seen_document_hashes:
                doc_duplicates += 1
            else:
                seen_document_hashes.add(doc_hash)
            records = source_records(text, row, args.chunk_size, args.overlap, extraction_method)
            corpus.extend(records)
            row.update(
                status="processed", date_processed=now(), content_hash=digest,
                document_hash=doc_hash, char_count=str(len(text)),
                word_count=str(len(re.findall(r"\b\w+\b", text, flags=re.UNICODE))),
                quality_flags=";".join(flags), extraction_method=extraction_method,
                chunks_generated=str(len(records)), error_message="",
            )
            processed += 1
            print(f"Processed: {row.get('filename')} — {len(records)} chunks — {len(text):,} chars — {len(flags)} quality flags")
        except Exception as e:
            row.update(status="error", date_processed=now(), chunks_generated="0", error_message=str(e))
            errors += 1
            corpus.extend(refresh_record_tags(old_by_source.get(sid, []), row.get("tags", "")))
            if url and isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError, RuntimeError)):
                # Website problems (page not found, offline, bad certificate): one clear line, no traceback.
                reason = getattr(e, "reason", None) or e
                print(f"WEB ERROR {url}: {reason}")
            else:
                print(f"ERROR {row.get('filename')}: {e}")
                if not args.no_tracebacks:
                    traceback.print_exc()

    # Keep orphaned previous records for backward compatibility/data safety.
    current_ids = set(rows_by_id)
    for sid, recs in old_by_source.items():
        if sid not in current_ids:
            corpus.extend(recs)

    # Merge identical chunk text and merge provenance. IDs are content-derived and stable.
    corpus = merge_corpus(corpus)
    corpus_lines = "".join(json.dumps(rec, ensure_ascii=False) + "\n" for rec in corpus)
    atomic_write_text(CORPUS_FILE, corpus_lines)
    save_manifest(sources)

    counts = {
        "processed_this_run": processed, "unchanged_reused": unchanged,
        "duplicate_documents_detected": doc_duplicates, "quality_rejected": rejected,
        "errors_or_missing": errors, "final_unique_chunks": len(corpus),
    }
    report = corpus_stats(corpus, sources, counts, args.chunk_size, args.overlap)
    atomic_write_text(REPORT_FILE, json.dumps(report, ensure_ascii=False, indent=2) + "\n")

    print("\nHybrid corpus build complete.")
    print(f"Sources discovered/manifested: {len(sources)}")
    print(f"Processed this run: {processed}")
    print(f"Unchanged reused: {unchanged}")
    print(f"Duplicate documents detected: {doc_duplicates}")
    print(f"Quality rejected: {rejected}")
    print(f"Errors/missing: {errors}")
    print(f"Final unique chunks: {len(corpus)}")
    print(f"Corpus: {CORPUS_FILE}")
    print(f"Manifest: {MANIFEST}")
    print(f"Report: {REPORT_FILE}")


class _Tee:
    def __init__(self, stream, fp):
        self._s, self._f = stream, fp

    def write(self, data):
        self._s.write(data)
        self._f.write(data.replace("\r\n", "\n").replace("\r", "\n"))
        return len(data)

    def flush(self):
        self._s.flush()
        self._f.flush()

    def __getattr__(self, name):
        return getattr(self._s, name)


def _run_with_log(log_name: str, section: str, fn) -> None:
    if os.environ.get("RUN2_LOGGED") == "1":
        fn()
        return
    log_path = DOCS_OUT / "5._Logs" / log_name
    log_path.parent.mkdir(parents=True, exist_ok=True)
    need_gap = log_path.exists() and log_path.stat().st_size > 0
    sep = "-" * 61
    started = datetime.now().isoformat(sep=" ", timespec="seconds")
    orig_out, orig_err = sys.stdout, sys.stderr
    code = 0
    with log_path.open("a", encoding="utf-8", errors="replace") as lf:
        lf.write(("\n" if need_gap else "") + f"{sep}\n{section} - {Path(__file__).name}\n{sep}\nStarted: {started}\n")
        lf.flush()
        sys.stdout, sys.stderr = _Tee(orig_out, lf), _Tee(orig_err, lf)
        try:
            fn()
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
            if not isinstance(exc.code, int) and exc.code:
                print(exc.code, file=sys.stderr)
            raise
        except Exception:
            code = 1
            traceback.print_exc()
            raise
        finally:
            print(f"Log saved to 0._Docs_n_Output/5._Logs: {log_path}")
            sys.stdout, sys.stderr = orig_out, orig_err
            lf.write(f"\nFinished: {datetime.now().isoformat(sep=' ', timespec='seconds')} (exit code {code})\n")


if __name__ == "__main__":
    _run_with_log("gen_n_training_log.txt", "Build Corpus", main)
