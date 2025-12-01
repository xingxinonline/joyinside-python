# -*- coding: utf-8 -*-

"""
文本对话示例
参考API文档：https://joyinside.jdcloud.com/docs/#/zh-cn/chat/textChat
"""

import json
import uuid
import requests
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from auth_token_demo import get_token
from config import *
from joy_inside_py.api_config import URL_TEXT_CHAT
from util.logger import logger


def chat():
    authorization = get_token()
    headers = {"Authorization": "Bearer " + authorization}
    params = {
        "requestId": str(uuid.uuid4()),
        "botId": BOT_ID,
        "messages": [
            {
                "role": "user",
                "content": "你是joyinside智能助手，请回答我的问题。每次回复不超过50字。"
            },
            {
                "role": "assistant",
                "content": "你好，我是joyinside智能助手，很高兴为你服务。请问您有什么问题需要我帮助解答的？"
            },
            {
                "role": "user",
                "content": "给我讲个故事"
            }
        ]
    }

    # 打印requestId
    logger.info("requestId: %s", params["requestId"])

    res = requests.post(URL_TEXT_CHAT, stream=True, headers=headers, json=params)
    if res.status_code != 200:
        logger.info("请求异常: %s", res.status_code)
        return

    for line_str in res.iter_lines(decode_unicode=True):
        if line_str.startswith('data:'):
            try:
                data = json.loads(line_str[5:].strip())
                finish_reason = data["choices"][0]["finish_reason"]
                if "stop" == finish_reason:
                    logger.info("回复结束")
                    return

                logger.info("回复文本: %s", data["choices"][0]["delta"]["content"])
            except json.JSONDecodeError:
                logger.info(f"JSON解析错误: {line_str}")


if __name__ == '__main__':
    chat()
