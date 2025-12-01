# -*- coding: utf-8 -*-
"""
@Author: ext.machenjun1@jd.com
@Date: 2025-10-16 
@Description: 

Copyright (c) 2025 by JD, All Rights Reserved.
"""
import logging
import os
import sys
from datetime import datetime

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def setup_logger():
    # 创建日志目录
    log_dir = f"{os.path.dirname(os.path.dirname(os.path.abspath(__file__)))}/logs"
    os.makedirs(log_dir, exist_ok=True)
    # 生成带时间戳的日志文件名
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = os.path.join(log_dir, f"joyinside_log_{timestamp}.log")
    # 创建logger
    logger = logging.getLogger("Joyinside_python")

    # 重要：防止日志重复
    if logger.handlers:  # 如果已经有handler，先清除
        logger.handlers.clear()
    # 设置日志级别
    logger.setLevel(logging.DEBUG)  
    
    # 添加文件处理器
    file_handler = logging.FileHandler(log_file, encoding='utf-8', mode='a')
    file_handler.setLevel(logging.DEBUG)
    # 创建格式化器
    formatter = logging.Formatter(
        '%(asctime)s.%(msecs)03d - %(name)s - %(filename)s - %(funcName)s - line %(lineno)d - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'#[:-3]  # 精确到毫秒
    )
    file_handler.setFormatter(formatter)
    
    # 添加控制台处理器
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    # 创建格式化器
    console_formatter = logging.Formatter( '%(asctime)s.%(msecs)03d - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    console_handler.setFormatter(console_formatter)
    
    # 设置其他库的日志级别
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("onnxruntime").setLevel(logging.ERROR)
    # 添加处理器到logger
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger


logger = setup_logger()
