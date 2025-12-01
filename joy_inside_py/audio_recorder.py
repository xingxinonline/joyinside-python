# -*- coding: utf-8 -*-
"""
音频录制模块
将收到的所有TTS音频数据保存为完整文件
"""

import base64
import os
import time
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from util.logger import logger


class AudioRecorder:
    """音频录制器 - 保存收到的TTS音频"""
    
    def __init__(self, output_dir="recorded_audio"):
        self.output_dir = output_dir
        self.audio_chunks = []  # 存储音频片段 [(data, format), ...]
        self.current_session_chunks = []  # 当前对话轮次的音频
        self.session_count = 0
        self._ensure_output_dir()
        
    def _ensure_output_dir(self):
        """确保输出目录存在"""
        if not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir)
            logger.info("[RECORDER] 📁 创建录制目录: %s", self.output_dir)
            
    def add_audio(self, audio_base64: str, audio_format: str = "mp3"):
        """添加音频数据"""
        try:
            audio_data = base64.b64decode(audio_base64)
            self.audio_chunks.append((audio_data, audio_format))
            self.current_session_chunks.append((audio_data, audio_format))
        except Exception as e:
            logger.error("[RECORDER] 解码音频失败: %s", str(e))
            
    def save_session(self):
        """保存当前对话轮次的音频"""
        if not self.current_session_chunks:
            return None
            
        self.session_count += 1
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        
        # 获取格式（取第一个片段的格式）
        audio_format = self.current_session_chunks[0][1] if self.current_session_chunks else "mp3"
        filename = f"session_{self.session_count}_{timestamp}.{audio_format}"
        filepath = os.path.join(self.output_dir, filename)
        
        # 合并所有音频数据
        combined_data = b''.join([chunk[0] for chunk in self.current_session_chunks])
        
        try:
            with open(filepath, 'wb') as f:
                f.write(combined_data)
            logger.info("[RECORDER] 💾 保存对话音频: %s (%d字节, %d个片段)", 
                       filename, len(combined_data), len(self.current_session_chunks))
            
            # 清空当前轮次
            self.current_session_chunks = []
            return filepath
        except Exception as e:
            logger.error("[RECORDER] 保存音频失败: %s", str(e))
            return None
            
    def save_all(self):
        """保存所有收到的音频（合并为一个文件）"""
        if not self.audio_chunks:
            logger.info("[RECORDER] 没有录制到音频数据")
            return None
            
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        audio_format = self.audio_chunks[0][1] if self.audio_chunks else "mp3"
        filename = f"all_audio_{timestamp}.{audio_format}"
        filepath = os.path.join(self.output_dir, filename)
        
        # 合并所有音频数据
        combined_data = b''.join([chunk[0] for chunk in self.audio_chunks])
        
        try:
            with open(filepath, 'wb') as f:
                f.write(combined_data)
            logger.info("[RECORDER] 💾 保存全部音频: %s (%d字节, %d个片段)", 
                       filename, len(combined_data), len(self.audio_chunks))
            return filepath
        except Exception as e:
            logger.error("[RECORDER] 保存全部音频失败: %s", str(e))
            return None
            
    def clear(self):
        """清空所有录制数据"""
        self.audio_chunks = []
        self.current_session_chunks = []
        self.session_count = 0
        
    def get_stats(self):
        """获取录制统计"""
        total_size = sum(len(chunk[0]) for chunk in self.audio_chunks)
        return {
            "total_chunks": len(self.audio_chunks),
            "total_size": total_size,
            "session_count": self.session_count,
            "current_session_chunks": len(self.current_session_chunks)
        }


# 全局实例
_recorder = None


def get_audio_recorder(output_dir="recorded_audio"):
    """获取录制器单例"""
    global _recorder
    if _recorder is None:
        _recorder = AudioRecorder(output_dir)
    return _recorder
