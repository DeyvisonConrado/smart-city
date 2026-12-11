from flask import Blueprint

from controllers.insights_controller import InsightsController
from middlewares.required_role import required_role
from middlewares.required_token import required_token

insights_bp = Blueprint('insights', __name__, url_prefix='/api/insights')

# Dados abertos da Central 156 (pipeline etl-smart-city, camada prata no Neon): só para o gestor.
insights_bp.route('/recife', methods=['GET'])(required_token(required_role('gestor', 'admin')(InsightsController.recife)))
