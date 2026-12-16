"""Qdrant 客户端、集合维度校验与重试初始化。"""
import time

from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

from app.config import EMBEDDING_DIM, QDRANT_COLLECTION, QDRANT_URL
from app.services.storage import ensure_bucket

qdrant = QdrantClient(url=QDRANT_URL)


class CollectionDimensionMismatch(RuntimeError):
    """Qdrant 集合的向量维度与 EMBEDDING_DIM 不一致。"""


def ensure_collection() -> None:
    if qdrant.collection_exists(QDRANT_COLLECTION):
        info = qdrant.get_collection(QDRANT_COLLECTION)
        vectors_config = info.config.params.vectors
        if hasattr(vectors_config, "size"):
            actual_dim = vectors_config.size
        else:  # 命名向量集合：取第一个向量的维度
            actual_dim = next(iter(vectors_config.values())).size
        if actual_dim != EMBEDDING_DIM:
            raise CollectionDimensionMismatch(
                f"Qdrant 集合 {QDRANT_COLLECTION} 的向量维度为 {actual_dim}，"
                f"与 EMBEDDING_DIM={EMBEDDING_DIM} 不一致；"
                "请修正 EMBEDDING_DIM，或删除该集合后重建。"
            )
        return

    qdrant.create_collection(
        collection_name=QDRANT_COLLECTION,
        vectors_config=qm.VectorParams(size=EMBEDDING_DIM, distance=qm.Distance.COSINE),
    )


def init_with_retry() -> None:
    last_error = None
    for _ in range(30):
        try:
            ensure_bucket()
            ensure_collection()
            return
        except CollectionDimensionMismatch:
            raise
        except Exception as exc:  # 等 qdrant/minio 就绪
            last_error = exc
            time.sleep(2)
    raise RuntimeError(f"初始化依赖服务失败: {last_error}")
