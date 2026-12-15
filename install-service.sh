#!/usr/bin/env bash
# Автозапуск бота на Linux через systemd. Запусти один раз: ./install-service.sh
# Бот будет работать без открытого терминала, подниматься после перезагрузки
# и при каждом старте забирать свежий код с GitHub.
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
USER_NAME="$(id -un)"
[ -f "$DIR/backend/.env" ] || { echo "Сначала заполни backend/.env (запусти ./start-server.sh)"; exit 1; }

# Останавливаем копии бота, запущенные вручную из этой папки (чужие программы не трогаем)
for pattern in start-server.sh "python main.py"; do
  for pid in $(pgrep -f "$pattern" || true); do
    [ "$(readlink "/proc/$pid/cwd" 2>/dev/null)" = "$DIR/backend" ] && kill "$pid" && echo "Остановил ручной запуск (pid $pid)"
  done
done
sleep 2

sudo tee /etc/systemd/system/shumahery.service >/dev/null <<UNIT
[Unit]
Description=Шумахеры — Telegram-бот
After=network-online.target tailscaled.service
Wants=network-online.target

[Service]
User=$USER_NAME
WorkingDirectory=$DIR
ExecStart=$DIR/start-server.sh
Restart=always
RestartSec=15
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
UNIT

sudo systemctl daemon-reload
sudo systemctl enable --now shumahery
sleep 8
systemctl --no-pager --lines=15 status shumahery || true
echo
echo "Готово. Логи: journalctl -u shumahery -f"
echo "Перезапуск: sudo systemctl restart shumahery   Стоп: sudo systemctl stop shumahery"
