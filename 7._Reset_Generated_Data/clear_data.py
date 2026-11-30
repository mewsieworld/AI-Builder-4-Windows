#!/usr/bin/env python3
"""Safely clear generated project outputs, with optional manifest removal."""
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIRS = [
    ROOT / "2._Corpus_builder" / "output",
    ROOT / "3._Embedding_generator" / "output",
    ROOT / "4._Fine-tuning_prep" / "output",
    ROOT / "5._Training_script" / "output",
]
MANIFEST = ROOT / "1._Sources-n-manifest" / "sources_manifest.csv"


def clear_directory_contents(directory: Path) -> int:
    """Remove children of a known generated output folder only."""
    if not directory.exists():
        return 0
    removed = 0
    for item in directory.iterdir():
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


if __name__ == "__main__":
    main()
