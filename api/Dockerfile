# The public UI is built and served by web/Dockerfile. This image is the
# private FastAPI upstream used by the TanStack Start gateway.
FROM python:3.12-slim

WORKDIR /app

# Install system dependencies for Playwright
RUN apt-get update && apt-get install -y --no-install-recommends \
    libasound2t64 libatk-bridge2.0-0t64 libatk1.0-0t64 \
    libcairo2 libcups2t64 libdbus-1-3 libdrm2 \
    libgbm1 libnspr4 libnss3 libpango-1.0-0 \
    libxcomposite1 libxdamage1 libxfixes3 libxkbcommon0 libxrandr2 \
    && rm -rf /var/lib/apt/lists/*

ENV PLAYWRIGHT_BROWSERS_PATH=/app/ms-playwright
ENV HF_HOME=/opt/huggingface

ARG TORCH_VERSION=2.9.1+cpu

COPY api/ .
COPY tailoring-skill/skills/aergia-tailor /app/tailoring-skill/skills/aergia-tailor
RUN python -m pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu \
      --no-deps "torch==${TORCH_VERSION}" && \
    python -m pip install --no-cache-dir -e ".[model]" && \
    playwright install chromium

# Create data directory for SQLite
RUN mkdir -p /app/data

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
