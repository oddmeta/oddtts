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

# ── LinaCodec ───────────────────────────────────────────────────────────
LINACODEC_SRC_CANDIDATES = [
    os.path.join(ROOT, "LinaCodec"),
]
LINACODEC_DST = os.path.join(ROOT, "oddtts", "vendor", "linacodec")
LINACODEC_REPO_URL = "https://github.com/ysharma3501/LinaCodec.git"

# ── LuxTTS ──────────────────────────────────────────────────────────────
LUXTTS_SRC_CANDIDATES = [
    os.path.join(ROOT, "LuxTTS"),
]
LUXTTS_DST = os.path.join(ROOT, "oddtts", "vendor", "luxtts")
LUXTTS_REPO_URL = "https://github.com/ysharma3501/LuxTTS.git"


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


def _find_luxtts_src() -> str | None:
    for c in LUXTTS_SRC_CANDIDATES:
        if os.path.isdir(c):
            return c
    return None


def _find_linacodec_src() -> str | None:
    for c in LINACODEC_SRC_CANDIDATES:
        if os.path.isdir(c):
            return c
    return None


def vendor_linacodec():
    """Copy LinaCodec package to oddtts/vendor/linacodec/."""
    src = _find_linacodec_src()
    if src is None:
        target = os.path.join(ROOT, "LinaCodec")
        print(f"[vendor] Cloning LinaCodec to {target} ...")
        try:
            subprocess.check_call(
                ["git", "clone", "--depth", "1", LINACODEC_REPO_URL, target],
            )
            src = target
        except Exception as e:
            print(f"[vendor] WARNING: LinaCodec clone failed: {e}")
            print(f"[vendor] Skipping LinaCodec vendor. Please clone manually:")
            print(f"  git clone --depth 1 {LINACODEC_REPO_URL} {target}")
            return

    # 查找包目录：优先 src/linacodec（src-layout），其次 linacodec（flat-layout）
    pkg_src = None
    for rel in ["src/linacodec", "linacodec"]:
        candidate = os.path.join(src, *rel.split("/"))
        if os.path.isdir(candidate):
            pkg_src = candidate
            break

    if pkg_src is None:
        print(f"[vendor] WARNING: Cannot find linacodec package inside {src}")
        return

    if os.path.isdir(LINACODEC_DST):
        print(f"[vendor] linacodec already exists at {LINACODEC_DST}, skipping")
        return

    print(f"[vendor] Copying linacodec from {pkg_src}")
    shutil.copytree(pkg_src, LINACODEC_DST, dirs_exist_ok=True)
    print(f"[vendor] linacodec copied to {LINACODEC_DST}")


def vendor_luxtts():
    """Copy LuxTTS source to oddtts/vendor/luxtts/."""
    src = _find_luxtts_src()
    if src is None:
        target = os.path.join(ROOT, "LuxTTS")
        print(f"[vendor] Cloning LuxTTS to {target} ...")
        try:
            subprocess.check_call(
                ["git", "clone", "--depth", "1", LUXTTS_REPO_URL, target],
            )
            src = target
        except Exception as e:
            print(f"[vendor] WARNING: LuxTTS clone failed: {e}")
            print(f"[vendor] Skipping LuxTTS vendor. Please clone manually:")
            print(f"  git clone --depth 1 {LUXTTS_REPO_URL} {target}")
            return

    if os.path.isdir(LUXTTS_DST):
        print(f"[vendor] luxtts already exists at {LUXTTS_DST}, skipping")
        return

    print(f"[vendor] Copying luxtts from {src}")
    ignore = shutil.ignore_patterns(
        "__pycache__", "*.egg-info", "generated_audio",
        ".cache", ".git", "*.onnx", "*.wav", "*.mp3",
    )
    shutil.copytree(src, LUXTTS_DST, ignore=ignore, dirs_exist_ok=True)
    # 仅删除根目录的 models/（预训练权重），保留代码子目录如 zipvoice/models/
    root_models = os.path.join(LUXTTS_DST, "models")
    if os.path.isdir(root_models):
        shutil.rmtree(root_models)
        print(f"[vendor] Removed root models/ from {LUXTTS_DST}")
    print(f"[vendor] luxtts copied to {LUXTTS_DST}")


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
    vendor_linacodec()
    vendor_luxtts()
    print("[vendor] All vendor dependencies ready.")


if __name__ == "__main__":
    main()
