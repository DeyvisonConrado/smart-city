import datetime
import os
import unittest

import jwt

import apoio_testes  # noqa: F401  (JWT_SECRET e demais variáveis de teste)
from app import create_app
from config.config import ConfiguracaoAusente
from config.extensions import db
from models.user import User


class AmbienteTemporario:
    """Remove (valor None) ou define variáveis de ambiente durante o bloco e restaura depois."""

    def __init__(self, **valores):
        self.valores = valores
        self.originais = {}

    def __enter__(self):
        for nome, valor in self.valores.items():
            self.originais[nome] = os.environ.get(nome)
            if valor is None:
                os.environ.pop(nome, None)
            else:
                os.environ[nome] = valor
        return self

    def __exit__(self, *exc):
        for nome, valor in self.originais.items():
            if valor is None:
                os.environ.pop(nome, None)
            else:
                os.environ[nome] = valor


class ConfiguracaoObrigatoriaTestCase(unittest.TestCase):
    """RS18: a API não sobe sem JWT_SECRET ou DATABASE_URL e não usa segredo padrão."""

    def test_nao_inicia_sem_jwt_secret(self):
        with AmbienteTemporario(JWT_SECRET=None):
            with self.assertRaises(ConfiguracaoAusente) as ctx:
                create_app()
        self.assertIn('JWT_SECRET', str(ctx.exception))

    def test_nao_inicia_com_jwt_secret_vazio(self):
        with AmbienteTemporario(JWT_SECRET='   '):
            with self.assertRaises(ConfiguracaoAusente):
                create_app()

    def test_nao_inicia_sem_database_url(self):
        with AmbienteTemporario(DATABASE_URL=None):
            with self.assertRaises(ConfiguracaoAusente) as ctx:
                create_app()
        self.assertIn('DATABASE_URL', str(ctx.exception))

    def test_jwt_secret_e_duracao_vem_do_ambiente(self):
        with AmbienteTemporario(DATABASE_URL='sqlite:///:memory:', ACCESS_TOKEN_MINUTES=None):
            app = create_app()
        self.assertEqual(app.config['JWT_SECRET'], os.environ['JWT_SECRET'])
        self.assertEqual(app.config['ACCESS_TOKEN_MINUTES'], 30)


class TokensRS18TestCase(unittest.TestCase):
    """Teste 3 da seção 9.6 (RS18): tipos de token, chave de assinatura e duração do access."""

    def setUp(self):
        os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        db.session.add(User(username='ana', email='ana@example.com', password='Senha@123'))
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _login(self):
        dados = self.client.post('/auth/login', json={'email': 'ana@example.com', 'password': 'Senha@123'}).get_json()['data']
        return dados['access_token'], dados['refresh_token']

    def test_access_em_refresh_retorna_401(self):
        access, _ = self._login()
        self.assertEqual(self.client.post('/auth/refresh', json={'refresh_token': access}).status_code, 401)

    def test_refresh_em_rota_protegida_retorna_401(self):
        _, refresh = self._login()
        resposta = self.client.get('/api/demandas', headers={'Authorization': f'Bearer {refresh}'})
        self.assertEqual(resposta.status_code, 401)

    def test_access_dura_30_minutos(self):
        access, _ = self._login()
        payload = jwt.decode(access, self.app.config['JWT_SECRET'], algorithms=['HS256'])
        expira = datetime.datetime.fromtimestamp(payload['exp'], datetime.timezone.utc)
        restante = expira - datetime.datetime.now(datetime.timezone.utc)
        self.assertLessEqual(restante, datetime.timedelta(minutes=30))
        self.assertGreater(restante, datetime.timedelta(minutes=29))

    def test_token_assinado_com_outra_chave_e_recusado(self):
        forjado = jwt.encode(
            {'email': 'ana@example.com', 'jti': 'x', 'type': 'access',
             'exp': datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=5)},
            'outra-chave-qualquer-com-tamanho-suficiente', algorithm='HS256',
        )
        self.assertEqual(self.client.get('/auth/me', headers={'Authorization': f'Bearer {forjado}'}).status_code, 401)


if __name__ == '__main__':
    unittest.main()
