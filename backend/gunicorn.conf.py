"""Configuração do gunicorn (RS19). Usado pelo Procfile: gunicorn -c gunicorn.conf.py "app:create_app()"."""
import os

bind = f"0.0.0.0:{os.getenv('PORT', '5000')}"

# 2 processos x 4 threads: uma requisição lenta (ex.: insights do Neon, até 23 s) não
# trava a API inteira, como acontecia com 1 worker síncrono.
workers = int(os.getenv('WEB_CONCURRENCY', 2))
worker_class = 'gthread'
threads = int(os.getenv('GUNICORN_THREADS', 4))

# Requisição presa por mais de 30 s derruba só o worker, que é recriado.
timeout = 30
graceful_timeout = 30
keepalive = 5

# Recicla os workers periodicamente (vazamento de memória), com jitter para não reiniciarem juntos.
max_requests = 1000
max_requests_jitter = 100

# Logs de acesso do gunicorn desligados: a API já registra cada requisição em JSON (RS20).
accesslog = None
errorlog = '-'
loglevel = os.getenv('LOG_LEVEL', 'info')

# Atrás do proxy do Render: o ProxyFix da aplicação trata X-Forwarded-For.
forwarded_allow_ips = '*'
