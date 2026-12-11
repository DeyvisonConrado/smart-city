import datetime
import logging

from config.extensions import db
from models.demanda import Demanda, normalizar_busca
from models.user import User
from schemas.demandas_schema import (
    CATEGORIA_POR_VALOR_ARMAZENADO,
    CATEGORIAS_VALIDAS,
    REGIOES_VALIDAS,
    STATUS_FINALIZADOS,
    STATUS_POR_VALOR_ARMAZENADO,
    STATUS_VALIDOS,
    TRANSICOES_STATUS,
    DemandaCreateSchema,
    DemandaQuerySchema,
    DemandaUpdateSchema,
    transicao_permitida,
    valores_armazenados,
)
from services.audit_service import AuditService, diferencas
from services.notificacoes_service import notificar_mudanca_status
from services.roteamento_service import departamento_para_categoria
from utils.eventos_seguranca import registrar_evento_seguranca
from utils.uploads import ALLOWED_FORMATS_LABEL, detect_image_extension, delete_image, save_image

logger = logging.getLogger('acesso')

# O status "pendente" existe em dois formatos no banco: o legado ('aberto', gravado na
# criação) e o novo ('PENDING', gravado quando um gestor atualiza o status).
STATUS_PENDENTES = ('aberto', 'PENDING')


def _is_pendente(demanda: Demanda) -> bool:
    return demanda.status in STATUS_PENDENTES


# Tabela 6.2: papéis que gerenciam demandas (não criam nem editam o conteúdo).
PAPEIS_GESTAO = ('gestor', 'admin')
# O que a gestão pode alterar numa demanda (grupo_id: Fase 8, RS11).
CAMPOS_GESTAO = ('status', 'prioridade', 'grupo_id')
CAMPOS_EDITAVEIS = ('titulo', 'descricao', 'categoria', 'localizacao', 'status', 'prioridade', 'regiao', 'grupo_id')


def _gere(user: User, demanda: Demanda) -> bool:
    """RS06: admin gere todas; gestor só as do próprio departamento (sem departamento, nenhuma)."""
    if user.role == 'admin':
        return True
    return user.role == 'gestor' and user.departamento_id is not None and demanda.departamento_id == user.departamento_id


def _escopo(query, user: User):
    """Filtro sempre pelo usuário autenticado (nunca por parâmetro do cliente)."""
    if user.role == 'admin':
        return query
    if user.role == 'gestor':
        if user.departamento_id is None:
            return query.filter(db.false())
        return query.filter(Demanda.departamento_id == user.departamento_id)
    return query.filter(Demanda.usuario_id == user.id)


def _garantir_pode_editar(demanda: Demanda, user: User, acao: str = 'demanda.edit') -> None:
    """Conteúdo (dados ou foto) só pelo dono, e apenas enquanto a demanda está pendente (tabela 6.2)."""
    if demanda.usuario_id != user.id:
        _negar(user, demanda, acao)
    if not _is_pendente(demanda):
        raise PermissionError('Apenas demandas pendentes podem ser editadas.')


def _obter_ativa(demanda_id: int) -> Demanda:
    """Demanda não excluída (RS02); excluída ou inexistente = 404."""
    demanda = Demanda.ativas().filter(Demanda.id == demanda_id).first()
    if not demanda:
        raise LookupError('Demanda não encontrada.')
    return demanda


def _negar(user: User, demanda: Demanda, acao: str, mensagem: str = 'Acesso negado.'):
    """Registra o acesso negado (security.forbidden) e interrompe com PermissionError (403)."""
    registrar_evento_seguranca(
        'security.forbidden', usuario_id=user.id, entity_type='demanda', entity_id=demanda.id, acao=acao,
    )
    raise PermissionError(mensagem)


def _registrar_acesso(evento: str, user: User, demanda: Demanda | None = None, **campos) -> None:
    """RS04/RS05: log INFO de acesso, sem dado pessoal (só ids, papel e nomes de filtros).

    Na auditoria entram só os acessos de gestor/admin a demandas de terceiros (D15).
    """
    dados = {'usuario_id': user.id, 'papel': user.role, **campos}
    if demanda is not None:
        dados['demanda_id'] = demanda.id
    logger.info('Acesso: %s', evento, extra={'event': evento, 'dados': dados})
    if user.role != 'cidadao' and (demanda is None or demanda.usuario_id != user.id):
        AuditService.registrar(evento, 'demanda', demanda.id if demanda else None, after=campos or None, actor=user)


def _get_user_by_email(email: str) -> User:
    """
    Busca o usuário pelo e-mail extraído do payload JWT.
    Lança LookupError se não encontrado (situação anômala — token válido mas user deletado).
    """
    user = User.query.filter_by(email=email).first()
    if not user:
        raise LookupError('Usuário não encontrado.')
    return user


class DemandaService:

    @staticmethod
    def criar_demanda(data: dict, email: str) -> Demanda:
        """
        Valida os dados e persiste uma nova demanda.
        Recebe o e-mail do payload JWT para resolver o usuario_id.
        """
        schema = DemandaCreateSchema()
        erros = schema.validate(data)
        if erros:
            raise ValueError(erros)

        user = _get_user_by_email(email)
        # Tabela 6.2: só o cidadão registra demandas.
        if user.role != 'cidadao':
            registrar_evento_seguranca('security.forbidden', usuario_id=user.id, acao='demanda.create', papel=user.role)
            raise PermissionError('Apenas cidadãos podem registrar demandas.')
        dados = schema.load(data)

        demanda = Demanda(
            titulo=dados['titulo'],
            descricao=dados['descricao'],
            categoria=dados['categoria'],
            localizacao=dados['localizacao'],
            prioridade=dados['prioridade'],
            regiao=dados.get('regiao'),
            status='aberto',
            usuario_id=user.id,
            # RS06: roteamento pela categoria (nulo se nenhum departamento ativo atende).
            departamento_id=departamento_para_categoria(dados['categoria']),
        )

        db.session.add(demanda)
        db.session.commit()
        # RS01: quem criou, quando (created_at do registro) e o id da demanda.
        AuditService.registrar(
            'demanda.create', 'demanda', demanda.id, actor=user,
            after={'categoria': demanda.categoria, 'prioridade': demanda.prioridade, 'status': 'PENDING'},
        )
        return demanda

    @staticmethod
    def listar_demandas(query_params: dict, email: str):
        """
        Gestores veem todas as demandas; cidadãos, apenas as próprias.
        Suporta busca textual (q: título, descrição ou localização, sem diferenciar
        maiúsculas/acentos) e filtros por status, prioridade e categoria, com paginação.
        """
        schema = DemandaQuerySchema()
        erros = schema.validate(query_params)
        if erros:
            raise ValueError(erros)

        user = _get_user_by_email(email)
        params = schema.load(query_params)

        query = Demanda.ativas()

        # Escopo por papel (RS04, RS06): cidadão vê o que criou; gestor, o seu departamento.
        query = _escopo(query, user)
        if params.get('meu_grupo') and user.role in PAPEIS_GESTAO:
            # "Meu Grupo": grupo real do gestor autenticado; sem grupo, nenhuma demanda.
            query = query.filter(Demanda.grupo_id == user.grupo_id) if user.grupo_id else query.filter(db.false())

        # Filtros opcionais
        # status/categoria: o banco guarda valores legados ('aberto', 'infraestrutura'...) e novos;
        # o filtro aceita o valor da API e casa com todos os equivalentes.
        if 'status' in params:
            query = query.filter(Demanda.status.in_(valores_armazenados(STATUS_POR_VALOR_ARMAZENADO, params['status'])))
        if 'prioridade' in params:
            query = query.filter_by(prioridade=params['prioridade'])
        if 'categoria' in params:
            query = query.filter(Demanda.categoria.in_(valores_armazenados(CATEGORIA_POR_VALOR_ARMAZENADO, params['categoria'])))
        if 'regiao' in params:
            query = query.filter_by(regiao=params['regiao'])
        termo = normalizar_busca(params.get('q', '').strip())
        if termo:
            # '%' e '_' digitados pelo usuário são literais, não curingas do LIKE.
            literal = termo.replace('!', '!!').replace('%', '!%').replace('_', '!_')
            query = query.filter(Demanda.texto_busca.like(f'%{literal}%', escape='!'))

        query = query.order_by(Demanda.created_at.desc())

        paginacao = query.paginate(page=params['page'], per_page=params['per_page'], error_out=False)
        filtros = sorted(campo for campo in params if campo not in ('page', 'per_page') and params[campo] is not False)
        _registrar_acesso('demanda.list', user, filtros=filtros, pagina=params['page'], total=paginacao.total)
        return paginacao

    @staticmethod
    def obter_demanda(demanda_id: int, email: str) -> Demanda:
        """
        Retorna uma demanda pelo ID.
        Cidadãos só acessam as próprias; gestores acessam qualquer uma.
        """
        demanda = _obter_ativa(demanda_id)

        user = _get_user_by_email(email)

        if user.role in PAPEIS_GESTAO:
            if not _gere(user, demanda):
                _negar(user, demanda, 'demanda.view')
        elif demanda.usuario_id != user.id:
            _negar(user, demanda, 'demanda.view')

        _registrar_acesso('demanda.view', user, demanda)
        return demanda

    @staticmethod
    def atualizar_demanda(demanda_id: int, data: dict, email: str) -> Demanda:
        """
        Atualiza apenas os campos enviados.
        Regras:
          - Cidadãos só editam as próprias demandas pendentes e não podem alterar status.
          - Gestores só alteram status e prioridade (tabela 6.2), seguindo a máquina de estados.
        """
        demanda = _obter_ativa(demanda_id)

        user = _get_user_by_email(email)

        if user.role in PAPEIS_GESTAO:
            # RS06: gestor só mexe em demanda do próprio departamento.
            if not _gere(user, demanda):
                _negar(user, demanda, 'demanda.edit')
            # Tabela 6.2: gestão só muda status e prioridade, nunca o conteúdo do cidadão.
            conteudo = sorted(c for c in CAMPOS_EDITAVEIS if c in data and c not in CAMPOS_GESTAO)
            if conteudo:
                _negar(user, demanda, 'demanda.edit_conteudo',
                       'Gestores só podem alterar o status e a prioridade da demanda.')
        else:
            _garantir_pode_editar(demanda, user)
            if 'status' in data:
                raise PermissionError('Apenas gestores podem alterar o status de uma demanda.')
            if 'grupo_id' in data:
                raise PermissionError('Apenas gestores podem atribuir a demanda a um grupo.')

        schema = DemandaUpdateSchema()
        erros = schema.validate(data)
        if erros:
            raise ValueError(erros)

        dados = schema.load(data)

        # RS11: grupo existente, ativo e do mesmo departamento da demanda.
        if dados.get('grupo_id') is not None:
            from models.departamento import Grupo
            grupo = db.session.get(Grupo, dados['grupo_id'])
            if not grupo or not grupo.ativo or grupo.departamento_id != demanda.departamento_id:
                raise ValueError({'grupo_id': ['Informe um grupo ativo do departamento da demanda.']})

        # Unicidade do título excluindo o próprio registro
        if 'titulo' in dados:
            conflito = Demanda.query.filter(
                Demanda.titulo == dados['titulo'],
                Demanda.id != demanda_id
            ).first()
            if conflito:
                raise ValueError({'titulo': ['Já existe uma demanda com este título.']})

        status_anterior = STATUS_POR_VALOR_ARMAZENADO.get(demanda.status, 'PENDING')
        status_mudou = 'status' in dados and dados['status'] != status_anterior

        # RS07: só transições previstas na máquina de estados (inválida = 422).
        if 'status' in dados and not transicao_permitida(status_anterior, dados['status']):
            permitidas = ', '.join(TRANSICOES_STATUS.get(status_anterior, ())) or 'nenhuma (status final)'
            raise ValueError({'status': [
                f'Transição de status inválida: {status_anterior} → {dados["status"]}. Permitidas: {permitidas}.'
            ]})

        # RS03: valor anterior (formato da API) dos campos enviados, para a auditoria.
        antes = {campo: getattr(demanda, campo) for campo in dados}
        if 'status' in antes:
            antes['status'] = status_anterior
        if 'categoria' in antes:
            antes['categoria'] = CATEGORIA_POR_VALOR_ARMAZENADO.get(demanda.categoria, 'OTHER')

        for campo in CAMPOS_EDITAVEIS:
            if campo in dados:
                setattr(demanda, campo, dados[campo])

        agora = datetime.datetime.utcnow()
        if status_mudou:
            # Conclusão/recusa marca o fim do atendimento; reabrir a demanda zera a marca.
            demanda.resolvido_em = agora if dados['status'] in STATUS_FINALIZADOS else None

        demanda.updated_at = agora
        db.session.commit()

        anterior, novo = diferencas(antes, dados)
        if anterior or novo:
            AuditService.registrar('demanda.update', 'demanda', demanda.id, before=anterior, after=novo, actor=user)
        if status_mudou:
            AuditService.registrar(
                'demanda.status_change', 'demanda', demanda.id,
                before={'status': status_anterior}, after={'status': dados['status']}, actor=user,
            )
            notificar_mudanca_status(demanda, dados['status'], autor_da_mudanca_id=user.id)
        return demanda

    @staticmethod
    def deletar_demanda(demanda_id: int, email: str) -> None:
        """
        Exclusão lógica (RS02): preenche deleted_at. Registro e foto ficam até `flask purge-deleted`.
        Cidadãos só podem remover as próprias com status pendente.
        """
        demanda = _obter_ativa(demanda_id)
        user = _get_user_by_email(email)

        # Tabela 6.2: só o dono exclui (gestão não exclui demanda de cidadão).
        if demanda.usuario_id != user.id:
            _negar(user, demanda, 'demanda.delete')

        if not _is_pendente(demanda):
            raise PermissionError('Apenas demandas com status "aberto" podem ser removidas.')

        demanda.deleted_at = datetime.datetime.utcnow()
        db.session.commit()
        AuditService.registrar('demanda.delete', 'demanda', demanda.id, actor=user,
                               before={'status': STATUS_POR_VALOR_ARMAZENADO.get(demanda.status, 'PENDING')})

    @staticmethod
    def salvar_foto(demanda_id: int, arquivo, email: str) -> Demanda:
        """
        Anexa (ou substitui) a foto de uma demanda. Mesmas regras de permissão da edição.
        O tipo é validado pelo conteúdo do arquivo, não pela extensão enviada.
        """
        demanda = _obter_ativa(demanda_id)

        user = _get_user_by_email(email)
        _garantir_pode_editar(demanda, user, 'demanda.foto')

        if arquivo is None or not arquivo.filename:
            raise ValueError({'foto': ['Envie uma imagem no campo "foto".']})

        extensao = detect_image_extension(arquivo)
        if extensao is None:
            raise ValueError({'foto': [f'Formato não suportado. Envie uma imagem {ALLOWED_FORMATS_LABEL}.']})

        foto_antiga = demanda.foto
        demanda.foto = save_image(arquivo, extensao)
        demanda.updated_at = datetime.datetime.utcnow()
        db.session.commit()
        delete_image(foto_antiga)
        return demanda

    @staticmethod
    def metricas(user: User) -> dict:
        """
        Indicadores do painel (RS06): do departamento do gestor (admin: da cidade toda).
        Total, distribuição por status/categoria/região e tempo médio de atendimento.
        """
        AuditService.registrar('dashboard.metricas', 'demanda', None, actor=user,
                               after={'departamento_id': user.departamento_id, 'papel': user.role})
        por_status = {status: 0 for status in STATUS_VALIDOS}
        por_categoria = {categoria: 0 for categoria in CATEGORIAS_VALIDAS}
        por_regiao = {regiao: 0 for regiao in REGIOES_VALIDAS}
        por_regiao['NAO_INFORMADA'] = 0

        # Agrupado no banco pelo valor armazenado; legados ('aberto', 'infraestrutura'...)
        # são somados ao valor equivalente da API.
        linhas = (
            _escopo(db.session.query(Demanda.status, Demanda.categoria, Demanda.regiao, db.func.count(Demanda.id)), user)
            .filter(Demanda.deleted_at.is_(None))
            .group_by(Demanda.status, Demanda.categoria, Demanda.regiao)
            .all()
        )
        total = 0
        for status, categoria, regiao, quantidade in linhas:
            total += quantidade
            por_status[STATUS_POR_VALOR_ARMAZENADO.get(status, 'PENDING')] += quantidade
            por_categoria[CATEGORIA_POR_VALOR_ARMAZENADO.get(categoria, 'OTHER')] += quantidade
            por_regiao[regiao if regiao in por_regiao else 'NAO_INFORMADA'] += quantidade

        # Tempo de atendimento = registro -> conclusão/recusa. Demandas finalizadas antes da
        # coluna resolvido_em existir usam a última atualização como aproximação.
        finalizados = [
            armazenado
            for status in STATUS_FINALIZADOS
            for armazenado in valores_armazenados(STATUS_POR_VALOR_ARMAZENADO, status)
        ]
        atendidas = (
            _escopo(db.session.query(Demanda.created_at, db.func.coalesce(Demanda.resolvido_em, Demanda.updated_at)), user)
            .filter(Demanda.status.in_(finalizados), Demanda.deleted_at.is_(None))
            .all()
        )
        duracoes = []
        for inicio, fim in atendidas:
            if isinstance(fim, str):  # SQLite devolve o COALESCE como texto
                fim = datetime.datetime.fromisoformat(fim)
            if inicio is not None and fim is not None and fim >= inicio:
                duracoes.append((fim - inicio).total_seconds() / 3600)
        tempo_medio = round(sum(duracoes) / len(duracoes), 1) if duracoes else None

        return {
            'total': total,
            'por_status': por_status,
            'por_categoria': por_categoria,
            'por_regiao': por_regiao,
            'atendidas': len(duracoes),
            'tempo_medio_atendimento_horas': tempo_medio,
            'taxa_resolucao': round(por_status['RESOLVED'] / total, 3) if total else 0,
        }
