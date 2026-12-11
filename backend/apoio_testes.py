"""Ambiente comum dos testes (importado no topo de cada test_*.py).

A API exige JWT_SECRET e DATABASE_URL (RS18). Os testes definem os valores aqui, no
ambiente do processo de teste, sem nenhum atalho no código de produção.
"""
import os

# Valor fixo e público: serve só para assinar tokens dentro dos testes.
JWT_SECRET_TESTE = 'segredo-de-teste-nao-usar-em-producao-0123456789'

os.environ.setdefault('JWT_SECRET', JWT_SECRET_TESTE)
os.environ.setdefault('DATABASE_URL', 'sqlite:///:memory:')
# bcrypt com custo mínimo: os testes fazem centenas de logins.
os.environ.setdefault('BCRYPT_LOG_ROUNDS', '4')

# Rate limit desligado por padrão nos testes (centenas de logins); test_seguranca liga.
os.environ.setdefault('RATELIMIT_ENABLED', '0')


def gestor_com_departamento(username, email, password):
    """Gestor ligado a um departamento "Geral" que atende todas as categorias.

    Desde a Fase 8 (RS06) o gestor só vê as demandas do próprio departamento; os testes
    antigos, escritos para um gestor que via tudo, usam este helper.
    """
    from config.extensions import db
    from models.departamento import Departamento
    from models.user import User
    from schemas.demandas_schema import CATEGORIAS_VALIDAS

    geral = Departamento.query.filter_by(nome='Geral').first()
    if geral is None:
        geral = Departamento(nome='Geral', descricao='Departamento de teste')
        geral.lista_categorias = CATEGORIAS_VALIDAS
        db.session.add(geral)
        db.session.flush()
    gestor = User(username=username, email=email, password=password, role='gestor')
    gestor.departamento_id = geral.id
    return gestor
