"""
认证路由 - 登录、修改密码（纯 SQLite 版）
"""
from fastapi import APIRouter, Depends, HTTPException
from app.database import get_db
from app.schemas import LoginRequest, TokenResponse, ChangePasswordRequest
from app.auth import verify_password, create_access_token, get_current_user, hash_password, get_user_by_username

router = APIRouter(prefix="/api/auth", tags=["认证"])


@router.post("/login", response_model=TokenResponse)
def login(req: LoginRequest):
    user = get_user_by_username(req.username)
    if not user or not verify_password(req.password, user["hashed_password"]):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    if not user["is_active"]:
        raise HTTPException(status_code=403, detail="账号已被禁用")

    token = create_access_token(data={"sub": user["username"], "role": user["role"]})
    return TokenResponse(
        access_token=token,
        username=user["username"],
        role=user["role"],
        full_name=user["full_name"]
    )


@router.post("/change-password")
def change_password(req: ChangePasswordRequest, current_user=Depends(get_current_user)):
    if not verify_password(req.old_password, current_user["hashed_password"]):
        raise HTTPException(status_code=400, detail="原密码错误")
    with get_db() as conn:
        conn.execute(
            "UPDATE users SET hashed_password = ? WHERE id = ?",
            (hash_password(req.new_password), current_user["id"])
        )
    return {"message": "密码修改成功"}


@router.get("/me")
def get_me(current_user=Depends(get_current_user)):
    return {
        "id": current_user["id"],
        "username": current_user["username"],
        "full_name": current_user["full_name"],
        "role": current_user["role"]
    }
