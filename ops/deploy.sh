#!/usr/bin/env bash
# Chạy trên LAPTOP: đẩy tool lên VPS rồi gọi ops/vps-setup.sh trên VPS.
#
#   ops/deploy.sh user@IP_VPS              # lần đầu + mỗi lần cập nhật code
#   ops/deploy.sh user@IP_VPS --config     # gửi + ghi đè config.json/.secret.key (mặc định không gửi)
#   ops/deploy.sh user@IP_VPS --no-setup   # chỉ rsync, không cài/restart
#   ops/deploy.sh user@IP_VPS --tailscale  # thêm bước cài Tailscale + serve :8000
#
# Thư mục đích trên VPS mặc định ~/goodminton (đổi bằng REMOTE_DIR=...).
# Chỉ gửi đúng thứ tool cần để chạy: app/ web/ ops/ requirements.txt.
set -euo pipefail

usage() { sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }

[[ $# -ge 1 && $1 != -* ]] || usage
HOST=$1; shift
REMOTE_DIR=${REMOTE_DIR:-goodminton}
OVERWRITE_CONFIG=0 RUN_SETUP=1 SETUP_ARGS=()
for arg in "$@"; do
  case $arg in
    --config) OVERWRITE_CONFIG=1 ;;
    --no-setup) RUN_SETUP=0 ;;
    --tailscale) SETUP_ARGS+=(--tailscale) ;;
    *) usage ;;
  esac
done

cd "$(dirname "$0")/.."
for f in app web ops requirements.txt; do
  [[ -e $f ]] || { echo "Thiếu $f — chạy script từ repo goodminton." >&2; exit 1; }
done

echo "==> Đẩy code lên $HOST:~/$REMOTE_DIR"
ssh "$HOST" "mkdir -p ~/$REMOTE_DIR"
rsync -azR --info=stats1 --exclude '__pycache__/' \
  app web ops requirements.txt "$HOST:$REMOTE_DIR/"

# Mặc định KHÔNG gửi bí mật: nhập tài khoản Vinhomes trên web của VPS.
# --config: gửi config.json + .secret.key (phải đi cùng nhau), ghi đè bản trên VPS.
if [[ $OVERWRITE_CONFIG == 1 ]]; then
  echo "==> Ghi đè config.json + .secret.key trên VPS"
  rsync -az config.json .secret.key "$HOST:$REMOTE_DIR/"
fi

if [[ $RUN_SETUP == 1 ]]; then
  echo "==> Cài đặt + khởi động service trên VPS"
  ssh -t "$HOST" "bash ~/$REMOTE_DIR/ops/vps-setup.sh ${SETUP_ARGS[*]:-}"
fi

if systemctl --user is-active --quiet goodminton 2>/dev/null; then
  cat <<'EOF'

⚠️  Service goodminton trên LAPTOP vẫn đang chạy. Chỉ để MỘT máy bấm START —
    hai phiên cùng bắn sẽ tranh ngân sách 3 POST/60s và dính 1321 oan.
    Tắt laptop:  systemctl --user disable --now goodminton
EOF
fi
