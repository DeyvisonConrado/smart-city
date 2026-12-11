from flask import Blueprint

from controllers.admin_controller import AdminController
from middlewares.required_role import required_role
from middlewares.required_token import required_token

admin_bp = Blueprint('admin', __name__, url_prefix='/api/admin')


def _somente_admin(view):
    # RS08: token válido + papel admin. Acesso negado gera security.forbidden (required_role).
    return required_token(required_role('admin')(view))


admin_bp.route('/departamentos', methods=['GET'])(_somente_admin(AdminController.listar_departamentos))
admin_bp.route('/departamentos', methods=['POST'])(_somente_admin(AdminController.criar_departamento))
admin_bp.route('/departamentos/<int:departamento_id>', methods=['PATCH'])(_somente_admin(AdminController.atualizar_departamento))
# RS09: promoção de cidadão a gestor de um departamento ativo e revisão das promoções.
admin_bp.route('/usuarios/<int:usuario_id>/promover', methods=['POST'])(_somente_admin(AdminController.promover_gestor))
admin_bp.route('/gestores', methods=['GET'])(_somente_admin(AdminController.listar_gestores))
