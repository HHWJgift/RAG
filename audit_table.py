import time
from typing import List, Dict, Any

audits: List[Dict[str, Any]] = []
audit_seq = 0


def create_audit_record(
    user: str,
    department: str,
    question: str,
    answer: str,
    recalled_chunks: List[Dict[str, Any]],
    filter_condition: Dict[str, Any],
    citations: List[Dict[str, Any]],
    is_refusal: bool,
    latency_ms: int,
    model_name: str,
    config_version: str
) -> Dict[str, Any]:
    global audit_seq
    audit_seq += 1

    record = {
        "id": audit_seq,
        "user": user,
        "department": department,
        "question": question,
        "answer": answer,
        "recalled_chunks": recalled_chunks,
        "filter_condition": filter_condition,
        "citations": citations,
        "is_refusal": is_refusal,
        "latency_ms": latency_ms,
        "model_name": model_name,
        "config_version": config_version,
        "created_at": time.time()
    }

    audits.append(record)
    return record
import time
from audit_table import audits, create_audit_record

# 模拟聊天记录表（只给前端展示，字段少）
chat_history = []


def ask_and_audit(
    user: str,
    department: str,
    question: str,
    answer: str,
    recalled_chunks: list,
    filter_condition: dict,
    citations: list,
    is_refusal: bool,
    model_name: str = "demo-model",
    config_version: str = "v1"
):
    start = time.time()

    # 这里模拟“检索 + 生成”后的结果
    latency_ms = int((time.time() - start) * 1000)

    # 1. 写聊天记录（给前端展示）
    chat_history.append({
        "id": len(chat_history) + 1,
        "question": question,
        "answer": answer,
        "time": time.time()
    })

    # 2. 自动写审计表（给管理员/排错追溯）
    audit = create_audit_record(
        user=user,
        department=department,
        question=question,
        answer=answer,
        recalled_chunks=recalled_chunks,
        filter_condition=filter_condition,
        citations=citations,
        is_refusal=is_refusal,
        latency_ms=latency_ms,
        model_name=model_name,
        config_version=config_version
    )

    return {
        "answer": answer,
        "audit_id": audit["id"]
    }


if __name__ == "__main__":
    # 模拟一次问答
    res = ask_and_audit(
        user="zhangsan",
        department="研发部",
        question="报销标准是多少",
        answer="根据当前生效文档回答：800元",
        recalled_chunks=[{"doc_id": 2, "version": 2, "text": "报销800元", "score": 0.95}],
        filter_condition={"is_current": True, "department": "研发部"},
        citations=[{"doc_id": 2, "version": 2, "chapter": "第1章", "page": 1}],
        is_refusal=False
    )
    print("问答返回：", res)
    print("审计表里现在有：", len(audits), "条")