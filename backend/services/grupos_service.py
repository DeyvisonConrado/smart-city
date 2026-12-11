"""Grupos do departamento (RS10) e alocação de gestores (RS11).

O departamento vem sempre do gestor autenticado, nunca do corpo da requisição. Grupo de
outro departamento = acesso não autorizado (403 + security.forbidden).
"""
from config.extensions import db
from models.demanda import Demanda
from models.departamento import Grupo
from models.user import User
from services.admin_service import ConflitoError
from services.audit_service import AuditService
from utils.eventos_seguranca import registrar_evento_seguranca


def _departamento_do_gestor(gestor: User) -> int:
    if gestor.departamento_id is None:
        raise PermissionError('Gestor sem departamento: peça ao administrador o vínculo.')
    return gestor.departamento_id


def _grupo_do_gestor(gestor: User, grupo_id: int, acao: str) -> Grupo:
    departamento_id = _departamento_do_gestor(gestor)
    grupo = db.session.get(Grupo, grupo_id)
    if not grupo:
        raise LookupError('Grupo não encontrado.')
    if grupo.departamento_id != departamento_id:
        registrar_evento_seguranca('security.forbidden', usuario_id=gestor.id, entity_type='grupo',
                                   entity_id=grupo.id, acao=acao)
        raise PermissionError('Acesso negado.')
    return grupo


def _nome_em_uso(departamento_id: int, nome: str, exceto_id: int | None = None) -> bool:
    query = Grupo.query.filter(Grupo.departamento_id == departamento_id, Grupo.ativo.is_(True),
                               db.func.lower(Grupo.nome) == nome.lower())
    if exceto_id is not None:
        query = query.filter(Grupo.id != exceto_id)
    return query.first() is not None


class GruposService:

    @staticmethod
    def listar(gestor: User, incluir_inativos: bool = False) -> list[dict]:
        departamento_id = _departamento_do_gestor(gestor)
        query = Grupo.query.filter_by(departamento_id=departamento_id)
        if not incluir_inativos:
            query = query.filter_by(ativo=True)
        grupos = []
        for grupo in query.order_by(Grupo.nome).all():
            membros = User.query.filter_by(grupo_id=grupo.id).order_by(User.username).all()
            grupos.append({**grupo.to_dict(), 'membros': [{'id': m.id, 'nome': m.username} for m in membros]})
        return grupos

    @staticmethod
    def criar(gestor: User, dados: dict) -> Grupo:
        departamento_id = _departamento_do_gestor(gestor)
        if _nome_em_uso(departamento_id, dados['nome']):
            raise ConflitoError('Já existe um grupo ativo com este nome no departamento.')
        grupo = Grupo(nome=dados['nome'], departamento_id=departamento_id)
        db.session.add(grupo)
        db.session.commit()
        AuditService.registrar('grupo.create', 'grupo', grupo.id, actor=gestor, after=grupo.to_dict())
        return grupo

    @staticmethod
    def atualizar(gestor: User, grupo_id: int, dados: dict) -> Grupo:
        grupo = _grupo_do_gestor(gestor, grupo_id, 'grupo.update')
        if dados.get('ativo') is False and grupo.ativo:
            GruposService._garantir_sem_vinculos(grupo)
        nome = dados.get('nome', grupo.nome)
        reativando = dados.get('ativo') is True and not grupo.ativo
        if ('nome' in dados or reativando) and _nome_em_uso(grupo.departamento_id, nome, exceto_id=grupo.id):
            raise ConflitoError('Já existe um grupo ativo com este nome no departamento.')
        antes = {'nome': grupo.nome, 'ativo': grupo.ativo}
        grupo.nome = nome
        if 'ativo' in dados:
            grupo.ativo = dados['ativo']
        db.session.commit()
        depois = {'nome': grupo.nome, 'ativo': grupo.ativo}
        alterados = [c for c in depois if antes[c] != depois[c]]
        AuditService.registrar('grupo.update', 'grupo', grupo.id, actor=gestor,
                               before={c: antes[c] for c in alterados}, after={c: depois[c] for c in alterados})
        return grupo

    @staticmethod
    def _garantir_sem_vinculos(grupo: Grupo) -> None:
        membros = User.query.filter_by(grupo_id=grupo.id).count()
        demandas = Demanda.ativas().filter(Demanda.grupo_id == grupo.id).count()
        if membros or demandas:
            raise ConflitoError(
                f'O grupo tem {membros} pessoa(s) alocada(s) e {demandas} demanda(s) atribuída(s). '
                'Desaloque as pessoas e reatribua as demandas antes de excluir.',
                {'membros': membros, 'demandas': demandas},
            )

    @staticmethod
    def excluir(gestor: User, grupo_id: int) -> None:
        """Exclusão lógica (ativo = False); recusada com 409 se houver vínculos."""
        grupo = _grupo_do_gestor(gestor, grupo_id, 'grupo.delete')
        if not grupo.ativo:
            return
        GruposService._garantir_sem_vinculos(grupo)
        grupo.ativo = False
        db.session.commit()
        AuditService.registrar('grupo.delete', 'grupo', grupo.id, actor=gestor, before={'ativo': True}, after={'ativo': False})


class AlocacaoService:
    """RS11: alocação de gestores do mesmo departamento em grupos ativos (integridade referencial)."""

    @staticmethod
    def _negar(gestor: User, grupo: Grupo, usuario_id: int, acao: str, motivo: str):
        # Fora do escopo = tentativa de acesso não autorizado (403 + security.forbidden).
        registrar_evento_seguranca('security.forbidden', usuario_id=gestor.id, entity_type='grupo',
                                   entity_id=grupo.id, acao=acao, usuario_alvo=usuario_id, motivo=motivo)
        raise PermissionError('Só é possível alocar gestores do seu departamento.')

    @staticmethod
    def alocar(gestor: User, grupo_id: int, usuario_id: int) -> User:
        grupo = _grupo_do_gestor(gestor, grupo_id, 'grupo.alocar')
        if not grupo.ativo:
            raise ValueError({'grupo': ['O grupo está inativo.']})
        alvo = db.session.get(User, usuario_id)
        if not alvo or alvo.anonimizado_em is not None:
            raise LookupError('Usuário não encontrado.')
        if alvo.role != 'gestor' or alvo.departamento_id != grupo.departamento_id:
            AlocacaoService._negar(gestor, grupo, usuario_id, 'grupo.alocar', 'fora_do_departamento')
        anterior = alvo.grupo_id
        alvo.grupo_id = grupo.id
        db.session.commit()
        AuditService.registrar('grupo.alocar', 'grupo', grupo.id, actor=gestor,
                               before={'usuario_id': alvo.id, 'grupo_id': anterior},
                               after={'usuario_id': alvo.id, 'grupo_id': grupo.id})
        return alvo

    @staticmethod
    def desalocar(gestor: User, grupo_id: int, usuario_id: int) -> None:
        grupo = _grupo_do_gestor(gestor, grupo_id, 'grupo.desalocar')
        alvo = db.session.get(User, usuario_id)
        if not alvo or alvo.grupo_id != grupo.id:
            raise LookupError('Esta pessoa não está alocada neste grupo.')
        alvo.grupo_id = None
        db.session.commit()
        AuditService.registrar('grupo.desalocar', 'grupo', grupo.id, actor=gestor,
                               before={'usuario_id': alvo.id, 'grupo_id': grupo.id},
                               after={'usuario_id': alvo.id, 'grupo_id': None})
