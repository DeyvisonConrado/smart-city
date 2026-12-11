"""Roteamento de demandas para departamentos pela categoria (RS06, Fase 8)."""
import logging

from config.extensions import db
from models.demanda import Demanda
from models.departamento import Departamento
from schemas.demandas_schema import CATEGORIA_POR_VALOR_ARMAZENADO

logger = logging.getLogger(__name__)


def departamento_para_categoria(categoria_armazenada: str) -> int | None:
    """Id do primeiro departamento ativo (menor id) que atende a categoria, ou None."""
    categoria = CATEGORIA_POR_VALOR_ARMAZENADO.get(categoria_armazenada, categoria_armazenada)
    for departamento in Departamento.query.filter_by(ativo=True).order_by(Departamento.id).all():
        if categoria in departamento.lista_categorias:
            return departamento.id
    return None


def preencher_departamentos_pendentes() -> int:
    """Migração única e idempotente: demandas sem departamento recebem o da categoria.

    Roda na inicialização e depois de criar/alterar departamento. Só mexe em demandas com
    departamento_id nulo, então rodar de novo não muda nada já roteado.
    """
    if not Departamento.query.filter_by(ativo=True).first():
        return 0
    alteradas = 0
    for demanda in Demanda.query.filter(Demanda.departamento_id.is_(None)).all():
        departamento_id = departamento_para_categoria(demanda.categoria)
        if departamento_id is not None:
            demanda.departamento_id = departamento_id
            alteradas += 1
    if alteradas:
        db.session.commit()
        logger.info('Roteamento: %s demanda(s) ligada(s) a departamento', alteradas)
    return alteradas
