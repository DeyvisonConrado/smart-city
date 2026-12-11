"""Chaves e limites do rate limit (RS15).

O IP vem de request.remote_addr, já corrigido pelo ProxyFix (TRUSTED_PROXY_COUNT).
"""
import jwt
from flask import current_app, request

from utils.get_token import get_token_by_header

# Limites do documento (RS15). Formato do Flask-Limiter.
LIMITE_GERAL = '120 per minute'
LIMITE_LOGIN_IP = '5 per minute'
LIMITE_LOGIN_EMAIL = '10 per hour'
LIMITE_CADASTRO_IP = '5 per hour'
LIMITE_ESCRITA_USUARIO = '20 per hour'
LIMITE_EXPORTACAO_USUARIO = '5 per hour'

# Corpo maior que isso não é lido para extrair o e-mail (o limite de 64 KB responde 413 depois).
_MAX_CORPO_PARA_CHAVE = 64 * 1024


def chave_ip() -> str:
    return request.remote_addr or 'desconhecido'


def chave_email_login() -> str:
    """E-mail normalizado (minúsculas, sem espaços); sem e-mail válido, cai no IP."""
    if request.content_length is None or request.content_length <= _MAX_CORPO_PARA_CHAVE:
        dados = request.get_json(silent=True)
        if isinstance(dados, dict) and isinstance(dados.get('email'), str):
            email = ''.join(dados['email'].split()).lower()
            if email:
                return f'email:{email}'
    return f'ip:{chave_ip()}'


def chave_usuario() -> str:
    """Id do usuário autenticado (e-mail do JWT), não o IP. Sem token válido, cai no IP.

    O limite é verificado antes do middleware de token, então o JWT é lido aqui; a
    validação completa (tipo, revogação) continua em required_token.
    """
    token = get_token_by_header(request)
    if token:
        try:
            payload = jwt.decode(token, current_app.config['JWT_SECRET'], algorithms=['HS256'])
            if payload.get('email'):
                return f'usuario:{payload["email"].lower()}'
        except jwt.InvalidTokenError:
            pass
    return f'ip:{chave_ip()}'
