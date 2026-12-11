"""Testes de segurança da seção 9.6 do documento de requisitos (RS21).

Cada classe cita o teste da seção 9.6 e o requisito que cobre:

  Teste 1 (RS15) limitação de taxa ......... RateLimitTestCase
  Teste 2 (RS17) escalada de privilégio .... EscaladaDePrivilegioTestCase
  Teste 3 (RS18) tipos de token ............ TiposDeTokenTestCase
  Teste 4 (RS17) tamanho do corpo .......... TamanhoDoCorpoTestCase
  Teste 5 (RS16) cabeçalhos ................ CabecalhosTestCase
  Teste 6 (RS16) CORS ...................... CorsTestCase
  Teste 7 (RS19) falha do banco ............ FalhaDoBancoTestCase
  Teste 8 (RS15) excesso por e-mail ........ RateLimitTestCase (11ª tentativa por hora)
  Teste 9 (RS19) carga ..................... loadtest/k6-demandas.js (fora do unittest)

Rodar com: python -m unittest test_seguranca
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


def tearDownModule():
    shutil.rmtree(_UPLOAD_DIR, ignore_errors=True)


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

    def _auth(self, email='ana@example.com'):
        token = self.client.post('/auth/login', json={'email': email, 'password': SENHA}).get_json()['data']['access_token']
        return {'Authorization': f'Bearer {token}'}

    def _criar_demanda(self, email='ana@example.com', **extra):
        resposta = self.client.post('/api/demandas', json={**DEMANDA, **extra}, headers=self._auth(email))
        self.assertEqual(resposta.status_code, 201, resposta.get_json())
        return resposta.get_json()['data']['demanda']['id']



class EscaladaDePrivilegioTestCase(BaseSegurancaTestCase):
    """Teste 2 (RS17): cidadão não vira gestor por nenhuma rota pública."""

    def test_patch_update_com_role_retorna_400_e_registra(self):
        from models.audit_log import AuditLog
        headers = self._auth()
        for campos in ({'role': 'gestor'}, {'role': 'admin'}, {'email': 'novo@example.com'}, {'id': 1},
                       {'password_hash': 'x'}, {'created_at': '2020-01-01'}):
            resposta = self.client.patch('/auth/update', json=campos, headers=headers)
            self.assertEqual(resposta.status_code, 400, campos)
        self.assertEqual(User.get_user_by_email('ana@example.com').role, 'cidadao')
        self.assertEqual(AuditLog.query.filter_by(action='security.privilege_escalation_attempt').count(), 6)

    def test_cadastro_com_role_gestor_cria_cidadao(self):
        self.client.post('/auth/register', json={'username': 'eva', 'email': 'eva@example.com', 'password': SENHA, 'role': 'gestor'})
        self.assertEqual(User.get_user_by_email('eva@example.com').role, 'cidadao')

    def test_cidadao_nao_acessa_rotas_de_gestor(self):
        headers = self._auth()
        self.assertEqual(self.client.get('/api/demandas/metricas', headers=headers).status_code, 403)
        self.assertEqual(self.client.get('/api/insights/recife', headers=headers).status_code, 403)


class TiposDeTokenTestCase(BaseSegurancaTestCase):
    """Teste 3 (RS18): access e refresh não são intercambiáveis; refresh só vale uma vez."""

    def _tokens(self):
        dados = self.client.post('/auth/login', json={'email': 'ana@example.com', 'password': SENHA}).get_json()['data']
        return dados['access_token'], dados['refresh_token']

    def test_access_em_refresh_retorna_401(self):
        access, _ = self._tokens()
        self.assertEqual(self.client.post('/auth/refresh', json={'refresh_token': access}).status_code, 401)

    def test_refresh_em_rota_protegida_retorna_401(self):
        _, refresh = self._tokens()
        self.assertEqual(self.client.get('/api/demandas', headers={'Authorization': f'Bearer {refresh}'}).status_code, 401)

    def test_refresh_reutilizado_retorna_401(self):
        _, refresh = self._tokens()
        self.assertEqual(self.client.post('/auth/refresh', json={'refresh_token': refresh}).status_code, 200)
        self.assertEqual(self.client.post('/auth/refresh', json={'refresh_token': refresh}).status_code, 401)

    def test_access_revogado_no_logout(self):
        access, _ = self._tokens()
        headers = {'Authorization': f'Bearer {access}'}
        self.assertEqual(self.client.get('/auth/logout', headers=headers).status_code, 200)
        self.assertEqual(self.client.get('/auth/me', headers=headers).status_code, 401)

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



class RateLimitTestCase(BaseSegurancaTestCase):
    """Testes 1 e 8 (RS15): limites por IP, por e-mail e por usuário; 429 com Retry-After."""

    def setUp(self):
        os.environ['RATELIMIT_ENABLED'] = '1'
        os.environ.pop('REDIS_URL', None)  # memória local nos testes
        super().setUp()

    def tearDown(self):
        super().tearDown()
        os.environ['RATELIMIT_ENABLED'] = '0'

    def _login(self, email='ana@example.com', senha='Errada#123', ip='10.0.0.1'):
        return self.client.post('/auth/login', json={'email': email, 'password': senha},
                                environ_overrides={'REMOTE_ADDR': ip})

    def _assert_429(self, resposta):
        self.assertEqual(resposta.status_code, 429)
        dados = resposta.get_json()
        self.assertEqual(dados['status_code'], 429)
        self.assertGreaterEqual(int(resposta.headers['Retry-After']), 1)
        self.assertNotIn('e-mail', dados['message'].lower())

    def test_sexta_tentativa_de_login_por_minuto_recebe_429(self):
        for i in range(5):
            self.assertEqual(self._login(email=f'u{i}@example.com').status_code, 401)
        with self.assertLogs('seguranca', level='WARNING') as logs:
            self._assert_429(self._login(email='u9@example.com'))
        self.assertEqual(logs.records[-1].event, 'security.rate_limited')
        self.assertEqual(logs.records[-1].dados['rota'], '/auth/login')
        # Outro IP não é afetado.
        self.assertEqual(self._login(ip='10.0.0.2').status_code, 401)

    def test_decima_primeira_tentativa_por_hora_por_email_recebe_429(self):
        # IPs diferentes (driblando o limite por IP), mesmo e-mail com variação de maiúsculas.
        for i in range(10):
            email = 'ANA@Example.com' if i % 2 else 'ana@example.com'
            self.assertEqual(self._login(email=email, ip=f'10.1.0.{i}').status_code, 401)
        self._assert_429(self._login(ip='10.1.0.99'))
        # Mensagem igual para e-mail inexistente: não revela se a conta existe.
        for i in range(10):
            self._login(email='ninguem@example.com', ip=f'10.2.0.{i}')
        self.assertEqual(self._login(email='ninguem@example.com', ip='10.2.0.99').get_json()['message'],
                         self._login(ip='10.1.0.98').get_json()['message'])

    def test_cadastro_limitado_a_5_por_hora_por_ip(self):
        for i in range(5):
            self.client.post('/auth/register', json={'username': f'pessoa{i}', 'email': f'p{i}@example.com', 'password': SENHA})
        self._assert_429(self.client.post('/auth/register', json={'username': 'pessoa9', 'email': 'p9@example.com', 'password': SENHA}))

    def test_criacao_de_demanda_limitada_por_usuario(self):
        headers = self._auth()
        for i in range(20):
            resposta = self.client.post('/api/demandas', json={**DEMANDA, 'titulo': f'Demanda número {i}'}, headers=headers,
                                        environ_overrides={'REMOTE_ADDR': f'10.3.0.{i}'})
            self.assertEqual(resposta.status_code, 201)
        self._assert_429(self.client.post('/api/demandas', json={**DEMANDA, 'titulo': 'Demanda número 99'}, headers=headers))
        # Outro usuário, mesmo IP: não é afetado.
        resposta = self.client.post('/api/demandas', json={**DEMANDA, 'titulo': 'Demanda do Bruno'}, headers=self._auth('bruno@example.com'))
        self.assertEqual(resposta.status_code, 201)

    def test_limite_geral_por_ip(self):
        headers = self._auth()
        for _ in range(120):
            self.assertEqual(self.client.get('/api/demandas', headers=headers).status_code, 200)
        self._assert_429(self.client.get('/api/demandas', headers=headers))

    def test_health_nao_e_limitado(self):
        for _ in range(130):
            self.assertEqual(self.client.get('/health').status_code, 200)

    def test_redis_fora_do_ar_nao_derruba_a_api(self):
        os.environ['REDIS_URL'] = 'redis://127.0.0.1:1/0'  # porta sem servidor
        try:
            app = create_app()
            app.config['TESTING'] = True
            with app.app_context():
                db.create_all()
                resposta = app.test_client().get('/health')
        finally:
            os.environ.pop('REDIS_URL', None)
        self.assertEqual(resposta.status_code, 200)


class CabecalhosTestCase(BaseSegurancaTestCase):
    """Teste 5 (RS16): cabeçalhos de segurança e no-store."""

    def test_cabecalhos_de_seguranca_em_resposta_json(self):
        resposta = self.client.get('/health')
        self.assertEqual(resposta.headers['Strict-Transport-Security'], 'max-age=31536000')
        self.assertEqual(resposta.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(resposta.headers['X-Frame-Options'], 'DENY')
        self.assertEqual(resposta.headers['Referrer-Policy'], 'no-referrer')
        self.assertEqual(resposta.headers['Content-Security-Policy'], "default-src 'none'; frame-ancestors 'none'")

    def test_swagger_sem_csp_restrita(self):
        resposta = self.client.get('/swagger.yaml')
        self.assertNotIn('Content-Security-Policy', resposta.headers)
        self.assertEqual(resposta.headers['X-Content-Type-Options'], 'nosniff')
        resposta.close()

    def test_no_store_em_auth_e_respostas_autenticadas(self):
        login = self.client.post('/auth/login', json={'email': 'ana@example.com', 'password': SENHA})
        self.assertEqual(login.headers['Cache-Control'], 'no-store')
        lista = self.client.get('/api/demandas', headers=self._auth())
        self.assertEqual(lista.headers['Cache-Control'], 'no-store')

    def test_foto_com_tipo_pela_extensao_e_nosniff(self):
        demanda_id = self._criar_demanda()
        conteudo = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32
        resposta = self.client.put(f'/api/demandas/{demanda_id}/foto', headers=self._auth(), content_type='multipart/form-data',
                                   data={'foto': (io.BytesIO(conteudo), 'x.jpg', 'text/html')})
        url = resposta.get_json()['data']['demanda']['photoUrl'].replace('http://localhost', '')
        foto = self.client.get(url)
        self.assertEqual(foto.mimetype, 'image/png')
        self.assertEqual(foto.headers['X-Content-Type-Options'], 'nosniff')
        foto.close()


class CorsTestCase(unittest.TestCase):
    """Teste 6 (RS16): origem não autorizada não recebe Access-Control-Allow-Origin."""

    def _app(self, **ambiente):
        antigos = {chave: os.environ.get(chave) for chave in ('CORS_ORIGINS', 'FLASK_DEBUG')}
        try:
            for chave in antigos:
                os.environ.pop(chave, None)
            os.environ.update(ambiente)
            os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
            app = create_app()
        finally:
            for chave, valor in antigos.items():
                if valor is None:
                    os.environ.pop(chave, None)
                else:
                    os.environ[chave] = valor
        return app.test_client()

    def _preflight(self, client, origem):
        return client.options('/auth/login', headers={
            'Origin': origem, 'Access-Control-Request-Method': 'POST',
            'Access-Control-Request-Headers': 'Content-Type',
        })

    def test_origem_autorizada_recebe_allow_origin(self):
        client = self._app(CORS_ORIGINS='https://front.exemplo.app, https://outro.exemplo.app')
        resposta = self._preflight(client, 'https://front.exemplo.app')
        self.assertEqual(resposta.headers.get('Access-Control-Allow-Origin'), 'https://front.exemplo.app')

    def test_origem_nao_autorizada_sem_allow_origin(self):
        client = self._app(CORS_ORIGINS='https://front.exemplo.app')
        resposta = self._preflight(client, 'https://malicioso.exemplo.com')
        self.assertNotIn('Access-Control-Allow-Origin', resposta.headers)
        simples = client.get('/health', headers={'Origin': 'https://malicioso.exemplo.com'})
        self.assertNotIn('Access-Control-Allow-Origin', simples.headers)

    def test_producao_sem_variavel_nao_libera_nenhuma_origem(self):
        client = self._app()
        self.assertNotIn('Access-Control-Allow-Origin', self._preflight(client, 'http://localhost:3000').headers)

    def test_desenvolvimento_libera_localhost(self):
        client = self._app(FLASK_DEBUG='1')
        resposta = self._preflight(client, 'http://localhost:3000')
        self.assertEqual(resposta.headers.get('Access-Control-Allow-Origin'), 'http://localhost:3000')


class FalhaDoBancoTestCase(BaseSegurancaTestCase):
    """Teste 7 (RS19): banco fora do ar = 503 no envelope; volta a 200 sem reiniciar."""

    def _derrubar_banco(self):
        from unittest import mock
        from sqlalchemy.exc import OperationalError
        from sqlalchemy.orm import Session
        erro = OperationalError('SELECT 1', {}, Exception('connection refused'))
        return mock.patch.object(Session, 'execute', side_effect=erro)

    def test_health_ready_retorna_503_e_volta_a_200(self):
        self.assertEqual(self.client.get('/health/ready').status_code, 200)
        with self._derrubar_banco():
            resposta = self.client.get('/health/ready')
            self.assertEqual(resposta.status_code, 503)
            self.assertEqual(resposta.get_json()['status_code'], 503)
            # Liveness continua respondendo (não consulta o banco).
            self.assertEqual(self.client.get('/health').status_code, 200)
        self.assertEqual(self.client.get('/health/ready').status_code, 200)

    def test_rota_de_negocio_retorna_503_sem_detalhe_e_se_recupera(self):
        headers = self._auth()
        with self._derrubar_banco():
            resposta = self.client.get('/api/demandas', headers=headers)
        self.assertEqual(resposta.status_code, 503)
        texto = resposta.get_data(as_text=True)
        self.assertNotIn('connection refused', texto)
        self.assertNotIn('SELECT', texto)
        self.assertEqual(self.client.get('/api/demandas', headers=headers).status_code, 200)


class LimpezaDeTokensTestCase(BaseSegurancaTestCase):
    """RS19: token_used_list não cresce para sempre."""

    def test_apaga_so_registros_com_mais_de_8_dias(self):
        from datetime import datetime, timedelta
        from models.token_list import TokenUsedList
        from utils.cleanup_tokens import limpar_tokens_antigos
        antigo = TokenUsedList('antigo')
        antigo.created_at = datetime.utcnow() - timedelta(days=9)
        recente = TokenUsedList('recente')
        recente.created_at = datetime.utcnow() - timedelta(days=2)
        db.session.add_all([antigo, recente])
        db.session.commit()
        self.assertEqual(limpar_tokens_antigos(), 1)
        self.assertEqual([t.token_id for t in TokenUsedList.query.all()], ['recente'])


class ObservabilidadeTestCase(BaseSegurancaTestCase):
    """RS20: logs JSON sem dados sensíveis, X-Request-ID e Sentry opcional."""

    def test_request_id_gerado_e_devolvido(self):
        resposta = self.client.get('/health')
        self.assertRegex(resposta.headers['X-Request-ID'], r'^[0-9a-f]{32}$')

    def test_request_id_do_proxy_aceito_se_valido(self):
        valido = self.client.get('/health', headers={'X-Request-ID': 'render-abc-12345678'})
        self.assertEqual(valido.headers['X-Request-ID'], 'render-abc-12345678')
        injecao = self.client.get("/health", headers={"X-Request-ID": "x {nivel:ERROR} " + "a" * 80})
        self.assertRegex(injecao.headers['X-Request-ID'], r'^[0-9a-f]{32}$')

    def test_log_de_requisicao_em_json_sem_senha_nem_token(self):
        import json
        import logging
        from utils.observabilidade import FormatadorJSON
        with self.assertLogs('requisicao', level='INFO') as logs:
            resposta = self.client.post('/auth/login', json={'email': 'ana@example.com', 'password': SENHA})
        token = resposta.get_json()['data']['access_token']
        with self.app.test_request_context('/auth/login'):
            linha = FormatadorJSON().format(logs.records[-1])
        dados = json.loads(linha)
        for campo in ('horario', 'nivel', 'metodo', 'rota', 'status', 'duracao_ms', 'ip'):
            self.assertIn(campo, dados)
        self.assertEqual((dados['metodo'], dados['rota'], dados['status']), ('POST', '/auth/login', 200))
        self.assertNotIn(SENHA, linha)
        self.assertNotIn(token, linha)
        self.assertIsInstance(logging.getLogger().handlers[0].formatter, FormatadorJSON)

    def test_formatador_remove_chaves_sensiveis(self):
        import json
        import logging
        from utils.observabilidade import FormatadorJSON
        registro = logging.LogRecord('x', logging.WARNING, __file__, 1, 'teste', None, None)
        registro.event = 'teste'
        registro.dados = {'password': 'segredo', 'token': 'abc', 'usuario_id': 7}
        dados = json.loads(FormatadorJSON().format(registro))
        self.assertEqual(dados['dados'], {'password': '[removido]', 'token': '[removido]', 'usuario_id': 7})

    def test_evento_de_seguranca_tem_campo_event_e_nivel_warning(self):
        with self.assertLogs('seguranca', level='WARNING') as logs:
            self.client.get('/api/demandas', headers={'Authorization': 'Bearer invalido'})
        self.assertEqual(logs.records[-1].levelname, 'WARNING')
        self.assertEqual(logs.records[-1].event, 'security.invalid_token')
        self.assertIsNotNone(logs.records[-1].dados['request_id'])

    def test_sentry_so_inicia_com_dsn(self):
        from unittest import mock
        from utils import observabilidade
        os.environ.pop('SENTRY_DSN', None)
        with mock.patch('sentry_sdk.init') as init:
            self.assertFalse(observabilidade.iniciar_sentry())
            init.assert_not_called()
            os.environ['SENTRY_DSN'] = 'https://chave@exemplo.ingest.sentry.io/1'
            try:
                self.assertTrue(observabilidade.iniciar_sentry())
            finally:
                os.environ.pop('SENTRY_DSN', None)
        self.assertFalse(init.call_args.kwargs['send_default_pii'])

    def test_sentry_remove_authorization_cookie_e_corpo(self):
        from utils.observabilidade import remover_dados_sensiveis_sentry
        evento = {'request': {'headers': {'Authorization': 'Bearer x', 'Cookie': 'a=b', 'Accept': 'json'},
                              'cookies': {'a': 'b'}, 'data': {'password': 'x'}}}
        limpo = remover_dados_sensiveis_sentry(evento, None)
        self.assertEqual(limpo['request'], {'headers': {'Accept': 'json'}})

if __name__ == '__main__':
    unittest.main()
