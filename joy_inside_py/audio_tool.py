# -*- coding: utf-8 -*-
import base64
import json
import time
import uuid
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from joy_inside_py.api_config import BYTES_PER_FRAME, FRAME_MS
from util.logger import logger

# PCM_FILE_PATH = "examples/test.pcm"
PCM_FILE_PATH = "../examples/test.pcm"


def send_audio(ws, uid):
    with open(PCM_FILE_PATH, 'rb') as f:
        index = 0
        while True:
            data = f.read(BYTES_PER_FRAME)
            if not data:
                break

            # 判断是否是最后一次读取
            if len(data) < BYTES_PER_FRAME:
                index = ~index  # 取反操作

            logger.info(f"序号: {index}, 音频字节数: {len(data)}")
            audio_base64 = base64.b64encode(data).decode('utf-8')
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
            index += 1
            time.sleep(FRAME_MS / 1000)
