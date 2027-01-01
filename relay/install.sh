#!/usr/bin/env bash
# Установка посредника Джарвиса на сервер (Ubuntu/Debian). Запуск: bash install.sh jarvis.example.com
# Повторный запуск безопасен: обновит код и сохранит секрет и привязанные телефоны.
set -euo pipefail

DOMAIN="${1:-jarvis.example.com}"
DIR=/opt/jarvis-relay
SRC="$(cd "$(dirname "$0")" && pwd)"
CADDY_VER=2.8.4

say() { echo -e "\n=== $*"; }
[ "$(id -u)" = 0 ] || { echo "Запустите от root (sudo bash install.sh)"; exit 1; }

say "Проверяю порты"
# порт занят кем-то, кроме нашего Caddy (VPN на 443 трогать нельзя!)
busy() { ss -ltnpH | awk -v p="$1" '$4 ~ ("[:.]" p "$") && $0 !~ /"caddy"/ {f=1} END {exit !f}'; }
if busy 443; then P443=busy; else P443=free; fi
if busy 80; then P80=busy; else P80=free; fi
echo "80: $P80, 443: $P443"
if [ "$P443" = free ]; then HTTPS_PORT=443; URL="https://$DOMAIN"
elif [ "$P80" = free ]; then HTTPS_PORT=8443; URL="https://$DOMAIN:8443"
else
  echo "Порты 80 и 443 заняты (скорее всего, VPN). Пришлите этот вывод Claude — подберём другой способ:"
  ss -ltnp | grep -E ':(80|443) ' || true
  exit 2
fi
echo "Посредник будет доступен по адресу $URL"

say "Проверяю DNS"
MYIP="$(curl -4fsS https://api.ipify.org || true)"
DNSIP="$(getent ahostsv4 "$DOMAIN" | awk 'NR==1{print $1}' || true)"
echo "IP сервера: ${MYIP:-?}, $DOMAIN → ${DNSIP:-не найден}"
if [ -n "$MYIP" ] && [ "$MYIP" != "$DNSIP" ]; then
  echo "ВНИМАНИЕ: $DOMAIN пока не указывает на этот сервер. Сертификат получится, когда DNS обновится (до часа)."
fi

say "Ставлю Python"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv curl ca-certificates >/dev/null

mkdir -p "$DIR/data"
cp "$SRC/relay.py" "$SRC/requirements.txt" "$DIR/"
[ -d "$DIR/venv" ] || python3 -m venv "$DIR/venv"
"$DIR/venv/bin/pip" install -q --upgrade pip
"$DIR/venv/bin/pip" install -q -r "$DIR/requirements.txt"

if [ ! -f "$DIR/.env" ]; then
  echo "JARVIS_SECRET=$(head -c 32 /dev/urandom | base64 | tr -d '=+/\n' | cut -c1-40)" > "$DIR/.env"
  echo "DATA_DIR=$DIR/data" >> "$DIR/.env"
fi
# ключ Gemini для живого разговора (кладёт «Обновить посредника.bat»; на сервере остаётся только в .env)
if [ -f "$SRC/gemini.key" ]; then
  sed -i '/^GEMINI_API_KEY=/d' "$DIR/.env"
  echo "GEMINI_API_KEY=$(tr -d ' \r\n' < "$SRC/gemini.key")" >> "$DIR/.env"
  rm -f "$SRC/gemini.key"
  echo "Ключ Gemini записан."
fi
# свой прокси для Gemini (немецкий сервер), «-» — убрать
if [ -f "$SRC/gemini.proxy" ]; then
  sed -i '/^GEMINI_PROXY=/d' "$DIR/.env"
  GP="$(tr -d ' \r\n' < "$SRC/gemini.proxy")"
  [ "$GP" != "-" ] && [ -n "$GP" ] && echo "GEMINI_PROXY=$GP" >> "$DIR/.env" && echo "Gemini пойдёт через свой прокси."
  rm -f "$SRC/gemini.proxy"
fi
# ключ Firebase для push-уведомлений (кладёт «Обновить посредника.bat», если есть data\firebase.json у Джарвиса)
if [ -f "$SRC/firebase.json" ]; then
  cp "$SRC/firebase.json" "$DIR/data/firebase.json"
  chmod 600 "$DIR/data/firebase.json"
  rm -f "$SRC/firebase.json"
  echo "Ключ Firebase записан: push-уведомления включены."
fi
chmod 600 "$DIR/.env"
id jarvisrelay >/dev/null 2>&1 || useradd --system --home "$DIR" --shell /usr/sbin/nologin jarvisrelay
chown -R jarvisrelay: "$DIR"

say "Ставлю Caddy (HTTPS-сертификат Let's Encrypt)"
if [ ! -x /usr/local/bin/caddy ]; then
  ARCH=$(dpkg --print-architecture)
  curl -fsSL "https://github.com/caddyserver/caddy/releases/download/v${CADDY_VER}/caddy_${CADDY_VER}_linux_${ARCH}.tar.gz" \
    | tar -xz -C /usr/local/bin caddy
fi
mkdir -p /etc/jarvis-caddy /var/lib/jarvis-caddy
cat > /etc/jarvis-caddy/Caddyfile <<EOF
{
    https_port $HTTPS_PORT
    storage file_system /var/lib/jarvis-caddy
}
$DOMAIN:$HTTPS_PORT {
    encode gzip
    reverse_proxy 127.0.0.1:8787
}
EOF

cat > /etc/systemd/system/jarvis-relay.service <<EOF
[Unit]
Description=Jarvis relay (телефон <-> Джарвис)
After=network-online.target

[Service]
User=jarvisrelay
WorkingDirectory=$DIR
EnvironmentFile=$DIR/.env
ExecStart=$DIR/venv/bin/uvicorn relay:app --host 127.0.0.1 --port 8787 --ws-max-size 33554432 --proxy-headers
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/jarvis-caddy.service <<EOF
[Unit]
Description=Caddy для посредника Джарвиса
After=network-online.target

[Service]
ExecStart=/usr/local/bin/caddy run --config /etc/jarvis-caddy/Caddyfile --adapter caddyfile
Restart=always
RestartSec=5
AmbientCapabilities=CAP_NET_BIND_SERVICE

[Install]
WantedBy=multi-user.target
EOF

if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow "$HTTPS_PORT"/tcp >/dev/null
  [ "$P80" = free ] && ufw allow 80/tcp >/dev/null
fi

systemctl daemon-reload
systemctl enable -q --now jarvis-relay jarvis-caddy
systemctl restart jarvis-relay jarvis-caddy
sleep 3

say "Проверка"
curl -fsS http://127.0.0.1:8787/health && echo " — посредник работает" || echo "посредник не ответил: journalctl -u jarvis-relay -n 50"
echo -n "Gemini Live с этого сервера: "; curl -fsS http://127.0.0.1:8787/live/check || echo "не проверилось"
echo; echo -n "Push-уведомления: "; curl -fsS http://127.0.0.1:8787/push/check || echo "не проверилось"
echo

. "$DIR/.env"
echo
echo "RELAY_URL=$URL"
echo "RELAY_SECRET=$JARVIS_SECRET"
echo
echo "Готово. Эти две строки нужны Джарвису (установщик на компьютере подставит их сам)."
