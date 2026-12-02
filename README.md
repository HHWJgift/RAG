# RAG

**DGPTCrazy Thursday Squad** · 知识库 RAG 项目（v0.1）

一套 `docker compose` 拉起的 RAG 开发环境：**Qdrant + MySQL + MinIO + Ollama + Python 3.12 后端**。

队友只需要安装 Docker Desktop，`git clone` 后一条命令即可拉起全部容器；后端由 `Dockerfile` 自动构建，本地模型由 `ollama-init` 自动拉取。

## 目录结构

```
rag-project/
├─ docker-compose.yml   # 全套服务编排
├─ Dockerfile           # Python 3.12 后端镜像
├─ requirements.txt     # 后端依赖
├─ main.py              # FastAPI 后端（上传/解析/切片/向量化/检索/问答）
├─ README.md            # 本文件
├─ .env.example         # 配置模板（复制为 .env 后修改）
├─ .gitignore
└─ .dockerignore
```

## 前置条件

- Docker Desktop（Windows 需要 WSL2，`wsl --install`）
- 首次启动需要联网拉取镜像和模型；国内网络建议给 Docker 配置代理或镜像加速
- 内存建议 8GB 以上（本地模型 CPU 推理），磁盘预留约 20GB

## 一条命令启动

```bash
git clone https://github.com/HHWJgift/RAG.git
cd RAG
docker compose --profile local-llm up -d --build
```

首次启动会自动完成：

1. 拉取 Qdrant / MySQL / MinIO / Ollama 公共镜像；
2. 按 `Dockerfile` 构建 Python 3.12 后端 `rag-app`；
3. `ollama-init` 自动拉取 `qwen3.5:4b`（约 3.3GB）和 `bge-m3`（约 1.2GB）。

> 不用本地模型可去掉 `--profile local-llm`，并在 `.env` 中把 `CHAT_PROVIDER` / `EMBEDDING_PROVIDER` 切换为云端。

> 需要预拉公共镜像时用 `docker compose --profile local-llm pull --ignore-buildable`；**不要直接 `docker compose pull`**，它会尝试拉取本地构建的 `rag-app` 并报 `pull access denied`。`app` 服务已设置 `pull_policy: build`，`up` 时会强制构建。

## 启动后验证

| 服务 | 地址 / 账号 |
|---|---|
| 后端健康检查 | http://localhost:8000/health |
| 后端 API 文档 | http://localhost:8000/docs |
| Qdrant 控制台 | http://localhost:6333/dashboard |
| MySQL | localhost:**5432**，root / rag123456，库 `rag` |
| MinIO S3 API | localhost:9000，minioadmin / minioadmin123 |
| Ollama | localhost:11434 |

```bash
docker compose ps                 # 查看状态
docker compose logs -f app        # 后端日志
docker compose logs ollama-init   # 模型拉取日志
docker compose stop               # 停止
docker compose up -d              # 再次启动
docker compose down               # 删除容器，数据卷保留
docker compose down -v            # 连数据一起删除（慎用）
```

> 已移除 PostgreSQL，MySQL 使用原来的 PostgreSQL 端口 **5432**（宿主机 3306 被本机 MySQL 服务占用）。

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 健康检查（Qdrant / Ollama / MinIO） |
| POST | `/api/documents` | 上传文档（form-data: `file`），自动解析、切片、向量化、入库 |
| GET | `/api/documents` | 文档列表 |
| GET | `/api/documents/{id}` | 文档预览（`?download=1` 下载） |
| DELETE | `/api/documents/{id}` | 删除文档（MinIO 文件 + Qdrant 向量） |
| POST | `/api/chat` | RAG 问答，返回答案与引用片段 |

上传与问答示例（Windows 下中文请用 UTF-8 文件，避免 GBK 乱码）：

```powershell
curl.exe -F "file=@D:\docs\产品手册.pdf" http://localhost:8000/api/documents
curl.exe http://localhost:8000/api/documents
```

```json
// question.json（UTF-8 编码）
{"question": "这份文档讲了什么？", "top_k": 5}
```

```powershell
curl.exe -H "Content-Type: application/json" --data-binary "@question.json" http://localhost:8000/api/chat
```

## 配置（.env）

复制 `.env.example` 为 `.env` 后按需修改；**不复制也能用默认本地配置启动**。

| 变量 | 默认值 | 说明 |
|---|---|---|
| `CHAT_PROVIDER` | `ollama` | `ollama` 本地 / `deepseek` 云端 |
| `LOCAL_CHAT_MODEL` | `qwen3.5:4b` | 本地对话模型 |
| `EMBEDDING_PROVIDER` | `ollama` | `ollama` 本地 / `glm` 云端 |
| `EMBEDDING_MODEL` | `bge-m3` | 本地向量模型（1024 维） |
| `EMBEDDING_DIM` | `1024` | 必须与向量模型输出维度一致 |
| `DEEPSEEK_API_KEY` | 空 | 用云端对话时填写 |
| `ZHIPU_API_KEY` | 空 | 用 glm-embedding 时填写 |
| `MYSQL_ROOT_PASSWORD` | `rag123456` | MySQL 密码 |
| `MINIO_ROOT_USER/PASSWORD` | `minioadmin` / `minioadmin123` | MinIO 账号 |
| `MINIO_BUCKET` | `rag-documents` | 文件桶，后端启动时自动创建 |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `800` / `150` | 切片长度与冗余重叠 |

云端模式示例：

```env
CHAT_PROVIDER=deepseek
DEEPSEEK_API_KEY=sk-xxx

EMBEDDING_PROVIDER=glm
ZHIPU_API_KEY=xxx
EMBEDDING_DIM=1024   # 按 glm-embedding 实际维度调整
```

## 镜像与分发说明

- **不提交镜像 tar**：公共镜像由 compose 自动拉取，后端由 Dockerfile 构建；GitHub 单文件 100MB 限制也不允许提交大镜像。
- **`rag-app` 只能构建，不能拉取**：它是本地镜像，`app` 服务已设 `pull_policy: build`；预拉公共镜像请用 `--ignore-buildable`，否则 compose 会尝试从镜像仓库拉 `rag-app` 并失败。
- 国内网络拉取失败时：给 Docker Desktop 配置代理，或在 `daemon.json` 配置镜像加速。
- 完全离线场景才需要 `docker save` 导出镜像，用网盘/移动硬盘分发后 `docker load`。
- 如果要把后端镜像发到镜像仓库：
  ```bash
  IMAGE_REPO=registry.cn-hangzhou.aliyuncs.com/<命名空间>/rag-app docker compose build app
  docker compose push app
  ```

## 常见问题

- **MySQL 端口**：已移除 PostgreSQL，MySQL 对外使用 **5432**（宿主机 3306 常被本机 MySQL 占用）；容器内互连仍用 `mysql:3306`。
- **MinIO 控制台**：MinIO 开源版已归档，当前使用 `bitnamilegacy/minio:latest`，**不带 Web 控制台**（9001 无 UI），用 `mc` 或 S3 API 管理。
- **Windows 控制台中文乱码**：运行 Python 前设置 `PYTHONIOENCODING=utf-8`，或 `chcp 65001`。
- **首次问答很慢**：本地模型为 CPU 推理，首次加载需要时间；有 NVIDIA 显卡可给 ollama 服务配置 GPU。
- **报错 `rag-app:0.1.0` / pull access denied**：`rag-app` 不是公共镜像，不能拉取。用 `docker compose --profile local-llm up -d --build` 构建，或预拉公共镜像时加 `--ignore-buildable`。
- **模型没拉下来**：`docker compose logs ollama-init` 查看，或手动执行
  ```bash
  docker compose exec ollama ollama pull qwen3.5:4b
  docker compose exec ollama ollama pull bge-m3
  ```

## 技术选型（11.24 会议）

- 后端：Python 3.12 + FastAPI
- 文档解析：markitdown
- 向量库：Qdrant
- 本地模型：qwen3.5:4b + bge-m3；云端：deepseek-4.1-flash + glm-embedding，可切换
- 文件存储：MinIO（S3 协议）
- 关系库：MySQL
- 不部署 Coze / Dify
