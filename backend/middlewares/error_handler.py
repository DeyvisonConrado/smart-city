import logging

from sqlalchemy.exc import OperationalError as SQLAlchemyOperationalError
from utils.responses import standard_response
from werkzeug.exceptions import HTTPException

try:
    from psycopg2 import OperationalError as PsycopgOperationalError
except ImportError:  # pragma: no cover - psycopg2 sempre instalado em produção
    PsycopgOperationalError = SQLAlchemyOperationalError

logger = logging.getLogger(__name__)

class ErrorHandler:
    """
    Classe responsável por centralizar o tratamento de erros da API.
    Utiliza o padrão de handlers para capturar exceções HTTP e retornar
    respostas JSON padronizadas.
    """

    def __init__(self, app=None):
        if app is not None:
            self.init_app(app)

    def init_app(self, app):
        """
        Registra os handlers de erro na instância do Flask.
        """
        app.register_error_handler(400, self.handle_bad_request)
        app.register_error_handler(401, self.handle_unauthorized)
        app.register_error_handler(403, self.handle_forbidden)
        app.register_error_handler(404, self.handle_not_found)
        app.register_error_handler(405, self.handle_method_not_allowed)
        app.register_error_handler(413, self.handle_payload_too_large)
        app.register_error_handler(429, self.handle_too_many_requests)
        # RS19: banco fora do ar responde 503 (não 500), e a API volta sozinha quando ele voltar.
        app.register_error_handler(SQLAlchemyOperationalError, self.handle_database_unavailable)
        app.register_error_handler(PsycopgOperationalError, self.handle_database_unavailable)
        app.register_error_handler(Exception, self.handle_generic_error)

    def handle_bad_request(self, e):
        # Mensagem genérica: a descrição do Werkzeug pode trazer detalhes do parser (RS17).
        return standard_response(
            message="Requisição inválida (Bad Request).",
            data=None,
            status_code=400
        )

    def handle_too_many_requests(self, e):
        """RS15: 429 no envelope padrão, com Retry-After e mensagem que não revela se o e-mail existe."""
        from flask import request
        from config.extensions import limiter
        from utils.eventos_seguranca import registrar_evento_seguranca

        limite = getattr(e, 'limit', None)
        # Só log (sem gravar no banco): um ataque de volume não pode encher a auditoria.
        registrar_evento_seguranca(
            'security.rate_limited', persistir=False,
            usuario_id=getattr(getattr(request, 'current_db_user', None), 'id', None),
            limite=str(limite.limit) if limite is not None else None,
        )
        response, status = standard_response(
            message="Muitas requisições. Aguarde um pouco e tente novamente.",
            data=None,
            status_code=429
        )
        retry_after = None
        janela = limiter.current_limit
        if janela is not None:
            import time
            retry_after = max(1, int(janela.reset_at - time.time()))
        response.headers['Retry-After'] = str(retry_after or 60)
        return response, status

    def handle_database_unavailable(self, e):
        from config.extensions import db
        try:
            db.session.rollback()
        except Exception:
            pass
        logger.warning("Banco de dados indisponível", extra={'event': 'disponibilidade.banco_indisponivel'})
        return standard_response(
            message="Serviço temporariamente indisponível. Tente novamente em instantes.",
            data=None,
            status_code=503
        )

    def handle_payload_too_large(self, e):
        return standard_response(
            message="Requisição muito grande.",
            data=None,
            status_code=413
        )

    def handle_unauthorized(self, e):
        return standard_response(
            message="Não autorizado. Por favor, realize a autenticação.",
            data=None,
            status_code=401
        )

    def handle_forbidden(self, e):
        return standard_response(
            message="Acesso negado. Você não tem permissão para acessar este recurso.",
            data=None,
            status_code=403
        )

    def handle_not_found(self, e):
        return standard_response(
            message="Recurso não encontrado.",
            data={"path": e.description if hasattr(e, 'description') else "unknown"},
            status_code=404
        )

    def handle_method_not_allowed(self, e):
        return standard_response(
            message="Método HTTP não permitido para esta rota.",
            data={"allowed_methods": list(e.valid_methods) if hasattr(e, 'valid_methods') else []},
            status_code=405
        )

    def handle_generic_error(self, e):
        """
        Captura exceções não tratadas (Erro 500).
        """
        # Se for uma exceção HTTP que não mapeamos acima, mantém o status original
        if isinstance(e, HTTPException):
            return standard_response(message=str(e.description), status_code=e.code)
        
        # O detalhe (stack trace) vai só para o log; o cliente recebe mensagem genérica.
        logger.exception("Erro inesperado")

        return standard_response(
            message="Ocorreu um erro interno no servidor.",
            status_code=500
        )
