"""Observabilidade (RS20): logs JSON, X-Request-ID e Sentry opcional.

Nunca registrar senha, token nem corpo de requisição. O formatador remove por garantia
qualquer chave sensível que chegue em `dados`.
"""
import json
import logging
import os
import re
import sys
import time
import uuid
from datetime import datetime, timezone

from flask import g, has_request_context, request

CHAVES_SENSIVEIS = {
    'password', 'password_hash', 'senha', 'token', 'access_token', 'refresh_token',
    'authorization', 'cookie', 'push_token', 'jwt_secret',
}
# Campos que um `extra={...}` pode trazer e que vão para o JSON no nível de cima.
CAMPOS_EXTRAS = ('event', 'dados', 'metodo', 'rota', 'status', 'duracao_ms', 'ip', 'usuario_id')
# X-Request-ID aceito do proxy: só caracteres seguros e tamanho limitado (evita injeção no log).
_REQUEST_ID_VALIDO = re.compile(r'^[A-Za-z0-9._-]{8,64}$')

logger_requisicao = logging.getLogger('requisicao')


def _sanitizar(valor):
    if isinstance(valor, dict):
        return {k: ('[removido]' if str(k).lower() in CHAVES_SENSIVEIS else _sanitizar(v)) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_sanitizar(v) for v in valor]
    return valor


class FormatadorJSON(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        registro = {
            'horario': datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec='milliseconds'),
            'nivel': record.levelname,
            'logger': record.name,
            'mensagem': record.getMessage(),
        }
        if has_request_context():
            registro['request_id'] = g.get('request_id')
        for campo in CAMPOS_EXTRAS:
            if hasattr(record, campo):
                registro[campo] = _sanitizar(getattr(record, campo))
        if record.exc_info:
            registro['excecao'] = self.formatException(record.exc_info)
        return json.dumps(registro, ensure_ascii=False, default=str)


def configurar_logging() -> None:
    """Um único handler JSON no stdout (o Render coleta o stdout)."""
    raiz = logging.getLogger()
    raiz.setLevel(os.getenv('LOG_LEVEL', 'INFO').upper())
    if not any(getattr(h, '_resolveai_json', False) for h in raiz.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(FormatadorJSON())
        handler._resolveai_json = True
        raiz.handlers = [handler]
    # Log de acesso do Werkzeug duplicaria o nosso.
    logging.getLogger('werkzeug').setLevel(logging.ERROR)


def request_id_de_entrada() -> str:
    recebido = request.headers.get('X-Request-ID', '')
    return recebido if _REQUEST_ID_VALIDO.match(recebido) else uuid.uuid4().hex


def _usuario_id_da_requisicao():
    user = getattr(request, 'current_db_user', None)
    if user is not None:
        return user.id
    payload = getattr(request, 'current_user', None)
    if not payload:
        return None
    try:
        from models.user import User
        encontrado = User.query.filter_by(email=payload.get('email')).first()
        return encontrado.id if encontrado else None
    except Exception:  # banco fora do ar: o log da requisição não pode falhar
        return None


def registrar_observabilidade(app) -> None:
    @app.before_request
    def _inicio_da_requisicao():
        g.start_time = time.time()
        g.request_id = request_id_de_entrada()

    @app.after_request
    def _fim_da_requisicao(response):
        response.headers['X-Request-ID'] = g.get('request_id') or ''
        duracao = (time.time() - g.get('start_time', time.time())) * 1000
        logger_requisicao.info(
            '%s %s %s', request.method, request.path, response.status_code,
            extra={
                'metodo': request.method,
                'rota': request.path,  # sem query string (pode conter termo de busca)
                'status': response.status_code,
                'duracao_ms': round(duracao, 1),
                'ip': request.remote_addr,
                'usuario_id': _usuario_id_da_requisicao(),
            },
        )
        return response


def remover_dados_sensiveis_sentry(event, hint):
    """before_send do Sentry: sem Authorization, Cookie nem corpo da requisição."""
    requisicao = event.get('request') or {}
    cabecalhos = requisicao.get('headers')
    if isinstance(cabecalhos, dict):
        requisicao['headers'] = {k: v for k, v in cabecalhos.items() if k.lower() not in ('authorization', 'cookie')}
    for campo in ('cookies', 'data'):
        requisicao.pop(campo, None)
    if requisicao:
        event['request'] = requisicao
    return event


def iniciar_sentry() -> bool:
    """Só inicializa se SENTRY_DSN existir. Retorna se inicializou."""
    dsn = os.getenv('SENTRY_DSN')
    if not dsn:
        return False
    import sentry_sdk
    from sentry_sdk.integrations.flask import FlaskIntegration

    sentry_sdk.init(
        dsn=dsn,
        integrations=[FlaskIntegration()],
        send_default_pii=False,
        before_send=remover_dados_sensiveis_sentry,
        traces_sample_rate=float(os.getenv('SENTRY_TRACES_SAMPLE_RATE', '0')),
        environment=os.getenv('SENTRY_ENVIRONMENT', 'production'),
    )
    return True
