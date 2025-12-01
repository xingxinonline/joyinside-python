# 自由模式方案架构文档

## 1. 概述

### 1.1 背景
自由对话模式（Free Mode）旨在提供一种接近真人面对面交流的自然语音交互体验。与传统的“按键说话”（Push-to-Talk）模式不同，自由模式下用户无需手动触发录音，系统能够自动检测用户语音（VAD），并在用户说话时智能打断机器人的回复（Barge-in），实现全双工（Full-Duplex）或半双工的流畅对话。

### 1.2 设计目标
- **自然交互**：无需唤醒词，无需按键，张口即说。
- **低延迟**：端到端延迟控制在秒级以内，提供即时响应感。
- **智能打断**：用户可随时打断机器人说话，机器人应立即停止并倾听。
- **抗噪与回声消除**：在嘈杂环境或机器人正在说话时，仍能准确识别用户指令。

---

## 2. 总体架构

系统采用 **客户端-服务端** 架构，通过 **WebSocket** 长连接进行全双工通信。

```mermaid
graph TD
    User((用户))
    
    subgraph Client [客户端设备]
        direction TB
        Mic[麦克风采集]
        Spk[扬声器播放]
        AEC[AEC回声消除]
        OpusEnc[OPUS编码]
        OpusDec[OPUS解码]
        JitterBuf[抖动缓冲]
        WS_Client[WebSocket客户端]
        
        Mic --> AEC
        Spk -.->|参考信号| AEC
        AEC --> OpusEnc
        OpusEnc --> WS_Client
        
        WS_Client --> OpusDec
        OpusDec --> JitterBuf
        JitterBuf --> Spk
    end

    subgraph Cloud [云端服务]
        direction TB
        WS_Server[WebSocket网关]
        VAD[云端VAD]
        ASR[语音识别]
        LLM[大模型]
        TTS[语音合成]
        Control[对话控制中心]
        
        WS_Server --> VAD
        VAD --> ASR
        ASR --> LLM
        LLM --> TTS
        TTS --> WS_Server
        
        VAD -.->|语音开始信号| Control
        Control -.->|打断指令| WS_Server
    end

    User <-->|声波| Client
    WS_Client <==>|WSS协议 / 全双工| WS_Server

    classDef component fill:#f9f,stroke:#333,stroke-width:2px;
    classDef cloud fill:#e1f5fe,stroke:#0277bd,stroke-width:2px;
    class Client component
    class Cloud cloud
```

### 2.1 客户端 (Client)
客户端负责音频的采集、播放以及与云端的通信。
- **音频采集**：持续采集麦克风数据（推荐 16kHz, 16bit, 单声道）。
- **音频处理**：
    - **AEC (Acoustic Echo Cancellation)**：关键组件。消除设备自身播放的声音被麦克风再次录入，防止机器人“听到自己说话”而误触发。
    - **NS (Noise Suppression)**：降低环境噪音。
- **编解码**：
    - **上行**：推荐使用 OPUS 编码，降低带宽占用。
    - **下行**：支持 OPUS/PCM 流式播放。
- **网络模块**：维护 WebSocket 连接，处理断连重连、心跳保活。
- **播放控制**：接收 TTS 流并播放，**关键在于响应打断信号立即停止播放并清空缓冲**。

### 2.2 服务端 (Server)
服务端负责核心的语音处理和对话逻辑。
- **云端 VAD**：实时分析上行音频流，检测用户是否开始说话（Start of Speech）和结束说话（End of Speech）。
- **ASR (Automatic Speech Recognition)**：将语音流转换为文本。
- **LLM (Large Language Model)**：理解用户意图并生成回复。
- **TTS (Text to Speech)**：将回复文本流式合成为音频。
- **对话控制**：协调各模块，特别是处理打断逻辑。当 VAD 检测到用户说话时，立即终止当前的 TTS 生成和下发，并通知客户端停止播放。

---

## 3. 核心流程

### 3.1 语音交互循环流程

下图展示了从用户说话到听到回复的完整数据流转过程。

```mermaid
flowchart TD
    Start([开始]) --> Connect[建立WebSocket连接]
    Connect --> Config[交换音频配置]
    Config --> IdleState{空闲状态}
    
    subgraph UploadLoop [上行链路]
        MicRec[麦克风采集] --> AECProc[回声消除]
        AECProc --> Encode[OPUS编码]
        Encode --> WSSend[WebSocket发送]
    end
    
    IdleState --> MicRec
    
    subgraph CloudProcess [云端处理]
        WSSend --> VADCheck{VAD检测}
        VADCheck -- 静音 --> Discard[丢弃/保持连接]
        VADCheck -- 有语音 --> ASRRec[ASR识别]
        ASRRec --> LLMGen[LLM生成]
        LLMGen --> TTSGen[TTS合成]
    end
    
    subgraph DownloadLoop [下行链路]
        TTSGen --> WSRecv[WebSocket接收]
        WSRecv --> Decode[OPUS解码]
        Decode --> Buffer[播放缓冲]
        Buffer --> Play[扬声器播放]
    end
    
    Play --> IdleState
```

### 3.2 打断机制 (Barge-in) 时序图

这是自由模式最核心的特性。当机器人正在说话时，用户插话会触发打断。

```mermaid
sequenceDiagram
    participant User as 用户
    participant Client as 客户端
    participant Cloud as 云端服务

    Note over Client, Cloud: 状态: 机器人正在播放回复(TTS)
    Cloud->>Client: TTS音频帧 (持续下发)
    Client->>User: 播放音频...

    Note over User: 用户突然插话: "停一下!"
    User->>Client: 声波输入
    Client->>Cloud: 上传音频流 (包含用户语音)

    Note over Cloud: VAD检测到语音活动 (Start of Speech)
    Cloud->>Cloud: 触发打断逻辑
    
    par 并行处理
        Cloud->>Client: Event: CALL_AGENT_INTERRUPTED ⚡
        Cloud->>Cloud: 停止当前TTS生成任务
        Cloud->>Cloud: 准备识别新的用户语音
    end

    Note over Client: 收到打断事件
    Client->>Client: 1. 立即停止播放
    Client->>Client: 2. 清空播放缓冲队列
    Client->>Client: 3. 重置解码器状态
    
    Note over Client, Cloud: 进入新一轮对话
    Cloud->>Client: ASR识别结果: "停一下"
    Cloud->>Client: Event: CALL_AGENT_START
    Cloud->>Client: 新的回复音频...
```

---

## 4. 关键技术挑战与方案

### 4.1 回声消除 (AEC)
- **问题**：在自由模式下，麦克风常开。如果设备没有良好的 AEC，扬声器播放的声音会被麦克风录入，导致云端 VAD 误判为用户在说话，从而触发错误的打断或死循环（机器人听到自己声音 -> 以为用户说话 -> 打断自己 -> 识别出自己的话 -> 回复 -> 再次听到...）。
- **方案**：
    - **硬件 AEC**：推荐使用带有硬件 DSP 的麦克风阵列。
    - **软件 AEC**：在客户端集成 WebRTC APM 等库进行软件回声消除。
    - **云端辅助**：虽然主要依赖端侧，但云端可辅助判断音频特征。

### 4.2 网络延迟
- **问题**：高延迟会导致打断不及时，用户体验差（用户已经说完打断的话了，机器人还在喋喋不休）。
- **方案**：
    - **WebSocket 长连接**：减少握手开销。
    - **流式传输**：音频分帧传输（推荐 60ms/帧），ASR/TTS/LLM 全链路流式处理。
    - **边缘节点**：就近接入。

### 4.3 丢包与抖动
- **问题**：网络不稳定导致音频卡顿或快进。
- **方案**：
    - **Jitter Buffer**：客户端实现抖动缓冲（Jitter Buffer），在延迟和流畅性之间寻找平衡。
    - **OPUS 编码**：使用 OPUS 的丢包隐藏（PLC）和前向纠错（FEC）特性。

---

## 5. 状态机设计

客户端需要维护一个清晰的状态机来管理复杂的交互逻辑。

```mermaid
stateDiagram-v2
    [*] --> DISCONNECTED
    
    DISCONNECTED --> CONNECTING : connect()
    CONNECTING --> IDLE : on_open / config
    
    state "已连接 (Connected)" as Connected {
        IDLE : 空闲 / 等待唤醒
        LISTENING : 正在录音上传 (逻辑状态)
        PROCESSING : 等待回复 (思考中)
        SPEAKING : 正在播放回复
        INTERRUPTED : 打断处理中
        
        IDLE --> LISTENING : 用户开始说话(VAD)
        LISTENING --> PROCESSING : 语音结束
        PROCESSING --> SPEAKING : 收到TTS音频
        
        SPEAKING --> IDLE : 播放完成 (COMPLETE)
        SPEAKING --> INTERRUPTED : 收到打断事件
        
        INTERRUPTED --> LISTENING : 继续上传音频
        
        state SPEAKING {
            [*] --> Buffering
            Buffering --> Playing : 缓冲满足阈值
            Playing --> [*]
        }
    }
    
    Connected --> DISCONNECTED : on_close / error
```

### 5.1 状态说明
- **IDLE (空闲)**：连接建立，等待音频输入或下行消息。
- **LISTENING (聆听)**：用户正在说话（本地可能无感知，由云端 VAD 判断，但客户端持续上传）。
- **PLAYING (播放)**：正在播放 TTS 音频。
- **INTERRUPTED (被打断)**：收到打断信号，执行清理操作，过渡回 IDLE/LISTENING。

---

## 6. 接口协议简述
详细协议请参考《自由对话模式协议规范》。

- **上行**：
    - `AUDIO`: 音频数据包
    - `PING`: 心跳
    - `CLIENT_VOICE_CHAT_UPDATE`: 配置更新
- **下行**：
    - `TTS`: 音频数据包
    - `CALL_AGENT_INTERRUPTED`: 打断事件
    - `CALL_AGENT_START_EVENT`: 机器人开始响应
    - `TTS_SENTENCE_START`: 字幕同步

---

## 7. 总结
自由模式通过全链路的流式处理和云端 VAD/打断机制，实现了自然的语音交互。客户端的实现重点在于**稳定的音频采集**、**有效的回声消除**以及**对打断事件的快速响应**。
