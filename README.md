# 附身智能 API 使用示例
官方文档地址：https://joyinside.jdcloud.com/docs/#/zh-cn/api_overview


## 准备工作

1. 登陆 https://joy-inside.jd.com 可在"我的"获取 AccessKey ID 和 AccessKey Secret。
2. 在[config.py](config.py)中，设置应用及设备信息。

## 文档

| 文档                                         | 说明                           |
| -------------------------------------------- | ------------------------------ |
| [语音对话接入指南](docs/voice_chat_guide.md) | WebSocket 语音对话详细接入文档 |

## 示例代码

| Example       | File                                                        |
|---------------|-------------------------------------------------------------|
| 应用配置          | [config.py](config.py)                                      |
| AK/SK签名       | [auth.py](joy_inside_py/auth.py)                            |
| JWT令牌         | [auth_token_demo.py](examples/auth_token_demo.py)           |
| 设备注册          | [device_register_demo.py](examples/device_register_demo.py) |
| WebSocket语音对话 | [websocket_voice_chat_demo.py](examples/websocket_voice_chat_demo.py) |
| 文本对话          | [text_chat_demo.py](examples/text_chat_demo.py)                     |

