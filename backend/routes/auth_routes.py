from flask import Blueprint
from controllers.auth_controller import AuthController
from config.extensions import limiter
from middlewares.required_token import required_token
from utils.rate_limit import (
    LIMITE_CADASTRO_IP, LIMITE_EXPORTACAO_USUARIO, LIMITE_LOGIN_EMAIL, LIMITE_LOGIN_IP,
    chave_email_login, chave_usuario,
)

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')

# A rota apenas define o endpoint e o método, delegando a lógica para o Controller
# RS15: cadastro 5/h por IP; login 5/min por IP e 10/h por e-mail normalizado.
auth_bp.route('/register', methods=['POST'])(limiter.limit(LIMITE_CADASTRO_IP)(AuthController.register))
auth_bp.route('/login', methods=['POST'])(
    limiter.limit(LIMITE_LOGIN_IP)(limiter.limit(LIMITE_LOGIN_EMAIL, key_func=chave_email_login)(AuthController.login))
)
auth_bp.route('/refresh', methods=['POST'])(AuthController.refresh)
auth_bp.route('/logout',methods=['GET'])(required_token(AuthController.logout))
auth_bp.route('/me', methods=['GET'])(required_token(AuthController.get_me))
# RS14/LGPD: exclusão (anonimização) da conta e exportação dos dados do titular.
auth_bp.route('/me', methods=['DELETE'])(
    limiter.limit(LIMITE_EXPORTACAO_USUARIO, key_func=chave_usuario)(required_token(AuthController.excluir_conta))
)
auth_bp.route('/me/export', methods=['GET'])(
    limiter.limit(LIMITE_EXPORTACAO_USUARIO, key_func=chave_usuario)(required_token(AuthController.exportar_dados))
)
auth_bp.route('/update', methods=['PATCH'])(required_token(AuthController.update_profile))
# Expo push token do aparelho (notificações de mudança de status das demandas)
auth_bp.route('/push-token', methods=['PUT'])(required_token(AuthController.registrar_push_token))
auth_bp.route('/push-token', methods=['DELETE'])(required_token(AuthController.remover_push_token))
