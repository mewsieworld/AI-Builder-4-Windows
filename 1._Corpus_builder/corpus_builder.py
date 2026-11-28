#!/usr/bin/env python3
"""Hybrid AI Corpus Builder: manifest tracking + automatic discovery + robust extraction.

Place this script in the existing Corpus Builder folder. Project layout expected:
  project_root/6._Documents/
  project_root/2._Sources-n-manifest/sources_manifest.csv
  corpus_builder_folder/output/corpus.jsonl

Features: auto-discovery, manifest reconciliation, incremental local-file processing,
web extraction, PDF fallback, page labels, document/chunk deduplication, source
provenance merging, stable content-derived chunk IDs, and persistent manifest errors.
OCR intentionally remains disabled.
"""
from pathlib import Path
from urllib.parse import urlparse
from datetime import datetime, timezone
import csv, hashlib, json, re, sys, traceback

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "6._Documents"
MANIFEST_DIR = ROOT / "2._Sources-n-manifest"
MANIFEST = MANIFEST_DIR / "sources_manifest.csv"
OUTPUT_DIR = Path(__file__).resolve().parent / "output"
CORPUS_FILE = OUTPUT_DIR / "corpus.jsonl"
CHUNK_SIZE = 1200
OVERLAP = 200
SUPPORTED = {".txt", ".md", ".markdown", ".json", ".csv", ".html", ".htm", ".pdf", ".docx", ".url"}
URL_LIST_NAMES = {"urls.txt", "url_list.txt", "url-list.txt", "websites.txt", "websites_list.txt"}
FIELDS = ["source_id", "source_type", "source_path", "filename", "url", "date_discovered", "date_processed", "content_hash", "status", "chunks_generated", "error_message"]


def now(): return datetime.now(timezone.utc).isoformat()
def sha(text): return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
def file_sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def source_id_for(key): return "SRC_" + sha(key)[:16].upper()
def clean_text(text):
    text = str(text or "").replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def chunk_text(text, size=CHUNK_SIZE, overlap=OVERLAP):
    if size <= 0 or overlap < 0 or overlap >= size:
        raise ValueError("Chunk size must be positive and overlap must be between 0 and chunk size.")
    text = clean_text(text)
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            # Prefer paragraph, then sentence, then word boundaries.
            candidates = [text.rfind("\n", start, end), text.rfind(". ", start, end), text.rfind(" ", start, end)]
            boundary = next((b for b in candidates if b > start + size * 0.45), -1)
            if boundary > 0:
                end = boundary + (1 if text[boundary:boundary+1] == "." else 0)
        part = text[start:end].strip()
        if part: chunks.append(part)
        if end >= len(text): break
        start = max(end - overlap, start + 1)
    return chunks


def check_dependencies():
    required = {"fitz": "PyMuPDF", "trafilatura": "trafilatura", "bs4": "beautifulsoup4", "pandas": "pandas", "docx": "python-docx"}
    missing = []
    for module, package in required.items():
        try: __import__(module)
        except ImportError: missing.append(package)
    if missing:
        print("Missing packages:", ", ".join(missing))
        print("Install with: python -m pip install PyMuPDF trafilatura beautifulsoup4 pandas python-docx pypdf")
        sys.exit(1)


def read_text(path): return path.read_text(encoding="utf-8", errors="replace")
def read_json(path): return json.dumps(json.loads(read_text(path)), ensure_ascii=False, indent=2)
def read_csv(path):
    import pandas as pd
    df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8", encoding_errors="replace")
    return df.to_string(index=False)

def read_html(path):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(read_text(path), "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "iframe", "nav", "footer", "header", "aside"]): tag.decompose()
    return soup.get_text(separator="\n", strip=True)

def read_docx(path):
    from docx import Document
    doc = Document(path); parts=[]
    for p in doc.paragraphs:
        if p.text.strip(): parts.append(p.text.strip())
    for ti, table in enumerate(doc.tables, 1):
        parts.append(f"\n[TABLE {ti}]")
        for row in table.rows:
            parts.append(" | ".join(c.text.strip().replace("\n", " ") for c in row.cells))
    return "\n".join(parts)

def read_pdf(path):
    text = ""
    try:
        import fitz
        with fitz.open(path) as doc:
            pages = [f"\n[Page {i+1}]\n{p.get_text('text')}" for i,p in enumerate(doc) if p.get_text("text").strip()]
        text = "\n".join(pages)
    except Exception as e:
        print(f"  PyMuPDF warning: {e}")
    if len(text.strip()) < 30:
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            pages = [f"\n[Page {i+1}]\n{p.extract_text() or ''}" for i,p in enumerate(reader.pages)]
            fallback = "\n".join(pages)
            if len(fallback.strip()) > len(text.strip()): text = fallback
        except Exception as e:
            print(f"  pypdf fallback warning: {e}")
    if len(text.strip()) < 30:
        raise RuntimeError("PDF has little/no extractable text; likely scanned. OCR is disabled.")
    return text

def valid_url(url):
    try:
        p=urlparse(url.strip()); return p.scheme in {"http", "https"} and bool(p.netloc)
    except Exception: return False

def parse_url_file(path):
    urls=[]
    for line in read_text(path).splitlines():
        line=line.strip()
        if not line or line.startswith("#"): continue
        if line.lower().startswith("url="): line=line[4:].strip()
        if valid_url(line): urls.append(line)
    return list(dict.fromkeys(urls))

def extract_url(url):
    import trafilatura
    from bs4 import BeautifulSoup
    downloaded=trafilatura.fetch_url(url)
    if not downloaded: raise RuntimeError("Unable to download webpage")
    extracted=trafilatura.extract(downloaded, include_comments=False, include_tables=True, include_links=False, include_images=False, favor_precision=False, output_format="txt")
    if extracted and len(extracted.strip()) >= 100: return extracted
    soup=BeautifulSoup(downloaded, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "iframe", "nav", "footer", "header"]): tag.decompose()
    fallback=soup.get_text(separator="\n", strip=True)
    if len(fallback.strip()) >= 30: return fallback
    if extracted and extracted.strip(): return extracted
    raise RuntimeError("Web extraction produced little/no text")

def extract_file(path):
    ext=path.suffix.lower()
    if ext in {".txt", ".md", ".markdown"}: return read_text(path)
    if ext == ".json": return read_json(path)
    if ext == ".csv": return read_csv(path)
    if ext in {".html", ".htm"}: return read_html(path)
    if ext == ".pdf": return read_pdf(path)
    if ext == ".docx": return read_docx(path)
    raise RuntimeError(f"Unsupported file type: {ext}")


def load_manifest():
    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    if not MANIFEST.exists():
        with MANIFEST.open("w", newline="", encoding="utf-8") as f: csv.DictWriter(f, fieldnames=FIELDS).writeheader()
        return []
    with MANIFEST.open("r", newline="", encoding="utf-8-sig") as f:
        rows=list(csv.DictReader(f))
    # Normalize older manifests to the current schema.
    for row in rows:
        for field in FIELDS: row.setdefault(field, "")
    return rows

def save_manifest(rows):
    with MANIFEST.open("w", newline="", encoding="utf-8") as f:
        writer=csv.DictWriter(f, fieldnames=FIELDS); writer.writeheader(); writer.writerows(rows)


def discover_sources(existing_rows):
    """Auto-discover local docs and URLs, preserving manifest IDs/status where possible."""
    by_key={}
    for row in existing_rows:
        key=(row.get("url", "").strip() or row.get("source_path", "").strip())
        if key: by_key[key]=row
    discovered=[]
    if DOCS.exists():
        for path in sorted(DOCS.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in SUPPORTED: continue
            rel=path.relative_to(ROOT).as_posix()
            if path.suffix.lower()==".url" or path.name.lower() in URL_LIST_NAMES:
                try: urls=parse_url_file(path)
                except Exception as e:
                    discovered.append({"key":rel,"source_path":rel,"filename":path.name,"source_type":path.suffix.lower(),"url":"","error_message":str(e)})
                    continue
                for url in urls:
                    key=url
                    discovered.append({"key":key,"source_path":rel,"filename":path.name,"source_type":"webpage","url":url})
            else:
                discovered.append({"key":rel,"source_path":rel,"filename":path.name,"source_type":path.suffix.lower(),"url":""})
    # Also retain manifest-only entries (for external paths or manually registered URLs).
    discovered_keys={d["key"] for d in discovered}
    for row in existing_rows:
        key=row.get("url", "").strip() or row.get("source_path", "").strip()
        if key and key not in discovered_keys:
            discovered.append({"key":key,"source_path":row.get("source_path", ""),"filename":row.get("filename", ""),"source_type":row.get("source_type", ""),"url":row.get("url", "")})
    rows=[]
    for item in discovered:
        old=by_key.get(item["key"], {})
        row={field:old.get(field, "") for field in FIELDS}
        row.update({"source_path":item["source_path"],"filename":item["filename"],"source_type":item["source_type"],"url":item["url"]})
        row["source_id"]=old.get("source_id") or source_id_for(item["key"])
        row["date_discovered"]=old.get("date_discovered") or now()
        if item.get("error_message"): row["error_message"]=item["error_message"]
        rows.append(row)
    return rows


def load_existing_corpus():
    records=[]
    if CORPUS_FILE.exists():
        with CORPUS_FILE.open("r", encoding="utf-8") as f:
            for line in f:
                try: records.append(json.loads(line))
                except json.JSONDecodeError: print("Warning: skipping malformed existing corpus line")
    return records


def source_records(text, row):
    chunks=chunk_text(text); out=[]
    for i, chunk in enumerate(chunks):
        normalized=re.sub(r"\s+", " ", chunk).strip().lower()
        cid=sha(normalized)[:24]
        out.append({"id":cid,"text":chunk,"metadata":{"source_id":row["source_id"],"source":row.get("url") or row.get("source_path"),"filename":row.get("filename", ""),"file_type":row.get("source_type", ""),"chunk_index":i,"total_chunks":len(chunks),"url":row.get("url", "") or None}})
    return out


def merge_corpus(records):
    """Dedup chunks by normalized text; merge provenance rather than losing sources."""
    merged={}
    for record in records:
        text=record.get("text", "")
        key=sha(re.sub(r"\s+", " ", text).strip().lower())
        if key not in merged:
            merged[key]=record
            meta=record.setdefault("metadata", {})
            meta["sources"]=[{"source_id":meta.get("source_id"),"source":meta.get("source"),"filename":meta.get("filename"),"url":meta.get("url")}]
        else:
            target=merged[key]; meta=target.setdefault("metadata", {})
            incoming=record.get("metadata", {})
            ref={"source_id":incoming.get("source_id"),"source":incoming.get("source"),"filename":incoming.get("filename"),"url":incoming.get("url")}
            sources=meta.setdefault("sources", [])
            if ref not in sources: sources.append(ref)
    return list(merged.values())


def main():
    check_dependencies(); DOCS.mkdir(parents=True, exist_ok=True); OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest=load_manifest(); existing=load_existing_corpus()
    # Preserve records from sources not discovered this run only when their source IDs remain in manifest.
    sources=discover_sources(manifest); rows_by_id={r["source_id"]:r for r in sources}
    old_by_source={}
    for rec in existing:
        sid=rec.get("metadata", {}).get("source_id")
        if sid: old_by_source.setdefault(sid, []).append(rec)
    corpus=[]; processed=skipped=errors=unchanged=doc_duplicates=0; seen_doc_hashes=set()
    for row in sources:
        sid=row["source_id"]; url=row.get("url", "").strip(); rel=row.get("source_path", "")
        path=ROOT / rel
        try:
            if url:
                raw=extract_url(url); text=clean_text(raw); digest=sha(text)
                # URL content must be fetched to know if it changed; reuse chunks if hash unchanged.
                if row.get("content_hash")==digest and old_by_source.get(sid):
                    corpus.extend(old_by_source[sid]); unchanged+=1; print(f"Unchanged webpage: {url}"); continue
            else:
                if not path.exists():
                    row.update(status="missing", error_message="Source file not found", chunks_generated="0", date_processed=now()); errors+=1
                    # Preserve previously indexed content if a source temporarily disappears.
                    corpus.extend(old_by_source.get(sid, []))
                    continue
                digest=file_sha(path)
                if row.get("content_hash")==digest and old_by_source.get(sid):
                    corpus.extend(old_by_source[sid]); unchanged+=1; print(f"Unchanged: {row['filename']}"); continue
                text=clean_text(extract_file(path))
            if not text: raise RuntimeError("No text extracted")
            normalized_doc=re.sub(r"\s+", " ", text).strip().lower(); doc_hash=sha(normalized_doc)
            if doc_hash in seen_doc_hashes:
                doc_duplicates+=1
            else:
                seen_doc_hashes.add(doc_hash)
            # Create records for every source. Chunk deduplication below merges provenance.
            records=source_records(text,row); corpus.extend(records)
            row.update(status="processed",date_processed=now(),content_hash=digest,chunks_generated=str(len(source_records(text,row))),error_message="")
            processed+=1; print(f"Processed: {row['filename']} — {row['chunks_generated']} chunks")
        except Exception as e:
            row.update(status="error",date_processed=now(),chunks_generated="0",error_message=str(e)); errors+=1
            # Preserve last successful records on transient extraction/download errors.
            corpus.extend(old_by_source.get(sid, []))
            print(f"ERROR {row.get('filename')}: {e}"); traceback.print_exc()
    # Retain old corpus entries for manifest sources that are not currently processed/discovered,
    # except sources explicitly marked missing/error; helps avoid accidental data loss.
    current_ids=set(rows_by_id)
    for sid, recs in old_by_source.items():
        if sid not in current_ids: corpus.extend(recs)
    corpus=merge_corpus(corpus)
    with CORPUS_FILE.open("w", encoding="utf-8") as f:
        for rec in corpus: f.write(json.dumps(rec, ensure_ascii=False)+"\n")
    save_manifest(sources)
    print("\nHybrid corpus build complete.")
    print(f"Sources discovered/manifested: {len(sources)}")
    print(f"Processed this run: {processed}")
    print(f"Unchanged reused: {unchanged}")
    print(f"Duplicate documents: {doc_duplicates}")
    print(f"Errors/missing: {errors}")
    print(f"Final unique chunks: {len(corpus)}")
    print(f"Corpus: {CORPUS_FILE}")
    print(f"Manifest: {MANIFEST}")

if __name__ == "__main__":
    main()
