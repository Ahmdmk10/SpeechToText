#!/usr/bin/env bash
# Launcher mode WEB untuk Voice Studio.
# Akses dari laptop/tablet lain di Wi-Fi yang sama.
#
# Catatan mic browser (Chrome/Safari):
#   - http://localhost          -> ALWAYS jalan (mic diizinkan)
#   - http://<IP-LAPTOP>        -> mic DIBLOKIR di tablet (bukan secure context)
#   - https://<IP-LAPTOP> (SSL=1) -> mic jalan setelah pengguna terima sertifikat
#
# Penggunaan:
#   # Akses dari laptop itu sendiri (paling simpel):
#   SSL=0 ./web/run_web.sh
#
#   # Akses dari tablet lewat HTTPS (mic berfungsi):
#   SSL=1 ./web/run_web.sh
#
# Variabel opsional: PORT (default 5001), HOST, DEBUG.
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.."     # pastikan CWD = root proyek (db di data/)

if [ -d ".venv" ] && [ -f ".venv/bin/activate" ]; then
    source .venv/bin/activate
fi

export HOST="${HOST:-0.0.0.0}"
export PORT="${PORT:-5001}"
export SSL="${SSL:-0}"

if [ "$SSL" = "1" ]; then
    if [ ! -f "web/cert.pem" ] || [ ! -f "web/key.pem" ]; then
        echo "🔑 Membuat sertifikat mandiri (self-signed) untuk HTTPS..."
        openssl req -x509 -newkey rsa:2048 -nodes \
            -keyout web/key.pem -out web/cert.pem \
            -days 365 -subj "/CN=voice-studio"
    fi
fi

ip="$(hostname -I 2>/dev/null | awk '{print $1}')"
[ -z "$ip" ] && ip="<IP-LAPTOP>"
scheme=http; [ "$SSL" = "1" ] && scheme=https

echo "=================================================================="
echo "  🌐 Voice Studio - WEB MODE"
echo "  Dari laptop ini : $scheme://localhost:$PORT"
echo "  Dari tablet     : $scheme://$ip:$PORT"
echo "  (Pastikan laptop & tablet di Wi-Fi yang sama, dan firewall"
echo "   mengizinkan port $PORT masuk.)"
echo "=================================================================="
exec python web/app.py