import os

from flask import Blueprint, send_from_directory
from utils.responses import standard_response
from flask import request
from middlewares.required_token import required_token
from config.extensions import limiter

main_bp = Blueprint('main', __name__)

@main_bp.route('/')
@required_token
def index():
    user_info = {
        'email': request.current_user['email'],
    }
    return standard_response(message=f"Boas vindas. Seu email cadastrado é: {user_info['email']}", data={"version": "1.0.0"}, status_code=200)

@main_bp.route('/swagger.yaml')
def swagger_spec():
    # Especificação OpenAPI usada pelo Swagger UI em /docs.
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    return send_from_directory(backend_dir, 'swagger.yaml', mimetype='application/yaml')

@main_bp.route('/health')
@limiter.exempt
def health_check():
    return standard_response(message="Healthy", status_code=200)
