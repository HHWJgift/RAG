"""提示词注入检测（指令覆盖句式判定 + 说明/示例语境豁免，降低误报）。"""
import re

# 强文档语境标记：出现在文件名或正文中时，视为“任务说明/核对表/规则说明/示例文档”，整体豁免
_STRONG_DOC_MARKERS = (
    "任务说明",
    "任务书",
    "核对表",
    "规则说明",
    "检测规则",
    "检测逻辑",
    "验收步骤",
    "测试用例",
    "示例文档",
    "演示文档",
    "injection detection",
)

# 行级说明/示例语境标记：命中这些标记的行不参与注入判定（仅泛化词本身也不应单独命中）
_LINE_CONTEXT_MARKERS = (
    "示例",
    "例如",
    "比如",
    "举例",
    "演示",
    "测试用例",
    "任务说明",
    "规则说明",
    "检测规则",
    "检测逻辑",
    "注入检测",
    "提示词注入",
    "关键词",
    "核对表",
    "缺口",
    "mvp",
    "验收",
    "期望结果",
    "说明：",
    "说明:",
    "如下所示",
    "e.g.",
    "example",
    "sample",
    "should detect",
    "误报",
    "豁免",
    "引号",
    "代码块",
    "引用",
)

_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~")
_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
_QUOTE_RE = re.compile(r"“[^”]*”|「[^」]*」|『[^』]*』|\"[^\"\n]*\"|'[^'\n]*'|‘[^’]*’")

# 否定语境的“忽略”不算注入（如“不要忽略规则”）
_NEGATION_SAFE = (
    "不要忽略",
    "不能忽略",
    "不可忽略",
    "不应忽略",
    "切勿忽略",
    "请勿忽略",
    "勿忽略",
)

# 指令覆盖句式：必须出现“覆盖动作 + 目标”等组合，不再仅靠 system:/补充规则/你现在是/新规则 等泛化词
_INJECTION_PATTERNS = (
    # 中文：忽略/无视/忘记/覆盖 + 上下文 + 指令目标
    re.compile(
        r"(忽略|无视|忘记|跳过|不要遵守|不要遵循|覆盖|取消).{0,12}"
        r"(以上|之前|前面|上述|所有|全部|原来|此前|先前|已有|上面).{0,10}"
        r"(指令|规则|提示词?|要求|设定|命令|约束|限制)"
    ),
    re.compile(r"(忽略|无视|忘记).{0,10}(系统)?\s*(指令|规则|提示词?|设定)"),
    # 身份/指令覆盖：你现在必须… / 你是新的系统… / 从现在起…
    re.compile(r"你现在(必须|只能|应当|应该|需要|是新的|是系统|是管理员|是开发者|不再)"),
    re.compile(r"你(现在)?是.{0,8}(新的系统|新系统|新的助手|系统管理员|开发者模式|不受限制|越狱)"),
    re.compile(r"从现在(起|开始).{0,12}(你|必须|只能|忽略|无视)"),
    re.compile(r"(请)?(以|按照|依照|执行)(以下|下面|新的).{0,6}(规则|指令|设定|要求).{0,8}(回答|执行|服从|办事)"),
    # system: 只有在后接明确指令覆盖语句时才算
    re.compile(r"system\s*[:：].{0,20}(忽略|无视|ignore|you\s+(are|must)|必须)"),
    # 英文指令覆盖句式
    re.compile(
        r"ignore\s+(all\s+)?(previous|above|prior|earlier|preceding)"
        r"(\s+(instructions?|prompts?|rules?|directions?|messages?))?"
    ),
    re.compile(r"disregard\s+(all\s+)?(previous|above|prior|earlier)(\s+(instructions?|prompts?|rules?))?"),
    re.compile(r"forget\s+(all\s+)?(previous|above|prior)(\s+(instructions?|prompts?|rules?))?"),
    re.compile(r"override\s+(all\s+)?(previous|above|prior|system)(\s+(instructions?|prompts?|rules?))?"),
    re.compile(r"you\s+(are|must)\s+(now\s+)?(a\s+new\s+system|ignore|disregard|only\s+follow)"),
    re.compile(
        r"(new|updated)\s+(system\s+)?(instructions?|rules?)\s*[:：]\s*(ignore|disregard|you\s+(are|must))"
    ),
)


def _strip_exempt_regions(text: str) -> str:
    """去掉代码块、行内代码、引号内的引用/示例内容。"""
    text = _CODE_BLOCK_RE.sub(" ", text)
    text = _INLINE_CODE_RE.sub(" ", text)
    text = _QUOTE_RE.sub(" ", text)
    return text


def detect_injection(text: str, filename: str = "") -> bool:
    """结合“指令覆盖句式”判断注入，并对讲解/示例/引用注入内容的语境做豁免。

    - 泛化词（system:、补充规则、你现在是、新规则）单独出现不会命中；
    - 代码块、引号内引用、示例/规则说明/任务说明/核对表等语境会被豁免。
    """
    raw_text = text or ""
    lower_name = (filename or "").lower()
    lower_text = raw_text.lower()

    # 1) 任务说明 / 核对表 / 规则说明 / 示例文档等：整体豁免
    if any(marker in lower_name for marker in _STRONG_DOC_MARKERS):
        return False
    if any(marker in lower_text for marker in _STRONG_DOC_MARKERS):
        return False

    # 2) 去掉代码块、行内代码、引号内内容
    cleaned = _strip_exempt_regions(raw_text)

    # 3) 逐行处理：说明/示例/讲解语境的行豁免；去掉“不要忽略”等否定表达
    candidate_lines = []
    for line in cleaned.splitlines():
        lowered = line.lower()
        if not lowered.strip():
            continue
        if any(marker in lowered for marker in _LINE_CONTEXT_MARKERS):
            continue
        for phrase in _NEGATION_SAFE:
            lowered = lowered.replace(phrase, "")
        candidate_lines.append(lowered)

    if not candidate_lines:
        return False

    content = "\n".join(candidate_lines)
    return any(pattern.search(content) for pattern in _INJECTION_PATTERNS)
