# 语音对话接入指南

本文档详细介绍如何使用附身智能 API 进行语音对话接入。

> 📖 官方API文档：https://joyinside.jdcloud.com/docs/#/zh-cn/realtimeVoiceChat/voiceChat

## 目录

- [概述](#概述)
- [快速开始](#快速开始)
- [WebSocket 连接](#websocket-连接)
- [上行事件（客户端 → 服务端）](#上行事件客户端--服务端)
- [下行事件（服务端 → 客户端）](#下行事件服务端--客户端)
- [音频格式配置](#音频格式配置)
- [交互模式](#交互模式)
- [常见问题](#常见问题)
- [代码示例](#代码示例)

---

## 概述

语音对话基于 WebSocket 协议实现双向实时通信，所有的音频对话、上行事件和下行事件都在 WebSocket 连接的基础上进行。

### 核心流程

```
┌─────────────┐                          ┌─────────────┐
│   客户端     │                          │   服务端     │
└──────┬──────┘                          └──────┬──────┘
       │                                        │
       │  1. 获取 Token                          │
       │───────────────────────────────────────>│
       │                                        │
       │  2. 建立 WebSocket 连接                  │
       │<======================================>│
       │                                        │
       │  3. 收到 CFG_BOT_EVENT (默认配置)        │
       │<───────────────────────────────────────│
       │                                        │
       │  4. 发送心跳 PING (每30秒)               │
       │───────────────────────────────────────>│
       │                                        │
       │  5. 流式上传音频                         │
       │───────────────────────────────────────>│
       │                                        │
       │  6. 收到 ASR 识别结果                    │
       │<───────────────────────────────────────│
       │                                        │
       │  7. 收到智能体回复 + TTS音频              │
       │<───────────────────────────────────────│
       │                                        │
```

---

## 快速开始

### 1. 环境准备

```bash
# 安装依赖
pip install -r requirements.txt

# 主要依赖
# - websocket-client：WebSocket 客户端
# - pyaudio：音频录制和播放
# - pydub：MP3 音频解码
# - pynput：键盘监听
```

### 2. 配置信息

在项目根目录创建 `.env` 文件：

```env
ACCESS_VERSION=V2
ACCESS_KEY=你的AccessKey
ACCESS_KEY_SECRET=你的AccessKeySecret
VENDOR_ID=厂商ID
APP_ID=应用ID
BOT_ID=设备唯一标识
```

### 3. 运行示例

```bash
python examples/websocket_voice_chat_demo.py
```

操作说明：
- **按住空格键**：开始录音（如果正在播放会打断）
- **松开空格键**：结束录音，发送给服务端
- **按 Esc 键**：退出程序

---

## WebSocket 连接

### 连接地址

```
wss://joyinside.jd.com/soulmate/voiceChat/v1
```

### 请求参数

| 参数            | 类型    | 必选 | 说明                             |
| --------------- | ------- | ---- | -------------------------------- |
| botId           | string  | 是   | 设备唯一标识                     |
| requestId       | string  | 是   | 请求唯一标识，建议使用 UUID      |
| sessionId       | string  | 是   | 会话唯一标识，建议用 `uid+botId` |
| needManualCall  | boolean | 否   | 手动模式，传 `true` 启用         |
| needAudioBinary | boolean | 否   | 二进制音频传输，传 `true` 启用   |
| location        | string  | 否   | 位置信息                         |

### 请求头

```
Authorization: Bearer ${accessToken}
```

### 连接示例

```python
import websocket
import uuid

bot_id = "your_bot_id"
session_id = str(uuid.uuid4())
request_id = str(uuid.uuid4())
access_token = "your_access_token"

ws_url = f"wss://joyinside.jd.com/soulmate/voiceChat/v1?botId={bot_id}&sessionId={session_id}&requestId={request_id}"

ws = websocket.WebSocketApp(
    ws_url,
    header=[f"Authorization: Bearer {access_token}"],
    on_open=on_open,
    on_message=on_message,
    on_error=on_error,
    on_close=on_close
)
ws.run_forever()
```

### 重要注意事项

1. **Token 有效期**：建立连接时请确保 accessToken 在有效时间内
2. **设备互踢**：同一个 botId 只能建立一个 WebSocket 连接，重复连接会收到 `REPEAT_CLIENT_SESSION` 事件
3. **重新连接**：重新建立 WebSocket 连接时需要重新获取 Token
4. **用户标识**：uid 参数请传递真实用户信息，禁止所有设备使用相同固定值

---

## 上行事件（客户端 → 服务端）

### 1. 心跳发起 (PING)

建立连接后，需要定期发送心跳包保持连接活跃，建议 30 秒间隔。

```json
{
  "mid": "f70e8955-8b39-4ae8-bba1-2bea4aa6c50b",
  "contentType": "PING",
  "uid": "用户id"
}
```

### 2. 更新语音对话配置 (CLIENT_VOICE_CHAT_UPDATE)

更新当前会话的音频配置，**每个连接只需发送一次**。

```json
{
  "mid": "24279824-8def-48c6-8d1c-ea8ec3aa50ac",
  "contentType": "EVENT",
  "uid": "用户id",
  "content": {
    "eventType": "CLIENT_VOICE_CHAT_UPDATE",
    "eventData": {
      "audio": {
        "binary": false,
        "input": {
          "codec": "pcm",
          "sampleRate": "16000"
        },
        "output": {
          "codec": "pcm",
          "sampleRate": "16000",
          "frameSizeMs": "60"
        },
        "timbre": {
          "voiceSpeed": 1.0,
          "voiceVolume": 1.0
        }
      },
      "chat": {
        "roleCode": "角色编号"
      }
    }
  }
}
```

**配置项说明**

| 字段                     | 类型   | 说明                            |
| ------------------------ | ------ | ------------------------------- |
| audio.binary             | bool   | 二进制传输：true/false          |
| audio.input.codec        | string | 输入编码：pcm, opus             |
| audio.input.sampleRate   | string | 采样率：16000, 24000, 32000     |
| audio.input.frameSize    | string | opus 帧字节数（多帧拼接时使用） |
| audio.output.codec       | string | 输出编码：pcm, opus, mp3        |
| audio.output.sampleRate  | string | 输出采样率                      |
| audio.output.frameSizeMs | string | 帧时长(ms)：60-120              |
| audio.timbre.voiceSpeed  | float  | 语速：0.8-1.2                   |
| audio.timbre.voiceVolume | float  | 音量：0.5-10                    |

### 3. 流式上传音频 (AUDIO)

流式向服务端发送音频数据。

```json
{
  "mid": "f70e8955-8b39-4ae8-bba1-2bea4aa6c50b",
  "contentType": "AUDIO",
  "uid": "用户id",
  "content": {
    "audioBase64": "PwAVAOv/qP9i/yP/Df8O/wP/Cv8X/wr/8v7X/....",
    "index": 1
  }
}
```

**音频参数规范**

| 编码类型 | 采样率        | 位深  | 说明                               |
| -------- | ------------- | ----- | ---------------------------------- |
| pcm      | 16000（默认） | 16bit | 单声道，小端序，音频数据时长 120ms |
| opus     | 16000（默认） | 16bit | 标准帧时长 10/20/40/60ms           |

**注意事项**
- 每次发送音频不能超过 300ms
- 均匀发送音频包，间隔应与音频时长一致
- index 从 1 递增

### 4. 发送文本对话 (TEXT)

发送文本直接与智能体对话。

```json
{
  "mid": "f70e8955-8b39-4ae8-bba1-2bea4aa6c50b",
  "contentType": "TEXT",
  "uid": "用户id",
  "content": {
    "input": "讲个故事吧"
  }
}
```

### 5. 结束音频上传 (CLIENT_AUDIO_FINISH)

手动模式下，通知服务端音频上传结束。

```json
{
  "mid": "24279824-8def-48c6-8d1c-ea8ec3aa50ac",
  "contentType": "EVENT",
  "uid": "用户id",
  "content": {
    "eventType": "CLIENT_AUDIO_FINISH"
  }
}
```

### 6. 打断智能体输出 (CLIENT_INTERRUPT)

打断正在进行的语音回复。

```json
{
  "mid": "24279824-8def-48c6-8d1c-ea8ec3aa50ac",
  "contentType": "EVENT",
  "uid": "用户id",
  "content": {
    "eventType": "CLIENT_INTERRUPT"
  }
}
```

### 7. 请求语音合成 (CLIENT_INPUT_TEXT_TO_SPEECH)

主动提交文字进行语音合成，不触发智能体对话。

```json
{
  "mid": "f70e8955-8b39-4ae8-bba1-2bea4aa6c50b",
  "contentType": "EVENT",
  "uid": "用户id",
  "content": {
    "eventType": "CLIENT_INPUT_TEXT_TO_SPEECH",
    "eventData": {
      "text": "需要合成的文本"
    }
  }
}
```

---

## 下行事件（服务端 → 客户端）

### 1. 默认语音配置 (CFG_BOT_EVENT)

连接成功后立即收到。

```json
{
  "code": 200,
  "msg": "Event success",
  "requestId": "a4595acb-de6c-4ac9-92b2-8fa59a7f91f7",
  "contentType": "EVENT",
  "content": {
    "eventType": "CFG_BOT_EVENT",
    "eventData": {
      "timbre": {
        "voiceName": "小犀",
        "voiceSpeed": 1.0
      },
      "tts": {
        "aue": "pcm",
        "bit": 16,
        "channels": 1,
        "sr": "16000"
      }
    }
  },
  "t": 1749117478297
}
```

### 2. 配置更新成功 (SERVER_VOICE_CHAT_UPDATED)

更新配置后的确认响应。

```json
{
  "code": 200,
  "msg": "Event success",
  "contentType": "EVENT",
  "content": {
    "eventType": "SERVER_VOICE_CHAT_UPDATED",
    "eventData": {
      "audio": {
        "output": {
          "codec": "pcm"
        }
      }
    }
  }
}
```

### 3. 语音识别结果 (ASR)

流式语音识别结果。

```json
{
  "code": 200,
  "msg": "ASR success",
  "contentType": "ASR",
  "content": {
    "text": "语音测试，给我个结果",
    "textType": "IS_FINAL",
    "lang": "普通话"
  }
}
```

### 4. 智能体对话开始 (CALL_AGENT_START_EVENT)

```json
{
  "code": 200,
  "contentType": "EVENT",
  "content": {
    "roundId": "b1c9fc68-01c4-48b4-ba79-a8440dc9a9fa_222726_1",
    "eventType": "CALL_AGENT_START_EVENT",
    "eventData": {
      "input": "语音测试，给我个结果",
      "startTime": 1745507675867
    }
  }
}
```

### 5. 增量文本回复 (AGENT)

智能体的流式文本回复。

```json
{
  "code": 200,
  "contentType": "AGENT",
  "content": {
    "roundId": "a4595acb-de6c-4ac9-92b2-8fa59a7f91f7_2",
    "role": "assistant",
    "content": "嘿！你好呀，",
    "reasoningContent": "",
    "finishReason": ""
  }
}
```

**finishReason 值说明**
- `stop`：正常输出结束
- `error`：遇到错误
- `audit`：安全审核过滤

### 6. 增量流式音频字幕 (TTS_SENTENCE_START)

音频对应的字幕文本。

```json
{
  "code": 200,
  "contentType": "EVENT",
  "content": {
    "roundId": "140adc55-8d74-4eae-80d1-1425c36c8541_1",
    "eventType": "TTS_SENTENCE_START",
    "eventData": {
      "text": "音频对应的文本内容"
    }
  }
}
```

### 7. 增量流式音频 (TTS)

TTS 合成的音频数据。

```json
{
  "code": 200,
  "contentType": "TTS",
  "content": {
    "roundId": "a4595acb-de6c-4ac9-92b2-8fa59a7f91f7_2",
    "audioBase64": "UklGRiQAAABXQVZFZm10IBAAAAABAAEARKwAAIhYAQACABAAZGF0YQAAAAA...",
    "audioAue": "pcm",
    "audioDuration": 2000,
    "finish": false
  }
}
```

### 8. TTS 完成 (TTS_COMPLETE)

音频下行回复完成。

```json
{
  "code": 200,
  "contentType": "EVENT",
  "content": {
    "roundId": "551cc928-a9bb-464e-9ef0-aa7366b170a9_211532_1",
    "eventType": "TTS_COMPLETE"
  }
}
```

### 9. 对话轮次完成 (COMPLETE)

当前轮对话完成。

```json
{
  "code": 200,
  "contentType": "EVENT",
  "content": {
    "roundId": "a4595acb-de6c-4ac9-92b2-8fa59a7f91f7_2",
    "eventType": "COMPLETE"
  }
}
```

### 10. 打断事件 (CALL_AGENT_INTERRUPTED)

自由对话模式下的打断通知，客户端收到后应打断当前播放。

```json
{
  "code": 200,
  "contentType": "EVENT",
  "content": {
    "roundId": "XXX",
    "eventType": "CALL_AGENT_INTERRUPTED",
    "eventData": {
      "startTime": 1763968984181
    }
  }
}
```

### 11. 心跳响应 (PONG)

```json
{
  "code": 200,
  "contentType": "PONG"
}
```

### 12. 其他事件

| 事件类型              | 说明                               |
| --------------------- | ---------------------------------- |
| EMPTY_CONTENT         | 语音未识别出有效内容               |
| ACTIVITY              | 智能体主动回复（无对话交互时触发） |
| USER_AUDIT_FAIL       | 输入内容命中审核                   |
| REPEAT_CLIENT_SESSION | 设备互踢                           |

---

## 音频格式配置

### 输入音频

| 格式 | 默认采样率 | 位深   | 说明                             |
| ---- | ---------- | ------ | -------------------------------- |
| PCM  | 16000 Hz   | 16 bit | 单声道，小端序，每次不超过 300ms |
| OPUS | 16000 Hz   | 16 bit | 单声道，标准帧时长               |

### 输出音频

| 格式 | 说明                 | 帧切分          |
| ---- | -------------------- | --------------- |
| MP3  | 默认格式，每段 480ms | 不支持          |
| PCM  | 流式播放，延迟低     | 支持，60-120ms  |
| OPUS | 单声道裸流           | 支持，固定 60ms |

### 推荐配置

对于实时语音对话场景，推荐使用 **PCM 格式**：

```json
{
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

## 交互模式

### 自由对话模式（默认）

- 云端支持 VAD（语音活动检测）+ ASR
- 设备端需支持 AEC（回声消除）
- 收到 `CALL_AGENT_INTERRUPTED` 事件时打断播放

### 手动模式

启用方式：连接时添加参数 `needManualCall=true`

- 音频发送结束后必须发送 `CLIENT_AUDIO_FINISH`
- 需要打断 TTS 播放时发送 `CLIENT_INTERRUPT`
- 新一轮对话开始时，如果 TTS 还在输出，必须先打断

---

## 常见问题

### 连接相关

| 问题       | 解决方案                      |
| ---------- | ----------------------------- |
| Token 无效 | 检查 Token 是否过期，重新获取 |
| 设备互踢   | 确保同一 botId 只有一个连接   |
| 连接断开   | 检查心跳是否正常发送          |

### 音频相关

| 问题                       | 解决方案                             |
| -------------------------- | ------------------------------------ |
| `audio binary not support` | 未启用二进制格式却发送了 bytes 消息  |
| 回复延时异常               | 均匀发送音频包，间隔应与音频时长一致 |
| 播放卡顿                   | 使用 PCM 格式，确保内存充足          |

### 错误码

| 错误码 | 说明         |
| ------ | ------------ |
| 200    | 成功         |
| 400    | 请求参数错误 |
| 401    | 认证失败     |
| 403    | 权限不足     |

---

## 代码示例

### 完整的语音对话客户端

| 示例文件                                                                           | 模式         | 说明                                |
| ---------------------------------------------------------------------------------- | ------------ | ----------------------------------- |
| [websocket_voice_chat_demo.py](../examples/websocket_voice_chat_demo.py)           | 手动模式     | 按住空格键说话，松开发送            |
| [websocket_free_voice_chat_demo.py](../examples/websocket_free_voice_chat_demo.py) | 自由对话模式 | 云端 VAD 自动检测语音，无需手动控制 |

### 核心模块

| 模块     | 文件                 | 说明            |
| -------- | -------------------- | --------------- |
| 认证     | `auth.py`            | AK/SK 签名      |
| Token    | `auth_token_demo.py` | 获取/刷新 Token |
| 麦克风   | `microphone.py`      | 音频录制        |
| 播放器   | `audio_player.py`    | 音频播放        |
| 事件处理 | `event_handler.py`   | 心跳、事件发送  |

### 消息处理示例

```python
def on_message(ws, message):
    data = json.loads(message)
    content_type = data.get("contentType")
    
    if content_type == "TTS":
        # 处理音频数据
        content = data.get("content", {})
        audio_base64 = content.get("audioBase64", "")
        audio_format = content.get("audioAue", "mp3")
        # 播放音频...
        
    elif content_type == "EVENT":
        event_type = data["content"].get("eventType", "")
        
        if event_type == "CALL_AGENT_INTERRUPTED":
            # 打断当前播放
            audio_player.interrupt()
            
        elif event_type == "TTS_SENTENCE_START":
            # 显示字幕
            text = data["content"]["eventData"]["text"]
            print(f"字幕: {text}")
            
    elif content_type == "ASR":
        # 语音识别结果
        text = data["content"].get("text", "")
        print(f"识别: {text}")
        
    elif content_type == "AGENT":
        # 智能体文本回复
        content = data["content"].get("content", "")
        print(f"回复: {content}")
```

### 发送音频示例

```python
import base64
import json
import uuid

def send_audio(ws, audio_data, index, uid):
    """发送音频数据"""
    audio_base64 = base64.b64encode(audio_data).decode('utf-8')
    params = {
        "mid": str(uuid.uuid4()),
        "contentType": "AUDIO",
        "content": {
            "audioBase64": audio_base64,
            "index": index
        },
        "uid": uid
    }
    ws.send(json.dumps(params))
```

---

## 更多资源

- [官方API文档](https://joyinside.jdcloud.com/docs/#/zh-cn/realtimeVoiceChat/voiceChat)
- [获取授权Token](https://joyinside.jdcloud.com/docs/#/zh-cn/authToken/getToken)
- [设备注册](https://joyinside.jdcloud.com/docs/#/zh-cn/device/register)
