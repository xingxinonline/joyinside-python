# -*- coding: utf-8 -*-
import binascii
import hashlib
import hmac


def generate_sign(accessVersion, accessTimestamp, accessNonce, accessKeyId, accessKeySecret):
    params = {
        "accessVersion": accessVersion,
        "accessTimestamp": accessTimestamp,
        "accessNonce": accessNonce,
        "accessKeyId": accessKeyId
    }

    # 将params的key转为小写并排序
    lower_key_params = {k.lower(): params[k] for k in params}
    sorted_params = sorted(lower_key_params.items(), key=lambda item: item[0])

    # 拼接key=value
    joint_params = '&'.join([f'{k}={str(v)}' for k, v in sorted_params])

    # 计算签名
    h = hmac.new(accessKeySecret.encode('utf-8'), joint_params.encode('utf-8'), digestmod=hashlib.md5)
    return binascii.hexlify(h.digest()).decode('utf-8')
