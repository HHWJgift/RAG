# 知识库 RAG 后端镜像（Python 3.12）
FROM python:3.12-slim

# 国内构建默认走清华源；国外可用 --build-arg PIP_INDEX_URL=https://pypi.org/simple
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_INDEX_URL=${PIP_INDEX_URL}

# markitdown 识别文件类型需要 libmagic
RUN apt-get update \
    && apt-get install -y --no-install-recommends libmagic1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 先装依赖，利用构建缓存；改代码不必重装
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY main.py ./
COPY app ./app

EXPOSE 8000

# 开发模式：--reload 监听代码变更（生产部署请去掉该参数）
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
