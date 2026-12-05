#!/bin/sh
# Production start script (Railway / any Linux server).
# Collects static files, applies migrations and starts Gunicorn.
set -e
python manage.py collectstatic --noinput
python manage.py migrate --noinput
# Content/media housekeeping: if it fails, log it and still start the site.
python manage.py prepare_site || echo "AVISO: prepare_site falhou (veja o erro acima); o site vai iniciar mesmo assim."
# Telegram reminders (24 h before each trip, 8h daily agenda) every 30 minutes, inside this service: no
# separate cron needed. Each trip is reminded once (saved on the booking) and the agenda once a day, so a
# Railway cron running the same command too does not send twice. TELEGRAM_LOOP=0 turns it off.
if [ "${TELEGRAM_LOOP:-1}" != "0" ]; then
  (
    sleep 60
    while true; do
      python manage.py telegram_lembretes || echo "AVISO: telegram_lembretes falhou (veja o erro acima)."
      sleep "${TELEGRAM_LOOP_SECONDS:-1800}"
    done
  ) &
fi
# AI agents: weekly round (AGENTS_WEEKDAY at AGENTS_HOUR) and any queued request, every 10 minutes.
# Each week runs once per agent (saved in the database). AGENTS_LOOP=0 turns it off.
if [ "${AGENTS_LOOP:-1}" != "0" ] && [ -n "${ANTHROPIC_API_KEY:-}" ]; then
  (
    sleep 90
    while true; do
      python manage.py agents_run || echo "AVISO: agents_run falhou (veja o erro acima)."
      sleep "${AGENTS_LOOP_SECONDS:-600}"
    done
  ) &
fi
exec gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-3}" \
  --timeout 60 \
  --access-logfile - \
  --error-logfile -
