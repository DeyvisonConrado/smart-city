"""Testes de segurança da seção 9.6 do documento de requisitos (RS21).

Cada classe cita o requisito que cobre. Rodar com: python -m unittest test_seguranca
"""
import io
import os
import shutil
import tempfile
import unittest

import apoio_testes  # noqa: F401  (JWT_SECRET e demais variáveis de teste)

from app import create_app
from config.extensions import db
from models.user import User

# Pasta própria definida no app.config (não no ambiente, para não interferir em outros testes).
_UPLOAD_DIR = tempfile.mkdtemp(prefix='smartcity-seg-')

SENHA = 'Senha@123'
DEMANDA = {
    'titulo': 'Buraco na avenida',
    'descricao': 'Buraco grande perto do ponto de ônibus.',
    'categoria': 'ROAD_MAINTENANCE',
    'localizacao': 'Av. Central, 100',
    'prioridade': 'media',
}


class BaseSegurancaTestCase(unittest.TestCase):
    def setUp(self):
        os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.app.config['UPLOAD_FOLDER'] = _UPLOAD_DIR
        self.client = self.app.test_client()
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        db.session.add(User(username='ana', email='ana@example.com', password=SENHA))
        db.session.add(User(username='bruno', email='bruno@example.com', password=SENHA))
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()
        for name in os.listdir(_UPLOAD_DIR):
            os.remove(os.path.join(_UPLOAD_DIR, name))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(_UPLOAD_DIR, ignore_errors=True)

    def _auth(self, email='ana@example.com'):
        token = self.client.post('/auth/login', json={'email': email, 'password': SENHA}).get_json()['data']['access_token']
        return {'Authorization': f'Bearer {token}'}

    def _criar_demanda(self, email='ana@example.com', **extra):
        resposta = self.client.post('/api/demandas', json={**DEMANDA, **extra}, headers=self._auth(email))
        self.assertEqual(resposta.status_code, 201, resposta.get_json())
        return resposta.get_json()['data']['demanda']['id']


class TamanhoDoCorpoTestCase(BaseSegurancaTestCase):
    """Teste 4 (RS17): 64 KB para JSON, 8 MB só no upload de foto; excesso vira 413 no envelope."""

    def _foto(self, demanda_id, tamanho):
        conteudo = b'\xff\xd8\xff\xe0' + b'\x00' * (tamanho - 4)
        return self.client.put(
            f'/api/demandas/{demanda_id}/foto',
            data={'foto': (io.BytesIO(conteudo), 'foto.jpg', 'image/jpeg')},
            content_type='multipart/form-data',
            headers=self._auth(),
        )

    def test_json_de_100_kb_retorna_413(self):
        corpo = {**DEMANDA, 'descricao': 'x' * (100 * 1024)}
        resposta = self.client.post('/api/demandas', json=corpo, headers=self._auth())
        self.assertEqual(resposta.status_code, 413)
        dados = resposta.get_json()
        self.assertEqual(dados['status_code'], 413)
        self.assertIn('message', dados)

    def test_json_grande_em_rota_publica_retorna_413(self):
        resposta = self.client.post('/auth/login', json={'email': 'a@b.com', 'password': 'x' * (70 * 1024)})
        self.assertEqual(resposta.status_code, 413)

    def test_foto_de_7_mb_passa(self):
        demanda_id = self._criar_demanda()
        resposta = self._foto(demanda_id, 7 * 1024 * 1024)
        self.assertEqual(resposta.status_code, 200, resposta.get_json())

    def test_foto_de_9_mb_retorna_413(self):
        demanda_id = self._criar_demanda()
        resposta = self._foto(demanda_id, 9 * 1024 * 1024)
        self.assertEqual(resposta.status_code, 413)
        self.assertEqual(resposta.get_json()['status_code'], 413)


class ErrosGenericosTestCase(BaseSegurancaTestCase):
    """RS17: respostas de erro não expõem stack trace, SQL ou caminho de arquivo."""

    def test_json_malformado_tem_mensagem_generica(self):
        resposta = self.client.post('/auth/login', data='{nao e json', content_type='application/json')
        self.assertEqual(resposta.status_code, 400)
        texto = resposta.get_data(as_text=True)
        self.assertNotIn('Traceback', texto)
        self.assertNotIn('decode', texto.lower())

    def test_erro_inesperado_nao_vaza_detalhe(self):
        @self.app.route('/_teste_erro')
        def _quebra():
            raise RuntimeError('SELECT * FROM users WHERE senha = segredo em C:\\app\\x.py')

        with self.assertLogs(level='ERROR'):
            resposta = self.client.get('/_teste_erro')
        self.assertEqual(resposta.status_code, 500)
        texto = resposta.get_data(as_text=True)
        for proibido in ('SELECT', 'Traceback', 'x.py', 'segredo'):
            self.assertNotIn(proibido, texto)


if __name__ == '__main__':
    unittest.main()
