# OddTTS 使用 Kokoro-v1.1 合成英文失败问题

## 问题描述

在一些机器上可能会出现OddTTS 使用 Kokoro-v1.1 合成英文失败问题。若是发现类似的问题，请先看下后端的日志，查看是否有存在类似下面的日志。

```bash
2026-11-30 09:10:19 - oddtts.models.tts_kokoro_v11 - INFO - [响应] 模型加载完成 - 耗时: 0.846秒
2026-11-30 09:10:19 - oddtts.models.tts_kokoro_v11 - INFO - [响应] 加载管道: 开始创建英文管道...
2026-11-30 09:10:19 - oddtts.models.tts_kokoro_v11 - WARNING - [响应] 创建英文管道失败（通常是 en_core_web_sm 未安装导致）: ('Connection aborted.', ConnectionResetError(104, 'Connection reset by peer'))
2026-11-30 09:10:19 - oddtts.models.tts_kokoro_v11 - WARNING - [响应] 英文单词将使用中文管道处理，发音可能不准确。建议执行: python -m spacy download en_core_web_sm
2026-11-30 09:10:19 - oddtts.models.tts_kokoro_v11 - INFO - [响应] 加载管道: 开始创建中文管道...
2026-11-30 09:10:19 - oddtts.models.tts_kokoro_v11 - INFO - [响应] 管道加载完成 - 耗时: 0.487秒
2026-11-30 09:10:20 - oddtts.models.tts_kokoro_v11 - INFO - [响应] 预加载 103 个本地 voice 文件完成
2026-11-30 09:10:20 - oddtts.models.tts_kokoro_v11 - INFO - 开始生成语音...
2026-11-30 09:10:20 - oddtts.models.tts_kokoro_v11 - WARNING - 英文管道未加载，无法处理英文文本: AI
2026-11-30 09:10:20 - oddtts.models.tts_kokoro_v11 - WARNING - 英文管道未加载，无法处理英文文本: Good good study
2026-11-30 09:10:20 - oddtts.models.tts_kokoro_v11 - WARNING - 英文管道未加载，无法处理英文文本: day day up
```

## 问题原因分析

若是发现上述的告警，确认问题原因是en_core_web_sm 未安装导致。

## 解决方案

很简单，切到你的OddTTS的虚拟环境，然后执行一下这个命令安装一下即可

```bash
python -m spacy download en_core_web_sm
```

国内没有科学上网很容易失败，若是下载安装失败，该如何下载

国内直接访问 GitHub 下载会超时或失败，推荐以下几种方案：

### 方案一：使用 GitHub 代理直接安装（最推荐）

通过国内 GitHub 代理加速下载 whl 文件：

```bash
# 使用代理前缀（推荐 ghp.ci 或 ghproxy）
pip install https://ghp.ci/https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
```

如果 `ghp.ci` 失效，可换其他代理：

```bash
# 备用代理
pip install https://ghproxy.com/https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl

# 或 mirror.ghproxy
pip install https://mirror.ghproxy.com/https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
```

### 方案二：先手动下载 whl，再本地安装

如果代理也不稳定，可先在能访问 GitHub 的机器上下载，再传到服务器：

```bash
# 1. 下载 whl 文件（在可访问 GitHub 的环境中执行）
wget https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl

# 2. 上传到服务器后本地安装
pip install ./en_core_web_sm-3.8.0-py3-none-any.whl
```

### 方案三：使用 spacy 命令 + 代理环境变量

```bash
# 设置 HTTP 代理（如果你有可用的代理）
export HTTPS_PROXY=http://your-proxy:port

# 然后执行 spacy 下载
python -m spacy download en_core_web_sm
```

### 验证安装

安装完成后验证：

```bash
python -c "import spacy; nlp = spacy.load('en_core_web_sm'); print('加载成功')"
```

**总结**：国内环境最稳的方式是 **方案一**（GitHub 代理 + pip 直接装 whl），如果代理失效就改用 **方案二**（手动下载后本地安装）。
