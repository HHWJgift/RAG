"""大模型对话调用。"""
import httpx

from app.config import (
    CHAT_PROVIDER,
    DEEPSEEK_API_KEY,
    DEEPSEEK_BASE_URL,
    DEEPSEEK_CHAT_MODEL,
    LOCAL_CHAT_MODEL,
    OLLAMA_BASE_URL,
)


def call_chat(messages: list[dict]) -> str:
    if CHAT_PROVIDER.lower() == "deepseek":
        if not DEEPSEEK_API_KEY:
            raise RuntimeError("CHAT_PROVIDER=deepseek 但未配置 DEEPSEEK_API_KEY")
        with httpx.Client(timeout=300) as client:
            resp = client.post(
                f"{DEEPSEEK_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}"},
                json={"model": DEEPSEEK_CHAT_MODEL, "messages": messages, "temperature": 0.2},
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]

    with httpx.Client(timeout=600) as client:
        resp = client.post(
            f"{OLLAMA_BASE_URL}/api/chat",
            json={
                "model": LOCAL_CHAT_MODEL,
                "messages": messages,
                "stream": False,
                "think": False,
                "options": {"temperature": 0.2},
            },
        )
        resp.raise_for_status()
        return resp.json().get("message", {}).get("content", "")


def current_model_name() -> str:
    """当前生效的对话模型名（用于问答审计）。"""
    if CHAT_PROVIDER.lower() == "deepseek":
        return DEEPSEEK_CHAT_MODEL
    return LOCAL_CHAT_MODEL
