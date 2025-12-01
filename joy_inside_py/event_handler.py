# -*- coding: utf-8 -*-

import json
import time
import uuid

from util.logger import logger

def ping(ws, uid):
    ping_param = {"mid": str(uuid.uuid4()), "contentType": "PING", "uid": uid}
    while True:
        ws.send(json.dumps(ping_param))
        logger.info(json.dumps(ping_param))
        time.sleep(10)


def send_event_data(ws, uid, evenType, *args):
    event_param = {
        "mid": str(uuid.uuid4()),
        "contentType": "EVENT",
        "uid": uid,
        "content": {
            "eventType": evenType
        }
    }
    ws.send(json.dumps(event_param))
