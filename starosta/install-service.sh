#!/usr/bin/env bash
# Автозапуск «Старосты» через systemd. Запусти один раз: ./install-service.sh
# Работает отдельно от «Шумахеров»: своя служба, свой порт, своя база.
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
USER_NAME="$(id -un)"
[ -f "$DIR/backend/.env" ] || { echo "Сначала заполни starosta/backend/.env (запусти ./start-server.sh)"; exit 1; }

# Останавливаем копии, запущенные вручную из этой папки (другие программы не трогаем)
for pattern in start-server.sh "python main.py"; do
  for pid in $(pgrep -f "$pattern" || true); do
    [ "$(readlink "/proc/$pid/cwd" 2>/dev/null)" = "$DIR/backend" ] && kill "$pid" && echo "Остановил ручной запуск (pid $pid)"
  done
done
sleep 2

sudo tee /etc/systemd/system/starosta.service >/dev/null <<UNIT
[Unit]
Description=Староста — журнал пропусков (Telegram-бот)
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
sudo systemctl enable --now starosta
sleep 10
systemctl --no-pager --lines=20 status starosta || true
echo
echo "Адрес приложения для BotFather — в строке «Адрес приложения» выше или: journalctl -u starosta | grep 'Адрес'"
echo "Логи: journalctl -u starosta -f    Перезапуск: sudo systemctl restart starosta"
