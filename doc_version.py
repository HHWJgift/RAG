import hashlib

# 文档表
documents = {}
doc_seq = 0

# 向量库切片（模拟 Qdrant）
vectors = []


def calc_checksum(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def create_doc_record(doc_id, name, department, version, checksum, is_current, superseded_by, content):
    documents[doc_id] = {
        "id": doc_id,
        "name": name,
        "department": department,
        "version": version,             # 版本号 v1、v2
        "checksum": checksum,           # 内容指纹，判断是否改了
        "is_current": is_current,       # 是否当前生效
        "superseded_by": superseded_by, # 被谁替代了
        "content": content
    }


def add_vector_chunk(doc_id, version, is_current, chapter, page, text, score=0.95):
    vectors.append({
        "doc_id": doc_id,
        "version": version,
        "is_current": is_current,       # 是否当前版本
        "chapter": chapter,             # 第几章
        "page": page,                   # 第几页
        "text": text,
        "score": score
    })


def upload_doc(filename: str, department: str, content: str):
    global doc_seq

    checksum = calc_checksum(content.encode("utf-8"))

    # 查同名同部门有没有当前生效的文档
    current = None
    for d in documents.values():
        if d["name"] == filename and d["department"] == department and d["is_current"]:
            current = d
            break

    if current:
        # 内容指纹一样，不升版
        if current["checksum"] == checksum:
            return {
                "message": "内容没有变化，不升版",
                "doc_id": current["id"],
                "version": current["version"],
                "is_current": True
            }

        # 内容变了，升版
        doc_seq += 1
        new_id = doc_seq
        new_version = current["version"] + 1

        # 旧版标成非当前/被替代
        current["is_current"] = False
        current["superseded_by"] = new_id

        # 关键：旧版在向量库里的切片失效
        for v in vectors:
            if v["doc_id"] == current["id"]:
                v["is_current"] = False

        create_doc_record(
            new_id, filename, department, new_version,
            checksum, True, None, content
        )
        add_vector_chunk(
            new_id, new_version, True,
            "第1章", 1, content[:200]
        )

        return {
            "message": "升版成功",
            "doc_id": new_id,
            "version": new_version,
            "is_current": True,
            "superseded_doc_id": current["id"]
        }

    # 没有当前版，新建 v1
    doc_seq += 1
    new_id = doc_seq
    create_doc_record(
        new_id, filename, department, 1,
        checksum, True, None, content
    )
    add_vector_chunk(
        new_id, 1, True,
        "第1章", 1, content[:200]
    )

    return {
        "message": "新建成功",
        "doc_id": new_id,
        "version": 1,
        "is_current": True
    }


# 检索时只查当前版本
def get_current_vectors():
    return [v for v in vectors if v["is_current"] is True]


if __name__ == "__main__":
    # 测试：传 v1 650元
    print("1. 上传 v1：", upload_doc("报销制度.docx", "研发部", "报销标准 650 元"))
    # 传 v2 800元
    print("2. 上传 v2：", upload_doc("报销制度.docx", "研发部", "报销标准 800 元"))
    # 再传相同内容，不升版
    print("3. 再传相同内容：", upload_doc("报销制度.docx", "研发部", "报销标准 800 元"))
    # 看文档表
    print("4. 文档表当前记录：", documents)
    # 看当前有效切片
    print("5. 当前生效切片：", get_current_vectors())