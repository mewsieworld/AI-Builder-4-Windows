
from pathlib import Path
import json
import random
from collections import defaultdict

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "1._Corpus_builder" / "output" / "corpus.jsonl"
OUTPUT_DIR = Path(__file__).resolve().parent / "output"

VALIDATION_RATIO = 0.05
SEED = 42

def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if not CORPUS.exists():
        print("Corpus not found. Run RUN_CORPUS.bat first.")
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
                f.write(json.dumps({
                    "text": item["text"],
                    "metadata": item.get("metadata", {})
                }, ensure_ascii=False) + "\n")

    write_jsonl(OUTPUT_DIR / "train.jsonl", train)
    write_jsonl(OUTPUT_DIR / "validation.jsonl", validation)

    print("Training preparation complete.")
    print(f"Training records: {len(train)}")
    print(f"Validation records: {len(validation)}")
    print(f"Output: {OUTPUT_DIR}")

if __name__ == "__main__":
    main()
