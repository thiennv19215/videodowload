#!/usr/bin/env bash
set -e

# ==============================================================================
# Script tự động triển khai Video Downloader Service trên VPS Ubuntu / Debian
# ==============================================================================

echo "========================================================="
echo " 🚀 BẮT ĐẦU TRIỂN KHAI VIDEO DOWNLOADER SERVICE TRÊN VPS"
echo "========================================================="

# 1. Cập nhật hệ thống và cài đặt công cụ cần thiết
echo "[1/5] Đang cập nhật gói hệ thống & cài ffmpeg, curl, git, python3-pip..."
sudo apt-get update -y
sudo apt-get install -y ffmpeg curl git python3 python3-pip python3-venv

# 2. Tạo file cấu hình .env nếu chưa có
if [ ! -f ".env" ]; then
    echo "[2/5] Tạo file .env từ .env.example..."
    cp .env.example .env
    echo "⚠️  LƯU Ý: Vui lòng kiểm tra và sửa file .env để điền AWS_INSTANCE_ID nếu muốn xoay Elastic IP AWS!"
else
    echo "[2/5] File .env đã tồn tại, tiếp tục..."
fi

# 3. Tạo thư mục downloads
mkdir -p downloads

# 4. Kiểm tra Docker & Docker Compose
COMPOSE_CMD=()
if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    COMPOSE_CMD=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
    COMPOSE_CMD=(docker-compose)
fi

if [ ${#COMPOSE_CMD[@]} -gt 0 ]; then
    echo "[3/5] Phát hiện Docker & Docker Compose -> Triển khai dạng Docker Container..."
    "${COMPOSE_CMD[@]}" up -d --build --remove-orphans
    echo "✅ Container đã khởi chạy thành công!"
else
    echo "[3/5] Không dùng Docker -> Cấu hình chạy qua Python Virtual Environment & Systemd..."
    
    # Tạo môi trường ảo
    if [ ! -d "venv" ]; then
        python3 -m venv venv
    fi
    ./venv/bin/pip install --upgrade pip
    ./venv/bin/pip install -r requirements.txt

    # Cấu hình Systemd Service
    APP_DIR=$(pwd)
    CURRENT_USER=$(whoami)

    echo "[4/5] Cấu hình Systemd Service: video-downloader.service..."
    sudo tee /etc/systemd/system/video-downloader.service > /dev/null <<EOF
[Unit]
Description=Centralized Video Downloader Service
After=network.target

[Service]
User=$CURRENT_USER
WorkingDirectory=$APP_DIR
EnvironmentFile=$APP_DIR/.env
ExecStart=$APP_DIR/venv/bin/uvicorn main:app --host 0.0.0.0 --port 8001
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

    sudo systemctl daemon-reload
    sudo systemctl enable video-downloader
    sudo systemctl restart video-downloader
    echo "✅ Systemd service đã được bật và khởi chạy!"
fi

# 5. Kiểm tra Health Check
echo "[5/5] Đang kiểm tra trạng thái dịch vụ..."
HEALTHY=false
for _ in $(seq 1 30); do
    if curl --fail --silent --max-time 3 http://127.0.0.1:8001/health | grep -q "healthy"; then
        HEALTHY=true
        break
    fi
    sleep 2
done
if [ "$HEALTHY" = true ]; then
    echo "========================================================="
    echo "🎉 TRIỂN KHAI THÀNH CÔNG!"
    echo "👉 API Swagger Docs: http://$(curl -s https://api.ipify.org):8001/docs"
    echo "👉 Endpoint tải video: POST http://$(curl -s https://api.ipify.org):8001/api/v1/download"
    echo "👉 Endpoint xoay IP: POST http://$(curl -s https://api.ipify.org):8001/api/v1/rotate-ip"
    echo "========================================================="
else
    echo "⚠️  Dịch vụ chưa phản hồi ngay. Hãy kiểm tra: sudo journalctl -u video-downloader -f hoặc docker logs video-downloader-service"
fi
