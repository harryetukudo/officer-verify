#!/bin/sh
# Container roles: web | migrate | scheduler | <any manage.py command>
set -eu

wait_for_db() {
  python manage.py wait_for_db
}

case "${1:-web}" in
  web)
    wait_for_db
    # Refuse to start with an unsafe production configuration (see ops/checks.py).
    python manage.py check --deploy --fail-level ERROR
    exec gunicorn --config deploy/gunicorn.conf.py config.wsgi:application
    ;;
  migrate)
    wait_for_db
    exec python manage.py migrate --noinput
    ;;
  scheduler)
    wait_for_db
    exec python manage.py run_scheduler
    ;;
  *)
    exec python manage.py "$@"
    ;;
esac
