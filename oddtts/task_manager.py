import asyncio
import io
import json
import os
import threading
import time
import uuid
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import oddtts.oddtts_config as config
from oddtts.models.base_tts_driver import OddTTSDriver
from oddtts.oddtts_log import logger
from oddtts.oddtts_params import ODDTTS_TYPE, TTSParams


@dataclass
class TTSTask:
    task_id: str
    status: str = "pending"  # pending, running, completed, failed
    created_at: float = field(default_factory=time.time)
    segments: list[str] = field(default_factory=list)
    current_segment: int = 0
    total_segments: int = 0
    response_format: str = "wav"
    temp_dir: str = ""
    params: dict = field(default_factory=dict)
    error: str | None = None
    merged_file: str | None = None
    events: list[dict] = field(default_factory=list)
    chunk_files: list[str] = field(default_factory=list)

    def add_event(self, event: dict) -> None:
        self.events.append(event)


class TaskManager:
    def __init__(self, max_workers: int = 2) -> None:
        self.tasks: dict[str, TTSTask] = {}
        self.lock = threading.Lock()
        self.executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="tts_task")
        logger.info(f"[TaskManager] 初始化完成，最大并发数: {max_workers}")

    def create_task(
        self,
        text: str,
        voice: str,
        speed: float,
        volume: int,
        pitch: int,
        locale: str,
        response_format: str,
        tts_type: ODDTTS_TYPE,
        model_name: str | None = None,
        prompt_audio_path: str | None = None,
        prompt_text: str | None = None,
    ) -> str:
        """创建一个新的 TTS 任务并提交到后台执行。"""
        task_id = uuid.uuid4().hex[:16]
        text = self._normalize_text(text)
        segments = self._split_text_into_chunks(text, max_len=100)

        temp_dir = os.path.join(
            os.path.expanduser("~"), ".cache", "oddtts", "tasks", task_id
        )
        os.makedirs(temp_dir, exist_ok=True)

        task = TTSTask(
            task_id=task_id,
            segments=segments,
            total_segments=len(segments),
            response_format=response_format,
            temp_dir=temp_dir,
            params={
                "voice": voice,
                "speed": speed,
                "volume": volume,
                "pitch": pitch,
                "locale": locale,
                "tts_type": tts_type,
                "model_name": model_name,
                "prompt_audio_path": prompt_audio_path,
                "prompt_text": prompt_text,
            },
        )

        with self.lock:
            self.tasks[task_id] = task

        # 提交到线程池异步执行
        self.executor.submit(self._run_task, task_id)
        logger.info(f"[TaskManager] 创建任务 {task_id}，共 {len(segments)} 段")
        return task_id

    def get_task(self, task_id: str) -> TTSTask | None:
        with self.lock:
            return self.tasks.get(task_id)

    def get_events(self, task_id: str, last_index: int = 0) -> list[dict]:
        task = self.get_task(task_id)
        if not task:
            return []
        return task.events[last_index:]

    def _run_task(self, task_id: str) -> None:
        """在后台线程中执行合成任务。"""
        task = self.get_task(task_id)
        if not task:
            return

        task.status = "running"
        task.add_event({"type": "started", "total_segments": task.total_segments})

        # 每个线程创建独立的 driver 实例（避免线程安全问题）
        driver = OddTTSDriver(task.params["tts_type"])
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        try:
            for idx, segment in enumerate(task.segments):
                task.current_segment = idx
                task.add_event({
                    "type": "segment_start",
                    "index": idx,
                    "total": task.total_segments,
                })

                # 合成当前段
                seg_bytes = self._synthesize_segment(
                    loop, driver, segment, task.params, task.response_format
                )

                # 保存段文件
                ext = task.response_format
                seg_path = os.path.join(task.temp_dir, f"chunk_{idx}.{ext}")
                with open(seg_path, "wb") as f:
                    f.write(seg_bytes)
                task.chunk_files.append(seg_path)

                task.add_event({
                    "type": "chunk_ready",
                    "index": idx,
                    "total": task.total_segments,
                    "path": seg_path,
                    "size": len(seg_bytes),
                })
                logger.info(f"[TaskManager] 任务 {task_id} 第 {idx + 1}/{task.total_segments} 段合成完成")

            # 合并所有段
            task.merged_file = self._merge_chunks(task)
            task.status = "completed"
            task.add_event({
                "type": "completed",
                "merged_file": task.merged_file,
                "total_segments": task.total_segments,
            })
            logger.info(f"[TaskManager] 任务 {task_id} 全部完成，合并文件: {task.merged_file}")

        except Exception as e:
            task.status = "failed"
            task.error = str(e)
            task.add_event({"type": "error", "message": str(e)})
            logger.error(f"[TaskManager] 任务 {task_id} 失败: {e}")
        finally:
            loop.close()
            model_name = task.params.get("model_name")
            if model_name:
                try:
                    driver.unload_model(model_name)
                except Exception as e:
                    logger.warning(f"[TaskManager] 卸载模型失败: {e}")

    def _synthesize_segment(
        self,
        loop: asyncio.AbstractEventLoop,
        driver: OddTTSDriver,
        segment: str,
        params: dict,
        response_format: str,
    ) -> bytes:
        """合成单个文本段，返回完整音频 bytes。"""
        tts_params = TTSParams(
            voice=params["voice"],
            speed=params["speed"],
            volume=params["volume"],
            pitch=params["pitch"],
            locale=params["locale"],
            response_format=response_format,
            prompt_audio_path=params.get("prompt_audio_path"),
            prompt_text=params.get("prompt_text"),
        )

        chunks: list[bytes] = []
        async_gen = driver.generate_tts_stream(
            tts_type=params["tts_type"],
            text=segment,
            tts_params=tts_params,
        )

        while True:
            try:
                chunk = loop.run_until_complete(async_gen.__anext__())
                chunks.append(chunk)
            except StopAsyncIteration:
                break

        return b"".join(chunks)

    def _merge_chunks(self, task: TTSTask) -> str:
        """将任务的所有音频段合并为一个完整文件。"""
        if not task.chunk_files:
            return ""

        ext = task.response_format
        merged_path = os.path.join(task.temp_dir, f"merged.{ext}")

        if ext == "wav":
            merge_wav: wave.Wave_write | None = None
            for seg_path in task.chunk_files:
                with wave.open(seg_path, "rb") as w:
                    if merge_wav is None:
                        merge_wav = wave.open(merged_path, "wb")
                        merge_wav.setnchannels(w.getnchannels())
                        merge_wav.setsampwidth(w.getsampwidth())
                        merge_wav.setframerate(w.getframerate())
                    merge_wav.writeframes(w.readframes(w.getnframes()))
            if merge_wav:
                merge_wav.close()
        elif ext == "mp3":
            # MP3 直接追加原始 bytes
            with open(merged_path, "wb") as out:
                for seg_path in task.chunk_files:
                    with open(seg_path, "rb") as f:
                        out.write(f.read())
        else:
            # 其他格式直接拼接
            with open(merged_path, "wb") as out:
                for seg_path in task.chunk_files:
                    with open(seg_path, "rb") as f:
                        out.write(f.read())

        return merged_path

    @staticmethod
    def _normalize_text(text: str) -> str:
        """将文本中的换行符替换为空格并合并连续空格。"""
        if not text:
            return text
        text = text.replace("\r\n", " ").replace("\n", " ")
        while "  " in text:
            text = text.replace("  ", " ")
        return text.strip()

    @staticmethod
    def _split_text_into_chunks(text: str, max_len: int = 100) -> list[str]:
        """将长文本按句子/语义切分成小段。"""
        if not text or len(text) <= max_len:
            return [text]

        import re

        parts = re.split(r"([。！？.!?；;]+)", text)
        sentences = []
        i = 0
        while i < len(parts):
            s = parts[i]
            if i + 1 < len(parts) and re.match(r"[。！？.!?；;]+", parts[i + 1]):
                s += parts[i + 1]
                i += 2
            else:
                i += 1
            s = s.strip()
            if s:
                sentences.append(s)

        chunks = []
        current = ""
        for s in sentences:
            if len(current) + len(s) <= max_len:
                current += s
            else:
                if current:
                    chunks.append(current.strip())
                if len(s) > max_len:
                    for j in range(0, len(s), max_len):
                        chunks.append(s[j : j + max_len])
                else:
                    current = s
        if current:
            chunks.append(current.strip())
        return chunks

    def cleanup_task(self, task_id: str) -> None:
        """清理任务及其临时文件。"""
        task = self.get_task(task_id)
        if task and task.temp_dir and os.path.isdir(task.temp_dir):
            import shutil
            shutil.rmtree(task.temp_dir, ignore_errors=True)
            logger.info(f"[TaskManager] 清理任务 {task_id} 临时文件")
        with self.lock:
            self.tasks.pop(task_id, None)


# 全局任务管理器实例
task_manager = TaskManager(max_workers=config.oddtts_cfg.get("task_max_workers", 2))
