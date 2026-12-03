
from datetime import datetime
from pathlib import Path
import json
import os
import sys
import traceback
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DOCS_OUT = ROOT / "0._Docs_n_Output"
CORPUS_FILE = DOCS_OUT / "2._Corpus" / "corpus.jsonl"
OUTPUT_DIR = DOCS_OUT / "2._Corpus" / "embeddings"


def _use_hf_token_from_config() -> None:
    """Optional Hugging Face token from training_config.json ("hf_token"; blank is fine
    for public models). Hugging Face's libraries read it from HF_TOKEN when downloading."""
    cfg = DOCS_OUT / "3._Fine-tuning-n-Training" / "training_config.json"
    try:
        token = str(json.loads(cfg.read_text(encoding="utf-8")).get("hf_token") or "").strip()
    except Exception:
        return
    if token:
        os.environ["HF_TOKEN"] = token


_use_hf_token_from_config()

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
BATCH_SIZE = 32

def main():
    from sentence_transformers import SentenceTransformer
    try:
        import faiss
    except ImportError:
        faiss = None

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

    if faiss is not None:
        index = faiss.IndexFlatIP(embeddings.shape[1])
        index.add(embeddings)
        faiss.write_index(index, str(OUTPUT_DIR / "vector_index.faiss"))
    else:
        print("Note: skipped the optional FAISS search index (faiss-cpu doesn't support Python 3.15 yet). "
              "Your embeddings are saved and nothing else needs this file.")

    print("\nEmbedding generation complete.")
    print(f"Vectors: {len(embeddings)}")
    print(f"Dimensions: {embeddings.shape[1]}")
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
    _run_with_log("gen_n_training_log.txt", "Generate Embeddings", main)
