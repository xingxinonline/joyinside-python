# 自由对话模式协议规范

本文档是附身智能自由对话模式的完整技术参考，详细描述 WebSocket 协议、消息格式、音频编解码、状态机和时序交互的所有技术细节。

> **版本**: 1.1
> **更新日期**: 2025-12-02
> **适用范围**: 基于 WebSocket 的实时语音对话应用开发

---

## 目录

- [1. 概述](#1-概述)
  - [1.1 自由对话模式特点](#11-自由对话模式特点)
  - [1.2 协议分层](#12-协议分层)
- [2. WebSocket 连接](#2-websocket-连接)
  - [2.1 连接参数](#21-连接参数)
  - [2.2 认证方式](#22-认证方式)
  - [2.3 连接生命周期](#23-连接生命周期)
- [3. 消息协议](#3-消息协议)
  - [3.1 消息格式总览](#31-消息格式总览)
  - [3.2 上行消息详解](#32-上行消息详解)
  - [3.3 下行消息详解](#33-下行消息详解)
- [4. 音频规范](#4-音频规范)
  - [4.1 音频参数](#41-音频参数)
  - [4.2 PCM 格式](#42-pcm-格式)
  - [4.3 OPUS 编解码](#43-opus-编解码)
  - [4.4 音频帧结构](#44-音频帧结构)
- [5. 状态机与时序](#5-状态机与时序)
  - [5.1 连接状态机](#51-连接状态机)
  - [5.2 对话状态机](#52-对话状态机)
  - [5.3 完整时序图](#53-完整时序图)
- [6. 核心机制](#6-核心机制)
  - [6.1 心跳保活](#61-心跳保活)
  - [6.2 云端 VAD](#62-云端-vad)
  - [6.3 打断机制](#63-打断机制)
  - [6.4 音频播放策略](#64-音频播放策略)
- [7. 错误处理](#7-错误处理)
  - [7.1 错误码定义](#71-错误码定义)
  - [7.2 异常场景处理](#72-异常场景处理)
- [8. 附录](#8-附录)
  - [8.1 消息类型速查表](#81-消息类型速查表)
  - [8.2 配置参数参考](#82-配置参数参考)
  - [8.3 字节序与编码约定](#83-字节序与编码约定)
  - [8.4 实现检查清单](#84-实现检查清单)
- [9. 实现伪代码](#9-实现伪代码)
  - [9.1 主程序结构](#91-主程序结构)
  - [9.2 连接回调实现](#92-连接回调实现)
  - [9.3 事件处理实现](#93-事件处理实现)
  - [9.4 音频处理实现](#94-音频处理实现)
  - [9.5 心跳与配置](#95-心跳与配置)
- [10. 版本历史](#10-版本历史)
- [11. 参考资源](#11-参考资源)

---

## 1. 概述

### 1.1 自由对话模式特点

自由对话模式是一种基于云端 VAD（Voice Activity Detection，语音活动检测）的实时语音交互方式，具有以下核心特点：

| 特性         | 说明                                           |
| ------------ | ---------------------------------------------- |
| **云端 VAD** | 服务端自动检测用户语音起止，无需客户端手动控制 |
| **自动打断** | 用户说话时自动打断正在播放的 TTS 音频          |
| **持续录音** | 客户端始终保持录音状态，持续上传音频流         |
| **流式交互** | 上行音频流式上传，下行音频流式播放             |

**与手动模式的核心差异：**

| 对比项   | 自由对话模式                       | 手动模式                       |
| -------- | ---------------------------------- | ------------------------------ |
| 连接参数 | 无 `needManualCall` 或设为 `false` | `needManualCall=true`          |
| 录音控制 | 持续录音                           | 按键控制开始/结束              |
| VAD 检测 | 云端检测                           | 无（客户端控制）               |
| 结束信号 | 无需发送                           | 必须发送 `CLIENT_AUDIO_FINISH` |
| 打断方式 | 收到 `CALL_AGENT_INTERRUPTED` 事件 | 客户端发送 `CLIENT_INTERRUPT`  |
| 设备要求 | 建议支持 AEC（回声消除）           | 无特殊要求                     |

### 1.2 协议分层

本协议建立在 WebSocket 之上，分为三层：

1.  **传输层**：WebSocket (RFC 6455)，提供全双工通信通道。
2.  **消息层**：JSON 格式的文本帧，定义了信令交互格式。
3.  **媒体层**：Base64 编码的音频数据（PCM/OPUS），嵌入在 JSON 消息中传输。

> 💡 **架构说明**：关于系统的整体架构、模块划分及数据流向，请参考独立的 [《自由模式方案架构文档》](free_mode_architecture.md)。本文档专注于通信协议细节。

---

## 2. WebSocket 连接

### 2.1 连接参数

**连接地址：**
```
wss://joyinside.jd.com/soulmate/voiceChat/v1
```

**URL 参数：**

| 参数        | 类型   | 必选 | 说明                                      |
| ----------- | ------ | ---- | ----------------------------------------- |
| `botId`     | string | ✅    | 设备唯一标识，同一 botId 只能建立一个连接 |
| `sessionId` | string | ✅    | 会话标识，建议格式：`{botId}{uuid}`       |
| `requestId` | string | ✅    | 请求标识，每次连接唯一，使用 UUID         |

**完整 URL 示例：**
```
wss://joyinside.jd.com/soulmate/voiceChat/v1?botId=device_001&sessionId=device_001_abc123&requestId=550e8400-e29b-41d4-a716-446655440000
```

### 2.2 认证方式

**请求头：**
```
Authorization: Bearer {accessToken}
```

**Token 获取流程：**

1. 使用 AK/SK 签名请求 Token 接口
2. Token 有有效期（通常 7200 秒），需在过期前刷新
3. 每次建立 WebSocket 连接前确保 Token 有效

**Token 接口：**
```
POST https://joyinside.jd.com/auth/getToken
```

### 2.3 连接生命周期

```
┌─────────────────────────────────────────────────────────────────┐
│                      连接生命周期                                 │
└─────────────────────────────────────────────────────────────────┘

    [初始化]
        │
        ▼
    ┌───────────────────┐
    │  获取 Access Token │
    └─────────┬─────────┘
              │
              ▼
    ┌───────────────────┐
    │  建立 WebSocket   │
    │  连接              │
    └─────────┬─────────┘
              │
              ▼
    ┌───────────────────┐     ┌───────────────────┐
    │  连接成功          │────>│  收到 CFG_BOT_EVENT│
    │  on_open          │     │  (服务端配置)      │
    └─────────┬─────────┘     └───────────────────┘
              │
              ▼
    ┌───────────────────┐
    │  发送音频配置      │  CLIENT_VOICE_CHAT_UPDATE
    └─────────┬─────────┘
              │
              ▼
    ┌───────────────────┐     ┌───────────────────┐
    │  启动心跳线程      │────>│  启动麦克风采集    │
    │  (每10-30秒)      │     │                   │
    └─────────┬─────────┘     └───────────────────┘
              │
              ▼
    ┌───────────────────┐
    │   对话循环中...    │  <─── 持续录音、消息处理
    └─────────┬─────────┘
              │
              ▼
    ┌───────────────────┐
    │  连接关闭          │  on_close
    │  释放资源          │
    └───────────────────┘
```

**关键约束：**

1. **唯一连接**：同一 `botId` 只能建立一个 WebSocket 连接，重复连接会收到 `REPEAT_CLIENT_SESSION` 事件并被踢下线
2. **Token 有效性**：连接时 Token 必须在有效期内
3. **心跳必须**：必须定期发送心跳（PING），否则连接可能被服务端断开

---

## 3. 消息协议

### 3.1 消息格式总览

所有消息均为 JSON 格式的文本帧（非二进制帧）。

**基础消息结构：**

```json
{
  "mid": "消息唯一ID (UUID)",
  "contentType": "消息类型",
  "uid": "用户ID",
  "content": { ... }
}
```

**消息类型分类：**

| 方向 | contentType | 说明           |
| ---- | ----------- | -------------- |
| 上行 | `PING`      | 心跳请求       |
| 上行 | `AUDIO`     | 音频数据       |
| 上行 | `TEXT`      | 文本输入       |
| 上行 | `EVENT`     | 事件消息       |
| 下行 | `PONG`      | 心跳响应       |
| 下行 | `ASR`       | 语音识别结果   |
| 下行 | `AGENT`     | 智能体文本回复 |
| 下行 | `TTS`       | TTS 音频数据   |
| 下行 | `EVENT`     | 事件通知       |
| 下行 | `ACTIVITY`  | 主动回复       |

### 3.2 上行消息详解

#### 3.2.1 心跳请求 (PING)

**用途**：保持连接活跃，防止被服务端断开

**发送频率**：每 10-30 秒发送一次

```json
{
  "mid": "f70e8955-8b39-4ae8-bba1-2bea4aa6c50b",
  "contentType": "PING",
  "uid": "user_123"
}
```

| 字段          | 类型   | 说明               |
| ------------- | ------ | ------------------ |
| `mid`         | string | 消息 ID，UUID 格式 |
| `contentType` | string | 固定为 `"PING"`    |
| `uid`         | string | 用户标识           |

#### 3.2.2 音频配置 (CLIENT_VOICE_CHAT_UPDATE)

**用途**：配置上下行音频格式，每个连接只需发送一次

**发送时机**：连接建立后、收到 `CFG_BOT_EVENT` 之后

```json
{
  "mid": "24279824-8def-48c6-8d1c-ea8ec3aa50ac",
  "contentType": "EVENT",
  "uid": "user_123",
  "content": {
    "eventType": "CLIENT_VOICE_CHAT_UPDATE",
    "eventData": {
      "audio": {
        "binary": false,
        "input": {
          "codec": "opus",
          "sampleRate": "16000",
          "frameSize": "1920"
        },
        "output": {
          "codec": "opus",
          "sampleRate": "16000",
          "frameSizeMs": "60"
        },
        "timbre": {
          "voiceSpeed": 1.0,
          "voiceVolume": 1.0
        }
      }
    }
  }
}
```

**audio 配置项详解：**

| 字段路径                   | 类型    | 说明                                     |
| -------------------------- | ------- | ---------------------------------------- |
| `audio.binary`             | boolean | 是否二进制传输，设为 `false` 使用 Base64 |
| `audio.input.codec`        | string  | 上行编码：`"pcm"` 或 `"opus"`            |
| `audio.input.sampleRate`   | string  | 采样率：`"16000"`                        |
| `audio.input.frameSize`    | string  | OPUS 帧字节数（仅 OPUS 格式需要）        |
| `audio.output.codec`       | string  | 下行编码：`"pcm"`、`"opus"` 或 `"mp3"`   |
| `audio.output.sampleRate`  | string  | 采样率：`"16000"`                        |
| `audio.output.frameSizeMs` | string  | 帧时长毫秒：`"60"` 或 `"120"`            |
| `audio.timbre.voiceSpeed`  | float   | 语速：0.8 ~ 1.2                          |
| `audio.timbre.voiceVolume` | float   | 音量：0.5 ~ 10.0                         |

#### 3.2.3 音频数据 (AUDIO)

**用途**：流式上传麦克风采集的音频数据

**发送频率**：与音频帧时长一致（如 60ms 一帧）

```json
{
  "mid": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "contentType": "AUDIO",
  "uid": "user_123",
  "content": {
    "audioBase64": "PwAVAOv/qP9i/yP/Df8O/wP/Cv8X/wr/8v7X/...",
    "index": 1
  }
}
```

| 字段                  | 类型    | 说明                  |
| --------------------- | ------- | --------------------- |
| `content.audioBase64` | string  | Base64 编码的音频数据 |
| `content.index`       | integer | 帧序号，从 1 递增     |

**音频数据要求：**
- 每帧不超过 300ms
- 均匀发送，间隔应与音频时长一致
- index 必须连续递增

### 3.3 下行消息详解

#### 3.3.1 心跳响应 (PONG)

```json
{
  "code": 200,
  "contentType": "PONG"
}
```

#### 3.3.2 服务端配置 (CFG_BOT_EVENT)

**时机**：连接成功后立即收到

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

#### 3.3.3 配置更新确认 (SERVER_VOICE_CHAT_UPDATED)

**时机**：发送 `CLIENT_VOICE_CHAT_UPDATE` 后收到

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
          "codec": "opus"
        }
      }
    }
  }
}
```

#### 3.3.4 语音识别结果 (ASR)

```json
{
  "code": 200,
  "msg": "ASR success",
  "contentType": "ASR",
  "content": {
    "text": "你好，请问有什么可以帮你",
    "textType": "IS_FINAL",
    "lang": "普通话"
  }
}
```

| 字段               | 说明                                      |
| ------------------ | ----------------------------------------- |
| `content.text`     | 识别出的文本                              |
| `content.textType` | `"IS_FINAL"` 表示最终结果，否则为中间结果 |
| `content.lang`     | 语言类型                                  |

#### 3.3.5 智能体开始处理 (CALL_AGENT_START_EVENT)

```json
{
  "code": 200,
  "contentType": "EVENT",
  "content": {
    "roundId": "b1c9fc68-01c4-48b4-ba79-a8440dc9a9fa_222726_1",
    "eventType": "CALL_AGENT_START_EVENT",
    "eventData": {
      "input": "你好",
      "startTime": 1745507675867
    }
  }
}
```

#### 3.3.6 智能体文本回复 (AGENT)

```json
{
  "code": 200,
  "contentType": "AGENT",
  "content": {
    "roundId": "a4595acb-de6c-4ac9-92b2-8fa59a7f91f7_2",
    "role": "assistant",
    "content": "你好呀，",
    "reasoningContent": "",
    "finishReason": ""
  }
}
```

| 字段                   | 说明                                                             |
| ---------------------- | ---------------------------------------------------------------- |
| `content.content`      | 增量文本内容                                                     |
| `content.finishReason` | 结束原因：`"stop"`（正常）、`"error"`（错误）、`"audit"`（审核） |

#### 3.3.7 TTS 字幕 (TTS_SENTENCE_START)

```json
{
  "code": 200,
  "contentType": "EVENT",
  "content": {
    "roundId": "140adc55-8d74-4eae-80d1-1425c36c8541_1",
    "eventType": "TTS_SENTENCE_START",
    "eventData": {
      "text": "你好呀，很高兴见到你！"
    }
  }
}
```

#### 3.3.8 TTS 音频数据 (TTS)

```json
{
  "code": 200,
  "contentType": "TTS",
  "content": {
    "roundId": "a4595acb-de6c-4ac9-92b2-8fa59a7f91f7_2",
    "audioBase64": "T2dnUwACAAA...",
    "audioAue": "opus",
    "audioDuration": 60,
    "finish": false
  }
}
```

| 字段                    | 类型    | 说明                                   |
| ----------------------- | ------- | -------------------------------------- |
| `content.audioBase64`   | string  | Base64 编码的音频数据                  |
| `content.audioAue`      | string  | 音频格式：`"pcm"`、`"opus"` 或 `"mp3"` |
| `content.audioDuration` | integer | 音频时长（毫秒）                       |
| `content.finish`        | boolean | 是否为最后一帧                         |

#### 3.3.9 TTS 完成 (TTS_COMPLETE)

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

#### 3.3.10 对话轮次完成 (COMPLETE)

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

#### 3.3.11 打断事件 (CALL_AGENT_INTERRUPTED) ⭐

**这是自由对话模式最核心的事件！**

当云端 VAD 检测到用户在机器人说话期间开始说话时，会触发此事件。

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

**收到此事件后，客户端必须立即执行以下操作（优先级最高）：**
1. **停止播放**：立即停止当前 TTS 音频的播放。
2. **清空缓冲**：清空本地所有待播放的音频缓冲队列。
3. **重置状态**：
    - 如果使用 OPUS，**必须**重置解码器状态（销毁重建或调用 reset 接口），否则后续音频会有杂音。
    - 重置预缓冲计数器。
4. **丢弃旧帧**：记录当前被打断的 `roundId`，如果后续收到该 `roundId` 的 TTS 消息，直接丢弃。

---

## 4. 音频规范

### 4.1 音频参数

#### 4.1.1 基础参数

| 参数   | 值                      | 说明             |
| ------ | ----------------------- | ---------------- |
| 采样率 | 16000 Hz                | 固定值，不可更改 |
| 位深   | 16 bit                  | 有符号整数       |
| 声道数 | 1（单声道）             | 固定值           |
| 字节序 | 小端序（Little-Endian） | x86/ARM 默认     |

#### 4.1.2 上行音频规范

| 编码 | 采样率 | 帧时长 | 帧大小        | 带宽占用    |
| ---- | ------ | ------ | ------------- | ----------- |
| PCM  | 16kHz  | 60ms   | 1920 字节     | ~256 kbps   |
| PCM  | 16kHz  | 120ms  | 3840 字节     | ~256 kbps   |
| OPUS | 16kHz  | 60ms   | ~100-200 字节 | ~16-24 kbps |

#### 4.1.3 下行音频规范

| 编码 | 采样率 | 帧时长   | 特点                     |
| ---- | ------ | -------- | ------------------------ |
| PCM  | 16kHz  | 60-120ms | 无损、低延迟、带宽高     |
| OPUS | 16kHz  | 60ms     | 压缩、低延迟、带宽低     |
| MP3  | 16kHz  | ~480ms   | 通用、延迟高、需累积解码 |

**推荐配置**：上下行均使用 **OPUS** 格式，在保证音质的同时大幅降低带宽占用。

### 4.2 PCM 格式

#### 4.2.1 数据结构

PCM（Pulse Code Modulation）是未压缩的原始音频格式。

```
┌─────────────────────────────────────────────────────────────┐
│                    PCM 数据帧结构                            │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  Sample 0   Sample 1   Sample 2   ...   Sample N-1          │
│  ┌───────┐  ┌───────┐  ┌───────┐       ┌───────┐           │
│  │ 2字节  │  │ 2字节  │  │ 2字节  │ ... │ 2字节  │           │
│  │ 16bit │  │ 16bit │  │ 16bit │      │ 16bit │           │
│  │LE有符号│  │LE有符号│  │LE有符号│     │LE有符号│           │
│  └───────┘  └───────┘  └───────┘       └───────┘           │
│                                                             │
│  值范围: -32768 ~ +32767                                    │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

#### 4.2.2 帧大小计算

```
帧大小(字节) = 采样率 × 位深/8 × 声道数 × 帧时长(秒)

60ms 帧:  16000 × 2 × 1 × 0.060 = 1920 字节 (960 采样点)
120ms 帧: 16000 × 2 × 1 × 0.120 = 3840 字节 (1920 采样点)
```

#### 4.2.3 字节序

PCM 数据使用**小端序**（Little-Endian）：

```
数值 0x1234 在内存中的存储:
地址 N:   0x34 (低字节)
地址 N+1: 0x12 (高字节)

示例: 采样值 1000 (0x03E8)
字节流: [0xE8, 0x03]
```

### 4.3 OPUS 编解码

#### 4.3.1 OPUS 概述

OPUS 是一种高效的有损音频编码格式，特别适合实时语音通信：

| 特性     | 说明                      |
| -------- | ------------------------- |
| 压缩比   | 约 10:1（相比 PCM）       |
| 延迟     | 极低（算法延迟约 26.5ms） |
| 应用模式 | VOIP（语音优化）          |
| 帧时长   | 支持 2.5/5/10/20/40/60ms  |

#### 4.3.2 编码器配置

```
编码器初始化参数:
┌─────────────────────────────────────┐
│  参数          │  值                │
├─────────────────────────────────────┤
│  采样率        │  16000 Hz          │
│  声道数        │  1 (单声道)        │
│  应用类型      │  APPLICATION_VOIP  │
│  比特率        │  自动 (约16-24kbps)│
│  帧时长        │  60ms              │
└─────────────────────────────────────┘
```

**APPLICATION_VOIP 模式特点：**
- 针对语音优化
- 较低比特率
- 更强的抗丢包能力

#### 4.3.3 编码流程

```
┌─────────────────────────────────────────────────────────────┐
│                    OPUS 编码流程                             │
└─────────────────────────────────────────────────────────────┘

    PCM 输入 (1920 字节 / 60ms)
         │
         ▼
    ┌─────────────────┐
    │   OPUS 编码器    │
    │   encode()      │
    │                 │
    │  输入: PCM 数据  │
    │  帧大小: 960    │  (采样点数，非字节数)
    └────────┬────────┘
             │
             ▼
    OPUS 输出 (~100-200 字节)
         │
         ▼
    Base64 编码
         │
         ▼
    JSON 封装发送
```

**编码伪代码：**
```
// 初始化编码器
encoder = opus_encoder_create(16000, 1, APPLICATION_VOIP)

// 编码循环
while recording:
    pcm_data = microphone.read(960)  // 读取 960 个采样点 (60ms)
    opus_data = encoder.encode(pcm_data, 960)
    base64_data = base64_encode(opus_data)
    send_audio_frame(base64_data)
    sleep(48ms)  // 略快于 60ms，避免累积延迟
```

#### 4.3.4 解码流程

```
┌─────────────────────────────────────────────────────────────┐
│                    OPUS 解码流程                             │
└─────────────────────────────────────────────────────────────┘

    Base64 数据 (来自 TTS 消息)
         │
         ▼
    Base64 解码
         │
         ▼
    OPUS 数据 (~100-200 字节)
         │
         ▼
    ┌─────────────────┐
    │   OPUS 解码器    │
    │   decode()      │
    │                 │
    │  帧大小: 960    │  (期望输出的采样点数)
    └────────┬────────┘
             │
             ▼
    PCM 输出 (1920 字节 / 60ms)
         │
         ▼
    送入播放队列
```

**解码伪代码：**
```
// 初始化解码器
decoder = opus_decoder_create(16000, 1)

// 解码
function decode_audio(opus_base64):
    opus_data = base64_decode(opus_base64)
    frame_size = 960  // 60ms @ 16kHz
    pcm_data = decoder.decode(opus_data, frame_size)
    return pcm_data
```

#### 4.3.5 解码器状态管理 ⚠️

**关键要点：OPUS 解码器是有状态的！**

OPUS 解码器内部维护历史帧信息用于预测和插值。当发生**打断**时，必须重置解码器状态，否则会产生杂音。

```
┌─────────────────────────────────────────────────────────────┐
│                  打断时的解码器处理                           │
└─────────────────────────────────────────────────────────────┘

    收到 CALL_AGENT_INTERRUPTED
              │
              ▼
    ┌─────────────────┐
    │  停止当前播放    │
    └────────┬────────┘
              │
              ▼
    ┌─────────────────┐
    │  清空播放队列    │
    └────────┬────────┘
              │
              ▼
    ┌─────────────────┐
    │  重置 OPUS 解码器 │  ← 必须！销毁旧解码器，创建新实例
    └────────┬────────┘
              │
              ▼
    ┌─────────────────┐
    │  准备接收新音频  │
    └─────────────────┘
```

**重置解码器的方法：**
```
// 方法1: 销毁并重新创建
opus_decoder_destroy(decoder)
decoder = opus_decoder_create(16000, 1)

// 方法2: 使用 reset 函数（如果 API 支持）
opus_decoder_ctl(decoder, OPUS_RESET_STATE)
```

### 4.4 音频帧结构

#### 4.4.1 上行音频帧

```
┌─────────────────────────────────────────────────────────────┐
│               上行音频帧 JSON 结构                           │
└─────────────────────────────────────────────────────────────┘

{
    "mid": "UUID",              // 消息唯一标识
    "contentType": "AUDIO",     // 固定值
    "uid": "user_id",           // 用户标识
    "content": {
        "audioBase64": "...",   // Base64 编码的音频数据
        "index": 1              // 帧序号，从 1 开始递增
    }
}

帧数据大小（Base64 编码后）:
- PCM 60ms:  约 2560 字符 (1920 * 4/3)
- OPUS 60ms: 约 150-270 字符
```

#### 4.4.2 下行音频帧

```
┌─────────────────────────────────────────────────────────────┐
│               下行 TTS 音频帧 JSON 结构                       │
└─────────────────────────────────────────────────────────────┘

{
    "code": 200,
    "contentType": "TTS",
    "content": {
        "roundId": "...",           // 对话轮次 ID
        "audioBase64": "...",       // Base64 编码的音频数据
        "audioAue": "opus",         // 音频格式: pcm/opus/mp3
        "audioDuration": 60,        // 音频时长（毫秒）
        "finish": false             // 是否为最后一帧
    }
}
```

#### 4.4.3 发送时序控制

为保证音频流畅，上行音频帧的发送间隔应与帧时长匹配：

```
时间线 (60ms 帧):

0ms      60ms     120ms    180ms    240ms    300ms
|--------|--------|--------|--------|--------|
  帧1发送   帧2发送   帧3发送   帧4发送   帧5发送

实际实现建议:
- 发送间隔 = 帧时长 × 0.8 ~ 0.9
- 例: 60ms 帧，发送间隔约 48-54ms
- 略快于实时，避免因处理延迟导致音频累积
```

#### 4.4.4 帧大小配置

上行 OPUS 配置中的 `frameSize` 字段：

```json
{
  "audio": {
    "input": {
      "codec": "opus",
      "sampleRate": "16000",
      "frameSize": "1920"    // PCM 帧字节数，非 OPUS 压缩后大小
    }
  }
}

frameSize 计算:
= 采样点数 × 字节/采样点
= 960 × 2
= 1920 字节
```

---

## 5. 状态机与时序

### 5.1 连接状态机

```mermaid
stateDiagram-v2
    [*] --> DISCONNECTED: 初始化
    DISCONNECTED --> CONNECTING: connect()
    CONNECTING --> CONNECTED: on_open
    CONNECTING --> ERROR: on_error
    CONNECTING --> DISCONNECTED: timeout
    CONNECTED --> DISCONNECTED: on_close
    ERROR --> DISCONNECTED: 错误处理完成
    
    DISCONNECTED: 断开状态
    CONNECTING: 连接中
    CONNECTED: 已连接
    ERROR: 连接错误
```

**状态说明：**

| 状态         | 说明           | 允许的操作      |
| ------------ | -------------- | --------------- |
| DISCONNECTED | 未连接或已断开 | connect()       |
| CONNECTING   | 正在建立连接   | 等待回调        |
| CONNECTED    | 连接已建立     | send(), close() |
| ERROR        | 连接出错       | reconnect()     |

### 5.2 对话状态机

```mermaid
stateDiagram-v2
    [*] --> IDLE: 连接成功
    IDLE --> LISTENING: 收到 ASR
    LISTENING --> PROCESSING: 收到 CALL_AGENT_START_EVENT
    PROCESSING --> SPEAKING: 收到 TTS
    SPEAKING --> IDLE: 收到 COMPLETE
    SPEAKING --> INTERRUPTED: 收到 CALL_AGENT_INTERRUPTED
    INTERRUPTED --> IDLE: 打断处理完成
    
    IDLE: 空闲 - 等待语音输入
    LISTENING: 听取中 - 显示识别状态
    PROCESSING: 处理中 - 智能体思考
    SPEAKING: 播放中 - 播放TTS音频
    INTERRUPTED: 已打断 - 停止播放/清空缓冲
```

**状态说明：**

| 状态        | 触发事件               | 客户端行为         |
| ----------- | ---------------------- | ------------------ |
| IDLE        | 初始/COMPLETE          | 等待语音输入       |
| LISTENING   | ASR                    | 显示识别中状态     |
| PROCESSING  | CALL_AGENT_START_EVENT | 显示处理中状态     |
| SPEAKING    | TTS                    | 播放音频           |
| INTERRUPTED | CALL_AGENT_INTERRUPTED | 停止播放，清空缓冲 |

### 5.3 完整时序图

#### 5.3.1 正常对话流程

```mermaid
sequenceDiagram
    autonumber
    participant C as 客户端
    participant S as 服务端

    rect rgb(240, 248, 255)
        Note over C,S: 连接建立阶段
        C->>S: WebSocket Connect (Authorization: Bearer token)
        S->>C: CFG_BOT_EVENT (服务端默认配置)
        C->>S: CLIENT_VOICE_CHAT_UPDATE (音频配置)
        S->>C: SERVER_VOICE_CHAT_UPDATED
    end

    rect rgb(255, 250, 240)
        Note over C,S: 心跳保活 (并行)
        C->>S: PING (每 10-30 秒)
        S->>C: PONG
    end

    rect rgb(240, 255, 240)
        Note over C,S: 音频流上传 (持续)
        C->>S: AUDIO (index=1, 60ms)
        C->>S: AUDIO (index=2, 60ms)
        C->>S: AUDIO (index=N, ...)
    end

    rect rgb(255, 245, 238)
        Note over C,S: 用户开始说话
        S->>C: ASR (中间结果)
        S->>C: ASR (IS_FINAL: "你好")
    end

    rect rgb(245, 245, 255)
        Note over C,S: 智能体处理
        S->>C: CALL_AGENT_START_EVENT
        S->>C: AGENT (流式文本)
        S->>C: AGENT (finishReason: stop)
    end

    rect rgb(255, 240, 245)
        Note over C,S: TTS 音频下发
        S->>C: TTS_SENTENCE_START (字幕)
        S->>C: TTS (音频帧 1)
        S->>C: TTS (音频帧 2)
        S->>C: TTS (finish=true)
        S->>C: TTS_COMPLETE
        S->>C: COMPLETE
    end
```

#### 5.3.2 打断流程

```mermaid
sequenceDiagram
    autonumber
    participant C as 客户端
    participant S as 服务端

    rect rgb(255, 240, 245)
        Note over C,S: 智能体正在播放 TTS
        S->>C: TTS (音频帧)
        Note right of C: 播放中...
        S->>C: TTS (音频帧)
        Note right of C: 播放中...
    end

    rect rgb(255, 230, 230)
        Note over C,S: 用户开始说话 (打断)
        C->>S: AUDIO (用户语音)
        S->>C: CALL_AGENT_INTERRUPTED ⚡
        Note right of C: 1. 停止播放<br/>2. 清空音频队列<br/>3. 重置OPUS解码器
    end

    rect rgb(240, 255, 240)
        Note over C,S: 新一轮对话开始
        S->>C: ASR (新的用户输入)
        S->>C: CALL_AGENT_START_EVENT
        Note over C,S: ... 继续新的对话轮次
    end
```

#### 5.3.3 事件时序汇总

```mermaid
sequenceDiagram
    autonumber
    participant C as 客户端
    participant S as 服务端

    Note over C,S: T0: 连接建立
    C->>S: WebSocket Connect
    S->>C: CFG_BOT_EVENT

    Note over C,S: T1: 配置交换
    C->>S: CLIENT_VOICE_CHAT_UPDATE
    S->>C: SERVER_VOICE_CHAT_UPDATED

    Note over C,S: T2: 开始音频流
    loop 持续发送
        C->>S: AUDIO
    end

    Note over C,S: T3: 心跳
    loop 每10-30秒
        C->>S: PING
        S->>C: PONG
    end

    Note over C,S: Ta: 用户说话
    S->>C: ASR (中间结果)
    S->>C: ASR (IS_FINAL)

    Note over C,S: Tb: 智能体响应
    S->>C: CALL_AGENT_START_EVENT
    S->>C: AGENT (流式)
    S->>C: TTS_SENTENCE_START
    S->>C: TTS (多帧)
    S->>C: TTS_COMPLETE
    S->>C: COMPLETE

    Note over C,S: 回到空闲，等待下一轮
```

---

## 6. 核心机制

### 6.1 心跳保活

#### 6.1.1 心跳机制

WebSocket 连接需要通过心跳机制保持活跃，防止被服务端或中间代理断开。

```
┌─────────────────────────────────────────────────────────────┐
│                    心跳机制                                  │
└─────────────────────────────────────────────────────────────┘

    ┌────────────────────────────────────────────────────────┐
    │  心跳线程 (独立运行)                                    │
    │                                                        │
    │  while (connected):                                    │
    │      send(PING)                                        │
    │      sleep(10~30 秒)                                   │
    │                                                        │
    └────────────────────────────────────────────────────────┘
```

#### 6.1.2 心跳消息格式

**发送 (PING)：**
```json
{
  "mid": "f70e8955-8b39-4ae8-bba1-2bea4aa6c50b",
  "contentType": "PING",
  "uid": "user_123"
}
```

**接收 (PONG)：**
```json
{
  "code": 200,
  "contentType": "PONG"
}
```

#### 6.1.3 心跳参数

| 参数     | 推荐值   | 说明                           |
| -------- | -------- | ------------------------------ |
| 发送间隔 | 10-30 秒 | 根据网络状况调整               |
| 超时判断 | 60 秒    | 超过此时间未收到 PONG 视为断连 |

#### 6.1.4 实现注意事项

1. **独立线程**：心跳发送应在独立线程中执行，不阻塞主逻辑
2. **异常处理**：发送失败时应触发重连逻辑
3. **资源释放**：连接关闭时需停止心跳线程

### 6.2 云端 VAD

#### 6.2.1 VAD 工作原理

自由对话模式依赖云端 VAD 自动检测用户语音：

```
┌─────────────────────────────────────────────────────────────┐
│                    云端 VAD 检测流程                         │
└─────────────────────────────────────────────────────────────┘

    客户端持续上传音频
           │
           ▼
    ┌─────────────────┐
    │   云端 VAD      │
    │   检测模块      │
    └────────┬────────┘
             │
        ┌────┴────┐
        │         │
    检测到语音  持续静音
        │         │
        ▼         ▼
    ┌─────────┐  继续
    │  ASR    │  监听
    │  识别   │
    └────┬────┘
         │
    用户停止说话
    (静音检测)
         │
         ▼
    ┌─────────────────┐
    │ 触发智能体处理   │
    └─────────────────┘
```

#### 6.2.2 VAD 相关事件

| 阶段           | 下发事件               | 说明                   |
| -------------- | ---------------------- | ---------------------- |
| 检测到语音开始 | ASR (中间结果)         | 流式识别结果           |
| 检测到语音结束 | ASR (IS_FINAL)         | 最终识别结果           |
| 开始处理       | CALL_AGENT_START_EVENT | 智能体开始响应         |
| 打断检测       | CALL_AGENT_INTERRUPTED | TTS 播放时检测到新语音 |

#### 6.2.3 AEC 回声消除建议

自由对话模式下，TTS 播放的声音可能被麦克风采集，导致误触发 VAD。

**解决方案：**

1. **硬件 AEC**：使用支持硬件回声消除的音频设备
2. **软件 AEC**：集成 WebRTC APM 等软件回声消除模块
3. **播放检测**：TTS 播放期间降低 VAD 灵敏度（需服务端支持）

### 6.3 打断机制

#### 6.3.1 打断触发条件

在自由对话模式下，当满足以下条件时触发打断：

```
触发条件:
1. 智能体正在播放 TTS 音频
2. 云端 VAD 检测到用户开始说话
3. 服务端发送 CALL_AGENT_INTERRUPTED 事件
```

#### 6.3.2 打断处理流程

```
┌─────────────────────────────────────────────────────────────┐
│                    打断处理流程                              │
└─────────────────────────────────────────────────────────────┘

    收到 CALL_AGENT_INTERRUPTED
              │
              ▼
    ┌─────────────────────────────────────┐
    │  Step 1: 设置打断标志                │
    │  interrupted = true                 │
    └─────────────────┬───────────────────┘
                      │
                      ▼
    ┌─────────────────────────────────────┐
    │  Step 2: 停止音频播放               │
    │  audio_stream.stop()                │
    └─────────────────┬───────────────────┘
                      │
                      ▼
    ┌─────────────────────────────────────┐
    │  Step 3: 清空播放队列               │
    │  while (!queue.empty()):            │
    │      queue.pop()                    │
    └─────────────────┬───────────────────┘
                      │
                      ▼
    ┌─────────────────────────────────────┐
    │  Step 4: 重置 OPUS 解码器 ⚠️         │
    │  decoder = new OpusDecoder(16000,1) │
    └─────────────────┬───────────────────┘
                      │
                      ▼
    ┌─────────────────────────────────────┐
    │  Step 5: 重置播放状态               │
    │  prebuffering = true                │
    │  stream_started = false             │
    └─────────────────────────────────────┘
```

#### 6.3.3 打断后的处理

打断后，客户端应：

1. **丢弃后续 TTS 帧**：打断后可能还会收到属于被打断轮次的 TTS 帧，应根据 `roundId` 判断并丢弃
2. **准备新一轮**：重置状态，准备接收新的对话轮次
3. **保持音频上传**：继续发送麦克风音频，不中断

### 6.4 音频播放策略

#### 6.4.1 预缓冲机制

为抵抗网络抖动，采用预缓冲策略：

```
┌─────────────────────────────────────────────────────────────┐
│                    预缓冲机制                                │
└─────────────────────────────────────────────────────────────┘

    TTS 音频帧到达
          │
          ▼
    ┌─────────────────┐
    │   解码为 PCM    │
    └────────┬────────┘
             │
             ▼
    ┌─────────────────┐
    │  加入播放队列   │
    └────────┬────────┘
             │
             ▼
    ┌─────────────────────────────────────┐
    │  检查队列深度                        │
    │                                     │
    │  if (prebuffering):                 │
    │      if (queue.size >= 3):          │  ← 缓冲 3 帧 (180ms)
    │          prebuffering = false       │
    │          开始播放                    │
    │      else:                          │
    │          继续等待                    │
    │  else:                              │
    │      正常播放                        │
    │                                     │
    └─────────────────────────────────────┘
```

#### 6.4.2 预缓冲参数

| 参数              | 推荐值 | 说明                 |
| ----------------- | ------ | -------------------- |
| PREBUFFER_FRAMES  | 3      | 开始播放前缓冲的帧数 |
| MIN_BUFFER_FRAMES | 1      | 最小缓冲帧数         |
| 预缓冲时长        | 180ms  | 3帧 × 60ms           |

#### 6.4.3 播放队列管理

```
┌─────────────────────────────────────────────────────────────┐
│                    播放队列结构                              │
└─────────────────────────────────────────────────────────────┘

    ┌─────────────────────────────────────┐
    │           PCM 播放队列               │
    │  ┌─────┐ ┌─────┐ ┌─────┐ ┌─────┐   │
    │  │帧 1 │→│帧 2 │→│帧 3 │→│帧 4 │   │
    │  └─────┘ └─────┘ └─────┘ └─────┘   │
    │     ↑                         ↑     │
    │   消费端                    生产端   │
    │  (播放线程)             (解码线程)   │
    └─────────────────────────────────────┘

    生产者 (解码线程):
    - 接收 TTS 帧
    - Base64 解码
    - OPUS/MP3 解码为 PCM
    - 入队

    消费者 (播放线程):
    - 检查预缓冲状态
    - 出队获取 PCM 数据
    - 写入音频输出流
```

#### 6.4.4 播放完成处理

```
┌─────────────────────────────────────────────────────────────┐
│                    播放完成处理                              │
└─────────────────────────────────────────────────────────────┘

    收到 TTS_COMPLETE
          │
          ▼
    ┌─────────────────────────────────────┐
    │  调用 flush()                       │
    │                                     │
    │  1. 通知解码器处理剩余数据           │
    │  2. 取消预缓冲等待（如有剩余帧）      │
    │  3. 播放队列中剩余数据               │
    │                                     │
    └─────────────────────────────────────┘
```

---

## 7. 错误处理

### 7.1 错误码定义

#### 7.1.1 HTTP/WebSocket 层错误码

| 错误码 | 说明           | 处理建议           |
| ------ | -------------- | ------------------ |
| 200    | 成功           | -                  |
| 400    | 请求参数错误   | 检查请求格式和参数 |
| 401    | 认证失败       | 刷新 Token 后重连  |
| 403    | 权限不足       | 检查账户权限配置   |
| 500    | 服务端内部错误 | 稍后重试           |

#### 7.1.2 业务层错误事件

| 事件类型              | 说明                          | 处理建议         |
| --------------------- | ----------------------------- | ---------------- |
| REPEAT_CLIENT_SESSION | 设备互踢，同一 botId 已有连接 | 确保唯一连接     |
| EMPTY_CONTENT         | 语音未识别出有效内容          | 提示用户重新说话 |
| USER_AUDIT_FAIL       | 输入内容命中审核              | 提示用户调整输入 |

### 7.2 异常场景处理

#### 7.2.1 连接异常

```
┌─────────────────────────────────────────────────────────────┐
│                    连接异常处理                              │
└─────────────────────────────────────────────────────────────┘

    连接异常
        │
        ├─── Token 过期 (401)
        │         │
        │         ▼
        │    刷新 Token → 重新连接
        │
        ├─── 网络断开
        │         │
        │         ▼
        │    指数退避重连
        │    (1s → 2s → 4s → 8s → 最大 30s)
        │
        ├─── 设备互踢 (REPEAT_CLIENT_SESSION)
        │         │
        │         ▼
        │    停止当前连接，通知用户
        │
        └─── 服务端错误 (500)
                  │
                  ▼
             等待 5 秒后重试
```

#### 7.2.2 音频异常

| 异常场景         | 表现         | 处理方法             |
| ---------------- | ------------ | -------------------- |
| 麦克风权限拒绝   | 无法采集音频 | 提示用户授权         |
| 音频设备占用     | 初始化失败   | 提示关闭其他音频应用 |
| 编码器初始化失败 | OPUS 不可用  | 回退到 PCM 格式      |
| 解码失败         | 播放异常     | 跳过该帧，记录日志   |
| 播放卡顿         | 音频断续     | 增加预缓冲帧数       |

#### 7.2.3 解码器错误恢复

```
┌─────────────────────────────────────────────────────────────┐
│                    解码器错误恢复                            │
└─────────────────────────────────────────────────────────────┘

    OPUS 解码失败
          │
          ▼
    ┌─────────────────────────────────────┐
    │  记录错误日志                        │
    │  log_error("decode failed", data)   │
    └─────────────────┬───────────────────┘
                      │
                      ▼
    ┌─────────────────────────────────────┐
    │  跳过当前帧                          │
    │  (不要中断整个播放流程)              │
    └─────────────────┬───────────────────┘
                      │
                      ▼
    ┌─────────────────────────────────────┐
    │  连续失败计数                        │
    │  error_count++                      │
    └─────────────────┬───────────────────┘
                      │
              ┌───────┴───────┐
              │               │
         count < 3       count >= 3
              │               │
              ▼               ▼
         继续播放      重置解码器
                      error_count = 0
```

#### 7.2.4 重连策略

```
┌─────────────────────────────────────────────────────────────┐
│                    指数退避重连策略                          │
└─────────────────────────────────────────────────────────────┘

    重连参数:
    ┌─────────────────────────────────────┐
    │  初始延迟:     1 秒                  │
    │  最大延迟:     30 秒                 │
    │  退避因子:     2                     │
    │  最大重试次数: 10 次                 │
    │  抖动范围:     ±20%                  │
    └─────────────────────────────────────┘

    重连流程:
    retry_count = 0
    delay = 1

    while (retry_count < max_retries):
        wait(delay + random_jitter)
        
        if (connect_success):
            break
        
        retry_count++
        delay = min(delay * 2, max_delay)
    
    if (retry_count >= max_retries):
        notify_user("连接失败，请稍后重试")
```

---

## 8. 附录

### 8.1 消息类型速查表

#### 8.1.1 上行消息 (客户端 → 服务端)

| contentType | eventType (如适用)          | 用途     | 发送时机       |
| ----------- | --------------------------- | -------- | -------------- |
| PING        | -                           | 心跳     | 每 10-30 秒    |
| AUDIO       | -                           | 音频数据 | 持续发送       |
| TEXT        | -                           | 文本输入 | 用户输入文本时 |
| EVENT       | CLIENT_VOICE_CHAT_UPDATE    | 音频配置 | 连接建立后一次 |
| EVENT       | CLIENT_AUDIO_FINISH         | 结束音频 | 仅手动模式     |
| EVENT       | CLIENT_INTERRUPT            | 打断播放 | 仅手动模式     |
| EVENT       | CLIENT_INPUT_TEXT_TO_SPEECH | 请求 TTS | 需要纯 TTS 时  |

#### 8.1.2 下行消息 (服务端 → 客户端)

| contentType | eventType (如适用)        | 用途       | 处理优先级 |
| ----------- | ------------------------- | ---------- | ---------- |
| PONG        | -                         | 心跳响应   | 低         |
| EVENT       | CFG_BOT_EVENT             | 服务端配置 | 高         |
| EVENT       | SERVER_VOICE_CHAT_UPDATED | 配置确认   | 中         |
| ASR         | -                         | 语音识别   | 中         |
| EVENT       | CALL_AGENT_START_EVENT    | 智能体开始 | 中         |
| AGENT       | -                         | 文本回复   | 中         |
| EVENT       | TTS_SENTENCE_START        | 字幕文本   | 中         |
| TTS         | -                         | 音频数据   | 高         |
| EVENT       | TTS_COMPLETE              | TTS 结束   | 高         |
| EVENT       | COMPLETE                  | 轮次完成   | 中         |
| EVENT       | CALL_AGENT_INTERRUPTED    | 打断通知   | **最高**   |
| EVENT       | EMPTY_CONTENT             | 未识别内容 | 低         |
| EVENT       | USER_AUDIT_FAIL           | 审核失败   | 中         |
| EVENT       | REPEAT_CLIENT_SESSION     | 设备互踢   | 高         |
| ACTIVITY    | -                         | 主动回复   | 中         |

### 8.2 配置参数参考

#### 8.2.1 音频配置完整示例

**OPUS 格式配置 (推荐)：**
```json
{
  "mid": "uuid",
  "contentType": "EVENT",
  "uid": "user_id",
  "content": {
    "eventType": "CLIENT_VOICE_CHAT_UPDATE",
    "eventData": {
      "audio": {
        "binary": false,
        "input": {
          "codec": "opus",
          "sampleRate": "16000",
          "frameSize": "1920"
        },
        "output": {
          "codec": "opus",
          "sampleRate": "16000",
          "frameSizeMs": "60"
        },
        "timbre": {
          "voiceSpeed": 1.0,
          "voiceVolume": 1.0
        }
      }
    }
  }
}
```

**PCM 格式配置：**
```json
{
  "mid": "uuid",
  "contentType": "EVENT",
  "uid": "user_id",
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
      }
    }
  }
}
```

#### 8.2.2 参数取值范围

| 参数               | 可选值         | 默认值 | 说明          |
| ------------------ | -------------- | ------ | ------------- |
| input.codec        | pcm, opus      | pcm    | 上行音频编码  |
| input.sampleRate   | 16000          | 16000  | 采样率        |
| input.frameSize    | 1920, 3840     | -      | OPUS 帧字节数 |
| output.codec       | pcm, opus, mp3 | mp3    | 下行音频编码  |
| output.sampleRate  | 16000          | 16000  | 采样率        |
| output.frameSizeMs | 60, 120        | 60     | 帧时长        |
| timbre.voiceSpeed  | 0.8 ~ 1.2      | 1.0    | 语速          |
| timbre.voiceVolume | 0.5 ~ 10.0     | 1.0    | 音量          |

### 8.3 字节序与编码约定

#### 8.3.1 数据编码

| 数据类型   | 编码方式      | 说明                     |
| ---------- | ------------- | ------------------------ |
| JSON 消息  | UTF-8         | WebSocket 文本帧         |
| 音频数据   | Base64        | 二进制转文本             |
| PCM 采样值 | Little-Endian | 小端序 16-bit 有符号整数 |

#### 8.3.2 Base64 编码

音频数据通过 Base64 编码后嵌入 JSON：

```
原始 PCM (1920 字节)
    │
    ▼
Base64 编码
    │
    ▼
约 2560 字符的字符串
    │
    ▼
嵌入 JSON audioBase64 字段
```

#### 8.3.3 UUID 格式

消息 ID (mid) 使用标准 UUID v4 格式：

```
格式: xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx

示例: f70e8955-8b39-4ae8-bba1-2bea4aa6c50b

其中:
- x: 随机十六进制字符 [0-9a-f]
- 4: 版本号 (固定为 4)
- y: 变体标识 [8-b]
```

### 8.4 实现检查清单

#### 8.4.1 连接建立检查

- [ ] 正确构造 WebSocket URL（包含所有必需参数）
- [ ] 设置 Authorization 请求头
- [ ] 实现 on_open, on_message, on_error, on_close 回调
- [ ] 收到 CFG_BOT_EVENT 后发送音频配置
- [ ] 启动心跳线程

#### 8.4.2 音频处理检查

- [ ] 麦克风采集：16kHz, 16bit, 单声道
- [ ] 帧大小正确：60ms = 960 采样点 = 1920 字节 (PCM)
- [ ] OPUS 编码器正确初始化 (APPLICATION_VOIP)
- [ ] Base64 编码音频数据
- [ ] 帧序号 index 从 1 递增

#### 8.4.3 播放处理检查

- [ ] 正确解析 TTS 消息
- [ ] 根据 audioAue 选择解码方式
- [ ] OPUS 解码器正确初始化
- [ ] 实现预缓冲机制 (建议 3 帧)
- [ ] 收到 TTS_COMPLETE 后调用 flush

#### 8.4.4 打断处理检查

- [ ] 监听 CALL_AGENT_INTERRUPTED 事件
- [ ] 收到打断事件后停止播放
- [ ] 清空播放队列
- [ ] 重置 OPUS 解码器状态
- [ ] 重置预缓冲状态

#### 8.4.5 错误处理检查

- [ ] 实现连接重试机制
- [ ] Token 过期自动刷新
- [ ] 解码失败时跳过而非崩溃
- [ ] 设备互踢时正确处理

---

## 9. 实现伪代码

本章提供与语言无关的伪代码实现参考，帮助理解核心逻辑。

### 9.1 主程序结构

```
┌─────────────────────────────────────────────────────────────┐
│                    主程序结构                                │
└─────────────────────────────────────────────────────────────┘

// 全局状态
struct AppState {
    websocket: WebSocket
    audio_player: AudioPlayer
    microphone: Microphone
    opus_encoder: OpusEncoder
    opus_decoder: OpusDecoder
    is_connected: bool
    is_speaking: bool          // 智能体是否在播放
    current_round_id: string
    audio_index: int
}

// 主入口
function main():
    state = AppState()
    
    // 1. 获取 Token
    token = get_access_token(ak, sk)
    
    // 2. 初始化音频组件
    state.microphone = Microphone(16000, 16bit, mono)
    state.audio_player = AudioPlayer(16000, 16bit, mono)
    state.opus_encoder = OpusEncoder(16000, 1, APPLICATION_VOIP)
    state.opus_decoder = OpusDecoder(16000, 1)
    
    // 3. 建立 WebSocket 连接
    url = build_websocket_url(bot_id, session_id, request_id)
    state.websocket = WebSocket(url, headers={"Authorization": "Bearer " + token})
    
    // 4. 设置回调
    state.websocket.on_open = on_open
    state.websocket.on_message = on_message
    state.websocket.on_error = on_error
    state.websocket.on_close = on_close
    
    // 5. 连接并运行
    state.websocket.connect()
    state.websocket.run_forever()
```

### 9.2 连接回调实现

```
┌─────────────────────────────────────────────────────────────┐
│                    连接回调实现                              │
└─────────────────────────────────────────────────────────────┘

function on_open(ws):
    // 等待 CFG_BOT_EVENT，然后发送配置
    // (实际实现中在 on_message 收到 CFG_BOT_EVENT 后发送)
    
    // 启动心跳线程
    start_thread(heartbeat_loop, ws)
    
    // 启动麦克风采集线程
    start_thread(audio_capture_loop, ws)
    
    // 启动音频播放线程
    start_thread(audio_play_loop)

function on_message(ws, message):
    data = json_parse(message)
    content_type = data["contentType"]
    
    switch (content_type):
        case "PONG":
            // 心跳响应，可忽略或记录
            break
            
        case "EVENT":
            handle_event(data)
            break
            
        case "ASR":
            handle_asr(data)
            break
            
        case "AGENT":
            handle_agent(data)
            break
            
        case "TTS":
            handle_tts(data)
            break
            
        case "ACTIVITY":
            handle_activity(data)
            break

function on_error(ws, error):
    log_error("WebSocket error: " + error)
    // 触发重连逻辑

function on_close(ws, code, reason):
    log_info("WebSocket closed: " + code + " " + reason)
    cleanup_resources()
```

### 9.3 事件处理实现

```
┌─────────────────────────────────────────────────────────────┐
│                    事件处理实现                              │
└─────────────────────────────────────────────────────────────┘

function handle_event(data):
    event_type = data["content"]["eventType"]
    event_data = data["content"]["eventData"]
    
    switch (event_type):
        case "CFG_BOT_EVENT":
            // 收到服务端配置，发送客户端音频配置
            send_audio_config(ws)
            break
            
        case "SERVER_VOICE_CHAT_UPDATED":
            log_info("配置已更新")
            break
            
        case "CALL_AGENT_START_EVENT":
            state.is_speaking = true
            state.current_round_id = data["content"]["roundId"]
            log_info("智能体开始处理: " + event_data["input"])
            break
            
        case "TTS_SENTENCE_START":
            // 显示字幕
            log_info("字幕: " + event_data["text"])
            break
            
        case "TTS_COMPLETE":
            // TTS 结束，刷新播放缓冲
            state.audio_player.flush()
            break
            
        case "COMPLETE":
            state.is_speaking = false
            log_info("对话轮次完成")
            break
            
        case "CALL_AGENT_INTERRUPTED":
            // ⚠️ 核心：打断处理
            handle_interrupt()
            break
            
        case "EMPTY_CONTENT":
            log_debug("未识别到有效内容")
            break
            
        case "USER_AUDIT_FAIL":
            log_warn("输入内容命中审核")
            break
            
        case "REPEAT_CLIENT_SESSION":
            log_error("设备互踢")
            ws.close()
            break

function handle_interrupt():
    log_info("收到打断事件")
    
    // 1. 停止播放
    state.audio_player.stop()
    
    // 2. 清空播放队列
    state.audio_player.clear_queue()
    
    // 3. 重置 OPUS 解码器
    state.opus_decoder = OpusDecoder(16000, 1)
    
    // 4. 重置播放状态
    state.audio_player.reset()
    state.is_speaking = false
```

### 9.4 音频处理实现

```
┌─────────────────────────────────────────────────────────────┐
│                    音频采集与发送                            │
└─────────────────────────────────────────────────────────────┘

function audio_capture_loop(ws):
    state.audio_index = 0
    frame_duration_ms = 60
    samples_per_frame = 960  // 16000 * 60 / 1000
    
    while (state.is_connected):
        // 1. 从麦克风读取 PCM 数据
        pcm_data = state.microphone.read(samples_per_frame)
        
        // 2. OPUS 编码 (可选，也可直接发送 PCM)
        opus_data = state.opus_encoder.encode(pcm_data, samples_per_frame)
        
        // 3. Base64 编码
        audio_base64 = base64_encode(opus_data)
        
        // 4. 构造消息
        state.audio_index++
        message = {
            "mid": generate_uuid(),
            "contentType": "AUDIO",
            "uid": user_id,
            "content": {
                "audioBase64": audio_base64,
                "index": state.audio_index
            }
        }
        
        // 5. 发送
        ws.send(json_stringify(message))
        
        // 6. 控制发送间隔
        sleep(frame_duration_ms * 0.8)  // 略快于实时


┌─────────────────────────────────────────────────────────────┐
│                    TTS 音频处理                              │
└─────────────────────────────────────────────────────────────┘

function handle_tts(data):
    content = data["content"]
    audio_base64 = content["audioBase64"]
    audio_format = content["audioAue"]
    is_finish = content["finish"]
    
    if (audio_base64 is empty):
        return
    
    // 1. Base64 解码
    audio_data = base64_decode(audio_base64)
    
    // 2. 根据格式解码为 PCM
    switch (audio_format):
        case "pcm":
            pcm_data = audio_data  // 直接使用
            break
            
        case "opus":
            frame_size = 960  // 60ms @ 16kHz
            pcm_data = state.opus_decoder.decode(audio_data, frame_size)
            break
            
        case "mp3":
            // MP3 需要累积后批量解码
            state.audio_player.add_mp3_chunk(audio_data)
            return
    
    // 3. 加入播放队列
    state.audio_player.enqueue(pcm_data)


┌─────────────────────────────────────────────────────────────┐
│                    音频播放循环                              │
└─────────────────────────────────────────────────────────────┘

function audio_play_loop():
    PREBUFFER_FRAMES = 3
    prebuffering = true
    
    while (state.is_connected):
        queue_size = state.audio_player.queue_size()
        
        // 预缓冲阶段
        if (prebuffering):
            if (queue_size >= PREBUFFER_FRAMES):
                prebuffering = false
                log_debug("预缓冲完成，开始播放")
            else:
                sleep(10)
                continue
        
        // 播放阶段
        if (queue_size == 0):
            sleep(5)
            continue
        
        pcm_data = state.audio_player.dequeue()
        state.audio_player.write_to_speaker(pcm_data)
```

### 9.5 心跳与配置

```
┌─────────────────────────────────────────────────────────────┐
│                    心跳循环                                  │
└─────────────────────────────────────────────────────────────┘

function heartbeat_loop(ws):
    interval_ms = 10000  // 10 秒
    
    while (state.is_connected):
        message = {
            "mid": generate_uuid(),
            "contentType": "PING",
            "uid": user_id
        }
        ws.send(json_stringify(message))
        sleep(interval_ms)


┌─────────────────────────────────────────────────────────────┐
│                    发送音频配置                              │
└─────────────────────────────────────────────────────────────┘

function send_audio_config(ws):
    message = {
        "mid": generate_uuid(),
        "contentType": "EVENT",
        "uid": user_id,
        "content": {
            "eventType": "CLIENT_VOICE_CHAT_UPDATE",
            "eventData": {
                "audio": {
                    "binary": false,
                    "input": {
                        "codec": "opus",
                        "sampleRate": "16000",
                        "frameSize": "1920"
                    },
                    "output": {
                        "codec": "opus",
                        "sampleRate": "16000",
                        "frameSizeMs": "60"
                    },
                    "timbre": {
                        "voiceSpeed": 1.0,
                        "voiceVolume": 1.0
                    }
                }
            }
        }
    }
    ws.send(json_stringify(message))
```

---

## 10. 版本历史

| 版本 | 日期       | 变更内容               |
| ---- | ---------- | ---------------------- |
| 1.0  | 2024-12-01 | 初始版本，完整协议规范 |

---

## 11. 参考资源

- **官方 API 文档**: https://joyinside.jdcloud.com/docs/#/zh-cn/realtimeVoiceChat/voiceChat
- **Token 获取接口**: https://joyinside.jdcloud.com/docs/#/zh-cn/authToken/getToken
- **OPUS 编解码库**: https://opus-codec.org/
- **WebSocket 协议**: RFC 6455
