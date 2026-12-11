import jwt
import uuid

from datetime import timezone, datetime, timedelta
from flask import current_app

from models.user import User
from models.token_list import TokenUsedList


# Tipo gravado no JWT: impede usar um token no lugar do outro (D-02). O access viaja em toda
# requisição; se também renovasse a sessão, quem o capturasse manteria acesso indefinidamente.
TOKEN_ACCESS = 'access'
TOKEN_REFRESH = 'refresh'


class AuthService:

    @staticmethod
    def _duracao_access() -> timedelta:
        """Token de acesso curto (padrão 30 min, ACCESS_TOKEN_MINUTES); o refresh dura 7 dias."""
        return timedelta(minutes=current_app.config.get('ACCESS_TOKEN_MINUTES', 30))

    @staticmethod
    def _generate_token(email:str, expires_in: timedelta, token_type: str) -> tuple[str, str]:
        """Gera um access ou refresh token. Retorna (token, token_id)"""
        token_id = str(uuid.uuid4())
        expiration = datetime.now(timezone.utc) + expires_in

        token = jwt.encode(
            {
                'email': email,
                'exp': expiration,
                'jti': token_id,
                'type': token_type,
            },
            current_app.config['JWT_SECRET'],
            algorithm='HS256'
        )

        return token, token_id
    
    @staticmethod
    def register_user(username, email, password, role='cidadao'):

        # O hash da senha é feito no __init__ do modelo User
        new_user = User.add(
            {
            'username':username,
            'email':email,
            'password':password,
            'role':role
            }
        )

        if not new_user:
            raise ValueError("Ocorreu algum problema no registro do usuário no BD.")
        
        return new_user
    
    @staticmethod
    def login_user(email:str, password:str) -> dict:
        user = User.query.filter_by(email=email).first() 
        if not user or not user.check_password(password):
            raise ValueError("E-mail ou senha incorretos.")
        
        access_token, _ = AuthService._generate_token(email, AuthService._duracao_access(), TOKEN_ACCESS)
        refresh_token, _ = AuthService._generate_token(email, timedelta(days=7), TOKEN_REFRESH)

        return {
            'access_token': access_token,
            'refresh_token': refresh_token,
            'user': user
        }
    
    @staticmethod
    def refresh_token(token:str) -> dict:
        try:
            payload = jwt.decode(
                token,
                current_app.config['JWT_SECRET'],
                algorithms=['HS256']
            )
        except jwt.ExpiredSignatureError:
            raise ValueError("Refresh token expirado, faça login novamente")
        except jwt.InvalidTokenError:
            raise ValueError("Refresh token inválido")
        
        # Só o refresh token renova a sessão. Tokens sem `type` (emitidos antes desta regra)
        # também são recusados: o usuário entra de novo e recebe o par novo.
        if payload.get('type') != TOKEN_REFRESH:
            raise ValueError("Refresh token inválido")

        if TokenUsedList.is_listed(payload['jti']):
            raise ValueError("Refresh Token já utilizado.")

        # Conta excluída/anonimizada (LGPD): o e-mail do token não existe mais.
        user = User.query.filter_by(email=payload.get('email')).first()
        if not user or user.anonimizado_em is not None:
            raise ValueError("Refresh token inválido")
        
        # invalidando o refresh token atual ao registrá-lo na tabela TokenUsedList
        TokenUsedList.add(payload['jti'])

        new_access, _ = AuthService._generate_token(payload['email'], AuthService._duracao_access(), TOKEN_ACCESS)
        new_refresh, _ = AuthService._generate_token(payload['email'], timedelta(days=7), TOKEN_REFRESH)

        return  {
            'access_token': new_access,
            'refresh_token': new_refresh,
        }
    
    @staticmethod
    def logout(token:str):
        try:
            payload = jwt.decode(
                token,
                current_app.config['JWT_SECRET'],
                algorithms=['HS256']
            )
        except jwt.InvalidTokenError:
            raise ValueError("Token inválido")

        if TokenUsedList.is_listed(payload['jti']):
            raise ValueError("Token já invalidado")

        TokenUsedList.add(payload['jti'])


