"""Administração (RS08, RS09): departamentos e promoção de gestores. Só para o papel admin."""
from config.extensions import db
from models.demanda import Demanda
from models.departamento import Departamento, Grupo
from models.user import User
from services.audit_service import AuditService, diferencas
from services.roteamento_service import preencher_departamentos_pendentes


class ConflitoError(Exception):
    """Regra de negócio impede a operação (resposta 409)."""

    def __init__(self, mensagem, dados=None):
        super().__init__(mensagem)
        self.dados = dados


class ConfirmacaoNecessaria(Exception):
    """A operação tem impacto e precisa de `confirmar: true` (resposta 422)."""

    def __init__(self, mensagem, impacto):
        super().__init__(mensagem)
        self.impacto = impacto


def _impacto(departamento: Departamento) -> dict:
    return {
        'gestores': User.query.filter_by(departamento_id=departamento.id, role='gestor').count(),
        'grupos': Grupo.query.filter_by(departamento_id=departamento.id, ativo=True).count(),
        'demandas': Demanda.ativas().filter(Demanda.departamento_id == departamento.id).count(),
    }


class AdminService:

    @staticmethod
    def listar_departamentos() -> list[dict]:
        return [{**d.to_dict(), 'impacto': _impacto(d)} for d in Departamento.query.order_by(Departamento.nome).all()]

    @staticmethod
    def criar_departamento(dados: dict, admin: User) -> Departamento:
        if Departamento.query.filter(db.func.lower(Departamento.nome) == dados['nome'].lower()).first():
            raise ConflitoError('Já existe um departamento com este nome.')
        departamento = Departamento(nome=dados['nome'], descricao=dados.get('descricao'))
        departamento.lista_categorias = dados.get('categorias') or []
        db.session.add(departamento)
        db.session.commit()
        AuditService.registrar('admin.departamento_create', 'departamento', departamento.id, actor=admin,
                               after=departamento.to_dict())
        preencher_departamentos_pendentes()
        return departamento

    @staticmethod
    def atualizar_departamento(departamento_id: int, dados: dict, admin: User) -> Departamento:
        departamento = db.session.get(Departamento, departamento_id)
        if not departamento:
            raise LookupError('Departamento não encontrado.')

        confirmar = dados.pop('confirmar', False)
        if dados.get('ativo') is False and departamento.ativo and not confirmar:
            impacto = _impacto(departamento)
            raise ConfirmacaoNecessaria(
                f"Inativar o departamento afeta {impacto['gestores']} gestor(es), {impacto['grupos']} grupo(s) "
                f"e {impacto['demandas']} demanda(s). Nada é apagado: vínculos e demandas são preservados, "
                'mas o departamento deixa de receber demandas novas. Envie "confirmar": true para inativar.',
                impacto,
            )
        if 'nome' in dados and dados['nome'].lower() != departamento.nome.lower():
            if Departamento.query.filter(db.func.lower(Departamento.nome) == dados['nome'].lower()).first():
                raise ConflitoError('Já existe um departamento com este nome.')

        antes = departamento.to_dict()
        if 'nome' in dados:
            departamento.nome = dados['nome']
        if 'descricao' in dados:
            departamento.descricao = dados['descricao']
        if 'categorias' in dados:
            departamento.lista_categorias = dados['categorias']
        if 'ativo' in dados:
            departamento.ativo = dados['ativo']
        db.session.commit()

        anterior, novo = diferencas(antes, departamento.to_dict())
        acao = 'admin.departamento_inativar' if anterior.get('ativo') is True and novo.get('ativo') is False else 'admin.departamento_update'
        AuditService.registrar(acao, 'departamento', departamento.id, actor=admin, before=anterior, after=novo)
        preencher_departamentos_pendentes()
        return departamento


class PromocaoService:
    """RS09: promoção de cidadão a gestor de um departamento ativo."""

    @staticmethod
    def promover(usuario_id: int, departamento_id: int, admin: User) -> User:
        usuario = db.session.get(User, usuario_id)
        if not usuario or usuario.anonimizado_em is not None:
            raise LookupError('Usuário não encontrado.')
        departamento = db.session.get(Departamento, departamento_id)
        if not departamento or not departamento.ativo:
            raise ValueError({'departamento_id': ['Informe um departamento existente e ativo.']})
        if usuario.role != 'cidadao':
            raise ConflitoError('Só contas de cidadão podem ser promovidas a gestor.')

        usuario.role = 'gestor'
        usuario.departamento_id = departamento.id
        usuario.grupo_id = None
        db.session.commit()
        # Quem promoveu (ator), quem foi promovido (entidade), departamento e horário (created_at).
        AuditService.registrar(
            'admin.promover_gestor', 'usuario', usuario.id, actor=admin,
            before={'role': 'cidadao', 'departamento_id': None},
            after={'role': 'gestor', 'departamento_id': departamento.id},
        )
        return usuario

    @staticmethod
    def listar_gestores() -> list[dict]:
        """Revisão periódica das promoções: gestores, departamento, grupo e quando foram promovidos."""
        from models.audit_log import AuditLog
        promocoes = {
            r.entity_id: r for r in AuditLog.query.filter_by(action='admin.promover_gestor').order_by(AuditLog.id).all()
        }
        departamentos = {d.id: d for d in Departamento.query.all()}
        gestores = []
        for gestor in User.query.filter_by(role='gestor').order_by(User.id).all():
            promocao = promocoes.get(str(gestor.id))
            departamento = departamentos.get(gestor.departamento_id)
            gestores.append({
                'id': gestor.id,
                'nome': gestor.username,
                'email': gestor.email,
                'departamento': {'id': departamento.id, 'nome': departamento.nome, 'ativo': departamento.ativo} if departamento else None,
                'grupoId': gestor.grupo_id,
                'promovidoEm': promocao.created_at.isoformat() if promocao else None,
                'promovidoPor': promocao.actor_email if promocao else None,
            })
        return gestores
