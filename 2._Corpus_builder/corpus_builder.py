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
  project_root/6._Documents/
  project_root/1._Sources-n-manifest/sources_manifest.csv
  corpus_builder_folder/output/corpus.jsonl

OCR remains intentionally disabled.
"""
from __future__ import annotations


from pathlib import Path
from urllib.parse import urlparse
from datetime import datetime, timezone
import argparse
import csv
import hashlib
import json
import math
import re
import sys
import traceback
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "6._Documents"
MANIFEST_DIR = ROOT / "1._Sources-n-manifest"
MANIFEST = MANIFEST_DIR / "sources_manifest.csv"
OUTPUT_DIR = Path(__file__).resolve().parent / "output"
CORPUS_FILE = OUTPUT_DIR / "corpus.jsonl"
REPORT_FILE = OUTPUT_DIR / "corpus_report.json"
CHUNK_SIZE = 1200
OVERLAP = 200
WEB_TIMEOUT_SECONDS = 30
WEB_MAX_BYTES = 20 * 1024 * 1024  # 20 MB per fetched page
SUPPORTED = {".txt", ".md", ".markdown", ".json", ".csv", ".html", ".htm", ".pdf", ".docx", ".url"}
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


def clean_text(text) -> str:
    """Normalize common text artifacts without flattening paragraph structure."""
    text = str(text or "").replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    # Remove non-printing control characters except tabs/newlines.
    text = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def normalize_for_hash(text: str) -> str:
    return re.sub(r"\s+", " ", clean_text(text)).strip().casefold()


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = OVERLAP):
    if size <= 0 or overlap < 0 or overlap >= size:
        raise ValueError("Chunk size must be positive and overlap must be between 0 and chunk size.")
    text = clean_text(text)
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
        part = text[start:end].strip()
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


def check_dependencies():
    required = {"fitz": "PyMuPDF", "trafilatura": "trafilatura", "bs4": "beautifulsoup4", "docx": "python-docx"}
    missing = []
    for module, package in required.items():
        try:
            __import__(module)
        except ImportError:
            missing.append(package)
    if missing:
        print("Missing packages:", ", ".join(missing))
        print("Install with: python -m pip install PyMuPDF trafilatura beautifulsoup4 python-docx pypdf")
        sys.exit(1)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def read_json(path: Path) -> str:
    return json.dumps(json.loads(read_text(path)), ensure_ascii=False, indent=2)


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


def read_docx(path: Path) -> str:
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
    return "\n".join(parts)


def read_pdf(path: Path) -> str:
    text = ""
    try:
        import fitz
        with fitz.open(path) as doc:
            pages = []
            for i, page in enumerate(doc):
                page_text = page.get_text("text") or ""
                if page_text.strip():
                    pages.append(f"\n[Page {i + 1}]\n{page_text}")
        text = "\n".join(pages)
    except Exception as e:
        print(f"  PyMuPDF warning: {e}")
    if len(text.strip()) < 30:
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            pages = [f"\n[Page {i + 1}]\n{page.extract_text() or ''}" for i, page in enumerate(reader.pages)]
            fallback = "\n".join(pages)
            if len(fallback.strip()) > len(text.strip()):
                text = fallback
        except Exception as e:
            print(f"  pypdf fallback warning: {e}")
    if len(text.strip()) < 30:
        raise RuntimeError("PDF has little/no extractable text; likely scanned. OCR is disabled.")
    return text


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


def extract_file(path: Path) -> tuple[str, str]:
    ext = path.suffix.lower()
    if ext in {".txt", ".md", ".markdown"}:
        return read_text(path), "plain_text"
    if ext == ".json":
        return read_json(path), "json"
    if ext == ".csv":
        return read_csv(path), "csv"
    if ext in {".html", ".htm"}:
        return read_html(path), "html"
    if ext == ".pdf":
        return read_pdf(path), "pdf_text"
    if ext == ".docx":
        return read_docx(path), "docx"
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
            if not path.is_file() or path.suffix.lower() not in SUPPORTED:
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
    chunks = chunk_text(text, chunk_size, overlap)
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
    parser.add_argument("--no-tracebacks", action="store_true", help="Print concise errors instead of full tracebacks")
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    if args.chunk_size <= 0 or args.overlap < 0 or args.overlap >= args.chunk_size:
        raise SystemExit("Invalid chunk settings: chunk-size must be positive and overlap smaller than chunk-size.")
    check_dependencies()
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
                text, extraction_method = extract_file(path)
                text = clean_text(text)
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


if __name__ == "__main__":
    main()
