# Sử dụng Python 3.11 Slim làm base image
FROM python:3.11-slim-bookworm

# Thiết lập biến môi trường
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DEBIAN_FRONTEND=noninteractive \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    XDG_CACHE_HOME=/tmp/.cache

# Cài đặt các công cụ hệ thống tối thiểu: curl & ca-certificates (Không cần ffmpeg)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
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

# Tạo thư mục lưu trữ video download
RUN mkdir -p /app/downloads /app/state \
    && chown -R appuser:appuser /app/downloads /app/state

# Mở port dịch vụ
EXPOSE 8001

USER appuser

# Chạy ứng dụng FastAPI thông qua Uvicorn
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001", "--no-access-log"]
