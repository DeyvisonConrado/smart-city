"""Trilha de auditoria (RS01, RS02, RS03, RS05, RS07, RS12, RS17)."""
import json
import os
import unittest

import apoio_testes  # noqa: F401  (JWT_SECRET e demais variáveis de teste)
from app import create_app
from config.extensions import db
from models.audit_log import AuditLog
from models.user import User

SENHA = 'Senha@123'
DEMANDA = {
    'titulo': 'Poste apagado na praça',
    'descricao': 'O poste da esquina está apagado há uma semana.',
    'categoria': 'PUBLIC_LIGHTING',
    'localizacao': 'Praça Central, 10',
    'prioridade': 'media',
}


class BaseAuditoriaTestCase(unittest.TestCase):
    def setUp(self):
        os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
        os.environ['PUSH_NOTIFICATIONS_DISABLED'] = '1'
        self.app = create_app()
        self.app.config['TESTING'] = True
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
        os.environ.pop('PUSH_NOTIFICATIONS_DISABLED', None)

    def _auth(self, email='ana@example.com'):
        token = self.client.post('/auth/login', json={'email': email, 'password': SENHA}).get_json()['data']['access_token']
        return {'Authorization': f'Bearer {token}'}

    def _criar(self, email='ana@example.com', **extra):
        resposta = self.client.post('/api/demandas', json={**DEMANDA, **extra}, headers=self._auth(email))
        self.assertEqual(resposta.status_code, 201, resposta.get_json())
        return resposta.get_json()['data']['demanda']['id']

    def _registros(self, action):
        return AuditLog.query.filter_by(action=action).order_by(AuditLog.id).all()


class AuditoriaCriacaoTestCase(BaseAuditoriaTestCase):
    """RS01: criação registra usuário, data/hora e id."""

    def test_criacao_e_auditada(self):
        demanda_id = self._criar()
        registro = self._registros('demanda.create')[-1]
        ana = User.get_user_by_email('ana@example.com')
        self.assertEqual((registro.actor_id, registro.actor_email), (ana.id, 'ana@example.com'))
        self.assertEqual(registro.entity_id, str(demanda_id))
        self.assertIsNotNone(registro.created_at)
        self.assertEqual(registro.after['categoria'], 'PUBLIC_LIGHTING')


class AuditoriaEdicaoTestCase(BaseAuditoriaTestCase):
    """RS03: edição grava só os campos alterados, com valor anterior e novo."""

    def test_edicao_grava_antes_e_depois_so_dos_campos_alterados(self):
        demanda_id = self._criar()
        self.client.patch(f'/api/demandas/{demanda_id}',
                          json={'localizacao': 'Praça Nova, 20', 'prioridade': 'media'},
                          headers=self._auth())
        registro = self._registros('demanda.update')[-1]
        self.assertEqual(registro.before, {'localizacao': 'Praça Central, 10'})
        self.assertEqual(registro.after, {'localizacao': 'Praça Nova, 20'})
        self.assertEqual(registro.actor_email, 'ana@example.com')
        self.assertEqual(registro.entity_type, 'demanda')
        self.assertEqual(registro.entity_id, str(demanda_id))
        self.assertEqual(registro.outcome, 'success')
        self.assertIsNotNone(registro.created_at)

    def test_mudanca_de_status_e_auditada(self):
        demanda_id = self._criar()
        self.client.patch(f'/api/demandas/{demanda_id}', json={'status': 'IN_PROGRESS'}, headers=self._auth('gestora@example.com'))
        registro = self._registros('demanda.status_change')[-1]
        self.assertEqual(registro.before, {'status': 'PENDING'})
        self.assertEqual(registro.after, {'status': 'IN_PROGRESS'})
        self.assertEqual(registro.actor_email, 'gestora@example.com')


class SoftDeleteTestCase(BaseAuditoriaTestCase):
    """RS02: exclusão lógica some das consultas, é auditada e a tentativa alheia é registrada."""

    def test_exclusao_logica_some_de_listagem_detalhe_e_metricas(self):
        demanda_id = self._criar()
        self._criar(titulo='Outra demanda qualquer')
        self.assertEqual(self.client.delete(f'/api/demandas/{demanda_id}', headers=self._auth()).status_code, 200)

        from models.demanda import Demanda
        self.assertIsNotNone(db.session.get(Demanda, demanda_id).deleted_at)  # registro preservado

        ana = self._auth()
        lista = self.client.get('/api/demandas', headers=ana).get_json()['data']
        self.assertEqual([d['id'] for d in lista['demandas']], [demanda_id + 1])
        self.assertEqual(self.client.get(f'/api/demandas/{demanda_id}', headers=ana).status_code, 404)
        self.assertEqual(self.client.patch(f'/api/demandas/{demanda_id}', json={'localizacao': 'Rua Y, 1'}, headers=ana).status_code, 404)
        self.assertEqual(self.client.delete(f'/api/demandas/{demanda_id}', headers=ana).status_code, 404)
        metricas = self.client.get('/api/demandas/metricas', headers=self._auth('gestora@example.com')).get_json()['data']
        self.assertEqual(metricas['total'], 1)

        registro = self._registros('demanda.delete')[-1]
        self.assertEqual((registro.entity_id, registro.actor_email), (str(demanda_id), 'ana@example.com'))

    def test_exclusao_de_demanda_alheia_bloqueada_e_registrada(self):
        demanda_id = self._criar()
        resposta = self.client.delete(f'/api/demandas/{demanda_id}', headers=self._auth('bruno@example.com'))
        self.assertEqual(resposta.status_code, 403)
        registro = self._registros('security.forbidden')[-1]
        self.assertEqual(registro.outcome, 'denied')
        self.assertEqual(registro.actor_email, 'bruno@example.com')
        self.assertEqual(registro.entity_id, str(demanda_id))
        self.assertEqual(registro.after['acao'], 'demanda.delete')


class LogDeAcessoTestCase(BaseAuditoriaTestCase):
    """RS04/RS05: acesso à listagem e ao detalhe gera log INFO sem dado pessoal."""

    def test_listagem_gera_log_sem_dado_pessoal(self):
        self._criar()
        headers = self._auth()
        with self.assertLogs('acesso', level='INFO') as logs:
            self.client.get('/api/demandas?q=poste&status=PENDING', headers=headers)
        registro = logs.records[-1]
        self.assertEqual(registro.event, 'demanda.list')
        self.assertEqual(registro.dados['filtros'], ['q', 'status'])
        texto = str(registro.dados)
        for pessoal in ('ana@example.com', 'poste', 'Praça Central'):
            self.assertNotIn(pessoal, texto)

    def test_detalhe_alheio_negado_e_registrado(self):
        demanda_id = self._criar()
        resposta = self.client.get(f'/api/demandas/{demanda_id}', headers=self._auth('bruno@example.com'))
        self.assertEqual(resposta.status_code, 403)
        registro = self._registros('security.forbidden')[-1]
        self.assertEqual((registro.after['acao'], registro.actor_email), ('demanda.view', 'bruno@example.com'))

    def test_acesso_do_gestor_a_demanda_de_terceiro_e_auditado(self):
        demanda_id = self._criar()
        self.client.get(f'/api/demandas/{demanda_id}', headers=self._auth('gestora@example.com'))
        registro = self._registros('demanda.view')[-1]
        self.assertEqual((registro.actor_email, registro.entity_id), ('gestora@example.com', str(demanda_id)))

    def test_acesso_do_dono_nao_enche_a_auditoria(self):
        demanda_id = self._criar()
        self.client.get(f'/api/demandas/{demanda_id}', headers=self._auth())
        self.assertEqual(self._registros('demanda.view'), [])


class EventosDeTokenTestCase(BaseAuditoriaTestCase):
    """RS12: 401/403 por token ausente, inválido ou perfil insuficiente geram evento de segurança."""

    def test_token_invalido_gera_evento_persistido(self):
        with self.assertLogs('seguranca', level='WARNING') as logs:
            resposta = self.client.get('/api/demandas', headers={'Authorization': 'Bearer nao.e.jwt'})
        self.assertEqual(resposta.status_code, 401)
        self.assertEqual(logs.records[-1].event, 'security.invalid_token')
        self.assertEqual(self._registros('security.invalid_token')[-1].after['motivo'], 'invalido')

    def test_sem_token_so_vai_para_o_log(self):
        with self.assertLogs('seguranca', level='WARNING') as logs:
            self.assertEqual(self.client.get('/api/demandas').status_code, 401)
        self.assertEqual(logs.records[-1].dados['motivo'], 'ausente')
        self.assertEqual(self._registros('security.invalid_token'), [])

    def test_refresh_como_access_gera_evento(self):
        refresh = self.client.post('/auth/login', json={'email': 'ana@example.com', 'password': SENHA}).get_json()['data']['refresh_token']
        self.client.get('/auth/me', headers={'Authorization': f'Bearer {refresh}'})
        self.assertEqual(self._registros('security.invalid_token')[-1].after['motivo'], 'refresh_como_access')

    def test_cidadao_nas_metricas_gera_forbidden(self):
        resposta = self.client.get('/api/demandas/metricas', headers=self._auth())
        self.assertEqual(resposta.status_code, 403)
        registro = self._registros('security.forbidden')[-1]
        self.assertEqual((registro.actor_email, registro.after['acao']), ('ana@example.com', 'perfil_insuficiente'))


class MaquinaDeEstadosTestCase(BaseAuditoriaTestCase):
    """RS07: só transições válidas; inválida = 422 com mensagem clara."""

    def _status(self, demanda_id, status):
        return self.client.patch(f'/api/demandas/{demanda_id}', json={'status': status},
                                 headers=self._auth('gestora@example.com'))

    def test_tabela_de_transicoes(self):
        from schemas.demandas_schema import transicao_permitida
        casos = {
            ('PENDING', 'IN_PROGRESS'): True, ('PENDING', 'REJECTED'): True, ('PENDING', 'RESOLVED'): False,
            ('IN_PROGRESS', 'RESOLVED'): True, ('IN_PROGRESS', 'REJECTED'): True, ('IN_PROGRESS', 'PENDING'): True,
            ('RESOLVED', 'PENDING'): False, ('RESOLVED', 'IN_PROGRESS'): False, ('REJECTED', 'PENDING'): False,
            ('RESOLVED', 'RESOLVED'): True,
        }
        for (de, para), esperado in casos.items():
            self.assertEqual(transicao_permitida(de, para), esperado, f'{de} -> {para}')

    def test_transicao_invalida_retorna_422(self):
        demanda_id = self._criar()
        resposta = self._status(demanda_id, 'RESOLVED')
        self.assertEqual(resposta.status_code, 422)
        self.assertIn('PENDING → RESOLVED', resposta.get_json()['data']['errors']['status'][0])

    def test_valor_legado_do_banco_segue_a_mesma_regra(self):
        from models.demanda import Demanda
        demanda_id = self._criar()
        db.session.get(Demanda, demanda_id).status = 'concluido'  # legado de RESOLVED
        db.session.commit()
        self.assertEqual(self._status(demanda_id, 'PENDING').status_code, 422)
        db.session.get(Demanda, demanda_id).status = 'em_andamento'  # legado de IN_PROGRESS
        db.session.commit()
        self.assertEqual(self._status(demanda_id, 'RESOLVED').status_code, 200)


class RBACTabela62TestCase(BaseAuditoriaTestCase):
    """Tabela 6.2: gestor só status/prioridade; só cidadão cria; dono edita/exclui enquanto pendente."""

    def test_gestor_altera_status_e_prioridade(self):
        demanda_id = self._criar()
        resposta = self.client.patch(f'/api/demandas/{demanda_id}', json={'status': 'IN_PROGRESS', 'prioridade': 'alta'},
                                     headers=self._auth('gestora@example.com'))
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.get_json()['data']['demanda']['priority'], 'alta')

    def test_gestor_nao_altera_conteudo(self):
        demanda_id = self._criar()
        for campo, valor in [('titulo', 'Título trocado pelo gestor'), ('descricao', 'Descrição trocada pelo gestor'),
                             ('categoria', 'OTHER'), ('localizacao', 'Outro lugar'), ('regiao', 'SUL')]:
            resposta = self.client.patch(f'/api/demandas/{demanda_id}', json={campo: valor},
                                         headers=self._auth('gestora@example.com'))
            self.assertEqual(resposta.status_code, 403, campo)
        self.assertEqual(self._registros('security.forbidden')[-1].after['acao'], 'demanda.edit_conteudo')

    def test_gestor_nao_cria_nem_exclui(self):
        resposta = self.client.post('/api/demandas', json=DEMANDA, headers=self._auth('gestora@example.com'))
        self.assertEqual(resposta.status_code, 403)
        demanda_id = self._criar()
        self.assertEqual(self.client.delete(f'/api/demandas/{demanda_id}', headers=self._auth('gestora@example.com')).status_code, 403)

    def test_cidadao_nao_altera_status(self):
        demanda_id = self._criar()
        resposta = self.client.patch(f'/api/demandas/{demanda_id}', json={'status': 'IN_PROGRESS'}, headers=self._auth())
        self.assertEqual(resposta.status_code, 403)

    def test_cidadao_a_nao_mexe_na_demanda_do_cidadao_b(self):
        # Cenário do risco R01 / evidência do RS14: isolamento entre cidadãos.
        import io
        demanda_id = self._criar('bruno@example.com')
        ana = self._auth()
        self.assertEqual(self.client.get(f'/api/demandas/{demanda_id}', headers=ana).status_code, 403)
        self.assertEqual(self.client.patch(f'/api/demandas/{demanda_id}', json={'localizacao': 'Rua da Ana'}, headers=ana).status_code, 403)
        self.assertEqual(self.client.delete(f'/api/demandas/{demanda_id}', headers=ana).status_code, 403)
        foto = self.client.put(f'/api/demandas/{demanda_id}/foto', headers=ana, content_type='multipart/form-data',
                               data={'foto': (io.BytesIO(b'\xff\xd8\xff\xe0' + b'0' * 32), 'f.jpg', 'image/jpeg')})
        self.assertEqual(foto.status_code, 403)
        lista = self.client.get('/api/demandas', headers=ana).get_json()['data']
        self.assertEqual(lista['demandas'], [])
        self.assertEqual(len(self._registros('security.forbidden')), 4)


class LoginComFalhaTestCase(BaseAuditoriaTestCase):
    """auth.login_failed: registrado sem a senha e sem revelar nada na resposta."""

    def test_login_com_falha_e_auditado_sem_senha(self):
        resposta = self.client.post('/auth/login', json={'email': 'ana@example.com', 'password': 'Errada#123'})
        self.assertEqual(resposta.status_code, 401)
        registro = self._registros('auth.login_failed')[-1]
        self.assertEqual(registro.actor_id, User.get_user_by_email('ana@example.com').id)
        self.assertNotIn('Errada#123', json.dumps(registro.to_dict()))

    def test_mesma_mensagem_para_conta_inexistente(self):
        inexistente = self.client.post('/auth/login', json={'email': 'ninguem@example.com', 'password': 'Errada#123'})
        existente = self.client.post('/auth/login', json={'email': 'ana@example.com', 'password': 'Errada#123'})
        self.assertEqual(inexistente.get_json()['message'], existente.get_json()['message'])
        self.assertIsNone(self._registros('auth.login_failed')[0].actor_id)


class AuditoriaSegurancaTestCase(BaseAuditoriaTestCase):
    """RS17: tentativa de escalada vira registro `denied`, sem valores sensíveis."""

    def test_escalada_de_privilegio_gravada_sem_valores(self):
        headers = self._auth()
        self.client.patch('/auth/update', json={'role': 'gestor', 'password_hash': 'abc'}, headers=headers)
        registro = self._registros('security.privilege_escalation_attempt')[-1]
        self.assertEqual(registro.outcome, 'denied')
        self.assertEqual(registro.actor_email, 'ana@example.com')
        self.assertEqual(registro.after['campos'], ['password_hash', 'role'])
        self.assertNotIn('abc', json.dumps(registro.to_dict()))

    def test_auditoria_nunca_guarda_senha(self):
        headers = self._auth()
        self.client.patch('/auth/update', json={'password': 'Outra#Senha1'}, headers=headers)
        tudo = json.dumps([r.to_dict() for r in AuditLog.query.all()])
        self.assertNotIn('Outra#Senha1', tudo)
        self.assertNotIn(SENHA, tudo)


if __name__ == '__main__':
    unittest.main()
