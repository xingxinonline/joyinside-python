# -*- coding: utf-8 -*-
"""
检测 Windows 设备的 AEC（回声消除）支持情况

此脚本会检测：
1. 系统音频设备信息
2. 麦克风是否支持回声消除
3. 提供 AEC 测试建议
"""

import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def check_pyaudio_devices():
    """检查 PyAudio 设备信息"""
    try:
        import pyaudio
        
        p = pyaudio.PyAudio()
        
        print("=" * 60)
        print("🎤 音频设备检测")
        print("=" * 60)
        
        # 获取主机 API 信息
        print("\n📌 音频 API 信息:")
        for i in range(p.get_host_api_count()):
            api_info = p.get_host_api_info_by_index(i)
            print(f"  [{i}] {api_info['name']} - 设备数: {api_info['deviceCount']}")
        
        # 获取默认设备
        try:
            default_input = p.get_default_input_device_info()
            print(f"\n📌 默认输入设备: {default_input['name']}")
            print(f"   采样率: {int(default_input['defaultSampleRate'])} Hz")
            print(f"   输入通道: {default_input['maxInputChannels']}")
        except:
            print("\n⚠️ 无法获取默认输入设备")
            
        try:
            default_output = p.get_default_output_device_info()
            print(f"\n📌 默认输出设备: {default_output['name']}")
            print(f"   采样率: {int(default_output['defaultSampleRate'])} Hz")
            print(f"   输出通道: {default_output['maxOutputChannels']}")
        except:
            print("\n⚠️ 无法获取默认输出设备")
        
        # 列出所有输入设备
        print("\n📌 所有输入设备:")
        input_devices = []
        for i in range(p.get_device_count()):
            dev_info = p.get_device_info_by_index(i)
            if dev_info['maxInputChannels'] > 0:
                input_devices.append(dev_info)
                # 检查设备名称中是否包含 AEC 相关关键词
                name = dev_info['name']
                aec_hint = ""
                if any(kw in name.lower() for kw in ['echo', 'aec', 'cancell', 'array', 'beamform']):
                    aec_hint = " ✅ 可能支持 AEC"
                print(f"  [{i}] {name}{aec_hint}")
                print(f"      通道: {dev_info['maxInputChannels']}, 采样率: {int(dev_info['defaultSampleRate'])} Hz")
        
        p.terminate()
        return input_devices
        
    except ImportError:
        print("❌ pyaudio 未安装，请运行: pip install pyaudio")
        return []
    except Exception as e:
        print(f"❌ 检测失败: {e}")
        return []


def check_windows_audio_features():
    """检查 Windows 音频功能"""
    print("\n" + "=" * 60)
    print("🔧 Windows 音频增强功能检测")
    print("=" * 60)
    
    try:
        import subprocess
        
        # 使用 PowerShell 检查音频设备
        ps_cmd = '''
        Get-WmiObject Win32_SoundDevice | Select-Object Name, Status, Manufacturer | Format-List
        '''
        result = subprocess.run(['powershell', '-Command', ps_cmd], 
                              capture_output=True, text=True, timeout=10)
        
        if result.stdout:
            print("\n📌 系统音频设备:")
            print(result.stdout)
            
    except Exception as e:
        print(f"⚠️ 无法获取 Windows 音频信息: {e}")


def check_microphone_array():
    """检查是否有麦克风阵列（通常支持 AEC）"""
    print("\n" + "=" * 60)
    print("🎯 AEC 支持情况分析")
    print("=" * 60)
    
    aec_support_hints = []
    
    try:
        import pyaudio
        p = pyaudio.PyAudio()
        
        for i in range(p.get_device_count()):
            dev_info = p.get_device_info_by_index(i)
            name = dev_info['name'].lower()
            
            # 麦克风阵列通常支持 AEC
            if 'array' in name or 'beamform' in name:
                aec_support_hints.append(f"✅ 发现麦克风阵列: {dev_info['name']}")
                
            # 某些品牌耳机/设备有内置 AEC
            if any(brand in name for brand in ['realtek', 'conexant', 'synaptics', 'dolby']):
                aec_support_hints.append(f"ℹ️ 发现品牌音频设备: {dev_info['name']} (可能有软件 AEC)")
                
            # USB 耳机通常有硬件 AEC
            if 'usb' in name and dev_info['maxInputChannels'] > 0:
                aec_support_hints.append(f"ℹ️ 发现 USB 音频设备: {dev_info['name']} (可能有硬件 AEC)")
        
        p.terminate()
        
    except:
        pass
    
    if aec_support_hints:
        for hint in set(aec_support_hints):
            print(f"  {hint}")
    else:
        print("  ⚠️ 未发现明确支持 AEC 的设备")
    
    # 打印建议
    print("\n" + "-" * 60)
    print("💡 AEC 测试建议:")
    print("-" * 60)
    print("""
1. 【简单测试】运行自由对话 demo，播放扬声器时说话：
   python examples/websocket_free_voice_chat_demo.py
   
   - 如果你说话时，智能体回复被打断 → AEC 可能不足
   - 如果对话正常进行 → AEC 工作正常

2. 【推荐方案】使用耳机进行语音对话：
   - 耳机可以物理隔离扬声器声音，避免回声问题
   - 这是最简单可靠的解决方案

3. 【Windows 设置】检查麦克风增强功能：
   - 控制面板 → 声音 → 录制 → 麦克风属性
   - 查看"增强"或"高级"标签是否有回声消除选项

4. 【硬件升级】考虑使用支持 AEC 的设备：
   - USB 会议麦克风（如 Jabra、Poly）
   - 带麦克风阵列的笔记本（Surface、ThinkPad 等）
   - 带降噪功能的耳机
""")


def run_aec_live_test():
    """运行实时 AEC 测试"""
    print("\n" + "=" * 60)
    print("🧪 是否要进行实时回声测试？")
    print("=" * 60)
    print("""
此测试会：
1. 播放一段测试音频
2. 同时录制麦克风输入
3. 分析是否录到了播放的声音（回声）

按 Enter 开始测试，或输入 'n' 跳过: """, end='')
    
    try:
        choice = input().strip().lower()
        if choice == 'n':
            print("跳过实时测试")
            return
            
        print("\n开始回声测试...")
        print("⚠️ 请确保扬声器音量适中，不要使用耳机")
        
        import pyaudio
        import numpy as np
        import time
        import threading
        
        SAMPLE_RATE = 16000
        CHANNELS = 1
        CHUNK = 1024
        TEST_DURATION = 3  # 秒
        
        p = pyaudio.PyAudio()
        
        # 生成测试音频 (440Hz 正弦波)
        t = np.linspace(0, TEST_DURATION, int(SAMPLE_RATE * TEST_DURATION), False)
        test_tone = (np.sin(2 * np.pi * 440 * t) * 32767 * 0.3).astype(np.int16)
        
        recorded_data = []
        recording = True
        
        def record_audio():
            """录音线程"""
            stream = p.open(format=pyaudio.paInt16,
                          channels=CHANNELS,
                          rate=SAMPLE_RATE,
                          input=True,
                          frames_per_buffer=CHUNK)
            
            while recording:
                data = stream.read(CHUNK, exception_on_overflow=False)
                recorded_data.append(np.frombuffer(data, dtype=np.int16))
                
            stream.stop_stream()
            stream.close()
        
        # 启动录音线程
        record_thread = threading.Thread(target=record_audio)
        record_thread.start()
        
        # 播放测试音
        print(f"🔊 播放 {TEST_DURATION} 秒测试音...")
        output_stream = p.open(format=pyaudio.paInt16,
                              channels=CHANNELS,
                              rate=SAMPLE_RATE,
                              output=True)
        
        output_stream.write(test_tone.tobytes())
        output_stream.stop_stream()
        output_stream.close()
        
        # 停止录音
        recording = False
        record_thread.join()
        p.terminate()
        
        # 分析录音
        if recorded_data:
            recorded = np.concatenate(recorded_data)
            max_amplitude = np.max(np.abs(recorded))
            avg_amplitude = np.mean(np.abs(recorded))
            
            print(f"\n📊 录音分析:")
            print(f"   最大振幅: {max_amplitude}")
            print(f"   平均振幅: {avg_amplitude:.1f}")
            
            # 简单判断
            if max_amplitude > 5000:
                print("\n⚠️ 检测到较强的回声信号")
                print("   建议: 使用耳机或启用系统回声消除")
            elif max_amplitude > 1000:
                print("\n⚡ 检测到中等回声信号")  
                print("   系统可能有部分 AEC 能力")
            else:
                print("\n✅ 回声信号很弱")
                print("   AEC 工作正常或麦克风隔离良好")
                
    except KeyboardInterrupt:
        print("\n测试已取消")
    except Exception as e:
        print(f"\n⚠️ 测试失败: {e}")
        print("   可能需要安装 numpy: pip install numpy")


if __name__ == "__main__":
    print("\n" + "🔍 Windows AEC（回声消除）支持检测工具".center(60))
    print("=" * 60)
    
    # 检查设备
    check_pyaudio_devices()
    
    # 检查 Windows 功能
    check_windows_audio_features()
    
    # 分析 AEC 支持
    check_microphone_array()
    
    # 可选：实时测试
    run_aec_live_test()
    
    print("\n" + "=" * 60)
    print("检测完成！")
    print("=" * 60)
