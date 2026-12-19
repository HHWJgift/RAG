"""环境变量与全局常量配置。"""
import os

# ===== 基础配置（都可由环境变量覆盖） =====
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "documents")

EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "ollama")  # ollama | glm
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "bge-m3")
EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "1024"))
EMBED_BATCH = int(os.getenv("EMBED_BATCH", "16"))

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
LOCAL_CHAT_MODEL = os.getenv("LOCAL_CHAT_MODEL", "qwen3.5:4b")

CHAT_PROVIDER = os.getenv("CHAT_PROVIDER", "ollama")  # ollama | deepseek
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
DEEPSEEK_CHAT_MODEL = os.getenv("DEEPSEEK_CHAT_MODEL", "deepseek-4.1-flash")

ZHIPU_API_KEY = os.getenv("ZHIPU_API_KEY", "")
GLM_BASE_URL = os.getenv("GLM_BASE_URL", "https://open.bigmodel.cn/api/paas/v4")
GLM_EMBEDDING_MODEL = os.getenv("GLM_EMBEDDING_MODEL", "glm-embedding")

CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]
SESSION_TTL_DAYS = int(os.getenv("SESSION_TTL_DAYS", "7"))
CONFIG_VERSION = os.getenv("CONFIG_VERSION", "1.0.0")

MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "localhost:9000")
MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "")
MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "")
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "rag-documents")
MINIO_SECURE = os.getenv("MINIO_SECURE", "false").lower() == "true"

DB_HOST = os.getenv("DB_HOST", "postgres")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_USER = os.getenv("DB_USER", "root")
# docker-compose 会把 .env 中的 POSTGRES_PASSWORD / POSTGRES_DB 映射为
# DB_PASSWORD / DB_NAME 注入容器；这里优先读 DB_*，同时兼容直接使用 POSTGRES_* 的环境。
DB_PASSWORD = os.getenv("DB_PASSWORD") or os.getenv("POSTGRES_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME") or os.getenv("POSTGRES_DB", "rag")

CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "800"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "150"))
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "50"))

# 检索参数：相似度阈值与返回条数上限
SCORE_THRESHOLD = float(os.getenv("SCORE_THRESHOLD", "0.35"))
TOP_K = int(os.getenv("TOP_K", "5"))

TEXT_EXTS = {".txt", ".md", ".markdown", ".csv", ".log"}
ALLOWED_UPLOAD_EXTS = {".pdf", ".docx", ".txt", ".md"}

OCR_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".pdf": "application/pdf",
}
