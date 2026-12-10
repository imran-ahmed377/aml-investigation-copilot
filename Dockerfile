FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install ".[anthropic,rag,ui,tracing]"

COPY ui ./ui
COPY evals ./evals

EXPOSE 8000 8101 8102 8103 8501
