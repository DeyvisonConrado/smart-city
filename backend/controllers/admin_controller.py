"""Rotas /api/admin (RS08, RS09). A rota já exige token e o papel admin (required_role)."""
from flask import request
from marshmallow import ValidationError

from schemas.admin_schema import DepartamentoCreateSchema, DepartamentoUpdateSchema, PromoverGestorSchema
from services.admin_service import AdminService, ConfirmacaoNecessaria, ConflitoError, PromocaoService
from utils.responses import standard_response


def _corpo():
    dados = request.get_json(silent=True)
    return dados if isinstance(dados, dict) else None


def _erro_validacao(err: ValidationError):
    return standard_response(data={'errors': err.messages}, message='Erro de validação', status_code=400)


class AdminController:

    @staticmethod
    def listar_departamentos():
        return standard_response(data={'departamentos': AdminService.listar_departamentos()}, status_code=200)

    @staticmethod
    def criar_departamento():
        dados = _corpo()
        if dados is None:
            return standard_response(message='Nenhum dado fornecido', status_code=400)
        try:
            dados = DepartamentoCreateSchema().load(dados)
            departamento = AdminService.criar_departamento(dados, request.current_db_user)
        except ValidationError as err:
            return _erro_validacao(err)
        except ConflitoError as e:
            return standard_response(message=str(e), status_code=409)
        return standard_response(data={'departamento': departamento.to_dict()}, message='Departamento criado.', status_code=201)

    @staticmethod
    def atualizar_departamento(departamento_id: int):
        dados = _corpo()
        if not dados:
            return standard_response(message='Nenhum dado fornecido', status_code=400)
        try:
            dados = DepartamentoUpdateSchema().load(dados)
            departamento = AdminService.atualizar_departamento(departamento_id, dados, request.current_db_user)
        except ValidationError as err:
            return _erro_validacao(err)
        except LookupError as e:
            return standard_response(message=str(e), status_code=404)
        except ConflitoError as e:
            return standard_response(message=str(e), status_code=409)
        except ConfirmacaoNecessaria as e:
            return standard_response(message=str(e), data={'impacto': e.impacto}, status_code=422)
        return standard_response(data={'departamento': departamento.to_dict()}, message='Departamento atualizado.', status_code=200)

    @staticmethod
    def promover_gestor(usuario_id: int):
        dados = _corpo()
        if dados is None:
            return standard_response(message='Nenhum dado fornecido', status_code=400)
        try:
            dados = PromoverGestorSchema().load(dados)
            usuario = PromocaoService.promover(usuario_id, dados['departamento_id'], request.current_db_user)
        except ValidationError as err:
            return _erro_validacao(err)
        except LookupError as e:
            return standard_response(message=str(e), status_code=404)
        except ConflitoError as e:
            return standard_response(message=str(e), status_code=409)
        except ValueError as e:
            return standard_response(message='Dados inválidos.', data={'errors': e.args[0]}, status_code=422)
        from schemas.user_schema import UserResponseSchema
        return standard_response(data={'usuario': UserResponseSchema().dump(usuario)}, message='Usuário promovido a gestor.', status_code=200)

    @staticmethod
    def listar_gestores():
        return standard_response(data={'gestores': PromocaoService.listar_gestores()}, status_code=200)
