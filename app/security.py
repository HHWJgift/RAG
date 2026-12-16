"""认证与鉴权（Cookie session_id 会话）。"""
import datetime

import bcrypt
import psycopg2.extras
from fastapi import Cookie, HTTPException

from app.db import _db_connection


def _verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def get_current_user(session_id: str | None = Cookie(default=None, alias="session_id")) -> dict:
    if not session_id:
        raise HTTPException(status_code=401, detail="未登录，请先登录")
    conn = _db_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cursor:
            cursor.execute(
                "SELECT u.id, u.username, u.department_id, u.role, s.expires_at "
                "FROM sessions s JOIN users u ON u.id = s.user_id "
                "WHERE s.session_id = %s",
                (session_id,),
            )
            row = cursor.fetchone()
            if not row:
                raise HTTPException(status_code=401, detail="会话无效，请重新登录")
            expires_at = row["expires_at"]
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=datetime.timezone.utc)
            if expires_at <= datetime.datetime.now(datetime.timezone.utc):
                cursor.execute("DELETE FROM sessions WHERE session_id = %s", (session_id,))
                conn.commit()
                raise HTTPException(status_code=401, detail="会话已过期，请重新登录")
            return {
                "id": row["id"],
                "username": row["username"],
                "department_id": row["department_id"],
                "role": row["role"],
            }
    finally:
        conn.close()
