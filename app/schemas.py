"""Pydantic 请求模型。"""
from pydantic import BaseModel


class LoginRequest(BaseModel):
    username: str
    password: str


class ChatRequest(BaseModel):
    question: str
    top_k: int = 5
