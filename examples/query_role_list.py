# -*- coding: utf-8 -*-
"""
@Author: ext.machenjun1@jd.com
@Date: 2025-10-15 
@Description: 
    查询角色列表示例
    参考API文档：https://joyinside.jdcloud.com/docs/#/zh-cn/agent/query_role_list

Copyright (c) 2025 by JD, All Rights Reserved.
"""
import json
import uuid
import requests
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from auth_token_demo import get_token
from config import *
from joy_inside_py.api_config import URL_ROLES_QUERY
from util.logger import logger


def role_list():
    authorization = get_token()
    headers = {"Authorization": "Bearer " + authorization}
    params = {
        "requestId": str(uuid.uuid4()),
        "appId": APP_ID,
        "botId": BOT_ID
    }

    res = requests.post(URL_ROLES_QUERY, stream=False, headers=headers, json=params)
    if res.status_code != 200:
        logger.error(f"请求异常 %s", res.status_code)
        return

    result_json = json.loads(res.text)
    if result_json["code"] == '0000':
        for role in result_json["data"]:
            logger.info(role)
    else:
        logger.info("角色列表为空")


if __name__ == '__main__':
    role_list()
