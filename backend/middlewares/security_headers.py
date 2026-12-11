"""Cabeçalhos de segurança e CORS (RS16)."""
import os

from flask import request
from flask_cors import CORS

# Swagger UI carrega scripts e estilos próprios: fica fora da CSP restrita da API.
ROTAS_SEM_CSP_RESTRITA = ('/docs', '/swagger.yaml')
CSP_API = "default-src 'none'; frame-ancestors 'none'"
ORIGENS_DESENVOLVIMENTO = ['http://localhost:3000', 'http://127.0.0.1:3000']


def origens_cors() -> list[str]:
    """CORS_ORIGINS (separadas por vírgula). Sem a variável: nenhuma em produção, localhost em dev."""
    bruto = os.getenv('CORS_ORIGINS', '')
    origens = [origem.strip().rstrip('/') for origem in bruto.split(',') if origem.strip()]
    if origens:
        return origens
    return ORIGENS_DESENVOLVIMENTO if os.getenv('FLASK_DEBUG') == '1' else []


def configurar_cors(app) -> None:
    # O app mobile não usa CORS (não é navegador); só o front web depende disto.
    CORS(
        app,
        origins=origens_cors(),
        methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
        allow_headers=['Authorization', 'Content-Type'],
        expose_headers=['Retry-After', 'X-Request-ID'],
    )


def aplicar_cabecalhos(response):
    response.headers.setdefault('Strict-Transport-Security', 'max-age=31536000')
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'DENY')
    response.headers.setdefault('Referrer-Policy', 'no-referrer')
    if not request.path.startswith(ROTAS_SEM_CSP_RESTRITA):
        response.headers.setdefault('Content-Security-Policy', CSP_API)
    # Dados de autenticação e respostas autenticadas nunca ficam em cache.
    if request.path.startswith('/auth/') or request.headers.get('Authorization'):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Pragma'] = 'no-cache'
    return response


def registrar_cabecalhos(app) -> None:
    app.after_request(aplicar_cabecalhos)
