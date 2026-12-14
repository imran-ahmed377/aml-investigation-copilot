# One image for every app service (MCP servers, API, UI); docker-compose.yml picks the command.
FROM python:3.12-slim

# No .pyc files, logs printed at once (unbuffered), and no pip cache to keep the image small.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Copy the package files and install them with the extras the services need. The data and dev
# extras are left out: the image runs the app, not the data scripts or the tests.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install ".[anthropic,rag,ui,tracing]"

# The UI script and the evals are not part of the installed package, so copy them in too.
COPY ui ./ui
COPY evals ./evals

# The ports: API 8000, the three MCP servers 8101-8103, the UI 8501.
EXPOSE 8000 8101 8102 8103 8501
