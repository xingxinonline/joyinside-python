# 立创实战派 ESP32-S3 实时对话终端方案设计

## 1. 项目概述
本项目旨在基于 **立创实战派 ESP32-S3 开发板**，实现 JoyInside 协议定义的 **自由对话模式（Free Mode）** 语音交互终端。该终端将具备全双工语音通话、实时回声消除（AEC）、智能打断（Barge-in）等功能，提供接近真人面对面交流的自然体验。

## 2. 硬件平台分析

### 2.1 核心硬件资源
*   **主控芯片**: ESP32-S3 (双核 Xtensa LX7, 240MHz, AI 指令扩展)
*   **音频 ADC**: ES7210 (4通道 ADC，支持 TDM 模式)
*   **音频 DAC**: ES8311 (单通道 DAC)
*   **麦克风**: 板载双麦克风阵列 (Mic1, Mic2)
*   **存储**: 16MB Flash, 8MB PSRAM (对音频缓冲至关重要)

### 2.2 音频链路设计 (关键)
本方案的核心在于利用硬件回采电路实现高质量 AEC。

*   **输入路径 (I2S TDM 模式)**:
    *   **Slot 0**: Mic 1 (左麦克风) - **主拾音**
    *   **Slot 1**: Mic 2 (右麦克风) - 辅助/备用
    *   **Slot 2**: **Reference Signal (参考信号)** - 来自 ES8311 输出的硬件回环
    *   **Slot 3**: 空/保留
*   **输出路径 (I2S Standard/Left-Justified)**:
    *   发送给 ES8311 进行播放。

> **设计决策**: 必须配置 ES7210 和 ESP32-S3 的 I2S 接口工作在 **TDM 模式**，以单根数据线同时采集 3 路信号。

## 3. 软件架构设计

### 3.1 总体架构
系统基于 **ESP-IDF** 和 **FreeRTOS** 构建，采用模块化设计。

```text
+---------------------------------------------------------------+
|                       业务逻辑层 (AppLogic)                   |
|                                                               |
|  +----------------+    +----------------+    +--------------+ |
|  | WebSocket 客户端|<-->| 协议解析/封装  |<-->| 对话状态机   | |
|  +-------^--------+    +----------------+    +--------------+ |
+----------|----------------------------------------------------+
           | (Opus 数据流)
           v
+---------------------------------------------------------------+
|                    音频处理流水线 (AudioPipeline)             |
|                                                               |
| [上行链路]                                                    |
|  +-------+    +-----+    +----+    +-----+    +-----------+   |
|  | Split |--->| AEC |--->| NS |--->| AGC |--->| Opus 编码 |   |
|  +---^---+    +-----+    +----+    +-----+    +-----------+   |
|      |                                              ^         |
|      |                                              |         |
| [下行链路]                                          |         |
|  +-----------+    +-----------+                     |         |
|  | Opus 解码 |--->| 抖动缓冲  |                     |         |
|  +-----------+    +-----|-----+                     |         |
+-------------------------|---------------------------|---------+
           ^              |                           |
           |              v                           |
+-----------------------------------------------------|---------+
|                       驱动层 (Driver)               |         |
|                                                     |         |
|  +----------------+             +--------------+    |         |
|  | I2S TDM 接收   |             |   I2S 发送   |    |         |
|  +-------^--------+             +-------|------+    |         |
|          |                              |           |         |
|  +-------|------------------------------|--------+  |         |
|  |       Codec 驱动 (ES7210 / ES8311)            |  |         |
|  +-----------------------------------------------+  |         |
+-----------------------------------------------------+         |
           |                              |                     |
           |                              v                     |
+---------------------------------------------------------------+
|                       硬件层 (Hardware)                       |
|                                                               |
|  +--------+   +----------+        +--------+      +-------+   |
|  | 双麦克风|   | 硬件回采 |        | 扬声器 |      | Wi-Fi |   |
|  +--------+   +----------+        +--------+      +-------+   |
+---------------------------------------------------------------+
```

### 3.2 核心任务 (Tasks) 划分

为了保证音频的实时性，建议划分以下 FreeRTOS 任务：

1.  **Audio Capture Task (高优先级)**:
    *   从 I2S 读取 TDM 数据 (e.g., 10ms/帧)。
    *   执行通道拆分 (De-interleave)。
    *   执行 3A 算法 (AEC -> NS -> AGC)。
    *   将处理后的 PCM 放入编码队列。
2.  **Audio Playback Task (高优先级)**:
    *   从播放 RingBuffer 读取 PCM 数据。
    *   写入 I2S 发送端口。
    *   *关键*: 响应“清空缓冲”指令以实现快速打断。
3.  **Network/Protocol Task (中优先级)**:
    *   维护 WebSocket 连接。
    *   **上行**: 从编码队列取 PCM -> Opus 编码 -> 封装 JSON -> 发送。
    *   **下行**: 接收 JSON -> 解析 -> Opus 解码 -> 放入播放 RingBuffer。
    *   处理信令 (Config, Heartbeat, Interrupt)。

### 3.3 核心交互时序图

#### 3.3.1 音频采集与上传流水线

```mermaid
sequenceDiagram
    participant I2S as I2S Driver
    participant CapTask as Audio Capture Task
    participant Algo as 3A Algorithm
    participant NetTask as Network Task
    participant WS as WebSocket

    loop Every 10ms
        I2S->>CapTask: DMA Interrupt (TDM Data)
        activate CapTask
        CapTask->>CapTask: De-interleave (Mic, Ref)
        CapTask->>Algo: Process(Mic, Ref)
        activate Algo
        Algo-->>CapTask: Clean PCM (Mono)
        deactivate Algo
        CapTask->>NetTask: Queue PCM Data
        deactivate CapTask
    end

    loop Every 60ms (Opus Frame)
        activate NetTask
        NetTask->>NetTask: Opus Encode
        NetTask->>NetTask: JSON Pack
        NetTask->>WS: Send AUDIO Message
        deactivate NetTask
    end
```

#### 3.3.2 下行播放与打断机制

```mermaid
sequenceDiagram
    participant WS as WebSocket
    participant NetTask as Network Task
    participant PlayBuf as RingBuffer
    participant PlayTask as Playback Task
    participant I2S as I2S Driver

    par Normal Playback
        WS->>NetTask: Receive TTS (Opus)
        NetTask->>NetTask: Opus Decode
        NetTask->>PlayBuf: Write PCM
        loop Playback Loop
            PlayTask->>PlayBuf: Read PCM
            PlayTask->>I2S: Write DMA
        end
    and Barge-in Event
        WS->>NetTask: Event: CALL_AGENT_INTERRUPTED
        activate NetTask
        NetTask->>PlayTask: Set Stop Flag
        NetTask->>PlayBuf: Clear Buffer!
        NetTask->>NetTask: Reset Opus Decoder
        deactivate NetTask
        Note over PlayTask: Stop writing to I2S immediately
    end
```

## 4. 关键技术方案

### 4.1 音频驱动配置
*   **采样率**: 16000 Hz (全链路统一)
*   **位深**: 16 bit
*   **I2S 模式**:
    *   RX: TDM, 4 Slots, 32-bit slot width (适配 ES7210)
    *   TX: Standard I2S / PCM
*   **DMA Buffer**: 需精心调整，平衡延迟与抗抖动能力 (建议 60ms 左右)。

### 4.2 3A 算法集成
*   **库选择**: 移植 Google WebRTC APM (Audio Processing Module) 或使用 ESP-ADF 提供的算法库。
*   **AEC 配置**:
    *   `Capture Stream`: Slot 0 (Mic 1)
    *   `Reverse Stream`: Slot 2 (Ref)
    *   模式: 推荐 `AEC Mobile` 模式以节省 ESP32 算力。
*   **NS/AGC**: 开启轻度降噪和自动增益，保证上传音量稳定。

### 4.3 编解码方案
*   **库**: `libopus` (ESP-IDF 组件管理器可直接引入)。
*   **参数**:
    *   Sample Rate: 16kHz
    *   Channels: 1 (Mono)
    *   Frame Size: 60ms (960 samples)
    *   Bitrate: ~24kbps (VBR)
    *   Application: `OPUS_APPLICATION_VOIP`

### 4.4 网络通信
*   **组件**: `esp_websocket_client`
*   **策略**:
    *   保持长连接，心跳间隔 15s。
    *   发送音频数据时不阻塞主线程。
    *   接收数据需处理粘包/拆包 (虽然 WebSocket 也就是帧，但 JSON 解析需注意)。

## 5. 业务逻辑与打断机制

### 5.1 启动流程
1.  初始化 NVS, Wi-Fi, I2S, Codec。
2.  连接 WebSocket 服务器 (鉴权)。
3.  发送 `CLIENT_VOICE_CHAT_UPDATE` 配置音频参数 (Opus/16k/60ms)。
4.  开启音频采集任务，开始流式上传。

### 5.2 打断机制 (Barge-in) 实现
当收到服务端下发的 `CALL_AGENT_INTERRUPTED` 事件时：
1.  **立即停止**: 设置标志位，停止向 I2S 写入新的 TTS 数据。
2.  **清空缓冲**: `xRingbufferClear(playback_buffer)`。
3.  **重置解码器**: 调用 `opus_decoder_ctl(dec, OPUS_RESET_STATE)`，防止爆音。
4.  **丢弃旧包**: 记录当前 `roundId`，丢弃网络队列中属于该轮次的剩余 TTS 包。

## 6. 开发路线图

### Phase 1: 硬件验证与驱动 (C/C++)
- [ ] 搭建 ESP-IDF 开发环境。
- [ ] 调通 ES7210 (TDM模式) 和 ES8311 驱动。
- [ ] 实现 `Mic -> I2S -> Memory -> I2S -> Spk` 的音频直通。
- [ ] 验证硬件回采通道 (Slot 2) 是否有数据。

### Phase 2: 算法移植与调优
- [ ] 引入 WebRTC APM 库。
- [ ] 实现 `(Mic, Ref) -> AEC -> Out` 处理链路。
- [ ] 调整 AEC 参数，确保回声消除效果。

### Phase 3: 网络与协议栈
- [ ] 调通 Wi-Fi 和 WebSocket 连接。
- [ ] 实现 JSON 协议封装与解析。
- [ ] 集成 Opus 编解码。

### Phase 4: 综合联调
- [ ] 整合所有模块，实现全双工对话。
- [ ] 调试打断功能的响应速度。
- [ ] 优化内存使用 (PSRAM 分配) 和 任务优先级。
