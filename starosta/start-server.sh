#!/usr/bin/env bash
# Запуск «Старосты» на Linux: ./start-server.sh  (перед каждым стартом — git pull)
cd "$(dirname "$0")/backend" || exit 1
if [ ! -f .env ]; then cp .env.example .env; echo "Заполни starosta/backend/.env (токен бота и свой id) и запусти снова"; exit 1; fi
[ -x .venv/bin/python ] || python3 -m venv .venv || exit 1
while true; do
  git -C ../.. pull --ff-only
  .venv/bin/pip install -q -r requirements.txt
  .venv/bin/python main.py
  if [ $? -eq 3 ]; then echo "Бот уже работает — второй не запускаю."; exit 0; fi
  echo "Бот остановился, перезапуск через 10 с"; sleep 10
done
