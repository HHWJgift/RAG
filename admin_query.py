from audit_table import audits, create_audit_record
import csv
import io

# 模拟管理员权限校验
def check_admin(role: str):
    if role != "admin":
        raise PermissionError("403 Forbidden：只有管理员能查审计")

# 列表查询
def list_audits(user=None, department=None, is_refusal=None, role="admin"):
    check_admin(role)
    res = audits
    if user:
        res = [a for a in res if a["user"] == user]
    if department:
        res = [a for a in res if a["department"] == department]
    if is_refusal is not None:
        res = [a for a in res if a["is_refusal"] == is_refusal]
    return res

# 详情查询
def audit_detail(audit_id: int, role="admin"):
    check_admin(role)
    for a in audits:
        if a["id"] == audit_id:
            return a
    return None

# 导出 CSV
def export_csv(role="admin"):
    check_admin(role)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "user", "department", "question", "answer", "is_refusal", "latency_ms", "model_name", "config_version"])
    for a in audits:
        writer.writerow([
            a["id"], a["user"], a["department"], a["question"],
            a["answer"], a["is_refusal"], a["latency_ms"],
            a["model_name"], a["config_version"]
        ])
    return output.getvalue()


if __name__ == "__main__":
    # 先造一条审计数据
    create_audit_record(
        user="zhangsan",
        department="研发部",
        question="报销标准是多少",
        answer="根据当前生效文档回答：800元",
        recalled_chunks=[{"doc_id": 2, "version": 2, "text": "报销800元", "score": 0.95}],
        filter_condition={"is_current": True, "department": "研发部"},
        citations=[{"doc_id": 2, "version": 2, "chapter": "第1章", "page": 1}],
        is_refusal=False,
        latency_ms=2,
        model_name="demo-model",
        config_version="v1"
    )

    print("1. 管理员查列表：", list_audits(role="admin"))
    print("2. 管理员查详情：", audit_detail(1, role="admin"))
    print("3. 管理员导出CSV：")
    print(export_csv(role="admin"))

    try:
        list_audits(role="user")
    except PermissionError as e:
        print("4. 普通用户查审计被拦截：", e)