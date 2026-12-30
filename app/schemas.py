"""Pydantic 请求模型。"""
from pydantic import BaseModel


class LoginRequest(BaseModel):
    username: str
    password: str


class ChatRequest(BaseModel):
    question: str
    top_k: int = 5
    retrieval_mode: str = "rag"  # rag | graphrag
    scene_id: int | None = None  # graphrag 可选：限定当前场景
    qa_mode: str = "auto"  # auto | file | db（独立于 retrieval_mode）
