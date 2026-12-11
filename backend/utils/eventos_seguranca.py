"""Eventos de segurança (RS17, RS20): log WARNING com um campo `event` fixo.

O campo `event` facilita a busca nos logs do Render (ex.: event=security.forbidden).
Nunca inclua senha, hash, token ou corpo bruto da requisição nos campos.
"""
import logging

from flask import g, has_request_context, request

logger = logging.getLogger('seguranca')


def ip_cliente():
    """IP do cliente (já corrigido pelo ProxyFix quando a API está atrás de proxy)."""
    return request.remote_addr if has_request_context() else None


def contexto_requisicao() -> dict:
    if not has_request_context():
        return {}
    return {
        'ip': ip_cliente(),
        'metodo': request.method,
        'rota': request.path,
        'request_id': g.get('request_id'),
    }


def registrar_evento_seguranca(evento: str, usuario_id=None, **campos) -> None:
    dados = {**contexto_requisicao(), 'usuario_id': usuario_id, **campos}
    logger.warning('Evento de segurança: %s', evento, extra={'event': evento, 'dados': dados})
