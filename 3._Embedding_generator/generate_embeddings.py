
from pathlib import Path
import json
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
CORPUS_FILE = ROOT / "2._Corpus_builder" / "output" / "corpus.jsonl"
OUTPUT_DIR = Path(__file__).resolve().parent / "output"

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
BATCH_SIZE = 32

def main():
    from sentence_transformers import SentenceTransformer
    import faiss

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if not CORPUS_FILE.exists():
        print("Corpus not found. Run the corpus builder first.")
        return

    records = []
    with open(CORPUS_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                records.append(json.loads(line))

    if not records:
        print("Corpus is empty.")
        return

    texts = [r["text"] for r in records]
    metadata = [
        {"id": r["id"], "metadata": r.get("metadata", {})}
        for r in records
    ]

    print(f"Loading embedding model: {MODEL_NAME}")
    model = SentenceTransformer(MODEL_NAME)

    embeddings = model.encode(
        texts,
        batch_size=BATCH_SIZE,
        show_progress_bar=True,
        convert_to_numpy=True,
        normalize_embeddings=True
    ).astype("float32")

    np.save(OUTPUT_DIR / "embeddings.npy", embeddings)

    with open(OUTPUT_DIR / "metadata.json", "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2, ensure_ascii=False)

    index = faiss.IndexFlatIP(embeddings.shape[1])
    index.add(embeddings)
    faiss.write_index(index, str(OUTPUT_DIR / "vector_index.faiss"))

    print("\nEmbedding generation complete.")
    print(f"Vectors: {len(embeddings)}")
    print(f"Dimensions: {embeddings.shape[1]}")
    print(f"Output: {OUTPUT_DIR}")

if __name__ == "__main__":
    main()
