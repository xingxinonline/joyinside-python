# -*- coding: utf-8 -*-
"""
麦克风录音模块
支持按键控制录音，实时流式发送音频数据
支持 PCM 和 OPUS 编码格式
"""

import base64
import json
import threading
import uuid
import pyaudio
import sys
import os
import platform

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from joy_inside_py.api_config import BYTES_PER_FRAME, FRAME_MS
from util.logger import logger

# 加载本地 libopus 库
def _load_opus_library():
    """加载本地 opus 动态库"""
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    system = platform.system().lower()
    machine = platform.machine().lower()
    
    if machine in ('x86_64', 'amd64', 'x64'):
        arch = 'x64'
    elif machine in ('aarch64', 'arm64'):
        arch = 'arm64'
    else:
        arch = 'x64'
    
    if system == 'windows':
        lib_path = os.path.join(project_root, 'libs', 'libopus', 'win', arch, 'opus.dll')
    elif system == 'darwin':
        lib_path = os.path.join(project_root, 'libs', 'libopus', 'mac', arch, 'libopus.dylib')
    else:
        lib_path = os.path.join(project_root, 'libs', 'libopus', 'linux', arch, 'libopus.so')
    
    if os.path.exists(lib_path):
        lib_dir = os.path.dirname(lib_path)
        if system == 'windows':
            os.environ['PATH'] = lib_dir + os.pathsep + os.environ.get('PATH', '')
            if hasattr(os, 'add_dll_directory'):
                os.add_dll_directory(lib_dir)
        else:
            os.environ['LD_LIBRARY_PATH'] = lib_dir + os.pathsep + os.environ.get('LD_LIBRARY_PATH', '')
        return True
    return False

_load_opus_library()

# 尝试导入 opuslib 用于 OPUS 编码
try:
    import opuslib
    HAS_OPUS = True
except ImportError:
    HAS_OPUS = False
    logger.warning("opuslib 未安装或 opus 库不可用，将使用 PCM 格式")

# 音频参数 (与API要求一致)
SAMPLE_RATE = 16000  # 采样率
CHANNELS = 1         # 单声道
FORMAT = pyaudio.paInt16  # 16位
CHUNK_SIZE = int(SAMPLE_RATE * FRAME_MS / 1000)  # 每帧采样点数


class Microphone:
    """麦克风录音类，支持 PCM 和 OPUS 编码"""
    
    def __init__(self):
        self.audio = None
        self.stream = None
        self.is_recording = False
        self.ws = None
        self.uid = ""
        self.audio_index = 0
        self.send_thread = None
        self._lock = threading.Lock()
        self._running = False
        
        # 音频编码格式
        self.audio_codec = "pcm"
        
        # OPUS 编码器
        self.opus_encoder = None
        
    def start(self, ws, uid, audio_codec="pcm"):
        """初始化麦克风
        
        Args:
            ws: WebSocket 连接
            uid: 用户ID
            audio_codec: 音频编码格式，支持 'pcm' 或 'opus'
        """
        self.ws = ws
        self.uid = uid
        self._running = True
        self.audio_codec = audio_codec
        
        try:
            self.audio = pyaudio.PyAudio()
            
            # 初始化 OPUS 编码器
            if audio_codec == "opus" and HAS_OPUS:
                try:
                    self.opus_encoder = opuslib.Encoder(SAMPLE_RATE, CHANNELS, opuslib.APPLICATION_VOIP)
                    logger.info("[MIC] 🎙️ 麦克风已初始化 (OPUS 编码)")
                except Exception as e:
                    logger.error("[MIC] OPUS 编码器初始化失败: %s，回退到 PCM", str(e))
                    self.audio_codec = "pcm"
                    logger.info("[MIC] 🎙️ 麦克风已初始化 (PCM 编码)")
            else:
                if audio_codec == "opus" and not HAS_OPUS:
                    logger.warning("[MIC] OPUS 不可用，回退到 PCM")
                    self.audio_codec = "pcm"
                logger.info("[MIC] 🎙️ 麦克风已初始化 (%s 编码)", self.audio_codec.upper())
                
            logger.info("[MIC] 💡 按住空格键开始录音，松开结束录音")
        except Exception as e:
            logger.error("[MIC] 麦克风初始化失败: %s", str(e))
            
    def stop(self):
        """停止并释放资源"""
        self._running = False
        self.stop_recording()
        
        if self.audio:
            self.audio.terminate()
            self.audio = None
        logger.info("[MIC] 麦克风已释放")
            
    def start_recording(self):
        """开始录音"""
        with self._lock:
            if self.is_recording or not self._running:
                return
                
            try:
                self.stream = self.audio.open(
                    format=FORMAT,
                    channels=CHANNELS,
                    rate=SAMPLE_RATE,
                    input=True,
                    frames_per_buffer=CHUNK_SIZE
                )
                self.is_recording = True
                self.audio_index = 0
                
                # 启动发送线程
                self.send_thread = threading.Thread(target=self._send_audio_loop, daemon=True)
                self.send_thread.start()
                
                logger.info("[MIC] 🔴 开始录音...")
            except Exception as e:
                logger.error("[MIC] 开启录音失败: %s", str(e))
                self.is_recording = False
                
    def stop_recording(self):
        """停止录音"""
        with self._lock:
            if not self.is_recording:
                return
                
            self.is_recording = False
            
            # 等待发送线程结束
            if self.send_thread and self.send_thread.is_alive():
                self.send_thread.join(timeout=1.0)
                
            if self.stream:
                try:
                    self.stream.stop_stream()
                    self.stream.close()
                except:
                    pass
                self.stream = None
                
            logger.info("[MIC] ⬜ 录音结束，共发送 %d 帧", self.audio_index)
            
    def _send_audio_loop(self):
        """录音并发送音频数据的循环"""
        while self.is_recording and self._running:
            try:
                if self.stream and self.stream.is_active():
                    # 读取音频数据 (PCM)
                    pcm_data = self.stream.read(CHUNK_SIZE, exception_on_overflow=False)
                    
                    if pcm_data and self.ws:
                        # 根据配置选择编码方式
                        if self.audio_codec == "opus" and self.opus_encoder:
                            try:
                                opus_data = self.opus_encoder.encode(pcm_data, CHUNK_SIZE)
                                self._send_audio_frame(opus_data)
                            except Exception as e:
                                logger.error("[MIC] OPUS 编码失败: %s", str(e))
                        else:
                            # 使用 PCM 格式
                            self._send_audio_frame(pcm_data)
            except Exception as e:
                if self.is_recording:
                    logger.error("[MIC] 录音错误: %s", str(e))
                break
                
        # 发送结束标记
        if self.ws and self.audio_index > 0:
            self._send_audio_frame(b'', is_last=True)
                
    def _send_audio_frame(self, data, is_last=False):
        """发送单帧音频数据"""
        try:
            if is_last:
                index = ~self.audio_index  # 取反表示最后一帧
            else:
                index = self.audio_index
                
            audio_base64 = base64.b64encode(data).decode('utf-8')
            params = {
                "mid": str(uuid.uuid4()),
                "contentType": "AUDIO",
                "content": {
                    "audioBase64": audio_base64,
                    "index": index
                },
                "uid": self.uid
            }
            self.ws.send(json.dumps(params))
            
            if not is_last:
                self.audio_index += 1
                if self.audio_index % 10 == 0:  # 每10帧打印一次
                    logger.debug("[MIC] 发送音频帧: %d", self.audio_index)
        except Exception as e:
            logger.error("[MIC] 发送音频失败: %s", str(e))


# 全局实例
_microphone = None


def get_microphone():
    """获取麦克风单例"""
    global _microphone
    if _microphone is None:
        _microphone = Microphone()
    return _microphone
