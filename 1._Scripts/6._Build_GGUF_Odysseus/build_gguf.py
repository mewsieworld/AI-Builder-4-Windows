#!/usr/bin/env python3
"""Build a GGUF (and an Ollama model) from what's in 0._Docs_n_Output.

What it uses from 0._Docs_n_Output (Wiki Docs and Logs are skipped):
  0._Your_Documents          -> every instructions.txt becomes the model's SYSTEM prompt
  1._Sources-n-manifest      -> source count recorded in build_info.json
  2._Corpus                  -> corpus record count recorded in build_info.json
  3._Fine-tuning-n-Training  -> training_config.json (base model) + trained_model/adapter
Output goes to 0._Docs_n_Output/4._GGUF:
  <name>-f16.gguf, <name>-<QUANT>.gguf (if llama-quantize.exe is built), Modelfile, build_info.json

Steps:
  1. Merge the LoRA adapter into the base model (peft merge_and_unload).
  2. Convert the merged model with llama.cpp's convert_hf_to_gguf.py (f16).
  3. Quantize with llama-quantize.exe if it has been built (optional).
  4. Write a Modelfile and, if Ollama is installed, run `ollama create`.

Settings come from environment variables (the run script sets them):
  GGUF_NAME      model name, default "my-corpus-ai"
  GGUF_QUANT     quantization type, default "Q4_K_M"; "none" skips quantizing
  GGUF_OLLAMA    "1" (default) registers the model with Ollama, "0" skips it
  LLAMA_CPP_DIR  llama.cpp checkout, default 2._Software/2._Llama.cpp/llama.cpp
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parents[2]
DOCS_OUT = ROOT / "0._Docs_n_Output"
YOUR_DOCS = DOCS_OUT / "0._Your_Documents"
MANIFEST = DOCS_OUT / "1._Sources-n-manifest" / "sources_manifest.csv"
CORPUS = DOCS_OUT / "2._Corpus" / "corpus.jsonl"
TRAIN_DIR = DOCS_OUT / "3._Fine-tuning-n-Training"
CONFIG_FILE = TRAIN_DIR / "training_config.json"
ADAPTER_DIR = TRAIN_DIR / "trained_model" / "adapter"
GGUF_DIR = DOCS_OUT / "4._GGUF"
DEFAULT_LLAMA = ROOT / "2._Software" / "2._Llama.cpp" / "llama.cpp"

SYSTEM_PROMPT_LIMIT = 4000


def clean_name(name: str) -> str:
    name = re.sub(r"[^a-zA-Z0-9._-]+", "-", name.strip().lower()).strip("-.")
    return name or "my-corpus-ai"


def run_streamed(cmd: list[str], cwd: Path | None = None) -> int:
    """Run a command and echo its output (so the log captures it too)."""
    print("> " + " ".join(f'"{c}"' if " " in c else c for c in cmd), flush=True)
    proc = subprocess.Popen(
        cmd, cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    assert proc.stdout is not None
    for line in iter(proc.stdout.readline, b""):
        print(line.decode("utf-8", "replace").rstrip(), flush=True)
    return proc.wait()


def find_quantizer(llama_dir: Path) -> Path | None:
    for rel in ("build/bin/Release/llama-quantize.exe", "build/bin/llama-quantize.exe",
                "build/bin/Release/llama-quantize", "build/bin/llama-quantize"):
        p = llama_dir / rel
        if p.is_file():
            return p
    return None


def find_ollama() -> str | None:
    exe = shutil.which("ollama")
    if exe:
        return exe
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return str(local) if local.is_file() else None


def gather_system_prompt() -> str:
    parts = []
    if YOUR_DOCS.exists():
        for p in sorted(YOUR_DOCS.rglob("instructions.txt")):
            text = p.read_text(encoding="utf-8", errors="replace").strip()
            if text:
                parts.append(text)
    prompt = "\n\n".join(parts)
    if len(prompt) > SYSTEM_PROMPT_LIMIT:
        print(f"[INFO] instructions.txt is long; using the first {SYSTEM_PROMPT_LIMIT} characters as SYSTEM.")
        prompt = prompt[:SYSTEM_PROMPT_LIMIT]
    return prompt


def count_lines(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open("r", encoding="utf-8", errors="replace") as f:
        return sum(1 for line in f if line.strip())


def count_manifest() -> int:
    if not MANIFEST.exists():
        return 0
    with MANIFEST.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
        return sum(1 for _ in csv.DictReader(f))


def merge_adapter(base_model: str, merged_dir: Path) -> None:
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    print(f"[1/4] Merging adapter into base model: {base_model}", flush=True)
    print("      (the base model downloads from Hugging Face the first time if it isn't cached)", flush=True)
    model = AutoModelForCausalLM.from_pretrained(base_model, dtype=torch.float16, low_cpu_mem_usage=True)
    model = PeftModel.from_pretrained(model, str(ADAPTER_DIR))
    model = model.merge_and_unload()
    if merged_dir.exists():
        shutil.rmtree(merged_dir)
    model.save_pretrained(str(merged_dir), safe_serialization=True)

    # The adapter folder carries the tokenizer used in training; fall back to the base model's.
    try:
        tok = AutoTokenizer.from_pretrained(str(ADAPTER_DIR))
    except Exception:
        tok = AutoTokenizer.from_pretrained(base_model)
    tok.save_pretrained(str(merged_dir))
    print(f"      Merged model saved to {merged_dir}", flush=True)


def main() -> None:
    name = clean_name(os.environ.get("GGUF_NAME", "my-corpus-ai"))
    quant = os.environ.get("GGUF_QUANT", "Q4_K_M").strip() or "Q4_K_M"
    register = os.environ.get("GGUF_OLLAMA", "1").strip() != "0"
    llama_dir = Path(os.environ.get("LLAMA_CPP_DIR") or DEFAULT_LLAMA)

    print("=" * 56)
    print(" BUILD GGUF FROM 0._Docs_n_Output")
    print("=" * 56)

    # --- checks -----------------------------------------------------------
    if not CONFIG_FILE.exists():
        sys.exit(f"[ERROR] Missing {CONFIG_FILE}. Restore training_config.json first.")
    config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    hf_token = str(config.get("hf_token") or "").strip()
    if hf_token:
        os.environ["HF_TOKEN"] = hf_token  # optional; used to download gated/private base models
    if not (ADAPTER_DIR / "adapter_config.json").exists():
        sys.exit("[ERROR] No trained adapter found in 3._Fine-tuning-n-Training/trained_model/adapter.\n"
                 "        Run the Train step (menu option 5) first.")
    adapter_cfg = json.loads((ADAPTER_DIR / "adapter_config.json").read_text(encoding="utf-8"))
    base_model = adapter_cfg.get("base_model_name_or_path") or config.get("base_model")
    if config.get("base_model") and config["base_model"] != base_model:
        print(f"[WARN] training_config.json says {config['base_model']} but the adapter was trained on "
              f"{base_model}. Using the adapter's base model.")
    converter = llama_dir / "convert_hf_to_gguf.py"
    if not converter.is_file():
        sys.exit(f"[ERROR] llama.cpp not found at {llama_dir}.\n"
                 "        Run the GGUF prerequisites check in the run script first.")

    GGUF_DIR.mkdir(parents=True, exist_ok=True)
    merged_dir = GGUF_DIR / "_merged_model_tmp"
    f16_path = GGUF_DIR / f"{name}-f16.gguf"

    # --- 1. merge ---------------------------------------------------------
    merge_adapter(base_model, merged_dir)

    # --- 2. convert -------------------------------------------------------
    print(f"[2/4] Converting to GGUF (f16): {f16_path.name}", flush=True)
    rc = run_streamed([sys.executable, str(converter), str(merged_dir),
                       "--outfile", str(f16_path), "--outtype", "f16",
                       "--model-name", name], cwd=llama_dir)
    if rc != 0 or not f16_path.exists():
        sys.exit("[ERROR] GGUF conversion failed. If it says a module is missing, run menu option 0 "
                 "again (requirements.txt includes the converter's packages).")
    shutil.rmtree(merged_dir, ignore_errors=True)

    # --- 3. quantize ------------------------------------------------------
    final_path = f16_path
    if quant.lower() == "none":
        print("[3/4] Quantizing skipped (GGUF_QUANT=none).", flush=True)
    else:
        quantizer = find_quantizer(llama_dir)
        if quantizer is None:
            print("[3/4] llama-quantize.exe not built yet, keeping the f16 GGUF.\n"
                  "      Build llama.cpp from the GGUF prerequisites menu to enable quantizing.", flush=True)
        else:
            q_path = GGUF_DIR / f"{name}-{quant}.gguf"
            print(f"[3/4] Quantizing to {quant}: {q_path.name}", flush=True)
            rc = run_streamed([str(quantizer), str(f16_path), str(q_path), quant])
            if rc == 0 and q_path.exists():
                final_path = q_path
            else:
                print(f"[WARN] Quantizing to {quant} failed; keeping the f16 GGUF.", flush=True)

    # --- 4. Modelfile + Ollama -------------------------------------------
    system_prompt = gather_system_prompt()
    lines = [f"FROM ./{final_path.name}", ""]
    if system_prompt:
        lines += ['SYSTEM """', system_prompt.replace('"""', "'''"), '"""', ""]
    lines += [
        "PARAMETER temperature 0.7",
        "PARAMETER top_k 40",
        "PARAMETER top_p 0.9",
        "PARAMETER repeat_penalty 1.1",
        "PARAMETER num_ctx 4096",
    ]
    modelfile = GGUF_DIR / "Modelfile"
    modelfile.write_text("\n".join(lines) + "\n", encoding="utf-8")

    info = {
        "built": datetime.now().isoformat(timespec="seconds"),
        "name": name,
        "base_model": base_model,
        "adapter": str(ADAPTER_DIR.relative_to(ROOT)),
        "gguf": final_path.name,
        "f16_gguf": f16_path.name,
        "quantization": quant if final_path != f16_path else "f16",
        "manifest_sources": count_manifest(),
        "corpus_records": count_lines(CORPUS),
        "system_prompt_from_instructions_txt": bool(system_prompt),
    }
    (GGUF_DIR / "build_info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(f"[4/4] Wrote Modelfile and build_info.json in {GGUF_DIR}", flush=True)

    if register:
        ollama = find_ollama()
        if ollama is None:
            print("[INFO] Ollama is not installed, so the model was not registered.\n"
                  f"       Later: cd \"{GGUF_DIR}\" then: ollama create {name} -f Modelfile")
        else:
            rc = run_streamed([ollama, "create", name, "-f", "Modelfile"], cwd=GGUF_DIR)
            if rc == 0:
                print(f"[OK] Ollama model '{name}' created. It now shows up in the AI picker.")
            else:
                print("[WARN] `ollama create` failed. Is Ollama running? You can retry with:\n"
                      f"       cd \"{GGUF_DIR}\" then: ollama create {name} -f Modelfile")

    print(f"\nDone. GGUF: {final_path}")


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
    _run_with_log("gguf_build_log.txt", "Build GGUF", main)
