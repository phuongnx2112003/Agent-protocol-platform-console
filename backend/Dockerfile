FROM python:3.12-slim

ARG INSTALL_DEV=false

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY pyproject.toml requirements.txt ./
COPY src ./src
RUN if [ "$INSTALL_DEV" = "true" ]; then \
      pip install --no-cache-dir '.[dev]'; \
    else \
      pip install --no-cache-dir .; \
    fi

COPY alembic.ini ./alembic.ini
COPY migrations ./migrations
COPY configs ./configs
COPY resources ./resources
COPY examples ./examples
COPY tests ./tests
COPY test_support ./test_support

EXPOSE 8000
CMD ["uvicorn", "agent_platform.main:app", "--host", "0.0.0.0", "--port", "8000"]
