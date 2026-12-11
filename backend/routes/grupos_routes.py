from flask import Blueprint

from controllers.grupos_controller import GruposController
from middlewares.required_role import required_role
from middlewares.required_token import required_token

grupos_bp = Blueprint('grupos', __name__, url_prefix='/api/grupos')


def _somente_gestor(view):
    # RS10/RS11: só gestor, e só no próprio departamento (checado no serviço).
    return required_token(required_role('gestor')(view))


grupos_bp.route('', methods=['GET'])(_somente_gestor(GruposController.listar))
grupos_bp.route('', methods=['POST'])(_somente_gestor(GruposController.criar))
grupos_bp.route('/<int:grupo_id>', methods=['PATCH'])(_somente_gestor(GruposController.atualizar))
grupos_bp.route('/<int:grupo_id>', methods=['DELETE'])(_somente_gestor(GruposController.excluir))
# RS11: alocação e desalocação de gestores do mesmo departamento.
grupos_bp.route('/<int:grupo_id>/membros', methods=['POST'])(_somente_gestor(GruposController.alocar))
grupos_bp.route('/<int:grupo_id>/membros/<int:usuario_id>', methods=['DELETE'])(_somente_gestor(GruposController.desalocar))
