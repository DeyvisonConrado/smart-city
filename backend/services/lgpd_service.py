"""Direitos do titular (RS14, LGPD art. 18): exclusão da conta e portabilidade dos dados."""
import datetime
import logging
import secrets
import uuid

from config.extensions import bcrypt, db
from models.demanda import Demanda
from models.token_list import TokenUsedList
from models.user import User
from schemas.demandas_schema import CATEGORIA_POR_VALOR_ARMAZENADO, STATUS_POR_VALOR_ARMAZENADO
from services.audit_service import AuditService
from utils.uploads import delete_image

logger = logging.getLogger(__name__)

NOME_ANONIMIZADO = 'Usuário removido'
DOMINIO_ANONIMIZADO = 'anonimizado.invalid'


def _agora():
    return datetime.datetime.utcnow()


class LgpdService:

    @staticmethod
    def excluir_conta(user: User, senha: str, jti_atual: str | None) -> None:
        """Anonimiza a conta (decisão 7). As demandas ficam, ligadas à conta anonimizada,
        pelo prazo de retenção (docs/lgpd.md).

        - nome e e-mail viram valores não reversíveis (aleatórios, não um hash do e-mail);
        - a senha vira um hash de um valor aleatório descartado (ninguém mais entra);
        - push_token é apagado;
        - o token atual é revogado; os demais deixam de valer porque o e-mail do token
          não corresponde mais a nenhuma conta (todas as rotas e o /auth/refresh recusam).
        """
        if not user.check_password(senha or ''):
            raise PermissionError('Senha incorreta.')

        usuario_id = user.id
        user.username = NOME_ANONIMIZADO
        user.email = f'removido-{uuid.uuid4().hex}@{DOMINIO_ANONIMIZADO}'
        user.password_hash = bcrypt.generate_password_hash(secrets.token_urlsafe(32)).decode('utf-8')
        user.push_token = None
        user.anonimizado_em = _agora()
        db.session.commit()

        if jti_atual and not TokenUsedList.is_listed(jti_atual):
            TokenUsedList.add(jti_atual)

        # Sem e-mail nem nome na auditoria: só o id da conta anonimizada.
        AuditService.registrar('auth.account_delete', 'usuario', usuario_id, actor_id=usuario_id, actor_email=None)

    @staticmethod
    def exportar(user: User) -> dict:
        """Portabilidade: perfil e demandas do titular, sem hash de senha nem tokens."""
        demandas = Demanda.query.filter_by(usuario_id=user.id).order_by(Demanda.created_at).all()
        exportacao = {
            'gerado_em': _agora().isoformat() + 'Z',
            'perfil': {
                'id': user.id,
                'nome': user.username,
                'email': user.email,
                'perfil_de_acesso': user.role,
                'criado_em': user.created_at.isoformat() if user.created_at else None,
                'notificacoes_ativas': bool(user.push_token),
            },
            'demandas': [
                {
                    'id': d.id,
                    'titulo': d.titulo,
                    'descricao': d.descricao,
                    'categoria': CATEGORIA_POR_VALOR_ARMAZENADO.get(d.categoria, 'OTHER'),
                    'localizacao': d.localizacao,
                    'regiao': d.regiao,
                    'status': STATUS_POR_VALOR_ARMAZENADO.get(d.status, 'PENDING'),
                    'prioridade': d.prioridade,
                    'tem_foto': bool(d.foto),
                    'criada_em': d.created_at.isoformat() if d.created_at else None,
                    'atualizada_em': d.updated_at.isoformat() if d.updated_at else None,
                    'resolvida_em': d.resolvido_em.isoformat() if d.resolvido_em else None,
                    'excluida_em': d.deleted_at.isoformat() if d.deleted_at else None,
                }
                for d in demandas
            ],
        }
        AuditService.registrar('auth.data_export', 'usuario', user.id, actor=user,
                               after={'demandas': len(demandas)})
        return exportacao

    @staticmethod
    def purgar_excluidas(dias: int) -> dict:
        """Remove em definitivo demandas em soft delete há mais de `dias` e as fotos delas.

        Sem execução automática: rodar `flask --app config.config:create_app purge-deleted --days N`.
        Os registros de auditoria não são apagados.
        """
        limite = _agora() - datetime.timedelta(days=dias)
        antigas = Demanda.query.filter(Demanda.deleted_at.isnot(None), Demanda.deleted_at < limite).all()
        fotos = [d.foto for d in antigas if d.foto]
        ids = [d.id for d in antigas]
        for demanda in antigas:
            db.session.delete(demanda)
        db.session.commit()
        for foto in fotos:
            delete_image(foto)
        if ids:
            AuditService.registrar('demanda.purge', 'demanda', None, actor_id=None, actor_email=None,
                                   after={'ids': ids, 'dias': dias})
        logger.info('Purga de demandas excluídas: %s removida(s)', len(ids), extra={'event': 'lgpd.purge'})
        return {'demandas': len(ids), 'fotos': len(fotos)}
