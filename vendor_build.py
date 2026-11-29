"""Pre-build script: copy vendor dependencies into oddtts/vendor/ before wheel build.

Usage:
    python vendor_build.py          # copy all vendors
    python vendor_build.py clean    # remove oddtts/vendor/
"""

import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))

# ── moss-tts-nano ──────────────────────────────────────────────────────
MOSS_SRC_CANDIDATES = [
    os.path.join(ROOT, "tests", "moss-tts-nano"),
    os.path.join(ROOT, "moss-tts-nano"),
]
MOSS_DST = os.path.join(ROOT, "oddtts", "vendor", "moss-tts-nano")

# ── Audio8_TTS ─────────────────────────────────────────────────────────
AUDIO8_SRC = os.path.join(ROOT, "Audio8_TTS")
AUDIO8_DST = os.path.join(ROOT, "oddtts", "vendor", "Audio8_TTS")
AUDIO8_SUBDIRS = ["onnx_runtime", "onnx_runtime_0_1b_int8"]


def _find_moss_src() -> str | None:
    for c in MOSS_SRC_CANDIDATES:
        if os.path.isdir(c):
            return c
    return None


def vendor_moss_nano():
    """Copy moss-tts-nano source to oddtts/vendor/moss-tts-nano/."""
    src = _find_moss_src()
    if src is None:
        target = os.path.join(ROOT, "moss-tts-nano")
        print(f"[vendor] Cloning MOSS-TTS-Nano to {target} ...")
        subprocess.check_call(
            ["git", "clone", "--depth", "1",
             "https://github.com/OpenMOSS/MOSS-TTS-Nano.git", target],
        )
        src = target

    if os.path.isdir(MOSS_DST):
        print(f"[vendor] moss-tts-nano already exists at {MOSS_DST}, skipping")
        return

    print(f"[vendor] Copying moss-tts-nano from {src}")
    ignore = shutil.ignore_patterns(
        "models", "__pycache__", "*.egg-info", "generated_audio",
        ".cache", ".git", "*.onnx", "*.data", "*.wav",
    )
    shutil.copytree(src, MOSS_DST, ignore=ignore, dirs_exist_ok=True)
    print(f"[vendor] moss-tts-nano copied to {MOSS_DST}")


def vendor_audio8():
    """Copy Audio8_TTS runtime directories to oddtts/vendor/Audio8_TTS/."""
    src = AUDIO8_SRC
    if not os.path.isdir(src):
        target = AUDIO8_SRC
        print(f"[vendor] Cloning Audio8_TTS to {target} ...")
        subprocess.check_call(
            ["git", "clone", "--depth", "1",
             "https://github.com/Audio8-AI/Audio8_TTS.git", target],
        )

    os.makedirs(AUDIO8_DST, exist_ok=True)
    for subdir in AUDIO8_SUBDIRS:
        src_sub = os.path.join(src, subdir)
        dst_sub = os.path.join(AUDIO8_DST, subdir)
        if not os.path.isdir(src_sub):
            print(f"[vendor] WARNING: {src_sub} not found, skipping")
            continue
        if os.path.isdir(dst_sub):
            print(f"[vendor] Audio8_TTS/{subdir} already exists, skipping")
            continue
        print(f"[vendor] Copying Audio8_TTS/{subdir}")
        shutil.copytree(src_sub, dst_sub, dirs_exist_ok=True)
    print(f"[vendor] Audio8_TTS copied to {AUDIO8_DST}")


def clean():
    """Remove oddtts/vendor/."""
    vendor_dir = os.path.join(ROOT, "oddtts", "vendor")
    if os.path.isdir(vendor_dir):
        shutil.rmtree(vendor_dir)
        print(f"[vendor] Removed {vendor_dir}")
    else:
        print(f"[vendor] Nothing to clean")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "clean":
        clean()
        return

    vendor_dir = os.path.join(ROOT, "oddtts", "vendor")
    os.makedirs(vendor_dir, exist_ok=True)
    vendor_moss_nano()
    vendor_audio8()
    print("[vendor] All vendor dependencies ready.")


if __name__ == "__main__":
    main()
