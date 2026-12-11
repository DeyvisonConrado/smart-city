from flask_bcrypt import Bcrypt
from flask_limiter import Limiter
from flask_sqlalchemy import SQLAlchemy

from utils.rate_limit import LIMITE_GERAL, chave_ip

db = SQLAlchemy()
bcrypt = Bcrypt()
# RS15: limite geral por IP; as rotas sensíveis declaram limites próprios (routes/).
# Armazenamento (Redis ou memória) e fallback vêm do app.config em create_app.
limiter = Limiter(key_func=chave_ip, default_limits=[LIMITE_GERAL])
