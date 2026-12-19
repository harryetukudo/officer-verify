import os

bind = "0.0.0.0:8000"
worker_class = "gthread"
workers = int(os.environ.get("WEB_CONCURRENCY", "3"))
threads = int(os.environ.get("WEB_THREADS", "4"))
timeout = 30
graceful_timeout = 20
keepalive = 5
max_requests = 2000          # recycle workers now and then
max_requests_jitter = 200
worker_tmp_dir = "/dev/shm"  # the container filesystem is read-only
# Only Caddy can reach this port (it is never published), so trust its forwarded headers.
forwarded_allow_ips = "*"

accesslog = "-"
errorlog = "-"
# Path only, with no query string and no client IP: a log line must not reveal
# which service number someone looked up (/api/v1/verify?service_number=...).
access_log_format = '%(t)s "%(m)s %(U)s" %(s)s %(b)s %(M)sms'
