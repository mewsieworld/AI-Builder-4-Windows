
from datetime import datetime
from pathlib import Path
import json
import os
import random
import re
import sys
import traceback
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[2]
DOCS_OUT = ROOT / "0._Docs_n_Output"
CORPUS = DOCS_OUT / "2._Corpus" / "corpus.jsonl"
OUTPUT_DIR = DOCS_OUT / "3._Fine-tuning-n-Training" / "training_data"

VALIDATION_RATIO = 0.05
SEED = 42


def normalize_tags(value):
    """Normalize tags from either comma or semicolon separators for downstream use."""
    parts = value if isinstance(value, (list, tuple, set)) else re.split(r"[,;]", str(value or ""))
    tags, seen = [], set()
    for part in parts:
        tag = str(part).strip()
        if tag and tag.casefold() not in seen:
            tags.append(tag)
            seen.add(tag.casefold())
    return tags

def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if not CORPUS.exists():
        print("Corpus not found. Run the corpus builder first.")
        return

    records = []
    with open(CORPUS, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                records.append(json.loads(line))

    if len(records) < 2:
        print("Need at least two corpus records to split.")
        return

    grouped = defaultdict(list)
    for record in records:
        source = record.get("metadata", {}).get("source_id", "unknown")
        grouped[source].append(record)

    random.seed(SEED)
    sources = list(grouped.keys())
    random.shuffle(sources)

    if len(sources) >= 2:
        val_count = max(1, round(len(sources) * VALIDATION_RATIO))
        val_sources = set(sources[:val_count])

        # Ensure at least one source remains for training
        if len(val_sources) >= len(sources):
            val_sources = set(sources[:1])

        train = []
        validation = []

        for source, items in grouped.items():
            if source in val_sources:
                validation.extend(items)
            else:
                train.extend(items)
    else:
        print("WARNING: only one source. Splitting chunks can cause leakage.")
        random.shuffle(records)
        val_count = max(1, int(len(records) * VALIDATION_RATIO))
        validation = records[:val_count]
        train = records[val_count:]

    def write_jsonl(path, items):
        with open(path, "w", encoding="utf-8") as f:
            for item in items:
                metadata = dict(item.get("metadata", {}))
                # Keep manually assigned source tags available in train/validation
                # JSONL for future tag-aware tuning; current training still uses text only.
                metadata["tags"] = normalize_tags(metadata.get("tags", []))
                f.write(json.dumps({
                    "text": item["text"],
                    "metadata": metadata
                }, ensure_ascii=False) + "\n")

    write_jsonl(OUTPUT_DIR / "train.jsonl", train)
    write_jsonl(OUTPUT_DIR / "validation.jsonl", validation)

    print("Training preparation complete.")
    print(f"Training records: {len(train)}")
    print(f"Validation records: {len(validation)}")
    print(f"Output: {OUTPUT_DIR}")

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
    _run_with_log("gen_n_training_log.txt", "Prepare Training Data", main)
