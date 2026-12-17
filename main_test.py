from audit_table import audits, create_audit_record
from admin_query import list_audits, audit_detail, export_csv
from doc_version import upload_doc, get_current_vectors, documents


def ask_question(user, department, question, role="user"):
    # 只检索当前生效切片
    recalled = get_current_vectors()[:3]

    if not recalled:
        answer = "无相关依据，拒答"
        is_refusal = True
        citations = []
    else:
        answer = f"根据当前生效文档回答：{recalled[0]['text']}"
        is_refusal = False
        citations = [{
            "doc_id": recalled[0]["doc_id"],
            "version": recalled[0]["version"],
            "chapter": recalled[0]["chapter"],
            "page": recalled[0]["page"]
        }]

    # 自动写审计
    create_audit_record(
        user=user,
        department=department,
        question=question,
        answer=answer,
        recalled_chunks=recalled,
        filter_condition={"is_current": True, "department": department},
        citations=citations,
        is_refusal=is_refusal,
        latency_ms=2,
        model_name="demo-model",
        config_version="v1"
    )

    return {
        "answer": answer,
        "citations": citations,
        "is_refusal": is_refusal
    }


if __name__ == "__main__":
    print("=== 验收开始 ===")

    # 1. 同名同部门传 v1（650元）
    print("1. 上传 v1（650元）：", upload_doc("报销制度.docx", "研发部", "报销标准 650 元"))

    # 2. 同名同部门传 v2（800元）
    print("2. 上传 v2（800元）：", upload_doc("报销制度.docx", "研发部", "报销标准 800 元"))

    # 3. 提问，只按 800 答，来源里只有 v2
    print("3. 提问：", ask_question("zhangsan", "研发部", "报销标准是多少"))

    # 4. 查向量库，v1 切片已删或过滤生效
    print("4. 当前生效切片：", get_current_vectors())

    # 5. 查文档表，v1 非当前、v2 版本 2
    print("5. 文档表：", documents)

    # 6. 再传一份内容完全一样的，不升版
    print("6. 再传相同内容：", upload_doc("报销制度.docx", "研发部", "报销标准 800 元"))

    # 7. 审计查询与权限
    print("7. 管理员查审计列表：", list_audits(role="admin"))
    print("8. 管理员查审计详情：", audit_detail(1, role="admin"))
    print("9. 管理员导出CSV：\n", export_csv(role="admin"))

    try:
        list_audits(role="user")
    except PermissionError as e:
        print("10. 普通用户查审计被拦截：", e)

    print("=== 验收结束 ===")