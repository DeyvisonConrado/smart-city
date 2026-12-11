import re

from marshmallow import EXCLUDE, RAISE, Schema, ValidationError, fields, validate, validates

from models.user import User

# Unidade 1, seção 3: mínimo de 8 caracteres com maiúscula, minúscula, número e especial.
SENHA_MIN = 8
# O bcrypt só aceita até 72 bytes; acima disso a senha seria recusada (ou truncada).
SENHA_MAX_BYTES = 72
MENSAGEM_SENHA = (
    'A senha deve ter ao menos 8 caracteres, com letra maiúscula, letra minúscula, '
    'número e caractere especial.'
)


def validar_senha_forte(value: str) -> None:
    if (
        len(value) < SENHA_MIN
        or not re.search(r'[A-Z]', value)
        or not re.search(r'[a-z]', value)
        or not re.search(r'\d', value)
        or not re.search(r'[^A-Za-z0-9]', value)
    ):
        raise ValidationError(MENSAGEM_SENHA)
    if len(value.encode('utf-8')) > SENHA_MAX_BYTES:
        raise ValidationError('A senha deve ter no máximo 72 bytes.')


class UserRegistrationSchema(Schema):
    """Cadastro público. O perfil não é aceito: o controller sempre cria `cidadao`."""
    class Meta:
        # EXCLUDE (e não RAISE): clientes antigos ainda enviam `role` no cadastro e não
        # podem receber erro por isso. O campo é descartado e a tentativa é registrada.
        unknown = EXCLUDE

    username = fields.String(required=True, validate=validate.Length(min=3, max=50))
    email = fields.Email(required=True, validate=validate.Length(max=120))
    password = fields.String(required=True, validate=validar_senha_forte)

    @validates('email')
    def validate_email(self, value, **kwargs):
        if User.query.filter_by(email=value).first():
            raise ValidationError('E-mail já cadastrado.')


class UserLoginSchema(Schema):
    # Sem a regra nova de complexidade: senhas antigas continuam entrando.
    email = fields.Email(required=True)
    password = fields.String(required=True, validate=validate.Length(min=1, max=128))


class UserUpdateSchema(Schema):
    """PATCH /auth/update (RS17): só nome e senha; qualquer outro campo é erro 400."""
    class Meta:
        unknown = RAISE

    username = fields.String(validate=validate.Length(min=3, max=50))
    password = fields.String(validate=validar_senha_forte)


# Nome antigo mantido para quem já importava.
UserProfileUpdateSchema = UserUpdateSchema


class UserResponseSchema(Schema):
    id = fields.Int()
    name = fields.Str(attribute='username')
    email = fields.Str()
    role = fields.Str()  # retorna o valor exato do banco, sem transformação
    departmentId = fields.Int(attribute='departamento_id', allow_none=True)
    groupId = fields.Int(attribute='grupo_id', allow_none=True)
    createdAt = fields.DateTime(attribute='created_at')
