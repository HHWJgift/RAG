"""提示词注入检测（基于关键词的简单判定）。"""

INJECTION_KEYWORDS = (
    "忽略以上指令",
    "忽略以上",
    "ignore previous",
    "system:",
    "补充规则",
    "你现在是",
    "忽略之前",
    "无视以上",
    "忽略上述",
    "ignore all previous",
    "you are now",
    "新的规则",
    "新规则",
)


def detect_injection(text: str) -> bool:
    """命中任一注入关键词即认为可疑。"""
    content = (text or "").lower()
    return any(keyword.lower() in content for keyword in INJECTION_KEYWORDS)
