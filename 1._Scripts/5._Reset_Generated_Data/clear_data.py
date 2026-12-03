#!/usr/bin/env python3
"""Safely clear generated project outputs, with optional manifest removal."""
from datetime import datetime
from pathlib import Path
import os
import shutil
import sys
import traceback

ROOT = Path(__file__).resolve().parents[2]
DOCS_OUT = ROOT / "0._Docs_n_Output"
# Only generated outputs live here. training_config.json sits beside
# training_data/ and trained_model/, so those two subfolders are cleared
# instead of the whole 3._Fine-tuning-n-Training folder.
OUTPUT_DIRS = [
    DOCS_OUT / "2._Corpus",
    DOCS_OUT / "3._Fine-tuning-n-Training" / "training_data",
    DOCS_OUT / "3._Fine-tuning-n-Training" / "trained_model",
    DOCS_OUT / "4._GGUF",
]
MANIFEST = DOCS_OUT / "1._Sources-n-manifest" / "sources_manifest.csv"


def clear_directory_contents(directory: Path) -> int:
    """Remove children of a known generated output folder only."""
    if not directory.exists():
        return 0
    removed = 0
    for item in directory.iterdir():
        if item.name == ".gitkeep":
            continue
        try:
            if item.is_dir() and not item.is_symlink():
                shutil.rmtree(item)
            else:
                item.unlink()
            removed += 1
        except OSError as exc:
            print(f"[WARN] Could not remove {item}: {exc}")
    return removed


def main() -> None:
    print("=" * 56)
    print(" SAFE GENERATED-DATA RESET")
    print("=" * 56)
    print("This will clear generated output contents in:")
    for folder in OUTPUT_DIRS:
        print(f" - {folder.relative_to(ROOT)}")
    print("Protected: source documents, scripts, requirements, configs,")
    print("training_config.json, and downloaded model caches.")
    print("The manifest (including manually entered tags) is preserved by default.\n")

    first_confirm = input("Type 1 to begin the reset, or anything else to cancel: ").strip()
    if first_confirm != "1":
        print("Cancelled. No files were deleted.")
        return

    print("\nAre you sure? This will permanently remove generated outputs.")
    second_confirm = input("Type 1 once more to confirm, or anything else to cancel: ").strip()
    if second_confirm != "1":
        print("Cancelled. No files were deleted.")
        return

    total_removed = 0
    for folder in OUTPUT_DIRS:
        if folder.exists():
            removed = clear_directory_contents(folder)
            total_removed += removed
            print(f"Cleared {folder.relative_to(ROOT)} ({removed} item(s)).")
        else:
            print(f"Skipped missing folder: {folder.relative_to(ROOT)}")

    print()
    confirm_manifest = input(
        "Also delete sources_manifest.csv? This erases manually entered tags. "
        "Type DELETE MANIFEST to confirm, or press Enter to keep it: "
    ).strip()
    if confirm_manifest == "DELETE MANIFEST":
        try:
            if MANIFEST.exists():
                MANIFEST.unlink()
                print("Manifest deleted. Regenerate it using menu option 1.")
            else:
                print("Manifest not found; nothing to delete.")
        except OSError as exc:
            print(f"[WARN] Manifest could not be deleted: {exc}")
    else:
        print("Manifest preserved, including tags.")

    print(f"\nReset complete. Removed {total_removed} generated item(s).")
    print("Restart the pipeline from menu option 1 (Build Manifest).")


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
    _run_with_log("reset_clear_log.txt", "Clear Generated Data / Reset", main)
