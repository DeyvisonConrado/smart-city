from flask import request
from services.auth_service import AuthService
from models.user import User
import logging

from schemas.user_schema import UserRegistrationSchema, UserResponseSchema, UserLoginSchema, UserUpdateSchema
from marshmallow import ValidationError
from utils.responses import standard_response
from utils.get_token import get_token_by_header
from services.notificacoes_service import token_valido
from utils.eventos_seguranca import registrar_evento_seguranca

from config.extensions import db

logger = logging.getLogger(__name__)


class AuthController:
    registration_schema = UserRegistrationSchema()
    login_schema = UserLoginSchema()
    user_response_schema = UserResponseSchema()
    profile_update_schema = UserUpdateSchema()
    # E-mail fica de fora: ele identifica o usuário dentro dos tokens JWT já emitidos.
    CAMPOS_EDITAVEIS_PERFIL = ('username', 'password')

    @classmethod
    def register(cls):
        json_data = request.get_json()
        if not json_data:
            return standard_response(message="Nenhum dado fornecido", status_code=400)

        # O cadastro público nunca escolhe perfil. Pedir outro perfil é registrado (RS17).
        if isinstance(json_data, dict) and json_data.get('role') not in (None, 'cidadao'):
            registrar_evento_seguranca(
                'security.privilege_escalation_attempt', campos=['role'], origem='auth.register'
            )

        try:
            # Validação via Marshmallow
            data = cls.registration_schema.load(json_data)
            
            # Forçando role 'cidadao' para registros públicos via API
            new_user = AuthService.register_user(
                username=data['username'],
                email=data['email'],
                password=data['password'],
                role='cidadao'
            )
            
            # Formatação da resposta
            user_data = cls.user_response_schema.dump(new_user)
            return standard_response(
                data=user_data, 
                message="Usuário registrado com sucesso", 
                status_code=201
            )

        except ValidationError as err:
            return standard_response(
                data={"errors": err.messages}, 
                message="Erro de validação", 
                status_code=400
            )
        except Exception as e:
            db.session.rollback()
            return standard_response(
                message="Erro interno ao registrar usuário", 
                status_code=500
            )
        
    @classmethod
    def login(cls):
        json_data = request.get_json()
        if not json_data:
            return standard_response(message="Nenhum dado fornecido", status_code=400)
        
        try:
            data = cls.login_schema.load(json_data)
            result = AuthService.login_user(
                email=data['email'],
                password=data['password']
            )

            # Serializando os dados do usuário
            user_data = cls.user_response_schema.dump(result['user'])
            
            return standard_response(
                data={
                    'access_token': result['access_token'],
                    'refresh_token': result['refresh_token'],
                    'user': user_data
                },
                message="Login realizado com sucesso",
                status_code=200
            )

        except ValidationError as err:
            return standard_response(
                data={"errors": err.messages},
                message="Erro de validação",
                status_code=400
            )
        except ValueError as e:
            # Só o id de uma conta existente vai para a auditoria; o e-mail digitado não é gravado.
            existente = User.get_user_by_email(json_data.get('email')) if isinstance(json_data, dict) else None
            registrar_evento_seguranca('auth.login_failed', usuario_id=existente.id if existente else None,
                                       conta_existe=existente is not None)
            return standard_response(
                message=str(e),
                status_code=401
            )
        except Exception as e:
            logger.exception('Erro inesperado no login')
            return standard_response(
                message="Erro interno ao fazer login",
                status_code=500
            )
    
    @classmethod
    def get_me(cls):
        # O payload do token está em request.current_user (injetado pelo middleware)
        email = request.current_user.get('email')
        user = User.get_user_by_email(email)
        
        if not user:
            return standard_response(message="Usuário não encontrado", status_code=404)
        
        user_data = cls.user_response_schema.dump(user)
        return standard_response(data=user_data, status_code=200)

    @classmethod
    def update_profile(cls):
        email = request.current_user.get('email')
        user = User.get_user_by_email(email)
        
        if not user:
            return standard_response(message="Usuário não encontrado", status_code=404)
        
        json_data = request.get_json(silent=True)
        if not json_data:
            return standard_response(message="Nenhum dado fornecido", status_code=400)

        if not isinstance(json_data, dict):
            return standard_response(message="Nenhum dado fornecido", status_code=400)

        # RS17: só username e password. Qualquer outro campo (role, id, email, password_hash,
        # created_at...) é recusado com 400 e registrado como tentativa de escalada.
        # Gestores são habilitados pelo comando `create-gestor` ou pela rota administrativa.
        nao_permitidos = sorted(set(json_data) - set(cls.CAMPOS_EDITAVEIS_PERFIL))
        if nao_permitidos:
            registrar_evento_seguranca(
                'security.privilege_escalation_attempt',
                usuario_id=user.id,
                campos=nao_permitidos,  # só os nomes, nunca os valores
                origem='auth.update',
            )
            return standard_response(
                data={"errors": {campo: ["Campo não pode ser alterado por esta rota."] for campo in nao_permitidos}},
                message="Erro de validação",
                status_code=400
            )
        if not json_data:
            return standard_response(
                data={"errors": {"_schema": ["Envie ao menos um campo editável: username ou password."]}},
                message="Erro de validação",
                status_code=400
            )
        try:
            dados = cls.profile_update_schema.load(json_data)
        except ValidationError as err:
            return standard_response(data={"errors": err.messages}, message="Erro de validação", status_code=400)

        # O método update no Model já cuida de hash de senha e commit
        if user.update(dados):
            user_data = cls.user_response_schema.dump(user)
            return standard_response(
                data=user_data, 
                message="Perfil atualizado com sucesso", 
                status_code=200
            )
        else:
            return standard_response(message="Erro ao atualizar perfil", status_code=500)
        
    @classmethod
    def refresh(cls):
        json_data = request.get_json()
        refresh_token = json_data.get('refresh_token') if json_data else None

        if not refresh_token:
            return standard_response(message="Refresh token não fornecido", status_code=400)
        
        try:
            tokens = AuthService.refresh_token(refresh_token)
            return standard_response(data=tokens, message="Token renovado", status_code=200)
        except ValueError as e:
            return standard_response(message=str(e), status_code=401)
    
    @classmethod
    def logout(cls):

        token = get_token_by_header(request)
        if not token:
            return standard_response(message="Token não fornecido", status_code=401)

        try:
            AuthService.logout(token)
            # O aparelho deslogado deixa de receber as notificações desta conta.
            user = User.get_user_by_email(request.current_user.get('email'))
            if user and user.push_token:
                user.push_token = None
                db.session.commit()
            return standard_response(message="Logout realizado com sucesso", status_code=200)
        except ValueError as e:
            return standard_response(message=str(e), status_code=400)

    @classmethod
    def excluir_conta(cls):
        """DELETE /auth/me (RS14/LGPD): exige a senha atual e {"confirmar": true}."""
        from services.lgpd_service import LgpdService
        user = User.get_user_by_email(request.current_user.get('email'))
        if not user:
            return standard_response(message="Usuário não encontrado", status_code=404)

        dados = request.get_json(silent=True) or {}
        if not isinstance(dados, dict) or dados.get('confirmar') is not True or not isinstance(dados.get('password'), str):
            return standard_response(
                data={"errors": {"confirmar": ["Envie a senha atual em `password` e `confirmar: true`."]}},
                message="Erro de validação",
                status_code=400
            )
        try:
            LgpdService.excluir_conta(user, dados['password'], request.current_user.get('jti'))
        except PermissionError:
            registrar_evento_seguranca('auth.account_delete_denied', usuario_id=user.id, motivo='senha_incorreta')
            return standard_response(message="Senha incorreta.", status_code=403)
        return standard_response(
            message="Conta excluída. Seus dados pessoais foram anonimizados.",
            status_code=200
        )

    @classmethod
    def exportar_dados(cls):
        """GET /auth/me/export (RS14/LGPD, portabilidade): perfil e demandas do titular."""
        from services.lgpd_service import LgpdService
        user = User.get_user_by_email(request.current_user.get('email'))
        if not user:
            return standard_response(message="Usuário não encontrado", status_code=404)
        return standard_response(data=LgpdService.exportar(user), message="Exportação dos seus dados", status_code=200)

    @classmethod
    def registrar_push_token(cls):
        user = User.get_user_by_email(request.current_user.get('email'))
        if not user:
            return standard_response(message="Usuário não encontrado", status_code=404)

        token = (request.get_json(silent=True) or {}).get('token')
        if not token_valido(token):
            return standard_response(
                data={"errors": {"token": ["Informe um Expo push token válido (ExponentPushToken[...])."]}},
                message="Erro de validação",
                status_code=400
            )

        # Um aparelho pertence a uma conta por vez: se outra conta usava este token
        # (ex.: troca de usuário no mesmo celular), ela deixa de recebê-lo.
        User.query.filter(User.push_token == token, User.id != user.id).update({'push_token': None})
        user.push_token = token
        db.session.commit()
        return standard_response(message="Notificações ativadas neste aparelho", status_code=200)

    @classmethod
    def remover_push_token(cls):
        user = User.get_user_by_email(request.current_user.get('email'))
        if not user:
            return standard_response(message="Usuário não encontrado", status_code=404)
        user.push_token = None
        db.session.commit()
        return standard_response(message="Notificações desativadas neste aparelho", status_code=200)
