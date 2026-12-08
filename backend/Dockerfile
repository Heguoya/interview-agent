# ============================================================
# Interview Agent Platform — Backend Docker Image
# Python 3.11-slim + FastAPI + RAG pipeline
# ============================================================
FROM python:3.11-slim AS base

# System dependencies: build tools + asyncpg (libpq) + pgvector
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    g++ \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first (layer caching)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create data directory
RUN mkdir -p /app/data

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

# Default: run with uvicorn
CMD ["python", "main.py", "--host", "0.0.0.0", "--port", "8000"]
