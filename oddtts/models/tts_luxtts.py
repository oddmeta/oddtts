"""LuxTTS engine — zero-shot voice cloning based on ZipVoice.

Requires: LuxTTS source code (git clone https://github.com/ysharma3501/LuxTTS.git)
Models are automatically downloaded from HuggingFace / ModelScope on first use.
- Zero-shot voice cloning only (no built-in fixed voices)
- Supports Chinese, English
- Sample rate: 48000 Hz
"""

import os
import re
import sys
import time
import tempfile
import threading
import importlib.util
import subprocess
from typing import Any

import numpy as np

from oddtts.models.base_tts_driver import BaseTTS
from oddtts.utils.model_utils import resolve_model_dir, download_model, get_project_root
from oddtts.oddtts_params import ODDTTS_TYPE, TTSParams, convert_audio_format, convert_ndarray_to_format
from oddtts.utils.audio_utils import clamp_speed
from oddtts.oddtts_config import oddtts_cfg
from oddtts.oddtts_log import setup_logger
from oddtts.voice_clone import get_voice_clone_manager

logger = setup_logger(__name__)

ENGINE_NAME = "luxtts"
SAMPLE_RATE = 48000
MODEL_REPO_ID = "YatharthS/LuxTTS"
MODEL_REPO_ID_MS = "hf/YatharthS-LuxTTS"
LUXTTS_REPO_URL = "https://github.com/ysharma3501/LuxTTS.git"

# https://www.modelscope.cn/models/hf/YatharthS-LuxTTS

# LuxTTS/requirements.txt 中的依赖 -> 导入时使用的模块名
# 用于在安装前判断依赖是否已齐全，避免每次启动都执行 pip（git+ 依赖会强制访问 GitHub）
REQUIRED_DEP_MODULES = (
    "torch",
    "torchaudio",
    "numpy",
    "lhotse",
    "huggingface_hub",
    "safetensors",
    "tensorboard",
    "vocos",
    "pydub",
    "onnxruntime",
    "linacodec",
    "librosa",
    "transformers",
    "cn2an",
    "inflect",
    "jieba",
    "piper_phonemize",
    "pypinyin",
    "jsonargparse",
    "tqdm",
)


def _find_linacodec_source() -> str | None:
    """查找本地 LinaCodec 源码目录（可 pip install 的项目根目录）。"""
    candidates: list[str] = []
    try:
        import oddtts as _pkg

        pkg_dir = os.path.dirname(os.path.abspath(_pkg.__file__))
        candidates.append(os.path.join(pkg_dir, "vendor", "linacodec"))
    except Exception:
        pass
    candidates.append(os.path.join(get_project_root(), "LinaCodec"))

    for c in candidates:
        if os.path.isfile(os.path.join(c, "pyproject.toml")) or os.path.isfile(
            os.path.join(c, "setup.py")
        ):
            return c
    return None


def _missing_luxtts_deps() -> list[str]:
    """返回 requirements.txt 中尚未安装的依赖模块名列表。"""
    missing: list[str] = []
    for mod in REQUIRED_DEP_MODULES:
        try:
            if importlib.util.find_spec(mod) is None:
                missing.append(mod)
        except (ImportError, ValueError):
            # 父包缺失或模块名异常，同样视为缺失
            missing.append(mod)
    return missing


def _sanitize_requirements(req_file: str) -> str:
    """生成可离线安装的 requirements 副本（无改动时返回原文件路径）。

    requirements.txt 中的 git+ 依赖会强制 clone GitHub，即使本地已安装也无法避免；
    linacodec 已安装时直接丢弃该行，本地存在 LinaCodec 源码时改为本地路径安装。
    """
    with open(req_file, "r", encoding="utf-8") as f:
        lines = f.readlines()

    out: list[str] = []
    modified = False
    for line in lines:
        spec = line.strip()
        if spec.startswith("git+") and "linacodec" in spec.lower():
            if importlib.util.find_spec("linacodec") is not None:
                logger.info("[LuxTTS] linacodec 已安装，跳过 GitHub 依赖: %s", spec)
                modified = True
                continue
            local_src = _find_linacodec_source()
            if local_src:
                logger.info("[LuxTTS] 改用本地 LinaCodec 源码安装: %s", local_src)
                out.append(f"{local_src}\n")
                modified = True
                continue
        out.append(line)

    if not modified:
        return req_file

    fd, tmp_path = tempfile.mkstemp(prefix="luxtts_req_", suffix=".txt")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.writelines(out)
    return tmp_path


def _get_luxtts_model_dir() -> str:
    """动态获取模型目录（支持运行时修改 model_base_dir）。"""
    return resolve_model_dir(ODDTTS_TYPE.ODDTTS_LUXTTS.model_key)


def _find_luxtts_source() -> str | None:
    """查找 LuxTTS 源码目录，用于添加到 sys.path。"""
    # 1. vendor 目录（pip 安装后）
    try:
        import oddtts as _pkg

        pkg_dir = os.path.dirname(os.path.abspath(_pkg.__file__))
    except Exception:
        pkg_dir = None

    if pkg_dir:
        vendor = os.path.join(pkg_dir, "vendor", "luxtts")
        if os.path.isdir(vendor):
            return vendor

        # 2. 项目根目录（源码运行）
        root = os.path.dirname(pkg_dir) if pkg_dir else None
        if root:
            root_lux = os.path.join(root, "LuxTTS")
            if os.path.isdir(root_lux):
                return root_lux

    # 3. 环境变量
    env_dir = os.environ.get("LUXTTS_DIR", "")
    if env_dir and os.path.isdir(env_dir):
        return env_dir

    return None


def _auto_clone_luxtts() -> tuple[str, bool]:
    """自动 git clone LuxTTS 源码到项目根目录。

    Returns:
        (克隆后的源码目录路径, 是否新克隆的)

    Raises:
        RuntimeError: git 不可用或克隆失败。
    """
    target = os.path.join(get_project_root(), "LuxTTS")
    if os.path.isdir(target):
        logger.info("[LuxTTS] 源码目录已存在: %s", target)
        return target, False

    logger.info("[LuxTTS] 自动克隆源码到: %s", target)
    try:
        subprocess.check_call(
            ["git", "clone", "--depth", "1", LUXTTS_REPO_URL, target],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        logger.info("[LuxTTS] 源码克隆完成")
        return target, True
    except FileNotFoundError as e:
        raise RuntimeError(
            "[LuxTTS] 未找到 git 命令，无法自动克隆源码。\n"
            "请先安装 Git，或手动执行:\n"
            f"  git clone --depth 1 {LUXTTS_REPO_URL} {target}"
        ) from e
    except subprocess.CalledProcessError as e:
        raise RuntimeError(
            f"[LuxTTS] 源码克隆失败（网络或仓库问题）。\n"
            f"请手动执行:\n"
            f"  git clone --depth 1 {LUXTTS_REPO_URL} {target}"
        ) from e


def _auto_install_luxtts_deps(src_dir: str, *, force: bool = False) -> None:
    """自动安装 LuxTTS 的依赖（读取 requirements.txt）。

    默认先检查依赖是否已齐全，齐全时直接跳过，避免每次启动都执行 pip：
    requirements.txt 中的 git+ 依赖（LinaCodec）即使本地已安装也会被强制 clone。
    """
    req_file = os.path.join(src_dir, "requirements.txt")
    if not os.path.isfile(req_file):
        logger.warning("[LuxTTS] 未找到 requirements.txt，跳过依赖安装")
        return

    if not force:
        missing = _missing_luxtts_deps()
        if not missing:
            logger.info("[LuxTTS] 依赖已齐全，跳过 requirements.txt 安装")
            return
        logger.info("[LuxTTS] 检测到缺失依赖: %s", ", ".join(missing))

    install_target = _sanitize_requirements(req_file)
    tmp_req_file = install_target if install_target != req_file else None

    logger.info("[LuxTTS] 正在安装依赖: %s", req_file)
    try:
        # 捕获 pip 输出并写入日志，方便排查安装问题
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "-r", install_target],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            for line in proc.stdout.strip().splitlines():
                logger.info("[pip] %s", line)
        if proc.returncode != 0:
            if proc.stderr:
                for line in proc.stderr.strip().splitlines():
                    logger.error("[pip] %s", line)
            raise subprocess.CalledProcessError(
                proc.returncode, proc.args, output=proc.stdout, stderr=proc.stderr
            )
        logger.info("[LuxTTS] 依赖安装完成")
    except subprocess.CalledProcessError as e:
        logger.error("[LuxTTS] 依赖自动安装失败: %s", e)
        raise RuntimeError(
            f"[LuxTTS] 依赖自动安装失败: {e}\n"
            f"请手动执行: {sys.executable} -m pip install -r {req_file}"
        ) from e
    finally:
        if tmp_req_file:
            try:
                os.remove(tmp_req_file)
            except OSError:
                pass


def _ensure_single_dep(package_spec: str, import_name: str = "") -> bool:
    """确保单个依赖包已安装，未安装则尝试自动安装。

    Args:
        package_spec: pip 安装规格，如 "linacodec" 或 "git+https://..."
        import_name: 导入时使用的模块名，默认与 package_spec 相同

    Returns:
        是否成功确保安装
    """
    check = import_name or package_spec.split("=")[0].split("[")[0]
    if importlib.util.find_spec(check) is not None:
        return True

    logger.info("[LuxTTS] 尝试安装缺失依赖: %s", package_spec)
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", package_spec],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            for line in proc.stdout.strip().splitlines():
                logger.info("[pip] %s", line)
        if proc.returncode != 0:
            if proc.stderr:
                for line in proc.stderr.strip().splitlines():
                    logger.error("[pip] %s", line)
            raise subprocess.CalledProcessError(
                proc.returncode, proc.args, output=proc.stdout, stderr=proc.stderr
            )
        logger.info("[LuxTTS] %s 安装完成", package_spec)
        return True
    except subprocess.CalledProcessError as e:
        logger.error("[LuxTTS] %s 安装失败: %s", package_spec, e)
        return False


class LuxTTSAPI(BaseTTS):
    """LuxTTS engine API — zero-shot voice cloning."""

    def __init__(self) -> None:
        self.lux_tts: Any = None
        self.model_dir = _get_luxtts_model_dir()
        # 缓存参考音频编码结果: {audio_path: encoded_prompt}
        self._prompt_cache: dict[str, Any] = {}
        # 服务端开启 threaded=True 后可能并发首次请求，初始化需要串行
        self._init_lock = threading.Lock()
        # ONNX 时长修正补丁失效标记（失效等于每段重新丢约 1.15s 音频，必须可见）
        self._duration_patch_broken = False
        self._duration_patch_warned = False

    def health_warnings(self) -> list[str]:
        if self._duration_patch_broken:
            return [
                "LuxTTS: ONNX 时长修正补丁失效，合成结果每段可能少约 1.15 秒音频"
            ]
        return []

    def _ensure_linacodec_path(self) -> None:
        """如果 linacodec 已作为 vendor 打包，将其父目录加入 sys.path。"""
        if importlib.util.find_spec("linacodec") is not None:
            return
        try:
            import oddtts as _pkg

            pkg_dir = os.path.dirname(os.path.abspath(_pkg.__file__))
        except Exception:
            return
        vendor_parent = os.path.join(pkg_dir, "vendor")
        if (
            os.path.isdir(os.path.join(vendor_parent, "linacodec"))
            and vendor_parent not in sys.path
        ):
            sys.path.insert(0, vendor_parent)
            logger.info("[LuxTTS] 添加 vendor 路径以加载 linacodec: %s", vendor_parent)

    def _ensure_source(self) -> str:
        """确保 zipvoice.luxvoice 可导入。

        自动查找顺序：
        0. 检查 linacodec vendor 路径（离线打包场景）
        1. 已安装的 Python 包（sys.path 中已有）
        2. vendor / 项目根目录 / 环境变量指定的目录
        3. 自动 git clone 到项目根目录
        4. 自动安装依赖（requirements.txt）
        5. 兜底检查关键运行时依赖（linacodec 等）
        """
        # 0. 离线场景：linacodec 可能作为 vendor 被打包进 whl
        self._ensure_linacodec_path()

        if importlib.util.find_spec("zipvoice") is not None:
            self._ensure_runtime_deps()
            return "available"

        # 1. 尝试从已知位置查找
        src = _find_luxtts_source()
        if src and src not in sys.path:
            sys.path.insert(0, src)
            logger.info("[LuxTTS] 添加源码路径: %s", src)

        newly_cloned = False
        # 2. 如果还找不到，自动 git clone
        if importlib.util.find_spec("zipvoice") is None:
            try:
                src, newly_cloned = _auto_clone_luxtts()
                if src not in sys.path:
                    sys.path.insert(0, src)
                    logger.info("[LuxTTS] 添加自动克隆的源码路径: %s", src)
            except RuntimeError:
                # 自动克隆失败，继续检查是否已有其他路径可用
                pass

        # 3. 仅在 zipvoice 不可导入 / 刚刚克隆 / 有依赖缺失时才安装依赖
        #    （依赖齐全时 _auto_install_luxtts_deps 会直接跳过，不产生网络访问）
        if src and (
            importlib.util.find_spec("zipvoice") is None
            or newly_cloned
            or _missing_luxtts_deps()
        ):
            try:
                _auto_install_luxtts_deps(src)
            except RuntimeError as e:
                if newly_cloned or importlib.util.find_spec("zipvoice") is None:
                    raise
                logger.warning("[LuxTTS] 依赖安装未完成，继续尝试加载: %s", e)

        # 4. 最终检查 zipvoice 是否可用
        if importlib.util.find_spec("zipvoice") is None:
            raise RuntimeError(
                "[LuxTTS] 找不到 zipvoice 模块。请执行以下命令安装 LuxTTS:\n"
                f"  git clone --depth 1 {LUXTTS_REPO_URL}\n"
                "  cd LuxTTS && pip install -r requirements.txt\n"
                "或将 LuxTTS 目录路径加入环境变量 LUXTTS_DIR。"
            )

        # 5. 兜底检查关键运行时依赖（如 linacodec）
        self._ensure_runtime_deps()
        return src or "available"

    def _ensure_runtime_deps(self) -> None:
        """确保 LuxTTS 的运行时依赖（如 linacodec、jsonargparse）已安装。

        部分依赖（如 git+https 格式的包）可能在 requirements.txt 安装时失败，
        此处做兜底检查和单包安装。
        """
        # linacodec 是 LuxTTS 的声码器依赖，可能来自 vendor 或 pip
        if importlib.util.find_spec("linacodec") is None:
            # 优先使用本地源码（离线可用），否则才回退 GitHub
            dep_spec = (
                _find_linacodec_source()
                or "git+https://github.com/ysharma3501/LinaCodec.git"
            )
            ok = _ensure_single_dep(dep_spec, import_name="linacodec")
            if not ok:
                raise RuntimeError(
                    "[LuxTTS] 缺少 linacodec 依赖。请手动执行:\n"
                    "  pip install git+https://github.com/ysharma3501/LinaCodec.git"
                )

        # LinaCodec 的额外依赖，LuxTTS requirements.txt 中未列出
        for pkg in ("jsonargparse", "tqdm"):
            if importlib.util.find_spec(pkg) is None:
                ok = _ensure_single_dep(pkg)
                if not ok:
                    raise RuntimeError(
                        f"[LuxTTS] 缺少 {pkg} 依赖。请手动执行: pip install {pkg}"
                    )

        # LuxTTS 核心音频处理依赖
        if importlib.util.find_spec("librosa") is None:
            ok = _ensure_single_dep("librosa")
            if not ok:
                raise RuntimeError(
                    "[LuxTTS] 缺少 librosa 依赖。请手动执行: pip install librosa"
                )

        # LuxTTS 推理链关键依赖（requirements.txt 安装失败时的兜底）
        for pkg in ("lhotse", "pydub", "safetensors", "jieba", "pypinyin", "cn2an", "inflect"):
            if importlib.util.find_spec(pkg) is None:
                ok = _ensure_single_dep(pkg)
                if not ok:
                    raise RuntimeError(
                        f"[LuxTTS] 缺少 {pkg} 依赖。请手动执行: pip install {pkg}"
                    )

    # LuxTTS 模型必需的关键文件（用于判断本地模型是否完整）
    REQUIRED_MODEL_FILES = [
        "tokens.txt",
        "text_encoder.onnx",
        "fm_decoder.onnx",
        "config.json",
    ]

    def is_model_complete(self) -> bool:
        """检查 LuxTTS 模型是否完整下载（含 whisper 模型）。

        缺失任意一个文件即返回 False。
        whisper 模型检查 model.safetensors 或 pytorch_model.bin。
        """
        if not os.path.isdir(self.model_dir):
            return False

        # 1. 检查主模型文件
        for f in self.REQUIRED_MODEL_FILES:
            if not os.path.isfile(os.path.join(self.model_dir, f)):
                return False

        # 2. 检查 whisper-tiny（必须）—— 只看权重文件
        whisper_tiny_dir = os.path.join(self.model_dir, "whisper", "whisper-tiny")
        whisper_tiny_ok = (
            os.path.isfile(os.path.join(whisper_tiny_dir, "model.safetensors"))
            or os.path.isfile(os.path.join(whisper_tiny_dir, "pytorch_model.bin"))
        )
        if not whisper_tiny_ok:
            return False

        # 3. 检查 whisper-base（如果有独立目录则检查，否则允许回退到 tiny）
        whisper_base_dir = os.path.join(self.model_dir, "whisper", "whisper-base")
        if os.path.isdir(whisper_base_dir):
            whisper_base_ok = (
                os.path.isfile(os.path.join(whisper_base_dir, "model.safetensors"))
                or os.path.isfile(os.path.join(whisper_base_dir, "pytorch_model.bin"))
            )
            if not whisper_base_ok:
                return False

        return True

    def get_model_dir(self) -> str:
        """返回模型目录。"""
        return self.model_dir

    def _ensure_model(self) -> str:
        """确保模型已下载到本地，返回模型路径（或空字符串表示远程加载）。"""
        # 检查本地是否已有完整的模型文件
        if os.path.isdir(self.model_dir):
            missing = [
                f for f in self.REQUIRED_MODEL_FILES
                if not os.path.isfile(os.path.join(self.model_dir, f))
            ]
            if not missing:
                logger.info("[LuxTTS] 本地模型已存在: %s", self.model_dir)
                return self.model_dir
            logger.info(
                "[LuxTTS] 本地模型目录存在但缺少文件 %s，将重新下载",
                missing,
            )

        # LuxTTS 模型仅在 HuggingFace 上托管，直接指定 huggingface 源
        logger.info("[LuxTTS] 下载模型到: %s", self.model_dir)
        try:
            download_model(
                repo_id=MODEL_REPO_ID,
                local_dir=self.model_dir,
                source="huggingface",
            )
            return self.model_dir
        except Exception as e:
            logger.warning("[LuxTTS] 模型下载失败: %s", e)
            logger.warning(
                "[LuxTTS] 将回退到 HuggingFace 远程加载。"
                "如需离线使用，请手动下载模型到: %s",
                self.model_dir,
            )
            return ""

    def _patch_luxtts_cpu_bug(self) -> None:
        """修复 LuxTTS 源码中的硬编码路径问题。

        1. load_models_cpu 中 model_path 硬编码为 'YatharthS/LuxTTS'
        2. load_models_cpu/gpu 中 whisper 模型硬编码为 openai/whisper-*
        此处通过修改源文件修复（支持重复 patch 以更新路径）。
        """
        try:
            import zipvoice.modeling_utils as mu

            src_file = mu.__file__
            with open(src_file, "r", encoding="utf-8") as f:
                content = f.read()

            patched = False

            # --- Patch 1: model_path 硬编码 ---
            if "    if model_path is None:\n        model_path = snapshot_download('YatharthS/LuxTTS')" not in content:
                old = "\n    model_path = snapshot_download('YatharthS/LuxTTS')\n"
                new = "\n    if model_path is None:\n        model_path = snapshot_download('YatharthS/LuxTTS')\n"
                if old in content:
                    content = content.replace(old, new)
                    patched = True
                    logger.info("[LuxTTS] 已修复 load_models_cpu 的 model_path 硬编码问题")

            # --- Patch 2: whisper 模型硬编码 ---
            # 分别处理 whisper-base 和 whisper-tiny
            whisper_configs = [
                ("openai/whisper-base", getattr(self, "_whisper_base_path", None)),
                ("openai/whisper-tiny", getattr(self, "_whisper_tiny_path", None)),
            ]

            for original_repo, local_path in whisper_configs:
                if not local_path:
                    continue

                local_path = local_path.replace("\\", "/")
                original_str = f'model="{original_repo}"'
                target_str = f'model="{local_path}"'

                # 如果已经是目标路径，跳过
                if target_str in content:
                    continue

                # 直接替换原始值
                if original_str in content:
                    content = content.replace(original_str, target_str)
                    patched = True
                    logger.info("[LuxTTS] 已 patch %s 为本地路径: %s", original_repo, local_path)
                else:
                    # 可能之前被 patch 成其他路径，尝试查找更新
                    repo_name = original_repo.split("/")[-1]
                    pattern = rf'model="([^"]*{re.escape(repo_name)}[^"]*)"'
                    for m in re.finditer(pattern, content):
                        old_str = m.group(0)
                        if old_str != target_str:
                            content = content.replace(old_str, target_str)
                            patched = True
                            logger.info("[LuxTTS] 已更新 %s 的 patch 路径为: %s", original_repo, local_path)

            if patched:
                with open(src_file, "w", encoding="utf-8") as f:
                    f.write(content)
        except Exception as e:
            logger.warning("[LuxTTS] 修复 load_models_cpu 失败: %s", e)

    def _patch_luxtts_onnx_duration_bug(self) -> None:
        """修正 LuxTTS ONNX text_encoder 的时长公式缺陷（每句固定丢音）。

        导出的 text_encoder（bin/onnx_export.py）把参考段也纳入了 speed 缩放：
            total = ceil(P / Pn * (Pn + Tn) / speed)
        而上游 PyTorch 路径（models/zipvoice.py）只对文本段变速：
            total = P + ceil(P / Pn * Tn / speed)

        由于 sample() 之后会按未缩放的 P 帧切掉参考段，ONNX 路径每次请求都会固定
        少 P * (1 - 1/speed) 帧。generate_cpu 把 speed 乘了 1.3，参考音频又在
        process_audio 中被截断到 5s，因此每句固定吞掉约 1.15s 音频：文本越短丢字
        越明显，分段请求时每段各丢一次。

        这里对 text_condition 沿帧轴做均匀重采样，把总帧数修正为 PyTorch 公式的值
        （token 在 ONNX 里也是均匀分配帧，所以重采样等价于重新分配），使 ONNX 路径
        与 enable_gpu=True 时的行为一致。
        """
        try:
            import math

            import torch.nn.functional as F
            import zipvoice.onnx_modeling as om

            orig = om.OnnxModel.run_text_encoder
            if getattr(orig, "_oddtts_duration_fixed", False):
                return

            api_self = self

            def _scalar(value: Any) -> float:
                try:
                    return float(value.item())
                except Exception:
                    return float(value)

            def run_text_encoder(onnx_model, tokens, prompt_tokens, prompt_features_len, speed):
                text_condition = orig(onnx_model, tokens, prompt_tokens, prompt_features_len, speed)
                try:
                    prompt_frames = int(_scalar(prompt_features_len))
                    prompt_tokens_len = int(prompt_tokens.shape[1])
                    text_tokens_len = int(tokens.shape[1])
                    speed_value = _scalar(speed)
                    if prompt_frames > 0 and prompt_tokens_len > 0 and speed_value > 0:
                        expected = prompt_frames + max(
                            1,
                            math.ceil(
                                prompt_frames / prompt_tokens_len * text_tokens_len / speed_value
                            ),
                        )
                        current = int(text_condition.shape[1])
                        if expected != current:
                            dtype = text_condition.dtype
                            text_condition = (
                                F.interpolate(
                                    # transpose 后是非连续张量，显式 contiguous 避免
                                    # 依赖 ATen 对非连续输入的支持而偶发报错
                                    text_condition.transpose(1, 2).contiguous().float(),
                                    size=expected,
                                    mode="nearest",
                                )
                                .transpose(1, 2)
                                .to(dtype)
                            )
                            logger.info(
                                "[LuxTTS] 修正时长帧数: ONNX=%d -> 期望=%d (参考 %d 帧, speed=%.2f)",
                                current,
                                expected,
                                prompt_frames,
                                speed_value,
                            )
                except Exception as e:
                    # 退回未修复的 ONNX 输出等于重新丢音（且 sample() 里的负 pad
                    # 会静默裁剪参考段），必须升级为一次性的 error 并对外可见
                    if not api_self._duration_patch_warned:
                        api_self._duration_patch_warned = True
                        api_self._duration_patch_broken = True
                        logger.error(
                            "[LuxTTS] ONNX 时长修正失败，已退回未修复输出（会重新丢音）: %s", e
                        )
                    else:
                        logger.debug("[LuxTTS] ONNX 时长修正失败: %s", e)
                return text_condition

            run_text_encoder._oddtts_duration_fixed = True
            om.OnnxModel.run_text_encoder = run_text_encoder
            self._duration_patch_broken = False
            logger.info("[LuxTTS] 已安装 ONNX 时长修正补丁")
        except Exception as e:
            self._duration_patch_broken = True
            logger.error("[LuxTTS] 安装 ONNX 时长修正补丁失败（每段会丢音）: %s", e)

    def _ensure_onnx_duration_patch(self) -> None:
        """确保时长补丁仍装在当前的 OnnxModel 类上。

        importlib.reload 会用新的类对象替换模块里的 OnnxModel，若之后有实例再次
        初始化，旧实例的 run_text_encoder 可能落到未打补丁的类上，补丁静默丢失。
        """
        try:
            import zipvoice.onnx_modeling as om

            if not getattr(om.OnnxModel.run_text_encoder, "_oddtts_duration_fixed", False):
                self._patch_luxtts_onnx_duration_bug()
        except Exception as e:
            logger.debug("[LuxTTS] 校验 ONNX 时长补丁失败: %s", e)

    def _has_onnxruntime_gpu(self) -> bool:
        """检查是否安装了 onnxruntime-gpu 且 GPU provider 可用"""
        spec = importlib.util.find_spec("onnxruntime")
        if spec is None:
            return False
        try:
            import onnxruntime as ort
            providers = ort.get_available_providers()
            return any(p in providers for p in ("CUDAExecutionProvider", "DmlExecutionProvider"))
        except Exception:
            return False

    def _has_torch_gpu(self) -> bool:
        """检查 PyTorch 是否能使用 GPU"""
        try:
            import torch
            return torch.cuda.is_available()
        except Exception:
            return False

    @staticmethod
    def _is_whisper_dir_complete(local_dir: str | None) -> bool:
        """检查本地 whisper 目录是否已包含配置与权重文件。"""
        if not local_dir or not os.path.isdir(local_dir):
            return False
        has_weights = any(
            os.path.isfile(os.path.join(local_dir, f))
            for f in ("model.safetensors", "pytorch_model.bin")
        )
        return has_weights and os.path.isfile(os.path.join(local_dir, "config.json"))

    def _download_whisper_to_local(self, repo_id: str, tag: str, local_dir: str | None = None) -> str | None:
        """下载 whisper 模型，优先 ModelScope 镜像，回退 HuggingFace，返回本地路径"""
        # 本地已有完整模型时直接复用，避免每次启动都联网
        if self._is_whisper_dir_complete(local_dir):
            logger.info("[LuxTTS] %s 本地模型已存在，跳过下载: %s", tag, local_dir)
            return local_dir

        # ModelScope 镜像映射：openai/whisper-* -> openai-mirror/whisper-*
        ms_repo_id = repo_id.replace("openai/", "openai-mirror/")

        # 1. 优先尝试 ModelScope
        try:
            from modelscope import snapshot_download
            logger.info("[LuxTTS] 开始从 ModelScope 预缓存 %s (repo=%s)...", tag, ms_repo_id)
            model_path = snapshot_download(model_id=ms_repo_id, local_dir=local_dir)
            logger.info("[LuxTTS] %s 本地路径: %s", tag, model_path)

            # 验证模型可加载（Whisper 是 Seq2Seq 模型，不能用 pipeline 的默认 CTC 逻辑）
            from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor
            AutoModelForSpeechSeq2Seq.from_pretrained(model_path)
            AutoProcessor.from_pretrained(model_path)
            logger.info("[LuxTTS] %s 预缓存完成", tag)
            return model_path
        except Exception as e:
            logger.warning("[LuxTTS] ModelScope 预缓存 %s 失败: %s", tag, e)

        # 2. 回退 HuggingFace
        try:
            if not os.environ.get("HF_ENDPOINT"):
                os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

            from huggingface_hub import snapshot_download
            logger.info("[LuxTTS] 回退到 HuggingFace 预缓存 %s (repo=%s)...", tag, repo_id)
            model_path = snapshot_download(repo_id=repo_id, local_dir=local_dir)
            logger.info("[LuxTTS] %s 本地路径: %s", tag, model_path)

            from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor
            AutoModelForSpeechSeq2Seq.from_pretrained(model_path)
            AutoProcessor.from_pretrained(model_path)
            logger.info("[LuxTTS] %s 预缓存完成", tag)
            return model_path
        except Exception as e:
            logger.warning("[LuxTTS] HuggingFace 预缓存 %s 也失败: %s", tag, e)
            return None

    def _init_engine(self) -> None:
        """初始化 LuxTTS 引擎（lazy import + 模型加载），并发调用时只初始化一次。"""
        if self.lux_tts is not None:
            return
        with self._init_lock:
            if self.lux_tts is None:
                self._do_init_engine()

    def _do_init_engine(self) -> None:
        """真正的引擎初始化逻辑（调用方需持有 _init_lock）。"""
        self._ensure_source()
        self._ensure_runtime_deps()

        # 国内网络环境下自动设置 HuggingFace 镜像，避免 whisper-tiny 等模型下载超时
        if not os.environ.get("HF_ENDPOINT"):
            os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
            logger.info("[LuxTTS] 已设置 HuggingFace 镜像: %s", os.environ["HF_ENDPOINT"])

        # whisper 本地路径必须先确定：否则下面的源码 patch 会跳过，
        # LuxTTS 会使用 openai/whisper-* 远程仓库（本地已有也会联网）
        if not getattr(self, "_whisper_tiny_path", None):
            self._ensure_whisper_model()

        # 修复 LuxTTS 源码中的已知 bug（必须在导入模块前 patch 磁盘文件）
        self._patch_luxtts_cpu_bug()

        import importlib

        # 如果模块已被缓存，重新加载使 patch 生效
        if "zipvoice.onnx_modeling" in sys.modules:
            importlib.reload(sys.modules["zipvoice.onnx_modeling"])
        if "zipvoice.modeling_utils" in sys.modules:
            importlib.reload(sys.modules["zipvoice.modeling_utils"])

        # ONNX 时长修正必须在 reload 之后安装，否则会被 reload 重置
        self._patch_luxtts_onnx_duration_bug()

        from zipvoice.luxvoice import LuxTTS

        model_path = self._ensure_model()

        # 设备选择
        device = "cuda" if oddtts_cfg.get("enable_gpu", False) else "cpu"
        num_threads = oddtts_cfg.get("concurrent_thread", 4)

        kwargs: dict[str, Any] = {}
        if device == "cpu":
            kwargs["threads"] = num_threads

        try:
            if model_path:
                logger.info("[LuxTTS] 使用本地模型: %s", model_path)
                self.lux_tts = LuxTTS(model_path, device=device, **kwargs)
            else:
                logger.info("[LuxTTS] 使用 HuggingFace 远程模型: %s", MODEL_REPO_ID)
                self.lux_tts = LuxTTS(MODEL_REPO_ID, device=device, **kwargs)
        except Exception as e:
            raise RuntimeError(f"[LuxTTS] 引擎初始化失败: {e}") from e

        # 若期间又有人 reload 过模块，这里补一次，避免补丁落在旧类上
        self._ensure_onnx_duration_patch()

        logger.info("[LuxTTS] 引擎初始化完成 (device=%s)", device)

    def _ensure_whisper_model(self) -> None:
        """预下载 whisper 模型到本地缓存（语音克隆依赖）。

        策略（与 LuxTTS 源码逻辑一致）：
        - 有 onnxruntime-gpu 且 有 GPU → 下载 whisper-base（GPU 模式）
        - 否则 → 下载 whisper-tiny（CPU 模式）

        LuxTTS 源码中 load_models_gpu 使用 whisper-base，
        load_models_cpu 使用 whisper-tiny，此处分别提供本地路径。
        """
        try:
            import transformers
        except ImportError:
            logger.warning("[LuxTTS] transformers 未安装，跳过 whisper 预下载")
            return

        has_ort_gpu = self._has_onnxruntime_gpu()
        has_gpu = self._has_torch_gpu()
        logger.info("[LuxTTS] 设备检测: onnxruntime_gpu=%s, torch_gpu=%s", has_ort_gpu, has_gpu)

        whisper_dir = os.path.join(self.model_dir, "whisper")
        if has_ort_gpu and has_gpu:
            # GPU 环境：优先下载 whisper-base
            base_dir = os.path.join(whisper_dir, "whisper-base")
            base_path = self._download_whisper_to_local("openai/whisper-base", "whisper-base", base_dir)
            self._whisper_base_path = base_path
            # 同时尝试下载 whisper-tiny（CPU 回退需要）
            tiny_dir = os.path.join(whisper_dir, "whisper-tiny")
            tiny_path = self._download_whisper_to_local("openai/whisper-tiny", "whisper-tiny", tiny_dir)
            self._whisper_tiny_path = tiny_path or base_path
            self._whisper_model_path = base_path or tiny_path
        else:
            # CPU 环境：下载 whisper-tiny
            tiny_dir = os.path.join(whisper_dir, "whisper-tiny")
            tiny_path = self._download_whisper_to_local("openai/whisper-tiny", "whisper-tiny", tiny_dir)
            self._whisper_tiny_path = tiny_path
            # whisper-base 回退到 tiny（避免 load_models_gpu 被调用时出错）
            self._whisper_base_path = tiny_path
            self._whisper_model_path = tiny_path

    async def preload(self) -> None:
        """预加载模型（触发自动下载并初始化引擎）。"""
        logger.info("[预加载] 开始预加载 LuxTTS 模型...")
        import asyncio

        loop = asyncio.get_event_loop()

        # 先确保源码可用：仅在源码缺失时克隆、仅在依赖缺失时 pip 安装，
        # 避免每次启动都访问 GitHub（requirements.txt 含 git+ 依赖）
        await loop.run_in_executor(None, self._ensure_source)

        # 先预下载 whisper-tiny（语音克隆依赖），再初始化引擎
        await loop.run_in_executor(None, self._ensure_whisper_model)
        await loop.run_in_executor(None, self._init_engine)
        logger.info("[预加载] LuxTTS 模型预加载完成")

    async def get_voices(self) -> list[dict[str, str]]:
        """返回可用的克隆音色列表（LuxTTS 无内置固定音色）。"""
        cloned = get_voice_clone_manager().list_voices(ENGINE_NAME)
        return cloned

    def _resolve_ref_audio(self, tts_params: TTSParams) -> str:
        """解析参考音频路径。

        优先级:
            1. TTSParams.prompt_audio_path（即时上传 / API 指定）
            2. VoiceCloneManager 中已保存的克隆音色
        """
        # 1. 即时上传模式
        prompt_path = getattr(tts_params, "prompt_audio_path", None)
        if prompt_path and os.path.exists(prompt_path):
            return prompt_path

        # 2. 克隆库查找
        requested = tts_params.voice
        manager = get_voice_clone_manager()
        prompt_path = manager.get_audio_path(ENGINE_NAME, requested)
        if prompt_path and os.path.exists(prompt_path):
            logger.info("[LuxTTS] 使用克隆音色: %s, 参考音频: %s", requested, prompt_path)
            return prompt_path

        # 3. 未找到参考音频
        raise RuntimeError(
            "[LuxTTS] 未找到参考音频。LuxTTS 是零样本克隆引擎，必须提供参考音频才能合成。\n"
            "请通过以下方式之一提供:\n"
            "  1. 在音色克隆页面上传并保存参考音频\n"
            "  2. 通过 API 传入 prompt_audio_path 参数\n"
            "  3. 选择已保存的克隆音色作为 voice"
        )

    def _encode_prompt(self, audio_path: str) -> Any:
        """编码参考音频，带内存缓存。"""
        if audio_path in self._prompt_cache:
            logger.debug("[LuxTTS] 命中 prompt 缓存: %s", audio_path)
            return self._prompt_cache[audio_path]

        self._init_engine()

        logger.info("[LuxTTS] 编码参考音频: %s", audio_path)
        encoded = self.lux_tts.encode_prompt(audio_path, rms=0.01)
        self._prompt_cache[audio_path] = encoded
        return encoded

    def _synthesize(self, text: str, tts_params: TTSParams) -> np.ndarray:
        """内部合成方法，返回 numpy 音频数组。"""
        self._init_engine()
        # 补丁是安装在类对象上的全局状态，每次合成前低成本校验一次
        self._ensure_onnx_duration_patch()

        ref_audio = self._resolve_ref_audio(tts_params)
        encoded_prompt = self._encode_prompt(ref_audio)

        # 使用默认 4 步推理（速度与质量平衡）
        num_steps = 4

        speed = clamp_speed(tts_params.speed, 0.5, 2.0)

        logger.info("[LuxTTS] 开始合成: text=%s..., ref=%s, speed=%.2f", text[:50], ref_audio, speed)
        start_time = time.time()

        final_wav = self.lux_tts.generate_speech(
            text,
            encoded_prompt,
            num_steps=num_steps,
            speed=speed,
        )

        elapsed = time.time() - start_time

        # 转换为 numpy float32 数组
        if hasattr(final_wav, "numpy"):
            audio_np = final_wav.numpy().squeeze()
        elif hasattr(final_wav, "detach"):
            audio_np = final_wav.detach().cpu().numpy().squeeze()
        else:
            audio_np = np.array(final_wav).squeeze()

        if audio_np.dtype != np.float32:
            audio_np = audio_np.astype(np.float32)

        duration = len(audio_np) / SAMPLE_RATE
        logger.info(
            "[LuxTTS] 合成完成: %.2fs 音频 / %.2fs 耗时 (RTF=%.3f)",
            duration, elapsed, elapsed / max(duration, 0.01),
        )

        return audio_np

    async def generate_tts_file(self, text: str, tts_params: TTSParams) -> str:
        """生成语音文件。"""
        logger.info(
            "[LuxTTS] 生成语音文件: voice=%s, format=%s",
            tts_params.voice,
            tts_params.response_format,
        )
        audio_numpy = self._synthesize(text, tts_params)
        output_format = getattr(tts_params, "response_format", "wav") or "wav"
        result = convert_ndarray_to_format(audio_numpy, SAMPLE_RATE, output_format)
        if isinstance(result, str):
            return result
        raise TypeError(f"期望返回 str 类型，但得到 {type(result).__name__}")

    async def generate_tts_bytes(self, text: str, tts_params: TTSParams) -> bytes:
        """生成语音字节流。"""
        logger.info(
            "[LuxTTS] 生成语音字节流: voice=%s, format=%s",
            tts_params.voice,
            tts_params.response_format,
        )
        audio_numpy = self._synthesize(text, tts_params)
        output_format = getattr(tts_params, "response_format", "wav") or "wav"
        result = convert_audio_format(
            input_data=audio_numpy,
            input_type="numpy",
            output_format=output_format,
            output_type="bytes",
            sample_rate=SAMPLE_RATE,
        )
        if isinstance(result, bytes):
            return result
        raise TypeError(f"期望返回 bytes 类型，但得到 {type(result).__name__}")

    async def generate_tts_stream(self, text: str, tts_params: TTSParams):
        """生成语音流（LuxTTS 非流式，整段合成后返回）。"""
        logger.info(
            "[LuxTTS] 生成语音流: voice=%s, format=%s",
            tts_params.voice,
            tts_params.response_format,
        )
        audio_numpy = self._synthesize(text, tts_params)
        output_format = getattr(tts_params, "response_format", "wav") or "wav"
        audio_data = convert_audio_format(
            input_data=audio_numpy,
            input_type="numpy",
            output_format=output_format,
            output_type="bytes",
            sample_rate=SAMPLE_RATE,
        )
        yield audio_data
