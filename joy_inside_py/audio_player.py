# -*- coding: utf-8 -*-
"""
音频播放器模块
用于播放从 WebSocket 接收到的 TTS 音频数据

使用 pyaudio 实现流式播放：
- PCM 格式：直接写入音频流，无缝拼接
- MP3 格式：累积分片后批量解码为 PCM 播放（解决流式 MP3 分片无法单独解码的问题）
- OPUS 格式：实时解码为 PCM 播放，低延迟
"""

import base64
import io
import os
import platform
import queue
import threading
import time
import pyaudio
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from util.logger import logger

# 尝试导入 pydub 用于 MP3 解码
try:
    from pydub import AudioSegment
    HAS_PYDUB = True
except ImportError:
    HAS_PYDUB = False
    logger.warning("pydub 未安装，MP3 格式将无法播放")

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

# 尝试导入 opuslib 用于 OPUS 解码
try:
    import opuslib
    HAS_OPUS = True
except ImportError:
    HAS_OPUS = False
    logger.warning("opuslib 未安装或 opus 库不可用，OPUS 格式将无法播放")


class AudioPlayer:
    """
    音频播放器，使用 pyaudio 实现流式播放
    
    优化策略：
    1. 预缓冲：收到一定数量的音频帧后再开始播放，抵抗网络抖动
    2. 动态缓冲：根据队列深度动态调整播放策略
    """
    
    # 预缓冲配置
    PREBUFFER_FRAMES = 3      # 开始播放前预缓冲的帧数（3帧 = 180ms）
    MIN_BUFFER_FRAMES = 1     # 最小缓冲帧数，低于此值暂停等待
    
    def __init__(self, sample_rate=16000, channels=1, sample_width=2):
        self.sample_rate = sample_rate
        self.channels = channels
        self.sample_width = sample_width  # 16-bit = 2 bytes
        
        self.audio = None
        self.stream = None
        self.pcm_queue = queue.Queue()  # PCM 数据队列
        
        # MP3 累积解码相关
        self.mp3_chunks = []              # MP3 分片列表
        self.mp3_chunks_lock = threading.Lock()
        self.mp3_pending = threading.Event()   # 有待解码的 MP3 数据
        self.mp3_finish = threading.Event()    # 当前句子的 MP3 已收完
        self.mp3_first_chunk_time = None       # 首个分片到达时间
        
        # OPUS 解码器
        self.opus_decoder = None
        if HAS_OPUS:
            try:
                self.opus_decoder = opuslib.Decoder(sample_rate, channels)
                logger.info("OPUS 解码器已初始化")
            except Exception as e:
                logger.error("OPUS 解码器初始化失败: %s", str(e))
        
        self.play_thread = None
        self.decode_thread = None
        self._stop_event = threading.Event()
        self._interrupted = threading.Event()
        
        # 播放状态
        self._playing = False             # 是否正在播放
        self._prebuffering = True         # 是否在预缓冲阶段
        self._stream_started = False      # 当前音频流是否已开始
        
    def start(self):
        """启动播放器"""
        self._stop_event.clear()
        self._interrupted.clear()
        self.mp3_pending.clear()
        self.mp3_finish.clear()
        
        # 重置播放状态
        self._playing = False
        self._prebuffering = True
        self._stream_started = False
        
        # 清空 MP3 分片
        with self.mp3_chunks_lock:
            self.mp3_chunks = []
            self.mp3_first_chunk_time = None
        
        try:
            self.audio = pyaudio.PyAudio()
            self.stream = self.audio.open(
                format=pyaudio.paInt16,
                channels=self.channels,
                rate=self.sample_rate,
                output=True,
                frames_per_buffer=1920  # 60ms @ 16kHz，与 OPUS 帧对齐
            )
            
            # 启动播放线程
            self.play_thread = threading.Thread(target=self._play_loop, daemon=True)
            self.play_thread.start()
            
            # 启动 MP3 解码线程
            self.decode_thread = threading.Thread(target=self._mp3_decode_loop, daemon=True)
            self.decode_thread.start()
            
            logger.info("音频播放器已启动 (预缓冲 %d 帧)", self.PREBUFFER_FRAMES)
        except Exception as e:
            logger.error("音频播放器启动失败: %s", str(e))
        
    def stop(self):
        """停止播放器"""
        self._stop_event.set()
        self.mp3_pending.set()  # 唤醒解码线程使其退出
        
        # 清空队列
        while not self.pcm_queue.empty():
            try:
                self.pcm_queue.get_nowait()
            except queue.Empty:
                break
                
        # 关闭音频流
        if self.stream:
            try:
                self.stream.stop_stream()
                self.stream.close()
            except:
                pass
            self.stream = None
            
        if self.audio:
            try:
                self.audio.terminate()
            except:
                pass
            self.audio = None
            
        logger.info("音频播放器已停止")
        
    def add_audio(self, audio_base64: str, audio_format: str = "pcm"):
        """添加音频数据"""
        if not audio_base64:
            return
            
        try:
            audio_data = base64.b64decode(audio_base64)
            
            if audio_format == "pcm":
                # PCM 直接加入队列
                self.pcm_queue.put(audio_data)
            elif audio_format == "opus":
                # OPUS 实时解码
                if self.opus_decoder and HAS_OPUS:
                    try:
                        # OPUS 帧大小：60ms @ 16kHz = 960 samples
                        frame_size = int(self.sample_rate * 60 / 1000)
                        pcm_data = self.opus_decoder.decode(audio_data, frame_size)
                        if pcm_data:
                            self.pcm_queue.put(pcm_data)
                            logger.debug("OPUS 解码完成: %d 字节 -> %d 字节 PCM", len(audio_data), len(pcm_data))
                    except Exception as e:
                        logger.error("OPUS 解码失败: %s", str(e))
                else:
                    logger.warning("OPUS 解码器不可用")
            elif audio_format == "mp3":
                # MP3 累积分片，等待批量解码
                with self.mp3_chunks_lock:
                    if not self.mp3_chunks:
                        self.mp3_first_chunk_time = time.time()  # 记录首个分片时间
                    self.mp3_chunks.append(audio_data)
                self.mp3_pending.set()  # 通知解码线程有新数据
            else:
                logger.warning("不支持的音频格式: %s", audio_format)
                
        except Exception as e:
            logger.error("处理音频数据失败: %s", str(e))
            
    def _mp3_decode_loop(self):
        """MP3 解码循环 - 累积分片后批量解码"""
        if not HAS_PYDUB:
            logger.warning("pydub 未安装，MP3 解码线程退出")
            return
            
        while not self._stop_event.is_set():
            # 等待有数据或 finish 信号（缩短等待时间）
            self.mp3_pending.wait(timeout=0.02)
            
            if self._stop_event.is_set():
                break
                
            # 如果被打断，清空缓冲
            if self._interrupted.is_set():
                with self.mp3_chunks_lock:
                    self.mp3_chunks = []
                    self.mp3_first_chunk_time = None
                self.mp3_pending.clear()
                self.mp3_finish.clear()
                continue
            
            # 检查是否应该解码
            should_decode = False
            chunks_to_decode = []
            
            with self.mp3_chunks_lock:
                total_size = sum(len(c) for c in self.mp3_chunks)
                time_elapsed = 0
                if self.mp3_first_chunk_time:
                    time_elapsed = time.time() - self.mp3_first_chunk_time
                
                # 解码条件：累积超过 4KB 或等待超过 150ms 或收到 finish 信号
                if (total_size >= 4000 or 
                    time_elapsed >= 0.15 or 
                    (self.mp3_finish.is_set() and self.mp3_chunks)):
                    if self.mp3_chunks:
                        should_decode = True
                        chunks_to_decode = self.mp3_chunks[:]
                        self.mp3_chunks = []
                        self.mp3_first_chunk_time = None
                    
            if should_decode and chunks_to_decode:
                self._decode_mp3_chunks(chunks_to_decode)
                
            # 重置标志
            if self.mp3_finish.is_set():
                self.mp3_finish.clear()
            self.mp3_pending.clear()
            
    def _decode_mp3_chunks(self, chunks: list):
        """解码一批 MP3 分片"""
        if not chunks or not HAS_PYDUB:
            return
            
        try:
            # 合并所有分片
            mp3_data = b''.join(chunks)
            
            # 使用 pydub 解码
            audio = AudioSegment.from_mp3(io.BytesIO(mp3_data))
            
            # 转换为目标格式
            audio = audio.set_frame_rate(self.sample_rate)
            audio = audio.set_channels(self.channels)
            audio = audio.set_sample_width(self.sample_width)
            
            # 加入播放队列
            pcm_data = audio.raw_data
            if pcm_data:
                self.pcm_queue.put(pcm_data)
                logger.debug("MP3 解码完成: %d 字节 -> %d 字节 PCM", len(mp3_data), len(pcm_data))
                
        except Exception as e:
            logger.error("MP3 解码失败 (%d 字节): %s", len(b''.join(chunks)), str(e))
            
    def _play_loop(self):
        """
        播放循环 - 从队列读取 PCM 数据并写入音频流
        
        优化：预缓冲机制，先积累一定帧数再开始播放，避免因网络抖动导致的卡顿
        """
        while not self._stop_event.is_set():
            try:
                # 检查是否被打断
                if self._interrupted.is_set():
                    self._interrupted.clear()
                    self._prebuffering = True  # 重新进入预缓冲
                    self._stream_started = False
                    continue
                
                queue_size = self.pcm_queue.qsize()
                
                # 预缓冲阶段：等待积累足够的帧
                if self._prebuffering:
                    if queue_size >= self.PREBUFFER_FRAMES:
                        self._prebuffering = False
                        self._stream_started = True
                        logger.debug("预缓冲完成，开始播放 (缓冲 %d 帧)", queue_size)
                    else:
                        # 等待更多数据
                        time.sleep(0.01)
                        continue
                
                # 播放阶段
                if queue_size == 0:
                    # 队列空了，短暂等待
                    time.sleep(0.005)
                    continue
                    
                # 从队列获取数据
                pcm_data = self.pcm_queue.get(timeout=0.05)
                
                # 写入音频流
                if self.stream and pcm_data:
                    # 检查是否被打断
                    if self._interrupted.is_set():
                        continue
                    self.stream.write(pcm_data)
                    
            except queue.Empty:
                continue
            except Exception as e:
                if not self._stop_event.is_set():
                    logger.error("播放出错: %s", str(e))
                    
    def flush(self):
        """刷新 - 通知 MP3 解码器处理剩余数据，并取消预缓冲等待"""
        self.mp3_finish.set()
        self.mp3_pending.set()
        # 如果还在预缓冲，立即开始播放剩余数据
        if self._prebuffering and self.pcm_queue.qsize() > 0:
            self._prebuffering = False
            logger.debug("Flush: 取消预缓冲，播放剩余 %d 帧", self.pcm_queue.qsize())
            
    def interrupt(self):
        """打断当前播放"""
        # 设置打断标志
        self._interrupted.set()
        
        # 重置播放状态
        self._prebuffering = True
        self._stream_started = False
        
        # 清空 MP3 分片
        with self.mp3_chunks_lock:
            self.mp3_chunks = []
            self.mp3_first_chunk_time = None
        self.mp3_finish.clear()
        
        # 清空 PCM 队列
        while not self.pcm_queue.empty():
            try:
                self.pcm_queue.get_nowait()
            except queue.Empty:
                break
        
        # 重置 OPUS 解码器（清除内部状态，避免下次解码时产生杂音）
        if HAS_OPUS and self.opus_decoder is not None:
            try:
                self.opus_decoder = opuslib.Decoder(self.sample_rate, self.channels)
                logger.debug("OPUS 解码器已重置")
            except Exception as e:
                logger.error("OPUS 解码器重置失败: %s", str(e))
                
        logger.info("音频播放已被打断")


# 全局播放器实例
_player = None


def get_audio_player() -> AudioPlayer:
    """获取全局音频播放器实例"""
    global _player
    if _player is None:
        _player = AudioPlayer()
    return _player
