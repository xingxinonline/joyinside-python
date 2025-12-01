# -*- coding: utf-8 -*-

"""
自由对话模式示例 - 支持 VAD 自动语音活动检测 (OPUS 格式)

与手动模式不同，自由对话模式：
1. 云端支持 VAD（语音活动检测）+ ASR，无需手动控制录音开始/结束
2. 收到 CALL_AGENT_INTERRUPTED 事件时自动打断播放
3. 需要设备端支持 AEC（回声消除）以获得更好体验

音频格式：OPUS
- 上行：OPUS 编码，16kHz，单声道，60ms 帧
- 下行：OPUS 编码，16kHz，单声道，60ms 帧
- OPUS 格式相比 PCM 大幅减少带宽占用

参考API文档：https://joyinside.jdcloud.com/docs/#/zh-cn/realtimeVoiceChat/voiceChat

使用方法：
- 程序启动后自动开始录音，直接说话即可
- 云端 VAD 自动检测语音活动
- 按 Q 键：静音/取消静音麦克风
- 按 Esc 键：退出程序
"""

import json
import threading
import uuid
import websocket
import sys
import os
import time
import base64
import platform
import pyaudio

# 获取项目根目录
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(PROJECT_ROOT)

# 加载本地 libopus 库（在导入 opuslib 之前）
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
        arch = 'x64'  # 默认
    
    # 确定库路径
    if system == 'windows':
        lib_path = os.path.join(PROJECT_ROOT, 'libs', 'libopus', 'win', arch, 'opus.dll')
    elif system == 'darwin':
        lib_path = os.path.join(PROJECT_ROOT, 'libs', 'libopus', 'mac', arch, 'libopus.dylib')
    else:  # linux
        lib_path = os.path.join(PROJECT_ROOT, 'libs', 'libopus', 'linux', arch, 'libopus.so')
    
    if os.path.exists(lib_path):
        # 将库所在目录添加到系统路径
        lib_dir = os.path.dirname(lib_path)
        if system == 'windows':
            os.environ['PATH'] = lib_dir + os.pathsep + os.environ.get('PATH', '')
            # Windows 还需要添加到 DLL 搜索路径
            if hasattr(os, 'add_dll_directory'):
                os.add_dll_directory(lib_dir)
        else:
            os.environ['LD_LIBRARY_PATH'] = lib_dir + os.pathsep + os.environ.get('LD_LIBRARY_PATH', '')
        return lib_path
    return None

# 加载 opus 库
opus_lib_path = load_opus_library()
if opus_lib_path:
    print(f"✅ 已加载 opus 库: {opus_lib_path}")

# OPUS 编解码支持
HAS_OPUS = False
try:
    import opuslib
    HAS_OPUS = True
    print("✅ OPUS 编解码库初始化成功")
except Exception as e:
    print(f"⚠️ OPUS 库加载失败: {e}")
    print("💡 将使用 PCM 格式")
from auth_token_demo import get_token
from config import BOT_ID
from joy_inside_py.api_config import URL_VOICE_CHAT
from joy_inside_py.event_handler import ping
from joy_inside_py.audio_player import get_audio_player
from joy_inside_py.audio_recorder import get_audio_recorder
from util.logger import logger

# 键盘监听
try:
    from pynput import keyboard
except ImportError:
    logger.error("请安装 pynput: pip install pynput")
    sys.exit(1)

# 音频参数 (与API要求一致)
SAMPLE_RATE = 16000  # 采样率
CHANNELS = 1         # 单声道
FORMAT = pyaudio.paInt16  # 16位
FRAME_MS = 60        # 帧时长 60ms
CHUNK_SIZE = int(SAMPLE_RATE * FRAME_MS / 1000)  # 每帧采样点数 (60ms = 960 samples)

# 音频编码格式：优先使用 OPUS，不可用时回退到 PCM
AUDIO_CODEC = "opus" if HAS_OPUS else "pcm"

# 音频录制开关：是否录制 TTS 音频到本地文件（默认关闭）
ENABLE_AUDIO_RECORDING = False


class ContinuousMicrophone:
    """
    持续录音麦克风 - 用于自由对话模式
    始终保持录音状态，实时流式发送音频数据
    支持 OPUS（优先）和 PCM 格式
    """
    
    def __init__(self):
        self.audio = None
        self.stream = None
        self.ws = None
        self.uid = ""
        self.audio_index = 0
        self.send_thread = None
        self._running = False
        self._muted = False  # 静音状态
        self._lock = threading.Lock()
        
        # OPUS 编码器 (仅在 OPUS 可用时初始化)
        self.opus_encoder = None
        if HAS_OPUS:
            try:
                self.opus_encoder = opuslib.Encoder(SAMPLE_RATE, CHANNELS, opuslib.APPLICATION_VOIP)
                logger.info("[MIC] OPUS 编码器已初始化")
            except Exception as e:
                logger.error("[MIC] OPUS 编码器初始化失败: %s", str(e))
        
    def start(self, ws, uid):
        """开始持续录音"""
        self.ws = ws
        self.uid = uid
        self._running = True
        self._muted = False
        self.audio_index = 0
        
        try:
            self.audio = pyaudio.PyAudio()
            self.stream = self.audio.open(
                format=FORMAT,
                channels=CHANNELS,
                rate=SAMPLE_RATE,
                input=True,
                frames_per_buffer=CHUNK_SIZE
            )
            
            # 启动发送线程
            self.send_thread = threading.Thread(target=self._send_audio_loop, daemon=True)
            self.send_thread.start()
            
            logger.info("[MIC] 🎙️ 麦克风已启动，持续录音中...")
        except Exception as e:
            logger.error("[MIC] 麦克风初始化失败: %s", str(e))
            
    def stop(self):
        """停止录音"""
        self._running = False
        
        if self.send_thread and self.send_thread.is_alive():
            self.send_thread.join(timeout=1.0)
            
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
            
        logger.info("[MIC] 🎙️ 麦克风已停止")
        
    def toggle_mute(self):
        """切换静音状态"""
        with self._lock:
            self._muted = not self._muted
            if self._muted:
                logger.info("[MIC] 🔇 麦克风已静音")
            else:
                logger.info("[MIC] 🔊 麦克风已取消静音")
        return self._muted
        
    def is_muted(self):
        """获取静音状态"""
        return self._muted
        
    def _send_audio_loop(self):
        """持续录音并发送音频数据（支持 PCM 和 OPUS）"""
        frame_duration = FRAME_MS / 1000.0  # 帧时长（秒）
        
        while self._running:
            try:
                if self.stream and self.stream.is_active():
                    # 读取音频数据 (PCM)
                    pcm_data = self.stream.read(CHUNK_SIZE, exception_on_overflow=False)
                    
                    if pcm_data and self.ws and not self._muted:
                        # 根据配置选择编码方式
                        if AUDIO_CODEC == "opus" and self.opus_encoder:
                            try:
                                opus_data = self.opus_encoder.encode(pcm_data, CHUNK_SIZE)
                                self._send_audio_frame(opus_data)
                            except Exception as e:
                                logger.error("[MIC] OPUS 编码失败: %s", str(e))
                        else:
                            # 使用 PCM 格式
                            self._send_audio_frame(pcm_data)
                        
                    # 控制发送间隔，与音频时长一致
                    time.sleep(frame_duration * 0.8)  # 稍快一点，避免累积延迟
                    
            except Exception as e:
                if self._running:
                    logger.error("[MIC] 录音错误: %s", str(e))
                break
                
    def _send_audio_frame(self, data):
        """发送单帧音频数据"""
        try:
            self.audio_index += 1
            audio_base64 = base64.b64encode(data).decode('utf-8')
            
            params = {
                "mid": str(uuid.uuid4()),
                "contentType": "AUDIO",
                "content": {
                    "audioBase64": audio_base64,
                    "index": self.audio_index
                },
                "uid": self.uid
            }
            self.ws.send(json.dumps(params))
            
            if self.audio_index % 50 == 0:  # 每50帧打印一次
                logger.debug("[MIC] 发送音频帧: %d", self.audio_index)
                
        except Exception as e:
            logger.error("[MIC] 发送音频失败: %s", str(e))


class FreeVoiceChatHandler:
    """自由对话模式 WebSocket 处理器"""
    
    def __init__(self):
        self.sessionId = BOT_ID + str(uuid.uuid4())
        self.requestId = str(uuid.uuid4())
        logger.info("requestId: %s", self.requestId)
        self.uid = ""
        self.audio_player = None
        self.microphone = None
        self.audio_recorder = None
        self.ws = None
        self.keyboard_listener = None
        
        # 音频配置（从服务端获取或自定义）
        self.audio_config = {
            "codec": "pcm",
            "sample_rate": 16000,
            "channels": 1,
            "bit": 16
        }
        
        # 当前对话状态
        self.is_agent_speaking = False  # 智能体是否正在说话
        self.current_round_id = None    # 当前对话轮次ID

    def start(self, uid):
        """启动自由对话"""
        self.uid = uid
        
        # 初始化并启动音频播放器
        self.audio_player = get_audio_player()
        self.audio_player.start()
        
        # 初始化持续录音麦克风
        self.microphone = ContinuousMicrophone()
        
        # 初始化音频录制器（根据开关控制）
        if ENABLE_AUDIO_RECORDING:
            self.audio_recorder = get_audio_recorder("recorded_audio")
            logger.info("[RECORDER] 📼 音频录制已启用")
        else:
            self.audio_recorder = None
        
        # 注意：自由对话模式不需要 needManualCall 参数（默认就是自由对话模式）
        ws_url = "%s?botId=%s&sessionId=%s&requestId=%s" % (
            URL_VOICE_CHAT, BOT_ID, self.sessionId, self.requestId
        )

        self.ws = websocket.WebSocketApp(
            ws_url,
            header=[f"Authorization: Bearer " + get_token()],
            on_open=self.on_open,
            on_message=self.on_message,
            on_error=self.on_error,
            on_close=self.on_close
        )
        self.ws.run_forever()

    def on_open(self, ws):
        """连接建立回调"""
        # 发送音频配置（使用 PCM 格式，流式播放更流畅）
        self._send_audio_config(ws)
        
        # 开始发送心跳
        threading.Thread(target=ping, args=(ws, self.uid), daemon=True).start()
        
        # 启动持续录音
        self.microphone.start(ws, self.uid)
        
        # 启动键盘监听
        self._start_keyboard_listener()
        
        logger.info("=" * 60)
        logger.info("🎙️  自由对话模式已就绪")
        logger.info("=" * 60)
        logger.info("💡 特点: 云端 VAD 自动检测语音，无需手动控制")
        logger.info("💡 直接说话即可，系统会自动识别并回复")
        logger.info("💡 当你开始说话时，会自动打断正在播放的回复")
        logger.info("-" * 60)
        logger.info("📌 按 Q 键: 静音/取消静音麦克风")
        logger.info("📌 按 Esc 键: 退出程序")
        logger.info("=" * 60)
        
    def _send_audio_config(self, ws):
        """发送音频配置，根据 AUDIO_CODEC 设置上下行格式"""
        if AUDIO_CODEC == "opus":
            input_config = {
                "codec": "opus",
                "sampleRate": "16000",
                "frameSize": str(CHUNK_SIZE * 2)  # opus 帧字节数 (samples * 2 bytes)
            }
            output_config = {
                "codec": "opus",
                "sampleRate": "16000",
                "frameSizeMs": "60"
            }
            config_desc = "OPUS/16kHz/60ms"
        else:
            input_config = {
                "codec": "pcm",
                "sampleRate": "16000"
            }
            output_config = {
                "codec": "pcm",
                "sampleRate": "16000",
                "frameSizeMs": "60"
            }
            config_desc = "PCM/16kHz/60ms"
            
        config = {
            "mid": str(uuid.uuid4()),
            "contentType": "EVENT",
            "uid": self.uid,
            "content": {
                "eventType": "CLIENT_VOICE_CHAT_UPDATE",
                "eventData": {
                    "audio": {
                        "binary": False,
                        "input": input_config,
                        "output": output_config,
                        "timbre": {
                            "voiceSpeed": 1.0,
                            "voiceVolume": 1.0
                        }
                    }
                }
            }
        }
        ws.send(json.dumps(config))
        logger.info("[CONFIG] 📤 已发送音频配置: 输入=%s, 输出=%s", config_desc, config_desc)
        
    def _start_keyboard_listener(self):
        """启动键盘监听"""
        def on_press(key):
            try:
                # Q 键切换静音
                if hasattr(key, 'char') and key.char == 'q':
                    if self.microphone:
                        self.microphone.toggle_mute()
                        
                # Esc 退出
                elif key == keyboard.Key.esc:
                    logger.info("正在退出...")
                    if self.ws:
                        self.ws.close()
                    return False
            except AttributeError:
                pass
                
        self.keyboard_listener = keyboard.Listener(on_press=on_press)
        self.keyboard_listener.start()

    def on_message(self, ws, message):
        """处理服务端消息"""
        try:
            data = json.loads(message)
            content_type = data.get("contentType")
            
            # 处理 TTS 音频数据
            if content_type == "TTS":
                content = data.get("content", {})
                audio_base64 = content.get("audioBase64", "")
                audio_format = content.get("audioAue", "mp3")
                is_finish = content.get("finish", False)
                round_id = content.get("roundId", "")
                
                if round_id:
                    self.current_round_id = round_id
                    self.is_agent_speaking = True
                
                if audio_base64:
                    # 播放音频
                    if self.audio_player:
                        self.audio_player.add_audio(audio_base64, audio_format)
                    # 录制音频
                    if self.audio_recorder:
                        self.audio_recorder.add_audio(audio_base64, audio_format)
                    audio_len = len(audio_base64) if audio_base64 else 0
                    logger.debug("[TTS] 音频数据: %d字节, 格式: %s", audio_len, audio_format)
                elif is_finish:
                    logger.info("[TTS] 音频流结束")
                    
            # 处理事件
            elif content_type == "EVENT":
                content = data.get("content", {})
                event_type = content.get("eventType", "")
                
                # 云端打断事件 - 自由对话模式的核心
                if event_type == "CALL_AGENT_INTERRUPTED":
                    self.is_agent_speaking = False
                    if self.audio_player:
                        self.audio_player.interrupt()
                    logger.info("[EVENT] 🔇 检测到语音输入，打断播放")
                    
                elif event_type == "TTS_SENTENCE_START":
                    event_data = content.get("eventData", {})
                    text = event_data.get("text", "")
                    logger.info("[字幕] 📝 %s", text)
                    
                elif event_type == "CALL_AGENT_START_EVENT":
                    event_data = content.get("eventData", {})
                    input_text = event_data.get("input", "")
                    self.is_agent_speaking = True
                    logger.info("[EVENT] 🎯 智能体开始处理: %s", input_text)
                    
                elif event_type == "TTS_COMPLETE":
                    logger.info("[EVENT] ✅ TTS完成")
                    self.is_agent_speaking = False
                    # 刷新音频缓冲
                    if self.audio_player:
                        self.audio_player.flush()
                    # 保存当前对话轮次的音频
                    if self.audio_recorder:
                        self.audio_recorder.save_session()
                        
                elif event_type == "COMPLETE":
                    self.is_agent_speaking = False
                    logger.info("[EVENT] ✅ 对话轮次完成")
                    
                elif event_type == "CFG_BOT_EVENT":
                    event_data = content.get("eventData", {})
                    tts_config = event_data.get("tts", {})
                    timbre = event_data.get("timbre", {})
                    
                    self.audio_config["codec"] = tts_config.get("aue", "mp3")
                    self.audio_config["sample_rate"] = int(tts_config.get("sr", "16000"))
                    self.audio_config["channels"] = tts_config.get("channels", 1)
                    self.audio_config["bit"] = tts_config.get("bit", 16)
                    
                    voice_name = timbre.get("voiceName", "默认")
                    voice_speed = timbre.get("voiceSpeed", 1.0)
                    
                    logger.info("[EVENT] ⚙️ 服务端配置: 格式=%s, 采样率=%s, 音色=%s, 语速=%.1f", 
                               self.audio_config["codec"], 
                               self.audio_config["sample_rate"],
                               voice_name,
                               voice_speed)
                               
                elif event_type == "SERVER_VOICE_CHAT_UPDATED":
                    event_data = content.get("eventData", {})
                    logger.info("[EVENT] ✅ 配置已更新: %s", json.dumps(event_data, ensure_ascii=False))
                    
                elif event_type == "EMPTY_CONTENT":
                    logger.debug("[EVENT] 未识别到有效内容")
                    
                elif event_type == "USER_AUDIT_FAIL":
                    logger.warning("[EVENT] ⚠️ 输入内容命中审核")
                    
                elif event_type == "REPEAT_CLIENT_SESSION":
                    logger.error("[EVENT] ❌ 设备互踢，同一 botId 只能建立一个连接")
                    
                elif event_type == "ACTIVITY":
                    # 智能体主动回复
                    event_data = content.get("eventData", {})
                    logger.info("[EVENT] 💬 智能体主动回复")
                    
                else:
                    logger.debug("[EVENT] %s", event_type)
                    
            # 处理 ASR 识别结果
            elif content_type == "ASR":
                content = data.get("content", {})
                text = content.get("text", "")
                text_type = content.get("textType", "")  # IS_FINAL 或其他
                lang = content.get("lang", "")
                
                if text:
                    if text_type == "IS_FINAL":
                        logger.info("[ASR] 🎤 最终识别: %s", text)
                    else:
                        logger.info("[ASR] 🎤 识别中: %s", text)
                
            # 处理智能体文本回复
            elif content_type == "AGENT":
                content = data.get("content", {})
                text_content = content.get("content", "")
                finish_reason = content.get("finishReason", "")
                
                if text_content:
                    logger.info("[AGENT] 🤖 %s", text_content)
                    
                if finish_reason:
                    if finish_reason == "stop":
                        logger.debug("[AGENT] 输出结束")
                    elif finish_reason == "error":
                        logger.warning("[AGENT] ⚠️ 输出遇到错误")
                    elif finish_reason == "audit":
                        logger.warning("[AGENT] ⚠️ 内容被安全审核过滤")
                    
            # 处理智能体主动回复
            elif content_type == "ACTIVITY":
                content = data.get("content", {})
                text_content = content.get("content", "")
                if text_content:
                    logger.info("[ACTIVITY] 💬 主动回复: %s", text_content)
                    
            # 处理心跳响应
            elif content_type == "PONG":
                pass
                
            # 其他消息类型
            else:
                logger.debug("[%s] %s", content_type, message[:200] if len(message) > 200 else message)
                    
        except json.JSONDecodeError:
            logger.warning("无法解析消息: %s", message[:100])
        except Exception as e:
            logger.error("处理消息出错: %s", str(e))

    def on_error(self, ws, error):
        """错误回调"""
        logger.error("WebSocket Error: %s", error)

    def on_close(self, ws, close_status_code, close_msg):
        """连接关闭回调"""
        logger.warning("WebSocket closed: %s, %s", close_status_code, close_msg)
        
        # 停止键盘监听
        if self.keyboard_listener:
            self.keyboard_listener.stop()
            
        # 停止麦克风
        if self.microphone:
            self.microphone.stop()
            
        # 停止音频播放
        if self.audio_player:
            self.audio_player.stop()
            
        # 保存所有录制的音频
        if self.audio_recorder:
            stats = self.audio_recorder.get_stats()
            logger.info("[RECORDER] 📊 录制统计: %d个片段, %d字节, %d个对话", 
                       stats["total_chunks"], stats["total_size"], stats["session_count"])
            self.audio_recorder.save_all()


if __name__ == "__main__":
    userId = str(uuid.uuid4())
    handler = FreeVoiceChatHandler()
    handler.start(userId)
