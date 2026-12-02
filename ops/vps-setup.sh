#!/usr/bin/env bash
# Chạy trên VPS (deploy.sh tự gọi; chạy tay cũng được, chạy lại nhiều lần vẫn an toàn):
#   bash ~/goodminton/ops/vps-setup.sh [--tailscale]
#
# Tạo .venv + cài requirements, cài systemd user service, bật linger để service
# sống qua reboot/không SSH, restart rồi kiểm tra http://127.0.0.1:8000/login.
# Mật khẩu trang (APP_PASSWORD) đặt ở drop-in password.conf, không nằm trong repo.
# --tailscale: cài Tailscale nếu chưa có, đăng nhập, `tailscale serve --bg 8000`.
set -euo pipefail

APP_DIR=$(cd "$(dirname "$0")/.." && pwd)
UNIT_DIR=~/.config/systemd/user
# Giữ cổng của unit đã cài (vps2: 8001, nginx trỏ vào đó); chưa cài thì 8000. Ép bằng PORT=...
PORT=${PORT:-$(grep -oP -- '--port \K[0-9]+' "$UNIT_DIR/goodminton.service" 2>/dev/null || echo 8000)}
SUDO=$([[ $EUID == 0 ]] && echo "" || echo sudo)
WITH_TAILSCALE=0
[[ ${1:-} == --tailscale ]] && WITH_TAILSCALE=1
cd "$APP_DIR"

echo "==> Python"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' \
  || { echo "Cần Python >= 3.10 (đang có $(python3 --version))." >&2; exit 1; }
if ! python3 -m venv --help >/dev/null 2>&1 || ! python3 -c 'import ensurepip' 2>/dev/null; then
  command -v apt-get >/dev/null || { echo "Thiếu python3-venv, cài tay rồi chạy lại." >&2; exit 1; }
  $SUDO apt-get update -qq && $SUDO apt-get install -y -qq python3-venv
fi
[[ -x .venv/bin/python ]] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

echo "==> Bí mật"
for f in config.json .secret.key; do
  if [[ -f $f ]]; then chmod 600 "$f"; else echo "⚠️  Chưa có $f — nhập tài khoản trên web sau."; fi
done

echo "==> systemd service (cổng $PORT)"
mkdir -p "$UNIT_DIR"
# File gốc trỏ %h/Documents/goodminton (đường dẫn trên laptop) -> đổi sang thư mục thật.
sed -e "s#%h/Documents/goodminton#$APP_DIR#g" -e "s#--port 8000#--port $PORT#" \
  ops/goodminton.service > "$UNIT_DIR/goodminton.service"
if [[ $(loginctl show-user "$USER" -p Linger --value 2>/dev/null) != yes ]]; then
  $SUDO loginctl enable-linger "$USER"
fi
if ! grep -qs '^Environment=APP_PASSWORD=.' "$UNIT_DIR/goodminton.service.d/password.conf"; then
  echo "⚠️  Chưa đặt mật khẩu trang -> web khoá hẳn. Tạo $UNIT_DIR/goodminton.service.d/password.conf:"
  echo "      [Service]"
  echo "      Environment=APP_PASSWORD=<mật khẩu>"
fi
systemctl --user daemon-reload
systemctl --user enable goodminton >/dev/null
systemctl --user restart goodminton

echo "==> Kiểm tra web"
for _ in $(seq 1 20); do
  curl -s -o /dev/null "http://127.0.0.1:$PORT/login" && break
  sleep 1
done
if ! curl -sS -o /dev/null -w "%{http_code}" "http://127.0.0.1:$PORT/login" | grep -qE "^(200|503)$"; then
  echo "❌ Service không lên. Log:" >&2
  journalctl --user -u goodminton -n 40 --no-pager >&2
  exit 1
fi
echo "✅ Tool chạy tại http://127.0.0.1:$PORT (chỉ nghe nội bộ)"

if [[ $(timedatectl show -p NTPSynchronized --value 2>/dev/null) != yes ]]; then
  echo "⚠️  Đồng hồ hệ thống chưa đồng bộ NTP: $SUDO timedatectl set-ntp true"
fi

if [[ $WITH_TAILSCALE == 1 ]]; then
  echo "==> Tailscale"
  command -v tailscale >/dev/null || curl -fsSL https://tailscale.com/install.sh | sh
  $SUDO tailscale status >/dev/null 2>&1 || $SUDO tailscale up   # in link đăng nhập
  $SUDO tailscale serve --bg "$PORT"
  $SUDO tailscale serve status
  echo "📱 Điện thoại: cài app Tailscale, đăng nhập cùng tài khoản, mở link https ở trên."
fi
