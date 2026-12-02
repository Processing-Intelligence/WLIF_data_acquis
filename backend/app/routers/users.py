"""
用户管理路由 - CRUD（纯 SQLite 版）
"""
from fastapi import APIRouter, Depends, HTTPException
from app.database import get_db
from app.schemas import UserCreate, UserUpdate
from app.auth import get_current_user, require_admin, hash_password

router = APIRouter(prefix="/api/users", tags=["用户管理"])


@router.get("")
def list_users(current_user=Depends(require_admin)):
    with get_db() as conn:
        cursor = conn.execute("SELECT id, username, full_name, role, is_active, created_at FROM users ORDER BY id")
        return [dict(row) for row in cursor.fetchall()]


@router.post("")
def create_user(req: UserCreate, current_user=Depends(require_admin)):
    with get_db() as conn:
        if conn.execute("SELECT 1 FROM users WHERE username=?", (req.username,)).fetchone():
            raise HTTPException(status_code=400, detail="用户名已存在")
        cursor = conn.execute(
            "INSERT INTO users (username, hashed_password, full_name, role) VALUES (?, ?, ?, ?)",
            (req.username, hash_password(req.password), req.full_name, req.role)
        )
        user_id = cursor.lastrowid
        cursor = conn.execute("SELECT id, username, full_name, role, is_active, created_at FROM users WHERE id=?", (user_id,))
        return dict(cursor.fetchone())


@router.put("/{user_id}")
def update_user(user_id: int, req: UserUpdate, current_user=Depends(require_admin)):
    with get_db() as conn:
        user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="用户不存在")
        updates = []
        params = []
        if req.full_name is not None:
            updates.append("full_name=?")
            params.append(req.full_name)
        if req.role is not None:
            updates.append("role=?")
            params.append(req.role)
        if req.is_active is not None:
            updates.append("is_active=?")
            params.append(1 if req.is_active else 0)
        if updates:
            params.append(user_id)
            conn.execute(f"UPDATE users SET {', '.join(updates)} WHERE id=?", params)
        cursor = conn.execute("SELECT id, username, full_name, role, is_active, created_at FROM users WHERE id=?", (user_id,))
        return dict(cursor.fetchone())


@router.delete("/{user_id}")
def delete_user(user_id: int, current_user=Depends(require_admin)):
    if user_id == current_user["id"]:
        raise HTTPException(status_code=400, detail="不能删除当前登录用户")
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM users WHERE id=?", (user_id,)).fetchone():
            raise HTTPException(status_code=404, detail="用户不存在")
        conn.execute("DELETE FROM users WHERE id=?", (user_id,))
    return {"message": "删除成功"}


@router.post("/{user_id}/reset-password")
def reset_password(user_id: int, current_user=Depends(require_admin)):
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM users WHERE id=?", (user_id,)).fetchone():
            raise HTTPException(status_code=404, detail="用户不存在")
        conn.execute("UPDATE users SET hashed_password=? WHERE id=?", (hash_password("123456"), user_id))
    return {"message": "密码已重置为 123456"}
