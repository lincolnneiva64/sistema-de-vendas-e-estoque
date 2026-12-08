"""Configuração enxuta para a carga do Modo Rua no plano de 512 MB.

Start: gunicorn --config python:sistema.gunicorn_config sistema.wsgi:application
Uma carga por processo é admitida pelo endpoint; a outra thread atende o sistema.
"""
workers = 1
worker_class = 'gthread'
threads = 2
timeout = 120
graceful_timeout = 120
