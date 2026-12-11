"""Comandos de linha de comando da API (flask --app config.config:create_app <comando>)."""
import click
from marshmallow import ValidationError

from config.extensions import db
from models.user import User
from schemas.user_schema import MENSAGEM_SENHA, validar_senha_forte

# 'admin' (RS08) só é criado por linha de comando, nunca por rota pública.
PAPEIS_VALIDOS = ('cidadao', 'gestor', 'admin')


@click.command('create-gestor')
@click.option('--email', required=True, help='E-mail do gestor público.')
@click.option('--nome', default=None, help='Nome exibido (obrigatório se a conta ainda não existir).')
@click.option('--senha', default=None, help='Senha (obrigatória se a conta ainda não existir).')
def create_gestor(email, nome, senha):
    """Cria uma conta de Gestor Público, ou promove a gestor uma conta já existente.

    O cadastro público (POST /auth/register) sempre cria cidadãos; gestores são
    habilitados por aqui, por quem administra o servidor.
    """
    user = User.get_user_by_email(email)
    if user:
        user.role = 'gestor'
        db.session.commit()
        click.echo(f'Conta {email} promovida a gestor.')
        return

    if not nome or not senha:
        raise click.UsageError('Para criar uma conta nova informe --nome e --senha.')
    try:
        validar_senha_forte(senha)
    except ValidationError:
        raise click.UsageError(MENSAGEM_SENHA)

    db.session.add(User(username=nome, email=email, password=senha, role='gestor'))
    db.session.commit()
    click.echo(f'Gestor {email} criado.')


@click.command('create-admin')
@click.option('--email', required=True, help='E-mail do administrador.')
@click.option('--nome', default=None, help='Nome exibido (obrigatório se a conta ainda não existir).')
@click.option('--senha', default=None, help='Senha (obrigatória se a conta ainda não existir).')
def create_admin(email, nome, senha):
    """Cria uma conta de Administrador (RS08), ou promove a admin uma conta existente.

    O admin gerencia departamentos e promove gestores; não edita demandas de cidadãos.
    """
    user = User.get_user_by_email(email)
    if user:
        user.role = 'admin'
        user.departamento_id = None
        user.grupo_id = None
        db.session.commit()
        click.echo(f'Conta {email} promovida a admin.')
        return

    if not nome or not senha:
        raise click.UsageError('Para criar uma conta nova informe --nome e --senha.')
    try:
        validar_senha_forte(senha)
    except ValidationError:
        raise click.UsageError(MENSAGEM_SENHA)

    db.session.add(User(username=nome, email=email, password=senha, role='admin'))
    db.session.commit()
    click.echo(f'Admin {email} criado.')


@click.command('set-role')
@click.argument('email')
@click.argument('papel', type=click.Choice(PAPEIS_VALIDOS))
def set_role(email, papel):
    """Altera o perfil (cidadao/gestor/admin) de uma conta existente."""
    user = User.get_user_by_email(email)
    if not user:
        raise click.UsageError(f'Nenhuma conta com o e-mail {email}.')
    user.role = papel
    db.session.commit()
    click.echo(f'Conta {email} agora é {papel}.')


@click.command('create-departamento')
@click.option('--nome', required=True, help='Nome do departamento.')
@click.option('--categorias', default='', help='Categorias atendidas, separadas por vírgula (ex.: ROAD_MAINTENANCE,PUBLIC_LIGHTING).')
@click.option('--descricao', default=None)
def create_departamento(nome, categorias, descricao):
    """Transição da Fase 8: cria um departamento sem precisar do token de admin."""
    from models.departamento import Departamento
    from schemas.demandas_schema import CATEGORIAS_VALIDAS
    from services.roteamento_service import preencher_departamentos_pendentes
    lista = [c.strip() for c in categorias.split(',') if c.strip()]
    invalidas = [c for c in lista if c not in CATEGORIAS_VALIDAS]
    if invalidas:
        raise click.UsageError(f"Categorias inválidas: {', '.join(invalidas)}. Válidas: {', '.join(CATEGORIAS_VALIDAS)}")
    if Departamento.query.filter_by(nome=nome).first():
        raise click.UsageError(f'Já existe o departamento {nome}.')
    departamento = Departamento(nome=nome, descricao=descricao)
    departamento.lista_categorias = lista
    db.session.add(departamento)
    db.session.commit()
    roteadas = preencher_departamentos_pendentes()
    click.echo(f'Departamento {nome} criado (id {departamento.id}); {roteadas} demanda(s) roteada(s).')


@click.command('set-departamento')
@click.argument('email')
@click.argument('departamento_id', type=int)
def set_departamento(email, departamento_id):
    """Transição da Fase 8: liga um gestor JÁ EXISTENTE a um departamento ativo."""
    from models.departamento import Departamento
    from services.audit_service import AuditService
    user = User.get_user_by_email(email)
    if not user or user.role != 'gestor':
        raise click.UsageError(f'Nenhum gestor com o e-mail {email}.')
    departamento = db.session.get(Departamento, departamento_id)
    if not departamento or not departamento.ativo:
        raise click.UsageError('Informe um departamento existente e ativo.')
    anterior = user.departamento_id
    user.departamento_id = departamento.id
    user.grupo_id = None
    db.session.commit()
    AuditService.registrar('admin.vincular_gestor', 'usuario', user.id, actor_id=None, actor_email='cli',
                           before={'departamento_id': anterior}, after={'departamento_id': departamento.id})
    click.echo(f'Gestor {email} agora pertence ao departamento {departamento.nome}.')


@click.command('purge-deleted')
@click.option('--days', 'dias', type=click.IntRange(min=1), required=True,
              help='Remove demandas excluídas (soft delete) há mais de N dias, com as fotos.')
def purge_deleted(dias):
    """LGPD: exclusão definitiva de demandas em soft delete acima do prazo de retenção.

    Sem execução automática: quem administra decide quando rodar (docs/lgpd.md).
    """
    from services.lgpd_service import LgpdService
    resultado = LgpdService.purgar_excluidas(dias)
    click.echo(f"{resultado['demandas']} demanda(s) e {resultado['fotos']} foto(s) removida(s) em definitivo.")


def register_commands(app):
    app.cli.add_command(create_gestor)
    app.cli.add_command(create_admin)
    app.cli.add_command(set_role)
    app.cli.add_command(purge_deleted)
    app.cli.add_command(create_departamento)
    app.cli.add_command(set_departamento)
