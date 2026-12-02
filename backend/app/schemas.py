"""
Pydantic 请求/响应模型
"""
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime


# ============ 认证 ============
class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    role: str
    full_name: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


# ============ 用户 ============
class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=6)
    full_name: str = ""
    role: str = "viewer"  # admin / operator / viewer


class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None


class UserResponse(BaseModel):
    id: int
    username: str
    full_name: str
    role: str
    is_active: bool
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ============ PLC配置 ============
class PlcConfigBase(BaseModel):
    name: str = "默认PLC"
    ip: str
    rack: int = 0
    slot: int = 1
    db_number: int = 1
    offset_start_signal: int = 0
    offset_voltage: int = 2
    offset_pwm: int = 4
    offset_comm_freq: int = 6
    offset_speed: int = 8
    offset_status: int = 10
    offset_program_no: int = 12
    offset_pressure: int = 14
    offset_line_speed: int = 16
    offset_cycle_count: int = 18
    offset_swing_x: int = 20
    offset_swing_y: int = 22
    offset_sharpen_angle: int = 24
    offset_sharpen_time: int = 26
    collect_interval_ms: int = 50


class PlcConfigResponse(PlcConfigBase):
    id: int
    is_connected: bool

    class Config:
        from_attributes = True


class PlcTestRequest(BaseModel):
    ip: str
    rack: int = 0
    slot: int = 1


# ============ 数据 ============
class RealtimeData(BaseModel):
    timestamp: str
    start_signal: int
    voltage: int
    pwm: int
    comm_freq: int
    speed: int
    status: int
    program_no: int
    pressure: int
    line_speed: int
    cycle_count: int
    swing_x: int
    swing_y: int
    sharpen_angle: int
    sharpen_time: int


class HistoryQuery(BaseModel):
    start_time: str
    end_time: str
    fields: Optional[List[str]] = None  # 为空则查全部


class HistoryDataPoint(BaseModel):
    time: str
    values: Dict[str, Any]
