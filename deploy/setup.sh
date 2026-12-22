#!/bin/bash
# Cài FindThatMeme lên máy Oracle Cloud (Ubuntu 22.04/24.04, user "ubuntu").
# Chạy TRÊN SERVER:  curl -fsSL https://raw.githubusercontent.com/19127618-hcmus/findthatmeme/main/deploy/setup.sh | bash
# Tuỳ chọn tên miền riêng:  ... | DOMAIN=meme.example.com bash
set -euo pipefail

REPO=https://github.com/19127618-hcmus/findthatmeme.git
APP_DIR=$HOME/Meme

echo "==> Cài gói hệ thống"
sudo apt-get update -y
sudo apt-get install -y git python3 python3-venv python3-dev build-essential caddy

echo "==> Lấy mã nguồn"
if [ -d "$APP_DIR/.git" ]; then git -C "$APP_DIR" pull --ff-only; else git clone "$REPO" "$APP_DIR"; fi
cd "$APP_DIR"
mkdir -p data/uploads inbox

echo "==> Cài thư viện Python"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

echo "==> Dịch vụ systemd (tự chạy lại khi lỗi/khởi động máy)"
sudo tee /etc/systemd/system/meme.service >/dev/null <<EOF
[Unit]
Description=FindThatMeme (FastAPI)
After=network-online.target

[Service]
User=$USER
WorkingDirectory=$APP_DIR
ExecStart=$APP_DIR/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now meme

echo "==> Mở cổng 80/443 trong tường lửa của máy (Oracle Ubuntu mặc định chặn)"
if ! sudo iptables -C INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT 2>/dev/null; then
  sudo iptables -I INPUT 1 -p tcp -m multiport --dports 80,443 -j ACCEPT
  sudo apt-get install -y iptables-persistent >/dev/null 2>&1 || true
  sudo netfilter-persistent save || true
fi

echo "==> Caddy: HTTPS tự động"
IP=$(curl -fsS https://api.ipify.org)
DOMAIN=${DOMAIN:-${IP//./-}.sslip.io}
sudo tee /etc/caddy/Caddyfile >/dev/null <<EOF
$DOMAIN {
	encode gzip
	request_body {
		max_size 700MB
	}
	reverse_proxy 127.0.0.1:8000
}
EOF
sudo systemctl restart caddy

echo
echo "Xong! Web: https://$DOMAIN"
echo "Nếu chưa vào được: kiểm tra đã mở cổng 80, 443 trong Security List trên Oracle Console chưa."
echo "Còn thiếu .env và dữ liệu cũ -> chạy deploy/push-data.sh trên máy Mac."
