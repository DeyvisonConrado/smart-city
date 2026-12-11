"""Validação das rotas administrativas e de grupos (Fase 8, RS08 a RS11).

`unknown = RAISE` em todas: campo inesperado é erro 400, nunca ignorado em silêncio.
Textos são "sanitizados": espaços das pontas removidos, espaços internos colapsados e
recusados caracteres de controle e de marcação HTML (< >).
"""
import re

from marshmallow import RAISE, Schema, ValidationError, fields, pre_load, validate

from schemas.demandas_schema import CATEGORIAS_VALIDAS

_PROIBIDOS = re.compile(r'[<>\x00-\x1f\x7f]')


def sem_marcacao(valor: str) -> None:
    if _PROIBIDOS.search(valor or ''):
        raise ValidationError('Use apenas texto simples (sem < >, nem caracteres de controle).')


def _limpar_textos(dados, campos):
    if isinstance(dados, dict):
        dados = dict(dados)
        for campo in campos:
            if isinstance(dados.get(campo), str):
                dados[campo] = ' '.join(dados[campo].split())
    return dados


class DepartamentoCreateSchema(Schema):
    class Meta:
        unknown = RAISE

    nome = fields.String(required=True, validate=[validate.Length(min=3, max=80), sem_marcacao])
    descricao = fields.String(load_default=None, allow_none=True, validate=[validate.Length(max=500), sem_marcacao])
    categorias = fields.List(fields.String(validate=validate.OneOf(CATEGORIAS_VALIDAS)),
                             load_default=list, validate=validate.Length(max=len(CATEGORIAS_VALIDAS)))

    @pre_load
    def limpar(self, dados, **kwargs):
        return _limpar_textos(dados, ('nome', 'descricao'))


class DepartamentoUpdateSchema(Schema):
    class Meta:
        unknown = RAISE

    nome = fields.String(validate=[validate.Length(min=3, max=80), sem_marcacao])
    descricao = fields.String(allow_none=True, validate=[validate.Length(max=500), sem_marcacao])
    categorias = fields.List(fields.String(validate=validate.OneOf(CATEGORIAS_VALIDAS)),
                             validate=validate.Length(max=len(CATEGORIAS_VALIDAS)))
    ativo = fields.Boolean(truthy={True}, falsy={False})
    # Exigido para inativar: confirma que quem pediu viu o impacto (gestores e grupos ligados).
    confirmar = fields.Boolean(truthy={True}, falsy={False}, load_default=False)

    @pre_load
    def limpar(self, dados, **kwargs):
        return _limpar_textos(dados, ('nome', 'descricao'))


class PromoverGestorSchema(Schema):
    class Meta:
        unknown = RAISE

    departamento_id = fields.Integer(required=True, strict=True, validate=validate.Range(min=1))


class GrupoCreateSchema(Schema):
    class Meta:
        unknown = RAISE

    nome = fields.String(required=True, validate=[validate.Length(min=3, max=80), sem_marcacao])

    @pre_load
    def limpar(self, dados, **kwargs):
        return _limpar_textos(dados, ('nome',))


class GrupoUpdateSchema(Schema):
    class Meta:
        unknown = RAISE

    nome = fields.String(validate=[validate.Length(min=3, max=80), sem_marcacao])
    ativo = fields.Boolean(truthy={True}, falsy={False})

    @pre_load
    def limpar(self, dados, **kwargs):
        return _limpar_textos(dados, ('nome',))


class MembroSchema(Schema):
    class Meta:
        unknown = RAISE

    usuario_id = fields.Integer(required=True, strict=True, validate=validate.Range(min=1))
