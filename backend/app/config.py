"""
全局配置（极简版，不依赖 pydantic-settings）
"""
import os
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"))


class Settings:
    HOST = os.getenv("HOST", "0.0.0.0")
    PORT = int(os.getenv("PORT", "8021"))
    DEBUG = os.getenv("DEBUG", "true").lower() == "true"

    SECRET_KEY = os.getenv("SECRET_KEY", "zhui-zhi-gong-ke-secret-key-2024")
    ALGORITHM = os.getenv("ALGORITHM", "HS256")
    ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440"))

    PLC_IP = os.getenv("PLC_IP", "192.168.0.1")
    PLC_RACK = int(os.getenv("PLC_RACK", "0"))
    PLC_SLOT = int(os.getenv("PLC_SLOT", "1"))
    PLC_DB_NUMBER = int(os.getenv("PLC_DB_NUMBER", "1"))
    COLLECT_INTERVAL_MS = int(os.getenv("COLLECT_INTERVAL_MS", "50"))

    # ---- 检测记录根目录（CenterControl 工艺进程落盘位置，可用环境变量覆盖）----
    CENTER_CONTROL_ROOT = os.getenv(
        "CENTER_CONTROL_ROOT", "/home/wolif_ae012/CenterControl_release/CenterControl")
    # 2D：海康抓拍归档 BMP 目录（CoarseLocalPhoto.bmp 同目录下的 archive）
    RECORD_VISION2D_DIR = os.getenv(
        "RECORD_VISION2D_DIR", "/home/zz/Work/model/img/conf_images/archive")
    # 2.5D：误差修正 SrlinkDataEC_* 输出目录（C++ 相对路径 ./tmp）
    RECORD_PROFILE25D_DIR = os.getenv(
        "RECORD_PROFILE25D_DIR", os.path.join(CENTER_CONTROL_ROOT, "tmp"))
    # 点云：线激光轮廓 depend/<程序号>/*_data_x|z.csv
    RECORD_POINTCLOUD_DIR = os.getenv(
        "RECORD_POINTCLOUD_DIR", os.path.join(CENTER_CONTROL_ROOT, "depend"))


settings = Settings()
