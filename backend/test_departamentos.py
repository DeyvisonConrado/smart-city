"""Fase 8 (RS06 a RS11): departamentos, admin, escopo do gestor e grupos."""
import json
import os
import unittest

import apoio_testes  # noqa: F401  (JWT_SECRET e demais variáveis de teste)
from app import create_app
from config.extensions import db
from models.audit_log import AuditLog
from models.demanda import Demanda
from models.departamento import Departamento, Grupo
from models.user import User

SENHA = 'Senha@123'


def demanda(titulo, categoria='ROAD_MAINTENANCE'):
    return {
        'titulo': titulo, 'descricao': 'Descrição longa o bastante da demanda.',
        'categoria': categoria, 'localizacao': 'Rua A, 1', 'prioridade': 'media',
    }


class BaseFase8TestCase(unittest.TestCase):
    def setUp(self):
        os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
        os.environ['PUSH_NOTIFICATIONS_DISABLED'] = '1'
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        self.obras = Departamento(nome='Obras', descricao='Vias e calçadas')
        self.obras.lista_categorias = ['ROAD_MAINTENANCE']
        self.luz = Departamento(nome='Iluminação')
        self.luz.lista_categorias = ['PUBLIC_LIGHTING']
        db.session.add_all([self.obras, self.luz])
        db.session.commit()
        db.session.add_all([
            User(username='ana', email='ana@example.com', password=SENHA),
            User(username='bruno', email='bruno@example.com', password=SENHA),
            User(username='admin', email='admin@example.com', password=SENHA, role='admin'),
        ])
        gestor_obras = User(username='go', email='obras@example.com', password=SENHA, role='gestor')
        gestor_obras.departamento_id = self.obras.id
        gestor_obras2 = User(username='go2', email='obras2@example.com', password=SENHA, role='gestor')
        gestor_obras2.departamento_id = self.obras.id
        gestor_luz = User(username='gl', email='luz@example.com', password=SENHA, role='gestor')
        gestor_luz.departamento_id = self.luz.id
        sem_depto = User(username='gs', email='semdepto@example.com', password=SENHA, role='gestor')
        db.session.add_all([gestor_obras, gestor_obras2, gestor_luz, sem_depto])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()
        os.environ.pop('PUSH_NOTIFICATIONS_DISABLED', None)

    def _auth(self, email):
        token = self.client.post('/auth/login', json={'email': email, 'password': SENHA}).get_json()['data']['access_token']
        return {'Authorization': f'Bearer {token}'}

    def _criar(self, titulo, categoria='ROAD_MAINTENANCE', email='ana@example.com'):
        resposta = self.client.post('/api/demandas', json=demanda(titulo, categoria), headers=self._auth(email))
        self.assertEqual(resposta.status_code, 201, resposta.get_json())
        return resposta.get_json()['data']['demanda']

    def _registros(self, action):
        return AuditLog.query.filter_by(action=action).order_by(AuditLog.id).all()


class RoteamentoTestCase(BaseFase8TestCase):
    """RS06: a demanda recebe o departamento pela categoria."""

    def test_criacao_roteia_pela_categoria(self):
        self.assertEqual(self._criar('Buraco na rua central')['departmentId'], self.obras.id)
        self.assertEqual(self._criar('Poste apagado', 'PUBLIC_LIGHTING')['departmentId'], self.luz.id)
        self.assertIsNone(self._criar('Lixo na praça', 'GARBAGE_COLLECTION')['departmentId'])

    def test_departamento_inativo_nao_recebe(self):
        self.obras.ativo = False
        db.session.commit()
        self.assertIsNone(self._criar('Buraco na rua central')['departmentId'])

    def test_migracao_idempotente_de_demandas_antigas(self):
        from services.roteamento_service import preencher_departamentos_pendentes
        antiga = Demanda(titulo='Demanda antiga', descricao='Criada antes dos departamentos.', categoria='infraestrutura',
                         localizacao='Rua B', prioridade='baixa', status='aberto', usuario_id=1)
        db.session.add(antiga)
        db.session.commit()
        self.assertEqual(preencher_departamentos_pendentes(), 1)
        self.assertEqual(db.session.get(Demanda, antiga.id).departamento_id, self.obras.id)  # legado -> ROAD_MAINTENANCE
        self.assertEqual(preencher_departamentos_pendentes(), 0)



class AdminDepartamentosTestCase(BaseFase8TestCase):
    """RS08: só admin gerencia departamentos; entrada validada; inativação lógica com confirmação."""

    def test_cidadao_e_gestor_nao_acessam_rotas_admin(self):
        for email in ('ana@example.com', 'obras@example.com'):
            headers = self._auth(email)
            self.assertEqual(self.client.get('/api/admin/departamentos', headers=headers).status_code, 403)
            self.assertEqual(self.client.post('/api/admin/departamentos', json={'nome': 'Novo'}, headers=headers).status_code, 403)
            self.assertEqual(self.client.patch(f'/api/admin/departamentos/{self.obras.id}', json={'nome': 'X'}, headers=headers).status_code, 403)
        self.assertEqual(self.client.get('/api/admin/departamentos').status_code, 401)
        self.assertGreaterEqual(len(self._registros('security.forbidden')), 6)

    def test_admin_cria_e_lista_departamento(self):
        admin = self._auth('admin@example.com')
        resposta = self.client.post('/api/admin/departamentos', headers=admin,
                                    json={'nome': '  Limpeza   Urbana ', 'descricao': 'Coleta', 'categorias': ['GARBAGE_COLLECTION']})
        self.assertEqual(resposta.status_code, 201, resposta.get_json())
        self.assertEqual(resposta.get_json()['data']['departamento']['nome'], 'Limpeza Urbana')
        nomes = [d['nome'] for d in self.client.get('/api/admin/departamentos', headers=admin).get_json()['data']['departamentos']]
        self.assertIn('Limpeza Urbana', nomes)
        self.assertEqual(self._registros('admin.departamento_create')[-1].actor_email, 'admin@example.com')

    def test_criacao_valida_e_sanitiza(self):
        admin = self._auth('admin@example.com')
        casos = [
            {'nome': 'ab'},
            {'nome': '<script>alert(1)</script>'},
            {'nome': 'Válido', 'categorias': ['NAO_EXISTE']},
            {'nome': 'Válido', 'campo_extra': 1},
            {'nome': 'x' * 81},
        ]
        for corpo in casos:
            self.assertEqual(self.client.post('/api/admin/departamentos', json=corpo, headers=admin).status_code, 400, corpo)
        self.assertEqual(self.client.post('/api/admin/departamentos', json={'nome': 'obras'}, headers=admin).status_code, 409)

    def test_inativacao_sem_confirmacao_falha_e_mostra_impacto(self):
        admin = self._auth('admin@example.com')
        self._criar('Buraco na rua central')
        resposta = self.client.patch(f'/api/admin/departamentos/{self.obras.id}', json={'ativo': False}, headers=admin)
        self.assertEqual(resposta.status_code, 422)
        self.assertEqual(resposta.get_json()['data']['impacto'], {'gestores': 2, 'grupos': 0, 'demandas': 1})
        self.assertTrue(db.session.get(Departamento, self.obras.id).ativo)

    def test_inativacao_confirmada_e_logica(self):
        admin = self._auth('admin@example.com')
        demanda_id = self._criar('Buraco na rua central')['id']
        resposta = self.client.patch(f'/api/admin/departamentos/{self.obras.id}', json={'ativo': False, 'confirmar': True}, headers=admin)
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(db.session.get(Departamento, self.obras.id).ativo)
        self.assertEqual(db.session.get(Demanda, demanda_id).departamento_id, self.obras.id)  # preservado
        self.assertEqual(User.get_user_by_email('obras@example.com').departamento_id, self.obras.id)
        self.assertEqual(self._registros('admin.departamento_inativar')[-1].before, {'ativo': True})

    def test_departamento_inexistente_404(self):
        admin = self._auth('admin@example.com')
        self.assertEqual(self.client.patch('/api/admin/departamentos/999', json={'nome': 'Outro'}, headers=admin).status_code, 404)

    def test_comando_create_admin(self):
        resultado = self.app.test_cli_runner().invoke(args=['create-admin', '--email', 'root@prefeitura.gov.br', '--nome', 'Root', '--senha', 'Admin#2026x'])
        self.assertEqual(resultado.exit_code, 0, resultado.output)
        self.assertEqual(User.get_user_by_email('root@prefeitura.gov.br').role, 'admin')

    def test_admin_nao_cria_demanda(self):
        resposta = self.client.post('/api/demandas', json=demanda('Demanda do admin'), headers=self._auth('admin@example.com'))
        self.assertEqual(resposta.status_code, 403)


if __name__ == '__main__':
    unittest.main()
