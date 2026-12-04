#!/usr/bin/env python3
"""Inventory local documents and URL lists into sources_manifest.csv."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
import csv
import hashlib
import os
import sys
import traceback

ROOT = Path(__file__).resolve().parents[2]
DOCS_OUT = ROOT / "0._Docs_n_Output"
DOCUMENTS = DOCS_OUT / "0._Your_Documents"
MANIFEST = DOCS_OUT / "1._Sources-n-manifest" / "sources_manifest.csv"

FIELDS = [
    "source_id", "source_type", "source_path", "filename", "url",
    "date_discovered", "date_processed", "content_hash", "status",
    "chunks_generated", "error_message", "tags",
    "document_hash", "char_count", "word_count", "quality_flags", "extraction_method",
]

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".gif"}
# Keep these in step with 2._Corpus_builder/corpus_builder.py.
CODE_EXTENSIONS = {
    ".py", ".pyw", ".ipynb", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte",
    ".java", ".kt", ".kts", ".scala", ".groovy", ".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh",
    ".cs", ".fs", ".vb", ".go", ".rs", ".swift", ".rb", ".php", ".pl", ".lua", ".r", ".jl", ".dart",
    ".hs", ".ex", ".exs", ".erl", ".clj", ".zig", ".sh", ".bash", ".zsh", ".ps1", ".psm1",
    ".bat", ".cmd", ".sql", ".css", ".scss", ".sass", ".less",
    ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".gradle", ".cmake", ".proto", ".graphql",
}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".oga", ".opus", ".aac", ".wma", ".aiff", ".aif"}
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".m4v", ".flv", ".mpg", ".mpeg", ".3gp"}
SUPPORTED = {
    ".txt", ".md", ".markdown", ".json", ".jsonl", ".csv", ".html", ".htm",
    ".pdf", ".docx", ".url", *IMAGE_EXTENSIONS, *CODE_EXTENSIONS, *AUDIO_EXTENSIONS, *VIDEO_EXTENSIONS,
}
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


def hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def source_id_for(key: str) -> str:
    digest = hashlib.sha256(key.encode("utf-8", errors="replace")).hexdigest()
    return "SRC_" + digest[:16].upper()


def valid_url(url: str) -> bool:
    try:
        parsed = urlparse(url.strip())
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except Exception:
        return False


def parse_url_file(path: Path) -> list[str]:
    urls: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("url="):
            line = line[4:].strip()
        if valid_url(line):
            urls.append(line)
    return list(dict.fromkeys(urls))


def normalize_key(row: dict[str, str]) -> str:
    url = (row.get("url") or "").strip()
    if url:
        return url
    sp = (row.get("source_path") or "").strip().replace("\\", "/")
    return sp


def load_existing() -> dict[str, dict[str, str]]:
    if not MANIFEST.exists():
        return {}
    by_key: dict[str, dict[str, str]] = {}
    with MANIFEST.open("r", newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            for field in FIELDS:
                row.setdefault(field, "")
            key = normalize_key(row)
            if key:
                by_key[key] = row
    return by_key


def save_manifest(rows: list[dict[str, str]]) -> None:
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    temp = MANIFEST.with_suffix(MANIFEST.suffix + ".tmp")
    with temp.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(MANIFEST)


def main() -> None:
    DOCUMENTS.mkdir(parents=True, exist_ok=True)
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)

    old_by_key = load_existing()
    now = datetime.now(timezone.utc).isoformat()
    rows: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    for path in sorted(DOCUMENTS.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED or skip_path(path, DOCUMENTS):
            continue

        rel = path.relative_to(ROOT).as_posix()

        if path.suffix.lower() == ".url" or path.name.lower() in URL_LIST_NAMES:
            for url in parse_url_file(path):
                if url in seen_urls:
                    continue
                seen_urls.add(url)
                previous = old_by_key.get(url, {})
                row = {field: previous.get(field, "") for field in FIELDS}
                row.update({
                    "source_id": previous.get("source_id") or source_id_for(url),
                    "source_type": "webpage",
                    "source_path": rel,
                    "filename": path.name,
                    "url": url,
                    "date_discovered": previous.get("date_discovered") or now,
                    "status": previous.get("status") or "pending",
                    "chunks_generated": previous.get("chunks_generated") or "0",
                    # Manually maintained; retain tags across manifest regeneration.
                    "tags": previous.get("tags", ""),
                })
                rows.append(row)
            continue

        previous = old_by_key.get(rel, {})
        file_hash = hash_file(path)
        changed = previous.get("content_hash") != file_hash

        row = {field: previous.get(field, "") for field in FIELDS}
        row.update({
            "source_id": previous.get("source_id") or source_id_for(rel),
            "source_type": path.suffix.lower(),
            "source_path": rel,
            "filename": path.name,
            "url": "",
            "date_discovered": previous.get("date_discovered") or now,
            "content_hash": file_hash,
            "status": "pending" if changed else (previous.get("status") or "pending"),
            "date_processed": "" if changed else previous.get("date_processed", ""),
            "chunks_generated": "0" if changed else (previous.get("chunks_generated") or "0"),
            "error_message": "" if changed else previous.get("error_message", ""),
            "document_hash": "" if changed else previous.get("document_hash", ""),
            "char_count": "" if changed else previous.get("char_count", ""),
            "word_count": "" if changed else previous.get("word_count", ""),
            "quality_flags": "" if changed else previous.get("quality_flags", ""),
            "extraction_method": "" if changed else previous.get("extraction_method", ""),
            # Manually maintained; retain tags across manifest regeneration.
            "tags": previous.get("tags", ""),
        })
        rows.append(row)

    save_manifest(rows)

    print(f"Manifest created: {MANIFEST}")
    print(f"Sources inventoried: {len(rows)}")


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
    _run_with_log("srcs_manifest_genlog.txt", "Build Manifest", main)
