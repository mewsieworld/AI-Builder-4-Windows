
from pathlib import Path
import csv
import hashlib
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent
DOCUMENTS = ROOT / "6._Documents"
MANIFEST = Path(__file__).resolve().parent / "sources_manifest.csv"

FIELDS = [
    "source_id", "source_type", "source_path", "filename", "url",
    "date_discovered", "date_processed", "content_hash", "status",
    "chunks_generated", "error_message", "tags"
]

SUPPORTED = {
    ".txt", ".md", ".json", ".csv", ".html", ".htm",
    ".pdf", ".docx", ".url"
}

def hash_text(text):
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()

def hash_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def source_id(source):
    return hashlib.sha256(str(source).encode()).hexdigest()[:20]

def read_urls():
    urls = []
    url_file = DOCUMENTS / "urls.txt"
    if url_file.exists():
        for line in url_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                urls.append(line)
    return urls

def load_existing():
    if not MANIFEST.exists():
        return {}
    with open(MANIFEST, "r", newline="", encoding="utf-8-sig") as f:
        return {r["source_id"]: r for r in csv.DictReader(f)}

def main():
    DOCUMENTS.mkdir(parents=True, exist_ok=True)
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)

    old = load_existing()
    now = datetime.now(timezone.utc).isoformat()
    rows = []

    for path in DOCUMENTS.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED:
            continue
        if path.name.lower() == "urls.txt":
            continue

        sid = source_id(path.resolve())
        previous = old.get(sid, {})
        file_hash = hash_file(path)

        row = {
            "source_id": sid,
            "source_type": path.suffix.lower().lstrip("."),
            "source_path": str(path.relative_to(ROOT)),
            "filename": path.name,
            "url": "",
            "date_discovered": previous.get("date_discovered") or now,
            "date_processed": previous.get("date_processed", ""),
            "content_hash": file_hash,
            "status": previous.get("status", "pending"),
            "chunks_generated": previous.get("chunks_generated", "0"),
            "error_message": previous.get("error_message", ""),
            # Manually maintained; retain tags across manifest regeneration.
            "tags": previous.get("tags", "")
        }

        # Mark changed files as needing reprocessing
        if previous.get("content_hash") != file_hash:
            row["status"] = "pending"
            row["date_processed"] = ""
            row["chunks_generated"] = "0"
            row["error_message"] = ""

        rows.append(row)

    for url in read_urls():
        sid = source_id(url)
        previous = old.get(sid, {})

        rows.append({
            "source_id": sid,
            "source_type": "url",
            "source_path": "6._Documents/urls.txt",
            "filename": url,
            "url": url,
            "date_discovered": previous.get("date_discovered") or now,
            "date_processed": previous.get("date_processed", ""),
            "content_hash": previous.get("content_hash", ""),
            "status": previous.get("status", "pending"),
            "chunks_generated": previous.get("chunks_generated", "0"),
            "error_message": previous.get("error_message", ""),
            # Manually maintained; retain tags across manifest regeneration.
            "tags": previous.get("tags", "")
        })

    with open(MANIFEST, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Manifest created: {MANIFEST}")
    print(f"Sources inventoried: {len(rows)}")

if __name__ == "__main__":
    main()
