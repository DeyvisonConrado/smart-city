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


if __name__ == '__main__':
    unittest.main()
