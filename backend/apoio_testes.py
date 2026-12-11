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
