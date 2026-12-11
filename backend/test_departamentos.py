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



class PromocaoTestCase(BaseFase8TestCase):
    """RS09: admin promove cidadão a gestor de departamento ativo, com auditoria."""

    def _promover(self, usuario_id, departamento_id, email='admin@example.com'):
        return self.client.post(f'/api/admin/usuarios/{usuario_id}/promover', json={'departamento_id': departamento_id},
                                headers=self._auth(email))

    def test_promocao_grava_papel_departamento_e_auditoria(self):
        ana = User.get_user_by_email('ana@example.com')
        resposta = self._promover(ana.id, self.obras.id)
        self.assertEqual(resposta.status_code, 200, resposta.get_json())
        ana = User.get_user_by_email('ana@example.com')
        self.assertEqual((ana.role, ana.departamento_id), ('gestor', self.obras.id))
        registro = self._registros('admin.promover_gestor')[-1]
        self.assertEqual((registro.actor_email, registro.entity_id), ('admin@example.com', str(ana.id)))
        self.assertEqual(registro.after, {'role': 'gestor', 'departamento_id': self.obras.id})

    def test_promocao_para_departamento_inativo_ou_inexistente_falha(self):
        ana = User.get_user_by_email('ana@example.com')
        self.luz.ativo = False
        db.session.commit()
        self.assertEqual(self._promover(ana.id, self.luz.id).status_code, 422)
        self.assertEqual(self._promover(ana.id, 999).status_code, 422)
        self.assertEqual(User.get_user_by_email('ana@example.com').role, 'cidadao')

    def test_so_promove_cidadao(self):
        gestor = User.get_user_by_email('obras@example.com')
        self.assertEqual(self._promover(gestor.id, self.luz.id).status_code, 409)
        self.assertEqual(self._promover(999, self.obras.id).status_code, 404)

    def test_entrada_invalida(self):
        ana = User.get_user_by_email('ana@example.com')
        admin = self._auth('admin@example.com')
        for corpo in ({}, {'departamento_id': 'um'}, {'departamento_id': self.obras.id, 'role': 'admin'}):
            self.assertEqual(self.client.post(f'/api/admin/usuarios/{ana.id}/promover', json=corpo, headers=admin).status_code, 400, corpo)

    def test_gestor_nao_promove(self):
        ana = User.get_user_by_email('ana@example.com')
        self.assertEqual(self._promover(ana.id, self.obras.id, email='obras@example.com').status_code, 403)

    def test_listagem_de_gestores_para_revisao(self):
        ana = User.get_user_by_email('ana@example.com')
        self._promover(ana.id, self.luz.id)
        gestores = self.client.get('/api/admin/gestores', headers=self._auth('admin@example.com')).get_json()['data']['gestores']
        por_email = {g['email']: g for g in gestores}
        self.assertEqual(por_email['ana@example.com']['departamento']['nome'], 'Iluminação')
        self.assertEqual(por_email['ana@example.com']['promovidoPor'], 'admin@example.com')
        self.assertIsNone(por_email['semdepto@example.com']['departamento'])

    def test_patch_auth_update_continua_sem_mudar_papel(self):
        resposta = self.client.patch('/auth/update', json={'role': 'gestor'}, headers=self._auth('ana@example.com'))
        self.assertEqual(resposta.status_code, 400)

    def test_comandos_de_transicao(self):
        runner = self.app.test_cli_runner()
        resultado = runner.invoke(args=['create-departamento', '--nome', 'Saneamento', '--categorias', 'SANITATION'])
        self.assertEqual(resultado.exit_code, 0, resultado.output)
        saneamento = Departamento.query.filter_by(nome='Saneamento').one()
        resultado = runner.invoke(args=['set-departamento', 'semdepto@example.com', str(saneamento.id)])
        self.assertEqual(resultado.exit_code, 0, resultado.output)
        self.assertEqual(User.get_user_by_email('semdepto@example.com').departamento_id, saneamento.id)
        self.assertNotEqual(runner.invoke(args=['create-departamento', '--nome', 'X1', '--categorias', 'INVALIDA']).exit_code, 0)



class EscopoDoGestorTestCase(BaseFase8TestCase):
    """RS06/RS07: gestor do departamento A não lê nem altera demanda do departamento B."""

    def setUp(self):
        super().setUp()
        self.buraco = self._criar('Buraco na rua central')['id']               # Obras
        self.poste = self._criar('Poste apagado', 'PUBLIC_LIGHTING')['id']     # Iluminação
        self.lixo = self._criar('Lixo na praça', 'GARBAGE_COLLECTION')['id']   # sem departamento

    def _ids(self, email, query=''):
        resposta = self.client.get(f'/api/demandas{query}', headers=self._auth(email))
        self.assertEqual(resposta.status_code, 200)
        return sorted(d['id'] for d in resposta.get_json()['data']['demandas'])

    def test_listagem_por_departamento(self):
        self.assertEqual(self._ids('obras@example.com'), [self.buraco])
        self.assertEqual(self._ids('luz@example.com'), [self.poste])
        self.assertEqual(self._ids('semdepto@example.com'), [])
        self.assertEqual(self._ids('admin@example.com'), sorted([self.buraco, self.poste, self.lixo]))

    def test_parametro_do_cliente_nao_amplia_escopo(self):
        self.assertEqual(self._ids('obras@example.com', f'?departamento_id={self.luz.id}'), [self.buraco])

    def test_gestor_de_outro_departamento_nao_le_nem_altera(self):
        luz = self._auth('luz@example.com')
        self.assertEqual(self.client.get(f'/api/demandas/{self.buraco}', headers=luz).status_code, 403)
        resposta = self.client.patch(f'/api/demandas/{self.buraco}', json={'status': 'IN_PROGRESS'}, headers=luz)
        self.assertEqual(resposta.status_code, 403)
        self.assertEqual(db.session.get(Demanda, self.buraco).status, 'aberto')
        acoes = [r.after['acao'] for r in self._registros('security.forbidden')]
        self.assertEqual(acoes[-2:], ['demanda.view', 'demanda.edit'])

    def test_gestor_do_departamento_le_e_altera(self):
        obras = self._auth('obras@example.com')
        self.assertEqual(self.client.get(f'/api/demandas/{self.buraco}', headers=obras).status_code, 200)
        resposta = self.client.patch(f'/api/demandas/{self.buraco}', json={'status': 'IN_PROGRESS'}, headers=obras)
        self.assertEqual(resposta.status_code, 200)

    def test_demanda_sem_departamento_so_para_admin(self):
        self.assertEqual(self.client.get(f'/api/demandas/{self.lixo}', headers=self._auth('obras@example.com')).status_code, 403)
        self.assertEqual(self.client.get(f'/api/demandas/{self.lixo}', headers=self._auth('admin@example.com')).status_code, 200)

    def test_metricas_por_departamento_e_auditadas(self):
        obras = self.client.get('/api/demandas/metricas', headers=self._auth('obras@example.com')).get_json()['data']
        admin = self.client.get('/api/demandas/metricas', headers=self._auth('admin@example.com')).get_json()['data']
        vazio = self.client.get('/api/demandas/metricas', headers=self._auth('semdepto@example.com')).get_json()['data']
        self.assertEqual((obras['total'], admin['total'], vazio['total']), (1, 3, 0))
        registro = self._registros('dashboard.metricas')[0]
        self.assertEqual(registro.after, {'departamento_id': self.obras.id, 'papel': 'gestor'})

    def test_listagem_do_gestor_e_filtros_sao_auditados(self):
        self.client.get('/api/demandas?status=PENDING&meu_grupo=true', headers=self._auth('obras@example.com'))
        registro = self._registros('demanda.list')[-1]
        self.assertEqual(registro.actor_email, 'obras@example.com')
        self.assertEqual(registro.after['filtros'], ['meu_grupo', 'status'])

    def test_meu_grupo_usa_o_grupo_do_gestor_autenticado(self):
        grupo = Grupo(nome='Equipe Norte', departamento_id=self.obras.id)
        outro = Grupo(nome='Equipe Sul', departamento_id=self.obras.id)
        db.session.add_all([grupo, outro])
        db.session.commit()
        segundo = self._criar('Calçada quebrada')['id']
        gestor = User.get_user_by_email('obras@example.com')
        gestor.grupo_id = grupo.id
        db.session.commit()
        obras = self._auth('obras@example.com')
        self.assertEqual(self.client.patch(f'/api/demandas/{self.buraco}', json={'grupo_id': grupo.id}, headers=obras).status_code, 200)
        self.assertEqual(self.client.patch(f'/api/demandas/{segundo}', json={'grupo_id': outro.id}, headers=obras).status_code, 200)

        self.assertEqual(self._ids('obras@example.com', '?meu_grupo=true'), [self.buraco])
        # O id de grupo enviado pelo cliente é ignorado: vale o do usuário.
        self.assertEqual(self._ids('obras@example.com', f'?meu_grupo=true&grupo_id={outro.id}'), [self.buraco])
        # Gestor sem grupo: "Meu Grupo" vazio.
        self.assertEqual(self._ids('obras2@example.com', '?meu_grupo=true'), [])

    def test_atribuir_grupo_de_outro_departamento_falha(self):
        grupo_luz = Grupo(nome='Equipe Luz', departamento_id=self.luz.id)
        inativo = Grupo(nome='Equipe Antiga', departamento_id=self.obras.id, ativo=False)
        db.session.add_all([grupo_luz, inativo])
        db.session.commit()
        obras = self._auth('obras@example.com')
        for grupo_id in (grupo_luz.id, inativo.id, 999):
            resposta = self.client.patch(f'/api/demandas/{self.buraco}', json={'grupo_id': grupo_id}, headers=obras)
            self.assertEqual(resposta.status_code, 422, grupo_id)

    def test_cidadao_nao_atribui_grupo(self):
        grupo = Grupo(nome='Equipe Norte', departamento_id=self.obras.id)
        db.session.add(grupo)
        db.session.commit()
        resposta = self.client.patch(f'/api/demandas/{self.buraco}', json={'grupo_id': grupo.id}, headers=self._auth('ana@example.com'))
        self.assertEqual(resposta.status_code, 403)


class GruposTestCase(BaseFase8TestCase):
    """RS10: gestor gerencia grupos só no próprio departamento; exclusão lógica com 409."""

    def _novo_grupo(self, nome='Equipe Norte', email='obras@example.com'):
        return self.client.post('/api/grupos', json={'nome': nome}, headers=self._auth(email))

    def test_cidadao_e_admin_nao_acessam_grupos(self):
        for email in ('ana@example.com', 'admin@example.com'):
            headers = self._auth(email)
            self.assertEqual(self.client.get('/api/grupos', headers=headers).status_code, 403)
            self.assertEqual(self.client.post('/api/grupos', json={'nome': 'Equipe X'}, headers=headers).status_code, 403)
        self.assertEqual(self.client.get('/api/grupos').status_code, 401)

    def test_cria_no_proprio_departamento_ignorando_o_corpo(self):
        resposta = self.client.post('/api/grupos', json={'nome': 'Equipe Norte', 'departamento_id': self.luz.id},
                                    headers=self._auth('obras@example.com'))
        self.assertEqual(resposta.status_code, 400)  # campo extra é recusado (unknown=RAISE)
        resposta = self._novo_grupo()
        self.assertEqual(resposta.status_code, 201)
        self.assertEqual(resposta.get_json()['data']['grupo']['departamentoId'], self.obras.id)
        self.assertEqual(self._novo_grupo('equipe norte').status_code, 409)
        self.assertEqual(self._registros('grupo.create')[-1].actor_email, 'obras@example.com')

    def test_valida_e_sanitiza_nome(self):
        for nome in ('ab', '<b>Equipe</b>', 'x' * 81, 123):
            self.assertEqual(self._novo_grupo(nome).status_code, 400, nome)

    def test_gestor_sem_departamento_nao_cria(self):
        self.assertEqual(self._novo_grupo(email='semdepto@example.com').status_code, 403)

    def test_lista_so_do_proprio_departamento(self):
        self._novo_grupo('Equipe Obras')
        self._novo_grupo('Equipe Luz', email='luz@example.com')
        nomes = [g['nome'] for g in self.client.get('/api/grupos', headers=self._auth('obras@example.com')).get_json()['data']['grupos']]
        self.assertEqual(nomes, ['Equipe Obras'])

    def test_gestor_de_outro_departamento_nao_altera_nem_exclui(self):
        grupo_id = self._novo_grupo().get_json()['data']['grupo']['id']
        luz = self._auth('luz@example.com')
        self.assertEqual(self.client.patch(f'/api/grupos/{grupo_id}', json={'nome': 'Tomado'}, headers=luz).status_code, 403)
        self.assertEqual(self.client.delete(f'/api/grupos/{grupo_id}', headers=luz).status_code, 403)
        self.assertEqual(db.session.get(Grupo, grupo_id).nome, 'Equipe Norte')
        self.assertEqual(self._registros('security.forbidden')[-1].entity_type, 'grupo')

    def test_renomeia_e_exclui_logicamente(self):
        obras = self._auth('obras@example.com')
        grupo_id = self._novo_grupo().get_json()['data']['grupo']['id']
        self.assertEqual(self.client.patch(f'/api/grupos/{grupo_id}', json={'nome': 'Equipe Leste'}, headers=obras).status_code, 200)
        self.assertEqual(self.client.delete(f'/api/grupos/{grupo_id}', headers=obras).status_code, 200)
        grupo = db.session.get(Grupo, grupo_id)
        self.assertEqual((grupo.nome, grupo.ativo), ('Equipe Leste', False))  # não foi apagado
        self.assertEqual(self._registros('grupo.update')[-1].after, {'nome': 'Equipe Leste'})
        self.assertEqual(len(self._registros('grupo.delete')), 1)

    def test_exclusao_com_vinculos_responde_409_com_contagem(self):
        obras = self._auth('obras@example.com')
        grupo_id = self._novo_grupo().get_json()['data']['grupo']['id']
        demanda_id = self._criar('Buraco na rua central')['id']
        self.client.patch(f'/api/demandas/{demanda_id}', json={'grupo_id': grupo_id}, headers=obras)
        gestor = User.get_user_by_email('obras2@example.com')
        gestor.grupo_id = grupo_id
        db.session.commit()
        resposta = self.client.delete(f'/api/grupos/{grupo_id}', headers=obras)
        self.assertEqual(resposta.status_code, 409)
        self.assertEqual(resposta.get_json()['data'], {'membros': 1, 'demandas': 1})
        self.assertTrue(db.session.get(Grupo, grupo_id).ativo)
        inativar = self.client.patch(f'/api/grupos/{grupo_id}', json={'ativo': False}, headers=obras)
        self.assertEqual(inativar.status_code, 409)

    def test_grupo_inexistente_404(self):
        self.assertEqual(self.client.delete('/api/grupos/999', headers=self._auth('obras@example.com')).status_code, 404)



class AlocacaoTestCase(BaseFase8TestCase):
    """RS11: alocação só de gestores do mesmo departamento, em grupos ativos; tudo auditado."""

    def setUp(self):
        super().setUp()
        self.grupo = Grupo(nome='Equipe Norte', departamento_id=self.obras.id)
        self.grupo_luz = Grupo(nome='Equipe Luz', departamento_id=self.luz.id)
        db.session.add_all([self.grupo, self.grupo_luz])
        db.session.commit()

    def _alocar(self, grupo_id, usuario_id, email='obras@example.com'):
        return self.client.post(f'/api/grupos/{grupo_id}/membros', json={'usuario_id': usuario_id}, headers=self._auth(email))

    def test_aloca_e_desaloca_gestor_do_departamento(self):
        alvo = User.get_user_by_email('obras2@example.com')
        self.assertEqual(self._alocar(self.grupo.id, alvo.id).status_code, 200)
        self.assertEqual(User.get_user_by_email('obras2@example.com').grupo_id, self.grupo.id)
        registro = self._registros('grupo.alocar')[-1]
        self.assertEqual((registro.actor_email, registro.after), ('obras@example.com', {'usuario_id': alvo.id, 'grupo_id': self.grupo.id}))

        resposta = self.client.delete(f'/api/grupos/{self.grupo.id}/membros/{alvo.id}', headers=self._auth('obras@example.com'))
        self.assertEqual(resposta.status_code, 200)
        self.assertIsNone(User.get_user_by_email('obras2@example.com').grupo_id)
        self.assertEqual(len(self._registros('grupo.desalocar')), 1)

    def test_alocacao_fora_do_departamento_falha_e_e_auditada(self):
        cidadao = User.get_user_by_email('ana@example.com')
        gestor_luz = User.get_user_by_email('luz@example.com')
        sem_depto = User.get_user_by_email('semdepto@example.com')
        for alvo in (cidadao, gestor_luz, sem_depto):
            self.assertEqual(self._alocar(self.grupo.id, alvo.id).status_code, 403, alvo.email)
            self.assertIsNone(db.session.get(User, alvo.id).grupo_id)
        registros = [r for r in self._registros('security.forbidden') if r.after.get('acao') == 'grupo.alocar']
        self.assertEqual(len(registros), 3)
        self.assertEqual(registros[0].after['usuario_alvo'], cidadao.id)

    def test_grupo_de_outro_departamento_e_bloqueado(self):
        alvo = User.get_user_by_email('obras2@example.com')
        self.assertEqual(self._alocar(self.grupo_luz.id, alvo.id).status_code, 403)
        resposta = self.client.delete(f'/api/grupos/{self.grupo_luz.id}/membros/{alvo.id}', headers=self._auth('obras@example.com'))
        self.assertEqual(resposta.status_code, 403)

    def test_integridade_referencial(self):
        alvo = User.get_user_by_email('obras2@example.com')
        self.assertEqual(self._alocar(999, alvo.id).status_code, 404)
        self.assertEqual(self._alocar(self.grupo.id, 999).status_code, 404)
        self.grupo.ativo = False
        db.session.commit()
        self.assertEqual(self._alocar(self.grupo.id, alvo.id).status_code, 422)
        resposta = self.client.delete(f'/api/grupos/{self.grupo.id}/membros/{alvo.id}', headers=self._auth('obras@example.com'))
        self.assertEqual(resposta.status_code, 404)  # não estava alocado

    def test_entrada_invalida(self):
        obras = self._auth('obras@example.com')
        for corpo in ({}, {'usuario_id': 'x'}, {'usuario_id': 1, 'grupo_id': 2}):
            resposta = self.client.post(f'/api/grupos/{self.grupo.id}/membros', json=corpo, headers=obras)
            self.assertEqual(resposta.status_code, 400, corpo)

    def test_cidadao_nao_aloca(self):
        alvo = User.get_user_by_email('obras2@example.com')
        self.assertEqual(self._alocar(self.grupo.id, alvo.id, email='ana@example.com').status_code, 403)


if __name__ == '__main__':
    unittest.main()
