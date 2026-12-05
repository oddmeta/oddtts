"""LuxTTS engine — zero-shot voice cloning based on ZipVoice.

Requires: LuxTTS source code (git clone https://github.com/ysharma3501/LuxTTS.git)
Models are automatically downloaded from HuggingFace / ModelScope on first use.
- Zero-shot voice cloning only (no built-in fixed voices)
- Supports Chinese, English
- Sample rate: 48000 Hz
"""

import os
import sys
import time
import importlib.util
import subprocess
from typing import Any

import numpy as np

from oddtts.utils.model_utils import resolve_model_dir, download_model, get_project_root
from oddtts.oddtts_params import ODDTTS_TYPE, TTSParams, convert_audio_format, convert_ndarray_to_format
from oddtts.oddtts_config import oddtts_cfg
from oddtts.oddtts_log import setup_logger
from oddtts.voice_clone import get_voice_clone_manager

logger = setup_logger(__name__)

ENGINE_NAME = "luxtts"
SAMPLE_RATE = 48000
MODEL_REPO_ID = "YatharthS/LuxTTS"
MODEL_REPO_ID_MS = "YatharthS/LuxTTS"
LUXTTS_REPO_URL = "https://github.com/ysharma3501/LuxTTS.git"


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


def _auto_install_luxtts_deps(src_dir: str) -> None:
    """自动安装 LuxTTS 的依赖（读取 requirements.txt）。"""
    req_file = os.path.join(src_dir, "requirements.txt")
    if not os.path.isfile(req_file):
        logger.warning("[LuxTTS] 未找到 requirements.txt，跳过依赖安装")
        return

    logger.info("[LuxTTS] 正在安装依赖: %s", req_file)
    try:
        # 捕获 pip 输出并写入日志，方便排查安装问题
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "-r", req_file],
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
        logger.warning("[LuxTTS] 依赖自动安装失败: %s", e)
        logger.warning(
            "[LuxTTS] 请手动执行: %s -m pip install -r %s",
            sys.executable,
            req_file,
        )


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


class LuxTTSAPI:
    """LuxTTS engine API — zero-shot voice cloning."""

    def __init__(self) -> None:
        self.lux_tts: Any = None
        self.model_dir = _get_luxtts_model_dir()
        # 缓存参考音频编码结果: {audio_path: encoded_prompt}
        self._prompt_cache: dict[str, Any] = {}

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

        # 3. 如果 zipvoice 仍不可导入，或刚刚新克隆了源码，尝试自动安装依赖
        if src and (importlib.util.find_spec("zipvoice") is None or newly_cloned):
            _auto_install_luxtts_deps(src)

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
            ok = _ensure_single_dep(
                "git+https://github.com/ysharma3501/LinaCodec.git",
                import_name="linacodec",
            )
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

    # LuxTTS 模型必需的关键文件（用于判断本地模型是否完整）
    REQUIRED_MODEL_FILES = [
        "tokens.txt",
        "text_encoder.onnx",
        "fm_decoder.onnx",
        "config.json",
    ]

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

        # 尝试从 ModelScope / HuggingFace 下载
        logger.info("[LuxTTS] 下载模型到: %s", self.model_dir)
        try:
            download_model(
                repo_id=MODEL_REPO_ID,
                local_dir=self.model_dir,
                source="auto",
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
        此处通过修改源文件修复（幂等，只修改一次）。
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
            whisper_local = getattr(self, "_whisper_model_path", None)
            if whisper_local:
                # 使用正斜杠避免 Windows 反斜杠转义问题
                whisper_local = whisper_local.replace("\\", "/")
                for old_whisper in ('model="openai/whisper-tiny"', 'model="openai/whisper-base"'):
                    if old_whisper in content:
                        new_whisper = f'model="{whisper_local}"'
                        content = content.replace(old_whisper, new_whisper)
                        patched = True
                if patched:
                    logger.info("[LuxTTS] 已 patch whisper 模型路径为本地路径: %s", whisper_local)

            if patched:
                with open(src_file, "w", encoding="utf-8") as f:
                    f.write(content)
        except Exception as e:
            logger.warning("[LuxTTS] 修复 load_models_cpu 失败: %s", e)

    def _init_engine(self) -> None:
        """初始化 LuxTTS 引擎（lazy import + 模型加载）。"""
        if self.lux_tts is not None:
            return

        self._ensure_source()
        self._ensure_runtime_deps()

        # 国内网络环境下自动设置 HuggingFace 镜像，避免 whisper-tiny 等模型下载超时
        if not os.environ.get("HF_ENDPOINT"):
            os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
            logger.info("[LuxTTS] 已设置 HuggingFace 镜像: %s", os.environ["HF_ENDPOINT"])

        from zipvoice.luxvoice import LuxTTS

        # 修复 LuxTTS CPU 路径硬编码本地模型路径的问题
        self._patch_luxtts_cpu_bug()
        # 修改后需要重新加载 modeling_utils 模块使 patch 生效
        import zipvoice.modeling_utils as _mu

        import importlib

        importlib.reload(_mu)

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

        logger.info("[LuxTTS] 引擎初始化完成 (device=%s)", device)

    def _ensure_whisper_model(self) -> None:
        """预下载 whisper-tiny 模型到本地缓存（语音克隆依赖）。

        LuxTTS 的 process_audio 需要 whisper-tiny 做参考音频转录，
        在模型市场点击下载时一并预缓存，避免首次语音合成时去下载。
        使用 ModelScope 镜像源（oddmeta/whisper-tiny）。
        """
        try:
            import transformers
        except ImportError:
            logger.warning("[LuxTTS] transformers 未安装，跳过 whisper-tiny 预下载")
            return

        WHISPER_REPO_ID = "oddmeta/whisper-tiny"

        try:
            logger.info("[LuxTTS] 开始从 ModelScope 预缓存 whisper-tiny...")
            from modelscope import snapshot_download

            model_path = snapshot_download(model_id=WHISPER_REPO_ID)
            logger.info("[LuxTTS] whisper-tiny 本地路径: %s", model_path)
            self._whisper_model_path = model_path

            # 从本地路径加载验证
            transformers.pipeline(
                "automatic-speech-recognition",
                model=model_path,
                device="cpu",
            )
            logger.info("[LuxTTS] whisper-tiny 预缓存完成")
        except Exception as e:
            logger.warning("[LuxTTS] whisper-tiny 预缓存失败（不影响 LuxTTS 本体下载）: %s", e)

    async def preload(self) -> None:
        """预加载模型（触发自动下载并初始化引擎）。"""
        logger.info("[预加载] 开始预加载 LuxTTS 模型...")
        import asyncio

        loop = asyncio.get_event_loop()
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

        ref_audio = self._resolve_ref_audio(tts_params)
        encoded_prompt = self._encode_prompt(ref_audio)

        # 使用默认 4 步推理（速度与质量平衡）
        num_steps = 4

        logger.info("[LuxTTS] 开始合成: text=%s..., ref=%s", text[:50], ref_audio)
        start_time = time.time()

        final_wav = self.lux_tts.generate_speech(
            text,
            encoded_prompt,
            num_steps=num_steps,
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
