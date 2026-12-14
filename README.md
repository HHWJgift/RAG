# RAG

**DGPTCrazy Thursday Squad** · 知识库 RAG 项目（v0.1）

一套 `docker compose` 拉起的 RAG 开发环境：**Qdrant + PostgreSQL + MinIO + Ollama + Python 3.12 后端**。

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
├─ local_data/          # 数据持久化目录（postgres/qdrant/minio/ollama，首次启动自动创建）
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

1. 拉取 Qdrant / PostgreSQL / MinIO / Ollama 公共镜像；
2. 按 `Dockerfile` 构建 Python 3.12 后端 `rag-app`；
3. `ollama-init` 自动拉取 `qwen3.5:4b`（约 3.3GB）和 `bge-m3`（约 1.2GB）。

> 首次运行前请先按下方[「环境变量配置」](#环境变量配置首次运行必读)创建 `.env`，否则 compose 会因缺少必填变量而报错。

> 不用本地模型可去掉 `--profile local-llm`，并在 `.env` 中把 `CHAT_PROVIDER` / `EMBEDDING_PROVIDER` 切换为云端。

## 启动后验证

| 服务 | 地址 / 账号 |
|---|---|
| 后端健康检查 | http://localhost:8000/health |
| 后端 API 文档 | http://localhost:8000/docs |
| Qdrant 控制台 | http://localhost:6333/dashboard |
| PostgreSQL | localhost:**5432**，用户 `root`，密码与库名见 `.env` |
| MinIO S3 API | localhost:9000，账号密码见 `.env` |
| Ollama | localhost:11434 |

```bash
docker compose ps                 # 查看状态
docker compose logs -f app        # 后端日志
docker compose logs ollama-init   # 模型拉取日志
docker compose stop               # 停止
docker compose up -d              # 再次启动
docker compose down               # 删除容器，数据保留在 ./local_data
docker compose down -v            # 删除容器（数据在 ./local_data，不会被删）
```

> 关系库已改回 PostgreSQL 16（`postgres:16-alpine`），直接使用标准端口 **5432**；容器内互连用 `postgres:5432`，数据目录挂载到 `./local_data/postgres`。

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 健康检查（Qdrant / PostgreSQL / Ollama / MinIO） |
| POST | `/api/documents` | 上传文档（form-data: `files`，支持多文件），需请求头 `X-API-Token`；仅支持 `.pdf` / `.docx` / `.txt` / `.md` |
| GET | `/api/documents` | 文档列表（由 PostgreSQL 提供） |
| GET | `/api/documents/{id}` | 用户预览：直接返回原文件流（原格式 + 正确 Content-Type，inline 预览；`?download=1` 下载），不做任何文本转换 |
| DELETE | `/api/documents/{id}` | 删除文档（需请求头 `X-API-Token`；MinIO 文件 + Qdrant 向量 + PostgreSQL 记录） |
| POST | `/api/chat` | RAG 问答（纯文本答案 + 引用片段，问题上限 500 字，问答记录写入 PostgreSQL） |

上传与问答示例（Windows 下中文请用 UTF-8 文件，避免 GBK 乱码）：

```powershell
curl.exe -H "X-API-Token: 你的API_TOKEN" -F "files=@D:\docs\产品手册.pdf" -F "files=@D:\docs\说明.docx" http://localhost:8000/api/documents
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

### 环境变量配置（首次运行必读）

首次运行前，需要把 `.env.example` 复制为 `.env`，并填入真实的密码和 API Key（`.env` 已被 `.gitignore` 忽略，不会提交到仓库）：

```bash
cp .env.example .env              # Windows PowerShell: Copy-Item .env.example .env
```

| 变量 | 是否必填 | 说明 |
|---|---|---|
| `POSTGRES_PASSWORD` | 必填 | PostgreSQL 密码 |
| `POSTGRES_DB` | 必填 | PostgreSQL 数据库名（如 `rag`） |
| `MINIO_ROOT_USER` | 必填 | MinIO 账号 |
| `MINIO_ROOT_PASSWORD` | 必填 | MinIO 密码 |
| `API_TOKEN` | 必填 | 上传/删除接口的鉴权 Token（请求头 `X-API-Token`） |
| `ZHIPU_API_KEY` | 按需 | 使用 glm 向量 / 扫描件 OCR 时填写 |
| `DEEPSEEK_API_KEY` | 按需 | 使用云端对话时填写 |

> 必填变量在 `docker-compose.yml` 中使用 `${VAR:?提示}` 语法：缺失或为空时 `docker compose` 会**直接报错**并提示变量名，例如 `POSTGRES_PASSWORD must be set in .env`。

### 其他可调参数（均有默认值，可不填）

| 变量 | 默认值 | 说明 |
|---|---|---|
| `CHAT_PROVIDER` | `ollama` | `ollama` 本地 / `deepseek` 云端 |
| `LOCAL_CHAT_MODEL` | `qwen3.5:4b` | 本地对话模型 |
| `EMBEDDING_PROVIDER` | `ollama` | `ollama` 本地 / `glm` 云端 |
| `EMBEDDING_MODEL` | `bge-m3` | 本地向量模型（1024 维） |
| `EMBEDDING_DIM` | `1024` | 必须与向量模型输出维度一致，启动时会校验 Qdrant 集合维度 |
| `CORS_ORIGINS` | `http://localhost:5173` | 允许跨域的前端地址，多个用逗号分隔 |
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
- 国内网络拉取失败时：给 Docker Desktop 配置代理，或在 `daemon.json` 配置镜像加速。
- 完全离线场景才需要 `docker save` 导出镜像，用网盘/移动硬盘分发后 `docker load`。
- 如果要把后端镜像发到镜像仓库：
  ```bash
  IMAGE_REPO=registry.cn-hangzhou.aliyuncs.com/<命名空间>/rag-app docker compose build app
  docker compose push app
  ```

## 常见问题

- **PostgreSQL 端口**：关系库为 PostgreSQL 16，对外使用 **5432**；容器内互连用 `postgres:5432`。
- **数据持久化**：所有服务数据通过本地目录挂载到 `./local_data/`（`postgres/`、`qdrant/`、`minio/`、`ollama/`），`docker compose down` 不会删除；要彻底清空请手动删除该目录。
- **MinIO 控制台**：MinIO 开源版已归档，当前使用 `bitnamilegacy/minio:latest`，**不带 Web 控制台**（9001 无 UI），用 `mc` 或 S3 API 管理。
- **Windows 控制台中文乱码**：运行 Python 前设置 `PYTHONIOENCODING=utf-8`，或 `chcp 65001`。
- **首次问答很慢**：本地模型为 CPU 推理，首次加载需要时间；有 NVIDIA 显卡可给 ollama 服务配置 GPU。
- **GPU 加速**：默认不申请 GPU，避免无显卡环境启动失败；有 NVIDIA 显卡时取消 `docker-compose.yml` 中 ollama 的 `deploy` 注释（需已安装 nvidia-container-toolkit）。
- **开发热更新**：后端容器启用 `uvicorn --reload` 并挂载源码目录，改代码自动生效；正式部署时请去掉该参数。
- **模型没拉下来**：`docker compose logs ollama-init` 查看，或手动执行
  ```bash
  docker compose exec ollama ollama pull qwen3.5:4b
  docker compose exec ollama ollama pull bge-m3
  ```

- **.doc 格式拦截**：老版 `.doc` 文件暂不支持上传，请另存为 `.docx` 或 `.pdf` 后重新上传。
- **智能降级路由**：上传 PDF / 图片时，若解析出的文本过少（疑似扫描件），会自动调用智谱 OCR（`glm-4.6v-flash`）提取文字，需在 `.env` 中配置 `ZHIPU_API_KEY`。

## 技术选型（11.24 会议）

- 后端：Python 3.12 + FastAPI
- 文档解析：markitdown（PDF / Word / PPT，扫描件走智谱 OCR 降级）
- 向量库：Qdrant
- 本地模型：qwen3.5:4b + bge-m3；云端：deepseek-4.1-flash + glm-embedding，可切换
- 文件存储：MinIO（S3 协议）
- 关系库：PostgreSQL 16
- 不部署 Coze / Dify
