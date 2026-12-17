#!/usr/bin/env bash
# Start the Telegram bot, and the router first if it is not running yet.
#
#   ./scripts/run_bot.sh
#
# Needs TELEGRAM_BOT_TOKEN in .env (and, optionally, GOOGLE_MAPS_API_KEY).
# Stop with Ctrl+C: the router started here stops too.
set -euo pipefail

cd "$(dirname "$0")/.."

if ! grep -q '^TELEGRAM_BOT_TOKEN=.\+' .env 2>/dev/null; then
  echo "Нет токена бота. Добавьте в файл .env строку:" >&2
  echo "TELEGRAM_BOT_TOKEN=<токен от @BotFather>" >&2
  exit 1
fi

router_up() { curl -fs -o /dev/null http://localhost:8989/info; }

GH_PID=""
if router_up; then
  echo "Маршрутизатор уже работает."
else
  echo "Запускаю маршрутизатор (первый запуск может занять пару минут)…"
  ./scripts/run_graphhopper.sh > data/graphhopper.log 2>&1 &
  GH_PID=$!
  trap '[ -n "$GH_PID" ] && kill "$GH_PID" 2>/dev/null || true' EXIT
  for _ in $(seq 1 180); do
    if router_up; then break; fi
    if ! kill -0 "$GH_PID" 2>/dev/null; then
      echo "Маршрутизатор не запустился. Последние строки data/graphhopper.log:" >&2
      tail -n 20 data/graphhopper.log >&2
      exit 1
    fi
    sleep 1
  done
  router_up || { echo "Маршрутизатор не ответил за 3 минуты, см. data/graphhopper.log" >&2; exit 1; }
  echo "Маршрутизатор готов."
fi

echo "Запускаю бота…"
uv run bot/stroller_bot.py
