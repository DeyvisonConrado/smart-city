"""Registro de auditoria (somente escrita). Ver models/audit_log.py."""
import logging

from flask import g, has_request_context, request

from config.extensions import db
from models.audit_log import AuditLog

logger = logging.getLogger(__name__)

# Campos que nunca vão para a auditoria, mesmo que alguém os passe por engano.
CAMPOS_PROIBIDOS = {'password', 'password_hash', 'senha', 'token', 'access_token', 'refresh_token', 'push_token'}

OUTCOME_SUCESSO = 'success'
OUTCOME_NEGADO = 'denied'


def _limpar(valores):
    if not isinstance(valores, dict):
        return valores
    return {chave: valor for chave, valor in valores.items() if chave not in CAMPOS_PROIBIDOS}


def _serializavel(valor):
    if hasattr(valor, 'isoformat'):
        return valor.isoformat()
    return valor


def _ator_da_requisicao():
    """(id, email) do usuário autenticado na requisição, se houver."""
    if not has_request_context():
        return None, None
    user = getattr(request, 'current_db_user', None)
    if user is not None:
        return user.id, user.email
    payload = getattr(request, 'current_user', None) or {}
    return None, payload.get('email')


class AuditService:

    @staticmethod
    def registrar(action, entity_type=None, entity_id=None, before=None, after=None,
                  outcome=OUTCOME_SUCESSO, actor=None, actor_id=None, actor_email=None):
        """Grava um registro de auditoria. Uma falha aqui nunca derruba a requisição."""
        if actor is not None:
            actor_id, actor_email = actor.id, actor.email
        elif actor_id is None and actor_email is None:
            actor_id, actor_email = _ator_da_requisicao()

        registro = AuditLog(
            actor_id=actor_id,
            actor_email=actor_email,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            before={k: _serializavel(v) for k, v in _limpar(before).items()} if before else None,
            after={k: _serializavel(v) for k, v in _limpar(after).items()} if after else None,
            ip=request.remote_addr if has_request_context() else None,
            request_id=g.get('request_id') if has_request_context() else None,
            outcome=outcome,
        )
        try:
            db.session.add(registro)
            db.session.commit()
        except Exception:
            db.session.rollback()
            logger.exception('Falha ao gravar auditoria (%s)', action)
        return registro


def diferencas(antes: dict, depois: dict):
    """Só os campos alterados: ({campo: valor_anterior}, {campo: valor_novo})."""
    alterados = [campo for campo in depois if antes.get(campo) != depois.get(campo)]
    return {c: antes.get(c) for c in alterados}, {c: depois.get(c) for c in alterados}
