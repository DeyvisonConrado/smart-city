import os
import unittest

import apoio_testes  # noqa: F401  (JWT_SECRET e demais variáveis de teste)
from app import create_app
from config.extensions import db
from models.user import User


class PerfisTestCase(unittest.TestCase):
    """Distinção Cidadão x Gestor: o cadastro cria cidadão e ninguém se promove sozinho."""

    def setUp(self):
        os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _registrar_e_logar(self, email='ana@example.com'):
        self.client.post('/auth/register', json={'username': 'ana', 'email': email, 'password': 'Senha@123', 'role': 'gestor'})
        response = self.client.post('/auth/login', json={'email': email, 'password': 'Senha@123'})
        return {'Authorization': f"Bearer {response.get_json()['data']['access_token']}"}

    def test_cadastro_publico_sempre_cria_cidadao(self):
        headers = self._registrar_e_logar()
        me = self.client.get('/auth/me', headers=headers).get_json()['data']
        self.assertEqual(me['role'], 'cidadao')

    def test_cidadao_nao_se_promove_a_gestor(self):
        # RS17: antes 403; agora 400 (campo não permitido) e evento de segurança.
        headers = self._registrar_e_logar()
        with self.assertLogs('seguranca', level='WARNING') as logs:
            response = self.client.patch('/auth/update', json={'role': 'gestor'}, headers=headers)
        self.assertEqual(response.status_code, 400)
        self.assertIn('role', response.get_json()['data']['errors'])
        self.assertEqual(User.get_user_by_email('ana@example.com').role, 'cidadao')
        self.assertEqual(logs.records[0].event, 'security.privilege_escalation_attempt')
        self.assertEqual(logs.records[0].dados['campos'], ['role'])

    def test_update_recusa_campos_nao_editaveis(self):
        headers = self._registrar_e_logar()
        for campo, valor in [('id', 99), ('email', 'x@y.com'), ('password_hash', 'x'), ('created_at', '2020-01-01')]:
            response = self.client.patch('/auth/update', json={'username': 'Ana Maria', campo: valor}, headers=headers)
            self.assertEqual(response.status_code, 400, campo)
        user = User.get_user_by_email('ana@example.com')
        self.assertEqual(user.username, 'ana')
        self.assertNotEqual(user.id, 99)

    def test_update_aceita_username(self):
        headers = self._registrar_e_logar()
        response = self.client.patch('/auth/update', json={'username': 'Ana Maria'}, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.get_user_by_email('ana@example.com').username, 'Ana Maria')

    def test_update_valida_tamanho_da_senha(self):
        headers = self._registrar_e_logar()
        response = self.client.patch('/auth/update', json={'password': '123'}, headers=headers)
        self.assertEqual(response.status_code, 400)

    def test_update_exige_senha_complexa(self):
        headers = self._registrar_e_logar()
        for fraca in ['senhasimples', 'SENHA@123', 'senha@123', 'Senha@abc', 'Senha1234']:
            response = self.client.patch('/auth/update', json={'password': fraca}, headers=headers)
            self.assertEqual(response.status_code, 400, fraca)
        response = self.client.patch('/auth/update', json={'password': 'Nova#Senha9'}, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.post('/auth/login', json={'email': 'ana@example.com', 'password': 'Nova#Senha9'}).status_code, 200)

    def test_user_update_ignora_campos_fora_da_lista(self):
        self._registrar_e_logar()
        user = User.get_user_by_email('ana@example.com')
        user.update({'role': 'gestor', 'email': 'x@y.com', 'username': 'Ana B'})
        user = User.get_user_by_email('ana@example.com')
        self.assertEqual((user.role, user.username), ('cidadao', 'Ana B'))

    def test_cadastro_com_role_gestor_registra_evento(self):
        with self.assertLogs('seguranca', level='WARNING') as logs:
            self.client.post('/auth/register', json={'username': 'eva', 'email': 'eva@example.com', 'password': 'Senha@123', 'role': 'gestor'})
        self.assertEqual(logs.records[0].event, 'security.privilege_escalation_attempt')
        self.assertEqual(User.get_user_by_email('eva@example.com').role, 'cidadao')

    def test_cadastro_exige_senha_complexa(self):
        response = self.client.post('/auth/register', json={'username': 'eva', 'email': 'eva@example.com', 'password': '123456'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('password', response.get_json()['data']['errors'])

    def test_login_aceita_senha_antiga_fora_da_regra_nova(self):
        db.session.add(User(username='velho', email='velho@example.com', password='123456'))
        db.session.commit()
        self.assertEqual(self.client.post('/auth/login', json={'email': 'velho@example.com', 'password': '123456'}).status_code, 200)

    def test_comando_create_gestor(self):
        runner = self.app.test_cli_runner()
        result = runner.invoke(args=['create-gestor', '--email', 'g@prefeitura.gov.br', '--nome', 'Gestora', '--senha', 'Gestora@123'])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(User.get_user_by_email('g@prefeitura.gov.br').role, 'gestor')

        login = self.client.post('/auth/login', json={'email': 'g@prefeitura.gov.br', 'password': 'Gestora@123'}).get_json()
        self.assertEqual(login['data']['user']['role'], 'gestor')

    def test_comando_promove_conta_existente(self):
        self._registrar_e_logar()
        runner = self.app.test_cli_runner()
        result = runner.invoke(args=['create-gestor', '--email', 'ana@example.com'])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(User.get_user_by_email('ana@example.com').role, 'gestor')


if __name__ == '__main__':
    unittest.main()
