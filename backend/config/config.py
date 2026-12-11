# Camada de configuração
import logging
import sys
from flask import Flask, abort, request
from werkzeug.middleware.proxy_fix import ProxyFix

from utils.observabilidade import configurar_logging, iniciar_sentry, registrar_observabilidade

# Garante encoding UTF-8 no stdout (resolve acentuação no Windows)
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

# RS20: logs em JSON no stdout (o Render coleta), sem print.
configurar_logging()

from routes.main_routes import main_bp
from routes.auth_routes import auth_bp
from routes.demandas_routes import demandas_bp
from routes.insights_routes import insights_bp
from routes.admin_routes import admin_bp
from routes.grupos_routes import grupos_bp

# middlewares
from middlewares.error_handler import ErrorHandler
from middlewares.security_headers import configurar_cors, registrar_cabecalhos
from .extensions import db, bcrypt, limiter
from utils.schema_migrations import apply_pending_columns, backfill_texto_busca
from dotenv import load_dotenv
import os

load_dotenv()

class ConfiguracaoAusente(RuntimeError):
    """Variável de ambiente obrigatória não definida: a API não sobe sem ela (RS18)."""


def _variavel_obrigatoria(nome: str) -> str:
    valor = (os.getenv(nome) or '').strip()
    if not valor:
        raise ConfiguracaoAusente(
            f'Variável de ambiente obrigatória ausente: {nome}. Veja backend/.env.example.'
        )
    return valor


def create_app():
    # RS20: Sentry só com SENTRY_DSN, sem dados pessoais nem Authorization/Cookie.
    iniciar_sentry()
    app = Flask(__name__, static_folder=os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'static')))
    # permite acentuação:
    app.json.ensure_ascii = False

    # RS18: segredos e conexão vêm só do ambiente, sem valor padrão no código.
    app.config['SQLALCHEMY_DATABASE_URI'] = _variavel_obrigatoria('DATABASE_URL')
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    # RS19: descarta conexões mortas antes de usar e recicla antes do timeout do provedor.
    opcoes_banco = {'pool_pre_ping': True, 'pool_recycle': 280}
    if app.config['SQLALCHEMY_DATABASE_URI'].startswith('postgres'):
        # Consulta presa por mais de 10 s é cancelada no PostgreSQL (o SQLite não aceita a opção).
        opcoes_banco['connect_args'] = {'options': '-c statement_timeout=10000', 'connect_timeout': 5}
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = opcoes_banco

    # Chave de assinatura dos JWT. Trocar o valor invalida todos os tokens emitidos.
    app.config['JWT_SECRET'] = _variavel_obrigatoria('JWT_SECRET')
    if len(app.config['JWT_SECRET']) < 32:
        logging.getLogger(__name__).warning('JWT_SECRET com menos de 32 caracteres: use um valor aleatório longo.')
    # SECRET_KEY do Flask (sessões/cookies) não é usada pela API; só é definida se vier do ambiente.
    if os.getenv('SECRET_KEY'):
        app.config['SECRET_KEY'] = os.getenv('SECRET_KEY')

    # Duração do token de acesso (Unidade 1, seção 3: 30 minutos).
    app.config['ACCESS_TOKEN_MINUTES'] = int(os.getenv('ACCESS_TOKEN_MINUTES', 30))
    # Custo do bcrypt: 12 em produção; os testes usam um valor menor para rodar rápido.
    app.config['BCRYPT_LOG_ROUNDS'] = int(os.getenv('BCRYPT_LOG_ROUNDS', 12))

    # Fotos das demandas: pasta local (fora do git) e limite de 8 MB só no upload da foto.
    default_upload_folder = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'uploads', 'demandas'))
    app.config['UPLOAD_FOLDER'] = os.getenv('UPLOAD_FOLDER') or default_upload_folder
    app.config['MAX_CONTENT_LENGTH'] = int(os.getenv('MAX_UPLOAD_BYTES', 8 * 1024 * 1024))
    # RS17: demais requisições (JSON) aceitam no máximo 64 KB.
    app.config['MAX_JSON_BYTES'] = 64 * 1024

    # RS15: IP real do cliente atrás do proxy do Render (mesmo IP no rate limit e nos logs).
    proxies = int(os.getenv('TRUSTED_PROXY_COUNT', 1))
    if proxies > 0:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxies, x_proto=proxies, x_host=proxies)

    # RS15: Redis compartilha os contadores entre workers. Sem REDIS_URL, ou com o Redis
    # fora do ar, usa memória local e a API continua no ar (in_memory_fallback).
    app.config['RATELIMIT_STORAGE_URI'] = os.getenv('REDIS_URL') or 'memory://'
    app.config['RATELIMIT_IN_MEMORY_FALLBACK_ENABLED'] = True
    app.config['RATELIMIT_SWALLOW_ERRORS'] = True
    app.config['RATELIMIT_HEADERS_ENABLED'] = True
    app.config['RATELIMIT_ENABLED'] = os.getenv('RATELIMIT_ENABLED', '1') != '0'

    # RS20: X-Request-ID e log JSON de cada requisição. Registrado antes do limitador para
    # que até o 429 saia com request_id.
    registrar_observabilidade(app)

    db.init_app(app)
    bcrypt.init_app(app)
    limiter.init_app(app)

    # RS16: CORS só para as origens de CORS_ORIGINS e cabeçalhos de segurança em toda resposta.
    configurar_cors(app)
    registrar_cabecalhos(app)
    ErrorHandler(app)

    # Garante o handler JSON também no processo filho do reloader (FLASK_DEBUG=1).
    configurar_logging()

    @app.before_request
    def limitar_tamanho_do_corpo():
        # RS17: 8 MB só em PUT /api/demandas/<id>/foto; 64 KB no resto. O limite por
        # requisição também vale para corpos sem Content-Length (chunked).
        if request.endpoint == 'demandas.enviar_foto':
            return None
        limite = app.config['MAX_JSON_BYTES']
        request.max_content_length = limite
        if request.content_length is not None and request.content_length > limite:
            abort(413)
        return None

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(demandas_bp)
    app.register_blueprint(insights_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(grupos_bp)

    # Comandos administrativos (ex.: flask --app config.config:create_app create-gestor ...)
    from commands import register_commands
    register_commands(app)

    # Configuração do Swagger UI
    from flask_swagger_ui import get_swaggerui_blueprint
    SWAGGER_URL = '/docs'
    # Servido a partir do swagger.yaml versionado (a pasta static/ não vai para o deploy).
    API_URL = '/swagger.yaml'
    swaggerui_blueprint = get_swaggerui_blueprint(
        SWAGGER_URL,
        API_URL,
        config={'app_name': "SmartCity API"}
    )
    app.register_blueprint(swaggerui_blueprint, url_prefix=SWAGGER_URL)

    # Criar tabelas se não existirem
    import models.audit_log  # noqa: F401  (registra a tabela audit_log no metadata)
    import models.departamento  # noqa: F401  (departamentos e grupos, Fase 8)
    from services.roteamento_service import preencher_departamentos_pendentes
    with app.app_context():
        db.create_all()
        apply_pending_columns(db)
        backfill_texto_busca(db)
        # Fase 8: liga demandas antigas ao departamento da categoria (idempotente).
        preencher_departamentos_pendentes()

    return app
