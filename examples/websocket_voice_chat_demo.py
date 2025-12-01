# -*- coding: utf-8 -*-

"""
语音对话示例 - 支持实时语音对话
参考API文档：https://joyinside.jdcloud.com/docs/#/zh-cn/realtimeVoiceChat/voiceChat

使用方法：
- 按住空格键：开始录音（如果正在播放会打断播放）
- 松开空格键：结束录音，发送给服务端
- 按 Esc 键：退出程序
"""

import json
import threading
import uuid
import websocket
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from auth_token_demo import get_token
from config import BOT_ID
from joy_inside_py.api_config import URL_VOICE_CHAT
from joy_inside_py.event_handler import ping
from joy_inside_py.audio_player import get_audio_player
from joy_inside_py.microphone import get_microphone
from joy_inside_py.audio_recorder import get_audio_recorder
from util.logger import logger

# 键盘监听
try:
    from pynput import keyboard
except ImportError:
    logger.error("请安装 pynput: pip install pynput")
    sys.exit(1)


class WebsocketHandler:
    sessionId = BOT_ID + str(uuid.uuid4())
    requestId = str(uuid.uuid4())
    logger.info("requestId: %s", requestId)
    uid = ""
    audio_player = None
    microphone = None
    audio_recorder = None
    ws = None
    keyboard_listener = None
    space_pressed = False
    
    # 音频配置（从服务端获取或自定义）
    audio_config = {
        "codec": "pcm",      # 输出编码: pcm/mp3/opus
        "sample_rate": 16000, # 采样率
        "channels": 1,        # 声道数
        "bit": 16             # 位深
    }

    def start(self, uid):
        self.uid = uid
        
        # 初始化并启动音频播放器
        self.audio_player = get_audio_player()
        self.audio_player.start()
        
        # 初始化麦克风
        self.microphone = get_microphone()
        
        # 初始化音频录制器
        self.audio_recorder = get_audio_recorder("recorded_audio")
        
        ws_url = "%s?botId=%s&sessionId=%s&requestId=%s" % (URL_VOICE_CHAT, BOT_ID, self.sessionId, self.requestId)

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
        # 发送音频配置（使用 PCM 格式，流式播放更流畅）
        self._send_audio_config(ws)
        
        # 开始发送心跳
        threading.Thread(target=ping, args=(ws, self.uid), daemon=True).start()
        
        # 初始化麦克风
        self.microphone.start(ws, self.uid)
        
        # 启动键盘监听
        self._start_keyboard_listener()
        
        logger.info("=" * 50)
        logger.info("🎙️  语音对话已就绪")
        logger.info("💡 按住空格键说话，松开发送")
        logger.info("💡 按 Esc 退出（会保存录制的音频）")
        logger.info("=" * 50)
        
    def _send_audio_config(self, ws):
        """发送音频配置，设置输出为 PCM 格式"""
        config = {
            "mid": str(uuid.uuid4()),
            "contentType": "CONFIG",
            "content": {
                "audio": {
                    "output": {
                        "codec": "pcm",          # PCM 格式，无头信息，适合流式播放
                        "sampleRate": "16000",   # 采样率 16kHz
                        "frameSizeMs": "60"      # 每帧 60ms
                    }
                }
            },
            "uid": self.uid
        }
        ws.send(json.dumps(config))
        logger.info("[CONFIG] 📤 已发送音频配置: 输出格式=PCM, 采样率=16000")
        
    def _start_keyboard_listener(self):
        """启动键盘监听"""
        def on_press(key):
            # 空格键按下 - 开始录音
            if key == keyboard.Key.space and not self.space_pressed:
                self.space_pressed = True
                # 打断当前播放
                if self.audio_player:
                    self.audio_player.interrupt()
                # 开始录音
                if self.microphone:
                    self.microphone.start_recording()
                    
            # Esc 退出
            elif key == keyboard.Key.esc:
                logger.info("正在退出...")
                if self.ws:
                    self.ws.close()
                return False  # 停止监听
                
        def on_release(key):
            # 空格键松开 - 停止录音
            if key == keyboard.Key.space:
                self.space_pressed = False
                if self.microphone:
                    self.microphone.stop_recording()
                    
        self.keyboard_listener = keyboard.Listener(
            on_press=on_press,
            on_release=on_release
        )
        self.keyboard_listener.start()

    def on_message(self, ws, message):
        try:
            data = json.loads(message)
            content_type = data.get("contentType")
            
            # 处理 TTS 音频数据
            if content_type == "TTS":
                content = data.get("content", {})
                audio_base64 = content.get("audioBase64", "")
                audio_format = content.get("audioAue", "mp3")
                is_finish = content.get("finish", False)
                
                if audio_base64:
                    # 播放音频
                    if self.audio_player:
                        self.audio_player.add_audio(audio_base64, audio_format)
                    # 录制音频
                    if self.audio_recorder:
                        self.audio_recorder.add_audio(audio_base64, audio_format)
                    audio_len = len(audio_base64) if audio_base64 else 0
                    logger.info("[TTS] 音频数据: %d字节, 格式: %s, 结束: %s", audio_len, audio_format, is_finish)
                elif is_finish:
                    logger.info("[TTS] 音频流结束")
                    
            # 处理事件
            elif content_type == "EVENT":
                content = data.get("content", {})
                event_type = content.get("eventType", "")
                
                if event_type == "CALL_AGENT_INTERRUPTED":
                    if self.audio_player:
                        self.audio_player.interrupt()
                    logger.info("[EVENT] 🔇 打断播放")
                    
                elif event_type == "TTS_SENTENCE_START":
                    event_data = content.get("eventData", {})
                    text = event_data.get("text", "")
                    logger.info("[字幕] 📝 %s", text)
                    
                elif event_type == "CALL_AGENT_START_EVENT":
                    event_data = content.get("eventData", {})
                    input_text = event_data.get("input", "")
                    logger.info("[EVENT] 🎯 智能体开始处理: %s", input_text)
                    
                elif event_type == "TTS_COMPLETE":
                    logger.info("[EVENT] ✅ TTS完成")
                    # 刷新音频缓冲，播放剩余数据
                    if self.audio_player:
                        self.audio_player.flush()
                    # 保存当前对话轮次的音频
                    if self.audio_recorder:
                        self.audio_recorder.save_session()
                        
                elif event_type == "COMPLETE":
                    logger.info("[EVENT] ✅ 对话轮次完成")
                    
                elif event_type == "CFG_BOT_EVENT":
                    # 服务端默认配置
                    event_data = content.get("eventData", {})
                    tts_config = event_data.get("tts", {})
                    self.audio_config["codec"] = tts_config.get("aue", "mp3")
                    self.audio_config["sample_rate"] = int(tts_config.get("sr", "16000"))
                    self.audio_config["channels"] = tts_config.get("channels", 1)
                    self.audio_config["bit"] = tts_config.get("bit", 16)
                    
                    logger.info("[EVENT] ⚙️ 服务端配置: 格式=%s, 采样率=%s, 声道=%d, 位深=%d", 
                               self.audio_config["codec"], 
                               self.audio_config["sample_rate"],
                               self.audio_config["channels"],
                               self.audio_config["bit"])
                    
                    # 如果不是 PCM，发送配置请求切换为 PCM
                    if self.audio_config["codec"] != "pcm":
                        self._send_audio_config(ws)
                        
                elif event_type == "SERVER_VOICE_CHAT_UPDATED":
                    # 配置更新确认
                    event_data = content.get("eventData", {})
                    audio_output = event_data.get("audio", {}).get("output", {})
                    if audio_output.get("codec"):
                        self.audio_config["codec"] = audio_output.get("codec")
                    if audio_output.get("sampleRate"):
                        self.audio_config["sample_rate"] = int(audio_output.get("sampleRate"))
                    logger.info("[EVENT] ✅ 配置已更新: 格式=%s, 采样率=%s", 
                               self.audio_config["codec"], 
                               self.audio_config["sample_rate"])
                               
                elif event_type == "EMPTY_CONTENT":
                    logger.debug("[EVENT] 未识别到有效内容")
                    
                else:
                    logger.debug("[EVENT] %s", event_type)
                    
            # 处理 ASR 识别结果
            elif content_type == "ASR":
                content = data.get("content", {})
                text = content.get("text", "")
                text_type = content.get("textType", "")
                if text:
                    logger.info("[ASR] 🎤 识别: %s", text)
                
            # 处理智能体文本回复
            elif content_type == "AGENT":
                content = data.get("content", {})
                text_content = content.get("content", "")
                finish_reason = content.get("finishReason", "")
                if text_content:
                    logger.info("[AGENT] 🤖 回复: %s", text_content)
                    
            # 处理智能体主动回复
            elif content_type == "ACTIVITY":
                content = data.get("content", {})
                text_content = content.get("content", "")
                if text_content:
                    logger.info("[ACTIVITY] 💬 主动回复: %s", text_content)
                    
            # 处理心跳响应
            elif content_type == "PONG":
                pass  # 心跳响应不打印
                
            # 其他消息类型
            else:
                logger.debug("[%s] %s", content_type, message[:200] if len(message) > 200 else message)
                    
        except json.JSONDecodeError:
            logger.warning("无法解析消息: %s", message[:100])
        except Exception as e:
            logger.error("处理消息出错: %s", str(e))

    def on_error(self, ws, error):
        logger.error("Error: %s", error)

    def on_close(self, ws, close_status_code, close_msg):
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
    handler = WebsocketHandler()
    handler.start(userId)
