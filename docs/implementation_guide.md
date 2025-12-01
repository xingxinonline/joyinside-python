# 附身智能语音对话 SDK 实现指南

本文档详细介绍如何使用附身智能 Python SDK 实现实时语音对话应用，包括项目架构、核心模块实现、最佳实践和常见问题解决方案。

## 目录

- [项目概览](#项目概览)
- [快速开始](#快速开始)
- [项目架构](#项目架构)
- [核心模块详解](#核心模块详解)
- [两种对话模式](#两种对话模式)
- [音频格式支持](#音频格式支持)
- [OPUS 编解码配置](#opus-编解码配置)
- [音频播放优化](#音频播放优化)
- [常见问题与解决方案](#常见问题与解决方案)
- [最佳实践](#最佳实践)

---

## 项目概览

### 功能特性

| 特性         | 说明                                               |
| ------------ | -------------------------------------------------- |
| 实时语音对话 | 基于 WebSocket 的双向实时通信                      |
| 多种音频格式 | 支持 PCM、OPUS、MP3 格式                           |
| 两种对话模式 | 手动模式（按键说话）和自由对话模式（VAD 自动检测） |
| 流式播放     | 预缓冲机制，抵抗网络抖动                           |
| 跨平台支持   | Windows、macOS、Linux                              |

### 技术栈

```
Python 3.8+
├── websocket-client    # WebSocket 通信
├── pyaudio             # 音频 I/O
├── pydub               # MP3 解码
├── opuslib             # OPUS 编解码
├── pynput              # 键盘监听
└── python-dotenv       # 环境变量管理
```

---

## 快速开始

### 1. 环境准备

```bash
# 克隆项目
git clone <repository_url>
cd joyinside-python

# 创建虚拟环境
python -m venv .venv

# 激活虚拟环境
# Windows:
.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

# 安装依赖
pip install -r requirements.txt
```

### 2. 配置凭证

创建 `.env` 文件（参考 `.env.example`）：

```env
ACCESS_VERSION=V2
ACCESS_KEY=你的AccessKey
ACCESS_KEY_SECRET=你的AccessKeySecret
VENDOR_ID=厂商ID
APP_ID=应用ID
BOT_ID=设备唯一标识
```

获取凭证：登录 https://joy-inside.jd.com，在"我的"页面获取 AccessKey ID 和 AccessKey Secret。

### 3. 运行示例

```bash
# 手动模式：按住空格键说话
python examples/websocket_voice_chat_demo.py

# 自由对话模式：云端 VAD 自动检测
python examples/websocket_free_voice_chat_demo.py
```

---

## 项目架构

### 目录结构

```
joyinside-python/
├── config.py                    # 应用配置
├── requirements.txt             # 依赖列表
├── .env                         # 环境变量（需自行创建）
├── docs/
│   ├── voice_chat_guide.md      # API 接入指南
│   └── implementation_guide.md  # 本文档
├── examples/
│   ├── auth_token_demo.py       # Token 获取示例
│   ├── device_register_demo.py  # 设备注册示例
│   ├── websocket_voice_chat_demo.py      # 手动模式示例
│   ├── websocket_free_voice_chat_demo.py # 自由对话模式示例
│   └── text_chat_demo.py        # 文本对话示例
├── joy_inside_py/
│   ├── api_config.py            # API 配置
│   ├── auth.py                  # AK/SK 签名
│   ├── audio_player.py          # 音频播放器
│   ├── audio_recorder.py        # 音频录制器
│   ├── microphone.py            # 麦克风模块
│   └── event_handler.py         # 事件处理
├── libs/
│   └── libopus/                 # OPUS 动态库
│       ├── win/x64/opus.dll
│       ├── mac/x64/libopus.dylib
│       └── linux/x64/libopus.so
└── util/
    └── logger.py                # 日志模块
```

### 核心流程图

```
┌─────────────────────────────────────────────────────────────────┐
│                        应用初始化                                │
├─────────────────────────────────────────────────────────────────┤
│  1. 加载配置 (config.py + .env)                                  │
│  2. 获取 Access Token (auth_token_demo.py)                      │
│  3. 初始化音频播放器 (audio_player.py)                           │
│  4. 初始化麦克风 (microphone.py / ContinuousMicrophone)          │
│  5. 建立 WebSocket 连接                                          │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                      WebSocket 连接建立                          │
├─────────────────────────────────────────────────────────────────┤
│  1. 收到 CFG_BOT_EVENT（服务端默认配置）                          │
│  2. 发送 CLIENT_VOICE_CHAT_UPDATE（配置音频格式）                 │
│  3. 启动心跳线程（每30秒发送 PING）                               │
│  4. 启动麦克风录音                                               │
│  5. 启动键盘监听                                                 │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                        对话循环                                  │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌──────────────────┐     ┌──────────────────┐                  │
│  │   用户说话        │     │   服务端处理      │                  │
│  │  (麦克风采集)     │────▶│  (VAD/ASR/LLM)   │                  │
│  └──────────────────┘     └──────────────────┘                  │
│           ▲                        │                            │
│           │                        ▼                            │
│  ┌──────────────────┐     ┌──────────────────┐                  │
│  │   播放器播放      │◀────│   TTS 音频返回    │                  │
│  │  (OPUS/PCM/MP3)  │     │  (流式下发)       │                  │
│  └──────────────────┘     └──────────────────┘                  │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## 核心模块详解

### 1. 配置模块 (config.py)

```python
# -*- coding: utf-8 -*-
import os
from dotenv import load_dotenv

load_dotenv()

ACCESS_VERSION = os.getenv("ACCESS_VERSION", "V2")
ACCESS_KEY = os.getenv("ACCESS_KEY", "")
ACCESS_KEY_SECRET = os.getenv("ACCESS_KEY_SECRET", "")
VENDOR_ID = int(os.getenv("VENDOR_ID", "0"))
APP_ID = os.getenv("APP_ID", "")
BOT_ID = os.getenv("BOT_ID", "")
```

**关键点：**
- 使用 `python-dotenv` 加载 `.env` 文件
- 敏感信息不要提交到版本控制
- `BOT_ID` 是设备唯一标识，同一 BOT_ID 只能建立一个 WebSocket 连接

### 2. Token 获取 (auth_token_demo.py)

```python
def get_token():
    """获取或刷新 Access Token"""
    global _cached_token, _token_expire_time
    
    # 检查缓存是否有效
    if _cached_token and time.time() < _token_expire_time:
        return _cached_token
    
    # 调用 API 获取新 Token
    response = requests.post(
        URL_GET_TOKEN,
        headers=get_headers(),
        json={
            "accessVersion": ACCESS_VERSION,
            "appId": APP_ID,
            "vendorId": VENDOR_ID
        }
    )
    
    data = response.json()
    _cached_token = data["data"]["accessToken"]
    _token_expire_time = time.time() + data["data"]["expireIn"] - 60
    
    return _cached_token
```

**关键点：**
- Token 有有效期，需要缓存并在过期前刷新
- 提前 60 秒刷新，避免使用时刚好过期
- 重新建立 WebSocket 连接时需要重新获取 Token

### 3. 音频播放器 (audio_player.py)

音频播放器是整个应用的核心模块，支持 PCM、OPUS、MP3 三种格式。

#### 类结构

```python
class AudioPlayer:
    """音频播放器，使用 pyaudio 实现流式播放"""
    
    # 预缓冲配置
    PREBUFFER_FRAMES = 3      # 开始播放前预缓冲的帧数（3帧 = 180ms）
    MIN_BUFFER_FRAMES = 1     # 最小缓冲帧数
    
    def __init__(self, sample_rate=16000, channels=1, sample_width=2):
        self.sample_rate = sample_rate
        self.channels = channels
        self.sample_width = sample_width
        
        self.pcm_queue = queue.Queue()  # PCM 数据队列
        self.opus_decoder = None        # OPUS 解码器
        # ...
```

#### 核心方法

| 方法                              | 说明                            |
| --------------------------------- | ------------------------------- |
| `start()`                         | 启动播放器，初始化音频流和线程  |
| `stop()`                          | 停止播放器，释放资源            |
| `add_audio(audio_base64, format)` | 添加音频数据，支持 pcm/opus/mp3 |
| `flush()`                         | 刷新缓冲，播放剩余数据          |
| `interrupt()`                     | 打断播放，清空队列并重置解码器  |

#### 预缓冲机制

```python
def _play_loop(self):
    """播放循环 - 预缓冲机制抵抗网络抖动"""
    while not self._stop_event.is_set():
        queue_size = self.pcm_queue.qsize()
        
        # 预缓冲阶段：等待积累足够的帧
        if self._prebuffering:
            if queue_size >= self.PREBUFFER_FRAMES:
                self._prebuffering = False
                self._stream_started = True
                # 开始播放
            else:
                time.sleep(0.01)
                continue
        
        # 播放阶段
        pcm_data = self.pcm_queue.get(timeout=0.05)
        self.stream.write(pcm_data)
```

**预缓冲的作用：**
1. 先积累 3 帧（180ms）音频数据再开始播放
2. 抵抗网络抖动导致的卡顿
3. 被打断后重新进入预缓冲状态

#### 打断处理

```python
def interrupt(self):
    """打断当前播放"""
    self._interrupted.set()
    self._prebuffering = True
    self._stream_started = False
    
    # 清空所有缓冲
    with self.mp3_chunks_lock:
        self.mp3_chunks = []
    while not self.pcm_queue.empty():
        self.pcm_queue.get_nowait()
    
    # 重置 OPUS 解码器（关键！避免打断后杂音）
    if HAS_OPUS and self.opus_decoder is not None:
        self.opus_decoder = opuslib.Decoder(self.sample_rate, self.channels)
```

**重置 OPUS 解码器的重要性：**
- OPUS 解码器有内部状态（预测数据、历史帧）
- 如果不重置，打断后解码新音频会产生杂音
- 每次打断必须重新创建解码器实例

### 4. 麦克风模块

#### 手动模式麦克风 (microphone.py)

```python
class Microphone:
    """按键控制的麦克风"""
    
    def start_recording(self):
        """开始录音"""
        self._recording = True
        self.record_thread = threading.Thread(target=self._record_loop)
        self.record_thread.start()
        
    def stop_recording(self):
        """停止录音并发送 CLIENT_AUDIO_FINISH"""
        self._recording = False
        self._send_audio_finish()
```

#### 自由对话模式麦克风 (ContinuousMicrophone)

```python
class ContinuousMicrophone:
    """持续录音麦克风 - 用于自由对话模式"""
    
    def __init__(self):
        self._muted = False
        # OPUS 编码器
        if HAS_OPUS:
            self.opus_encoder = opuslib.Encoder(
                SAMPLE_RATE, CHANNELS, 
                opuslib.APPLICATION_VOIP
            )
    
    def _send_audio_loop(self):
        """持续录音并发送音频数据"""
        while self._running:
            pcm_data = self.stream.read(CHUNK_SIZE)
            
            if not self._muted:
                if AUDIO_CODEC == "opus" and self.opus_encoder:
                    # OPUS 编码
                    opus_data = self.opus_encoder.encode(pcm_data, CHUNK_SIZE)
                    self._send_audio_frame(opus_data)
                else:
                    # PCM 原始数据
                    self._send_audio_frame(pcm_data)
            
            time.sleep(frame_duration * 0.8)
```

**关键差异：**

| 特性     | 手动模式            | 自由对话模式 |
| -------- | ------------------- | ------------ |
| 录音触发 | 按键控制            | 持续录音     |
| VAD      | 本地控制            | 云端检测     |
| 结束信号 | CLIENT_AUDIO_FINISH | 无需发送     |
| 打断方式 | CLIENT_INTERRUPT    | 云端自动检测 |

---

## 两种对话模式

### 手动模式 (needManualCall=true)

```
用户操作                     系统行为
   │                            │
   │  按下空格键                  │
   │──────────────────────────▶│  开始录音
   │                            │  打断当前播放
   │                            │
   │  说话...                    │  流式发送音频
   │                            │
   │  松开空格键                  │
   │──────────────────────────▶│  停止录音
   │                            │  发送 CLIENT_AUDIO_FINISH
   │                            │
   │                            │  服务端返回回复
   │◀──────────────────────────│
   │                            │
```

**连接参数：**
```python
ws_url = f"{URL_VOICE_CHAT}?botId={BOT_ID}&sessionId={session_id}&requestId={request_id}&needManualCall=true"
```

**关键事件：**
- `CLIENT_AUDIO_FINISH`：必须在录音结束后发送
- `CLIENT_INTERRUPT`：需要打断时手动发送

### 自由对话模式（默认）

```
用户操作                     系统行为
   │                            │
   │  开始说话                   │  云端 VAD 检测到语音
   │                            │  自动触发 ASR
   │                            │
   │  说话中...                  │  流式识别
   │                            │
   │  停止说话                   │  云端 VAD 检测静音
   │                            │  触发智能体处理
   │                            │
   │                            │  返回 TTS 音频
   │◀──────────────────────────│
   │                            │
   │  再次说话（打断）            │
   │──────────────────────────▶│  服务端检测到语音
   │                            │  发送 CALL_AGENT_INTERRUPTED
   │◀──────────────────────────│
   │                            │  客户端打断播放
```

**连接参数：**
```python
ws_url = f"{URL_VOICE_CHAT}?botId={BOT_ID}&sessionId={session_id}&requestId={request_id}"
# 不传 needManualCall 或传 false
```

**关键事件：**
- `CALL_AGENT_INTERRUPTED`：服务端检测到用户说话，客户端收到后打断播放
- 无需发送 `CLIENT_AUDIO_FINISH`，云端自动检测

**设备要求：**
- 建议支持 AEC（回声消除），否则 TTS 播放声音可能被误识别为用户输入

---

## 音频格式支持

### 上行音频（客户端 → 服务端）

| 格式 | 采样率 | 位深  | 帧时长   | 带宽       | 说明           |
| ---- | ------ | ----- | -------- | ---------- | -------------- |
| PCM  | 16kHz  | 16bit | 60-120ms | ~256kbps   | 无损，延迟低   |
| OPUS | 16kHz  | 16bit | 60ms     | ~16-24kbps | 压缩率高，推荐 |

### 下行音频（服务端 → 客户端）

| 格式 | 说明         | 帧时长   | 延迟 | 适用场景     |
| ---- | ------------ | -------- | ---- | ------------ |
| PCM  | 无损原始数据 | 60-120ms | 最低 | 高质量要求   |
| OPUS | 高效压缩     | 60ms     | 低   | 带宽受限场景 |
| MP3  | 通用格式     | ~480ms   | 较高 | 兼容性要求高 |

### 配置示例

```python
# OPUS 格式配置（推荐）
config = {
    "audio": {
        "input": {
            "codec": "opus",
            "sampleRate": "16000",
            "frameSize": "1920"  # 960 samples * 2 bytes
        },
        "output": {
            "codec": "opus",
            "sampleRate": "16000",
            "frameSizeMs": "60"
        }
    }
}

# PCM 格式配置
config = {
    "audio": {
        "input": {
            "codec": "pcm",
            "sampleRate": "16000"
        },
        "output": {
            "codec": "pcm",
            "sampleRate": "16000",
            "frameSizeMs": "60"
        }
    }
}
```

---

## OPUS 编解码配置

### 本地 OPUS 库

项目已包含预编译的 OPUS 动态库：

```
libs/libopus/
├── win/x64/opus.dll       # Windows x64
├── mac/x64/libopus.dylib  # macOS x64
├── mac/arm64/libopus.dylib # macOS Apple Silicon
├── linux/x64/libopus.so   # Linux x64
└── linux/arm64/libopus.so # Linux ARM64
```

### 加载 OPUS 库

```python
def load_opus_library():
    """加载本地 opus 动态库"""
    system = platform.system().lower()
    machine = platform.machine().lower()
    
    # 确定架构
    if machine in ('x86_64', 'amd64', 'x64'):
        arch = 'x64'
    elif machine in ('aarch64', 'arm64'):
        arch = 'arm64'
    else:
        arch = 'x64'
    
    # 确定库路径
    if system == 'windows':
        lib_path = os.path.join(PROJECT_ROOT, 'libs', 'libopus', 'win', arch, 'opus.dll')
    elif system == 'darwin':
        lib_path = os.path.join(PROJECT_ROOT, 'libs', 'libopus', 'mac', arch, 'libopus.dylib')
    else:
        lib_path = os.path.join(PROJECT_ROOT, 'libs', 'libopus', 'linux', arch, 'libopus.so')
    
    if os.path.exists(lib_path):
        lib_dir = os.path.dirname(lib_path)
        if system == 'windows':
            os.environ['PATH'] = lib_dir + os.pathsep + os.environ.get('PATH', '')
            if hasattr(os, 'add_dll_directory'):
                os.add_dll_directory(lib_dir)
        else:
            os.environ['LD_LIBRARY_PATH'] = lib_dir + os.pathsep + os.environ.get('LD_LIBRARY_PATH', '')
        return lib_path
    return None

# 必须在 import opuslib 之前调用
load_opus_library()
import opuslib
```

### OPUS 编码器配置

```python
# 编码器初始化
encoder = opuslib.Encoder(
    fs=16000,                          # 采样率
    channels=1,                        # 单声道
    application=opuslib.APPLICATION_VOIP  # VoIP 优化
)

# 编码
pcm_data = stream.read(960)  # 60ms @ 16kHz
opus_data = encoder.encode(pcm_data, 960)
```

### OPUS 解码器配置

```python
# 解码器初始化
decoder = opuslib.Decoder(
    fs=16000,    # 采样率
    channels=1   # 单声道
)

# 解码
frame_size = int(16000 * 60 / 1000)  # 60ms = 960 samples
pcm_data = decoder.decode(opus_data, frame_size)
```

---

## 音频播放优化

### 1. 预缓冲机制

**问题：** 网络抖动导致音频播放卡顿

**解决方案：** 预缓冲 3 帧（180ms）后再开始播放

```python
PREBUFFER_FRAMES = 3  # 180ms 缓冲

def _play_loop(self):
    while not self._stop_event.is_set():
        queue_size = self.pcm_queue.qsize()
        
        if self._prebuffering:
            if queue_size >= self.PREBUFFER_FRAMES:
                self._prebuffering = False
                # 开始播放
            else:
                time.sleep(0.01)
                continue
        
        # 正常播放
        pcm_data = self.pcm_queue.get()
        self.stream.write(pcm_data)
```

### 2. 打断后重置解码器

**问题：** 打断播放后，新回复开头有杂音

**原因：** OPUS 解码器保留了上一轮的内部状态

**解决方案：** 打断时重新创建解码器实例

```python
def interrupt(self):
    # 清空队列...
    
    # 重置 OPUS 解码器
    if HAS_OPUS and self.opus_decoder is not None:
        self.opus_decoder = opuslib.Decoder(self.sample_rate, self.channels)
```

### 3. MP3 累积解码

**问题：** MP3 流式分片无法单独解码

**解决方案：** 累积分片后批量解码

```python
def _mp3_decode_loop(self):
    while not self._stop_event.is_set():
        # 等待数据
        self.mp3_pending.wait(timeout=0.02)
        
        with self.mp3_chunks_lock:
            total_size = sum(len(c) for c in self.mp3_chunks)
            time_elapsed = time.time() - self.mp3_first_chunk_time
            
            # 累积 4KB 或等待 150ms 后解码
            if total_size >= 4000 or time_elapsed >= 0.15:
                chunks_to_decode = self.mp3_chunks[:]
                self.mp3_chunks = []
                
        if chunks_to_decode:
            self._decode_mp3_chunks(chunks_to_decode)
```

### 4. 帧大小对齐

**最佳实践：** PyAudio 缓冲区大小与 OPUS 帧大小对齐

```python
# OPUS 帧时长 60ms @ 16kHz = 960 samples
# PCM 16bit = 2 bytes/sample
# 缓冲区大小 = 960 * 2 = 1920 bytes

self.stream = self.audio.open(
    format=pyaudio.paInt16,
    channels=1,
    rate=16000,
    output=True,
    frames_per_buffer=1920  # 60ms @ 16kHz
)
```

---

## 常见问题与解决方案

### 1. OPUS 库加载失败

**错误信息：**
```
Could not find Opus library. Make sure it is installed.
```

**解决方案：**
1. 确保 `libs/libopus/` 目录存在且包含对应平台的库文件
2. 在 `import opuslib` 之前调用 `load_opus_library()`
3. Windows 用户确保使用 `os.add_dll_directory()`

### 2. 音频播放卡顿

**可能原因：**
- 网络延迟不稳定
- 预缓冲帧数太少
- 系统资源不足

**解决方案：**
1. 增加预缓冲帧数：`PREBUFFER_FRAMES = 5`
2. 使用 OPUS 格式减少带宽占用
3. 检查系统 CPU 和内存使用

### 3. 打断后有杂音

**原因：** OPUS 解码器状态未重置

**解决方案：** 在 `interrupt()` 方法中重新创建解码器

```python
def interrupt(self):
    # ...
    if HAS_OPUS and self.opus_decoder is not None:
        self.opus_decoder = opuslib.Decoder(self.sample_rate, self.channels)
```

### 4. WebSocket 连接失败

**检查项：**
1. Token 是否过期
2. BOT_ID 是否正确
3. 网络是否可达
4. 是否有其他连接占用同一 BOT_ID

### 5. 麦克风权限问题

**Windows：**
- 检查系统设置 → 隐私 → 麦克风权限

**macOS：**
- 系统偏好设置 → 安全性与隐私 → 麦克风
- 可能需要在终端运行时授权

### 6. Python 3.13+ audioop 问题

**错误信息：**
```
ModuleNotFoundError: No module named 'audioop'
```

**解决方案：**
```bash
pip install audioop-lts
```

---

## 最佳实践

### 1. 错误处理

```python
def on_message(self, ws, message):
    try:
        data = json.loads(message)
        # 处理消息...
    except json.JSONDecodeError:
        logger.warning("无法解析消息: %s", message[:100])
    except Exception as e:
        logger.error("处理消息出错: %s", str(e))
```

### 2. 资源清理

```python
def on_close(self, ws, close_status_code, close_msg):
    # 按顺序清理资源
    if self.keyboard_listener:
        self.keyboard_listener.stop()
    if self.microphone:
        self.microphone.stop()
    if self.audio_player:
        self.audio_player.stop()
```

### 3. 日志规范

```python
# 使用统一的日志模块
from util.logger import logger

# 不同级别的日志
logger.debug("[TTS] 音频帧: %d 字节", len(data))
logger.info("[ASR] 识别结果: %s", text)
logger.warning("[EVENT] 未知事件: %s", event_type)
logger.error("[ERROR] 连接失败: %s", error)
```

### 4. 配置分离

```python
# 音频参数集中配置
SAMPLE_RATE = 16000
CHANNELS = 1
FRAME_MS = 60
CHUNK_SIZE = int(SAMPLE_RATE * FRAME_MS / 1000)

# 根据环境选择编码格式
AUDIO_CODEC = "opus" if HAS_OPUS else "pcm"
```

### 5. 状态管理

```python
class VoiceChatHandler:
    def __init__(self):
        # 对话状态
        self.is_agent_speaking = False
        self.current_round_id = None
        
    def on_message(self, ws, message):
        if event_type == "CALL_AGENT_START_EVENT":
            self.is_agent_speaking = True
        elif event_type == "TTS_COMPLETE":
            self.is_agent_speaking = False
```

---

## 附录

### API 事件速查表

| 事件                     | 方向 | 说明                     |
| ------------------------ | ---- | ------------------------ |
| PING/PONG                | 双向 | 心跳保活                 |
| CLIENT_VOICE_CHAT_UPDATE | 上行 | 配置音频格式             |
| AUDIO                    | 上行 | 上传音频数据             |
| CLIENT_AUDIO_FINISH      | 上行 | 音频上传结束（手动模式） |
| CLIENT_INTERRUPT         | 上行 | 打断播放（手动模式）     |
| CFG_BOT_EVENT            | 下行 | 服务端配置               |
| ASR                      | 下行 | 语音识别结果             |
| AGENT                    | 下行 | 智能体文本回复           |
| TTS                      | 下行 | TTS 音频数据             |
| TTS_SENTENCE_START       | 下行 | 字幕文本                 |
| TTS_COMPLETE             | 下行 | TTS 完成                 |
| CALL_AGENT_INTERRUPTED   | 下行 | 打断事件（自由模式）     |
| COMPLETE                 | 下行 | 对话轮次完成             |

### 相关文档

- [语音对话 API 接入指南](./voice_chat_guide.md)
- [官方 API 文档](https://joyinside.jdcloud.com/docs/#/zh-cn/realtimeVoiceChat/voiceChat)
- [获取授权 Token](https://joyinside.jdcloud.com/docs/#/zh-cn/authToken/getToken)
