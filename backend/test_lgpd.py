"""LGPD (RS14): exclusão/anonimização da conta, exportação e purga."""
import datetime
import io
import json
import os
import shutil
import tempfile
import unittest

import apoio_testes  # noqa: F401  (JWT_SECRET e demais variáveis de teste)
from app import create_app
from config.extensions import db
from models.audit_log import AuditLog
from models.demanda import Demanda
from models.user import User

SENHA = 'Senha@123'
DEMANDA = {
    'titulo': 'Calçada quebrada',
    'descricao': 'Calçada quebrada em frente à escola municipal.',
    'categoria': 'ROAD_MAINTENANCE',
    'localizacao': 'Rua das Flores, 200',
    'prioridade': 'media',
}
_UPLOAD_DIR = tempfile.mkdtemp(prefix='smartcity-lgpd-')


def tearDownModule():
    shutil.rmtree(_UPLOAD_DIR, ignore_errors=True)


class LgpdTestCase(unittest.TestCase):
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
        db.session.add(User(username='gestora', email='gestora@example.com', password=SENHA, role='gestor'))
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()
        for nome in os.listdir(_UPLOAD_DIR):
            os.remove(os.path.join(_UPLOAD_DIR, nome))

    def _tokens(self, email='ana@example.com'):
        dados = self.client.post('/auth/login', json={'email': email, 'password': SENHA}).get_json()['data']
        return {'Authorization': f"Bearer {dados['access_token']}"}, dados['refresh_token']

    def _criar(self, headers, **extra):
        resposta = self.client.post('/api/demandas', json={**DEMANDA, **extra}, headers=headers)
        self.assertEqual(resposta.status_code, 201, resposta.get_json())
        return resposta.get_json()['data']['demanda']['id']

    # --- exclusão da conta ----------------------------------------------------------

    def test_exclusao_exige_senha_e_confirmacao(self):
        headers, _ = self._tokens()
        self.assertEqual(self.client.delete('/auth/me', json={'password': SENHA}, headers=headers).status_code, 400)
        self.assertEqual(self.client.delete('/auth/me', json={'password': 'Errada#1', 'confirmar': True}, headers=headers).status_code, 403)
        self.assertEqual(User.get_user_by_email('ana@example.com').username, 'ana')

    def test_exclusao_anonimiza_e_preserva_demandas(self):
        headers, refresh = self._tokens()
        self.client.put('/auth/push-token', json={'token': 'ExponentPushToken[abc]'}, headers=headers)
        demanda_id = self._criar(headers)
        ana_id = User.get_user_by_email('ana@example.com').id

        resposta = self.client.delete('/auth/me', json={'password': SENHA, 'confirmar': True}, headers=headers)
        self.assertEqual(resposta.status_code, 200)

        conta = db.session.get(User, ana_id)
        self.assertEqual(conta.username, 'Usuário removido')
        self.assertNotIn('ana', conta.email)
        self.assertTrue(conta.email.endswith('@anonimizado.invalid'))
        self.assertIsNone(conta.push_token)
        self.assertIsNotNone(conta.anonimizado_em)
        self.assertFalse(conta.check_password(SENHA))

        # Demanda preservada, ligada à conta anonimizada (prazo de retenção).
        demanda = db.session.get(Demanda, demanda_id)
        self.assertEqual(demanda.usuario_id, ana_id)
        self.assertIsNone(demanda.deleted_at)

        # Tokens deixam de valer: access, refresh e login.
        self.assertEqual(self.client.get('/auth/me', headers=headers).status_code, 401)
        self.assertEqual(self.client.post('/auth/refresh', json={'refresh_token': refresh}).status_code, 401)
        self.assertEqual(self.client.post('/auth/login', json={'email': 'ana@example.com', 'password': SENHA}).status_code, 401)

        registro = AuditLog.query.filter_by(action='auth.account_delete').one()
        self.assertEqual(registro.entity_id, str(ana_id))
        self.assertNotIn('ana@example.com', json.dumps(registro.to_dict()))

    def test_email_pode_ser_reutilizado_depois_da_exclusao(self):
        headers, _ = self._tokens()
        self.client.delete('/auth/me', json={'password': SENHA, 'confirmar': True}, headers=headers)
        resposta = self.client.post('/auth/register', json={'username': 'ana nova', 'email': 'ana@example.com', 'password': SENHA})
        self.assertEqual(resposta.status_code, 201)

    # --- exportação ------------------------------------------------------------------

    def test_exportacao_traz_perfil_e_demandas_sem_hash(self):
        headers, _ = self._tokens()
        self._criar(headers)
        self._criar(self._tokens('bruno@example.com')[0], titulo='Demanda do Bruno')

        resposta = self.client.get('/auth/me/export', headers=headers)
        self.assertEqual(resposta.status_code, 200)
        dados = resposta.get_json()['data']
        self.assertEqual(dados['perfil']['email'], 'ana@example.com')
        self.assertEqual([d['titulo'] for d in dados['demandas']], ['Calçada quebrada'])
        texto = json.dumps(dados)
        self.assertNotIn('password', texto)
        self.assertNotIn('$2b$', texto)  # prefixo de hash bcrypt
        self.assertEqual(resposta.headers['Cache-Control'], 'no-store')
        self.assertEqual(AuditLog.query.filter_by(action='auth.data_export').count(), 1)

    def test_exportacao_exige_autenticacao(self):
        self.assertEqual(self.client.get('/auth/me/export').status_code, 401)

    # --- purga -----------------------------------------------------------------------

    def test_purge_deleted_remove_so_acima_do_prazo_com_foto(self):
        headers, _ = self._tokens()
        antiga = self._criar(headers, titulo='Demanda antiga excluída')
        recente = self._criar(headers, titulo='Demanda recente excluída')
        foto = self.client.put(f'/api/demandas/{antiga}/foto', headers=headers, content_type='multipart/form-data',
                               data={'foto': (io.BytesIO(b'\xff\xd8\xff\xe0' + b'0' * 32), 'f.jpg', 'image/jpeg')})
        self.assertEqual(foto.status_code, 200)
        for demanda_id in (antiga, recente):
            self.client.delete(f'/api/demandas/{demanda_id}', headers=headers)
        db.session.get(Demanda, antiga).deleted_at = datetime.datetime.utcnow() - datetime.timedelta(days=40)
        db.session.commit()

        resultado = self.app.test_cli_runner().invoke(args=['purge-deleted', '--days', '30'])
        self.assertEqual(resultado.exit_code, 0, resultado.output)
        self.assertIn('1 demanda(s) e 1 foto(s)', resultado.output)
        self.assertIsNone(db.session.get(Demanda, antiga))
        self.assertIsNotNone(db.session.get(Demanda, recente))
        self.assertEqual(os.listdir(_UPLOAD_DIR), [])

    def test_purge_exige_dias(self):
        resultado = self.app.test_cli_runner().invoke(args=['purge-deleted'])
        self.assertNotEqual(resultado.exit_code, 0)

    # --- isolamento (evidência do RS14) --------------------------------------------

    def test_cidadao_nao_acessa_dados_de_outro_cidadao(self):
        demanda_bruno = self._criar(self._tokens('bruno@example.com')[0], titulo='Demanda do Bruno')
        ana, _ = self._tokens()
        self.assertEqual(self.client.get(f'/api/demandas/{demanda_bruno}', headers=ana).status_code, 403)
        exportacao = self.client.get('/auth/me/export', headers=ana).get_json()['data']
        self.assertEqual(exportacao['demandas'], [])


if __name__ == '__main__':
    unittest.main()
