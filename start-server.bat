@echo off
chcp 65001 >nul
rem Запуск бота на сервере. Перед каждым стартом забирает свежий код с GitHub.
cd /d "%~dp0backend"

if not exist ".env" (
  copy .env.example .env >nul
  echo Создан backend\.env — впиши BOT_TOKEN, ADMIN_IDS и WEBAPP_URL и запусти снова.
  notepad .env
  pause
  exit /b
)

if not exist ".venv\Scripts\python.exe" (
  echo Ставлю зависимости...
  python -m venv .venv || (echo Нужен Python 3.11+ : https://www.python.org/downloads/ & pause & exit /b)
)

:loop
if exist "..\.git" git -C .. pull --ff-only
.venv\Scripts\python -m pip install -q -r requirements.txt
echo [%date% %time%] Запуск...
.venv\Scripts\python main.py
if %errorlevel%==3 (echo Бот уже работает — второй не запускаю. & pause & exit /b)
echo Бот остановился, перезапуск через 10 секунд (Ctrl+C — выйти)
timeout /t 10 >nul
goto loop
