#!/bin/sh
# Web service: migrate, collect admin static files, serve with gunicorn.
set -e
python manage.py migrate --noinput
python manage.py collectstatic --noinput -v 0
exec gunicorn igen.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers "${GUNICORN_WORKERS:-3}" \
    --timeout 120 \
    --access-logfile - \
    --forwarded-allow-ips '*' \
    --no-control-socket
