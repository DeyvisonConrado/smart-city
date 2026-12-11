import datetime
import os
import unittest

import jwt

import apoio_testes  # noqa: F401  (JWT_SECRET e demais variáveis de teste)
from app import create_app
from config.extensions import db
from models.user import User


class TiposDeTokenTestCase(unittest.TestCase):
    """D-02: access e refresh token não são intercambiáveis (HU-02 e E2E-07 da suíte da QA)."""

    def setUp(self):
        os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        db.session.add(User(username='ana', email='ana@example.com', password='123456'))
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _login(self):
        dados = self.client.post('/auth/login', json={'email': 'ana@example.com', 'password': '123456'}).get_json()['data']
        return dados['access_token'], dados['refresh_token']

    def _header(self, token):
        return {'Authorization': f'Bearer {token}'}

    def test_access_token_nao_serve_como_refresh(self):
        access, _ = self._login()
        resposta = self.client.post('/auth/refresh', json={'refresh_token': access}, headers=self._header(access))
        self.assertEqual(resposta.status_code, 401)
        # A tentativa recusada não pode "gastar" o access token legítimo.
        self.assertEqual(self.client.get('/auth/me', headers=self._header(access)).status_code, 200)

    def test_refresh_token_nao_serve_como_credencial_de_acesso(self):
        _, refresh = self._login()
        self.assertEqual(self.client.get('/auth/me', headers=self._header(refresh)).status_code, 401)
        self.assertEqual(self.client.get('/api/demandas', headers=self._header(refresh)).status_code, 401)

    def test_refresh_legitimo_renova_e_preserva_a_identidade(self):
        _, refresh = self._login()
        resposta = self.client.post('/auth/refresh', json={'refresh_token': refresh})
        self.assertEqual(resposta.status_code, 200)
        novo_access = resposta.get_json()['data']['access_token']
        me = self.client.get('/auth/me', headers=self._header(novo_access)).get_json()['data']
        self.assertEqual(me['email'], 'ana@example.com')

    def test_refresh_token_so_pode_ser_usado_uma_vez(self):
        _, refresh = self._login()
        self.assertEqual(self.client.post('/auth/refresh', json={'refresh_token': refresh}).status_code, 200)
        self.assertEqual(self.client.post('/auth/refresh', json={'refresh_token': refresh}).status_code, 401)

    def test_refresh_sem_tipo_emitido_antes_da_correcao_e_recusado(self):
        legado = jwt.encode(
            {'email': 'ana@example.com', 'jti': 'legado-1',
             'exp': datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1)},
            self.app.config['JWT_SECRET'], algorithm='HS256',
        )
        self.assertEqual(self.client.post('/auth/refresh', json={'refresh_token': legado}).status_code, 401)

    def test_sessao_renovada_termina_no_logout_para_leitura_e_escrita(self):
        _, refresh = self._login()
        novo_access = self.client.post('/auth/refresh', json={'refresh_token': refresh}).get_json()['data']['access_token']
        self.assertEqual(self.client.get('/auth/logout', headers=self._header(novo_access)).status_code, 200)

        self.assertEqual(self.client.get('/auth/me', headers=self._header(novo_access)).status_code, 401)
        escrita = self.client.post('/api/demandas', headers=self._header(novo_access), json={
            'titulo': 'Buraco depois do logout', 'descricao': 'Nao deveria ser aceito.',
            'categoria': 'OTHER', 'localizacao': 'Rua X', 'prioridade': 'media',
        })
        self.assertEqual(escrita.status_code, 401)


if __name__ == '__main__':
    unittest.main()
