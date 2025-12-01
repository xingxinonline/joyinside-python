# -*- coding: utf-8 -*-

"""
配置准备
参考API文档：https://joyinside.jdcloud.com/docs/#/zh-cn/api_overview

配置说明：
1. 复制 .env.example 为 .env
2. 在 .env 文件中填入你的实际配置
"""

import os
from dotenv import load_dotenv

# 加载 .env 文件
load_dotenv()

ACCESS_VERSION = os.getenv("ACCESS_VERSION", "V2")
ACCESS_KEY = os.getenv("ACCESS_KEY", "")
ACCESS_KEY_SECRET = os.getenv("ACCESS_KEY_SECRET", "")
VENDOR_ID = int(os.getenv("VENDOR_ID", "0"))
APP_ID = os.getenv("APP_ID", "")
BOT_ID = os.getenv("BOT_ID", "")

