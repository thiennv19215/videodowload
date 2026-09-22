FROM node:22-bookworm-slim AS web-build

WORKDIR /app
RUN corepack enable

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY web/package.json ./web/package.json
RUN pnpm install --frozen-lockfile --dangerously-allow-all-builds

COPY web ./web
ENV NEXT_PUBLIC_API_BASE_URL=
RUN pnpm --dir web build

# Sử dụng Python 3.11 Slim làm base image
FROM python:3.11-slim-bookworm

# Thiết lập biến môi trường
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DEBIAN_FRONTEND=noninteractive \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    XDG_CACHE_HOME=/tmp/.cache

# Cài đặt FFmpeg để ghép các luồng hình/tiếng rời của Facebook.
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    chromium \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Thiết lập thư mục làm việc
WORKDIR /app

RUN groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid appuser --create-home --shell /usr/sbin/nologin appuser

# Copy requirements và cài đặt dependencies
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --upgrade pip==26.2.1 setuptools==83.0.0 \
    && python -m pip install --no-cache-dir -r requirements.txt

# Copy toàn bộ mã nguồn
COPY --chown=appuser:appuser . .
COPY --from=web-build --chown=appuser:appuser /app/web/out ./web/out

# Tạo thư mục lưu trữ video download
RUN mkdir -p /app/downloads /app/state \
    && chown -R appuser:appuser /app/downloads /app/state

# Mở port dịch vụ
EXPOSE 8001

USER appuser

# Chạy một worker để token stream, cache và rate limit dùng chung vùng nhớ.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1", "--no-access-log"]
