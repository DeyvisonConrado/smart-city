"""Rotas /api/admin (RS08, RS09). A rota já exige token e o papel admin (required_role)."""
from flask import request
from marshmallow import ValidationError

from schemas.admin_schema import DepartamentoCreateSchema, DepartamentoUpdateSchema
from services.admin_service import AdminService, ConfirmacaoNecessaria, ConflitoError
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
