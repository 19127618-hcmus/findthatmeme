#!/bin/bash
# Chạy TRÊN MÁY MAC: đẩy .env + data/ (DB + ảnh) lên server, ghi đè dữ liệu trên server.
# Dùng:  deploy/push-data.sh <IP-server>
# Nên tắt app local (./run.sh) trước để DB không bị ghi dở.
set -euo pipefail
IP=${1:?Cách dùng: deploy/push-data.sh <IP-server>}
KEY=${SSH_KEY:-$HOME/.ssh/oracle_meme}
SSH="ssh -i $KEY"
cd "$(dirname "$0")/.."

$SSH ubuntu@"$IP" 'sudo systemctl stop meme'
rsync -az -e "$SSH" .env ubuntu@"$IP":Meme/.env
rsync -az -e "$SSH" data/ ubuntu@"$IP":Meme/data/
$SSH ubuntu@"$IP" 'chmod 600 Meme/.env && sudo systemctl start meme && systemctl is-active meme'
echo "Đã đẩy dữ liệu lên $IP"
