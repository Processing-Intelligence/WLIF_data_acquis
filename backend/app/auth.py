"""
JWT 认证与权限管理（纯 SQLite 版）
已取消登录密码验证：所有请求默认以 admin 身份放行
"""
from datetime import datetime, timedelta
from typing import Optional
import bcrypt
from jose import JWTError, jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from app.config import settings
from app.database import get_db

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def hash_password(password: str) -> str:
    """使用 bcrypt 哈希密码"""
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """验证密码"""
    try:
        return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))
    except Exception:
        return False


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def get_user_by_username(username: str):
    """从 SQLite 查询用户"""
    with get_db() as conn:
        cursor = conn.execute("SELECT * FROM users WHERE username = ?", (username,))
        row = cursor.fetchone()
        return dict(row) if row else None


# 默认 admin 用户（已取消登录验证时使用）
DEFAULT_ADMIN_USER = {
    "id": 1,
    "username": "admin",
    "full_name": "管理员",
    "role": "admin",
    "is_active": 1,
}


def get_current_user(token: str = Depends(oauth2_scheme)):
    """
    已取消登录密码验证：
    - 若携带有效 token 则解析对应用户
    - 若未携带 token 或 token 无效，默认返回 admin 用户
    """
    if token:
        try:
            payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
            username: str = payload.get("sub")
            if username:
                user = get_user_by_username(username)
                if user and user["is_active"]:
                    return user
        except JWTError:
            pass
    # 未携带有效 token 时，默认以 admin 身份放行
    return DEFAULT_ADMIN_USER


def require_admin(current_user=Depends(get_current_user)):
    if current_user["role"] != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return current_user


def require_operator(current_user=Depends(get_current_user)):
    if current_user["role"] not in ("admin", "operator"):
        raise HTTPException(status_code=403, detail="需要操作员及以上权限")
    return current_user
