import jwt
from functools import wraps
from flask import request, current_app
from models.token_list import TokenUsedList
from utils.eventos_seguranca import registrar_evento_seguranca
from utils.responses import standard_response
from utils.get_token import get_token_by_header


def _recusar(mensagem: str, motivo: str, persistir: bool = True):
    # RS12: 401 por falta de token ou token inválido vira evento de segurança.
    # Sem token só vai para o log (D11), para tráfego anônimo não encher a auditoria.
    registrar_evento_seguranca('security.invalid_token', motivo=motivo, persistir=persistir)
    return standard_response(message=mensagem, status_code=401)


def required_token(f):
    @wraps(f)
    def decorated(*args, **kwargs):

        token = get_token_by_header(request)
        if not token:
            return _recusar("Token não fornecido", 'ausente', persistir=False)

        try:
            payload = jwt.decode(
                token,
                current_app.config['JWT_SECRET'],
                algorithms=['HS256']
            )

        except jwt.ExpiredSignatureError:
            return _recusar("Token expirado", 'expirado', persistir=False)
        except jwt.InvalidTokenError:
            return _recusar("Token inválido", 'invalido')

        # O refresh token só serve para POST /auth/refresh, nunca como credencial de acesso.
        # (Tokens antigos, sem `type`, continuam valendo como access até expirarem.)
        if payload.get('type') == 'refresh':
            return _recusar("Token inválido", 'refresh_como_access')

        if not payload.get('jti') or TokenUsedList.is_listed(payload['jti']):
            return _recusar("Token inválido", 'revogado')

        # injetando o payload na requisição para uso nas rotas. Através dele é possível ver o EMAIL do usuário.
        request.current_user = payload
        return f(*args, **kwargs)
    return decorated
