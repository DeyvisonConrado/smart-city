"""Rotas /api/grupos (RS10, RS11). A rota já exige token e o papel gestor (required_role)."""
from flask import request
from marshmallow import ValidationError

from schemas.admin_schema import GrupoCreateSchema, GrupoUpdateSchema, MembroSchema
from services.admin_service import ConflitoError
from services.grupos_service import AlocacaoService, GruposService
from utils.responses import standard_response


def _corpo():
    dados = request.get_json(silent=True)
    return dados if isinstance(dados, dict) else None


def _tratar(funcao):
    """Converte as exceções do serviço nas respostas padrão."""
    try:
        return funcao()
    except ValidationError as err:
        return standard_response(data={'errors': err.messages}, message='Erro de validação', status_code=400)
    except LookupError as e:
        return standard_response(message=str(e), status_code=404)
    except PermissionError as e:
        return standard_response(message=str(e), status_code=403)
    except ConflitoError as e:
        return standard_response(message=str(e), data=e.dados, status_code=409)
    except ValueError as e:
        return standard_response(message='Dados inválidos.', data={'errors': e.args[0]}, status_code=422)


class GruposController:

    @staticmethod
    def listar():
        incluir = request.args.get('incluir_inativos') == 'true'
        return _tratar(lambda: standard_response(
            data={'grupos': GruposService.listar(request.current_db_user, incluir)}, status_code=200))

    @staticmethod
    def criar():
        dados = _corpo()
        if dados is None:
            return standard_response(message='Nenhum dado fornecido', status_code=400)

        def executar():
            grupo = GruposService.criar(request.current_db_user, GrupoCreateSchema().load(dados))
            return standard_response(data={'grupo': grupo.to_dict()}, message='Grupo criado.', status_code=201)
        return _tratar(executar)

    @staticmethod
    def atualizar(grupo_id: int):
        dados = _corpo()
        if not dados:
            return standard_response(message='Nenhum dado fornecido', status_code=400)

        def executar():
            grupo = GruposService.atualizar(request.current_db_user, grupo_id, GrupoUpdateSchema().load(dados))
            return standard_response(data={'grupo': grupo.to_dict()}, message='Grupo atualizado.', status_code=200)
        return _tratar(executar)

    @staticmethod
    def excluir(grupo_id: int):
        def executar():
            GruposService.excluir(request.current_db_user, grupo_id)
            return standard_response(message='Grupo excluído.', status_code=200)
        return _tratar(executar)

    @staticmethod
    def alocar(grupo_id: int):
        dados = _corpo()
        if dados is None:
            return standard_response(message='Nenhum dado fornecido', status_code=400)

        def executar():
            usuario_id = MembroSchema().load(dados)['usuario_id']
            alvo = AlocacaoService.alocar(request.current_db_user, grupo_id, usuario_id)
            return standard_response(data={'membro': {'id': alvo.id, 'nome': alvo.username, 'grupoId': alvo.grupo_id}},
                                     message='Pessoa alocada no grupo.', status_code=200)
        return _tratar(executar)

    @staticmethod
    def desalocar(grupo_id: int, usuario_id: int):
        def executar():
            AlocacaoService.desalocar(request.current_db_user, grupo_id, usuario_id)
            return standard_response(message='Pessoa removida do grupo.', status_code=200)
        return _tratar(executar)
