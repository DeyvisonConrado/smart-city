"""Limpeza da lista de tokens revogados (RS19).

`token_used_list` recebe uma linha a cada logout e a cada refresh. Os tokens duram no
máximo 7 dias (refresh); depois disso a linha não tem mais utilidade. Este script apaga
as linhas com mais de 8 dias (1 dia de folga).

Uso (Cron Job do Render, diário):  python -m utils.cleanup_tokens
"""
import logging
import sys
from datetime import datetime, timedelta, timezone

DIAS_RETENCAO = 8

logger = logging.getLogger(__name__)


def limpar_tokens_antigos(dias: int = DIAS_RETENCAO) -> int:
    """Apaga registros mais antigos que `dias`. Precisa de app context. Retorna quantos apagou."""
    from config.extensions import db
    from models.token_list import TokenUsedList

    limite = datetime.now(timezone.utc) - timedelta(days=dias)
    # SQLite guarda sem fuso; comparar com o mesmo formato funciona nos dois bancos.
    limite = limite.replace(tzinfo=None)
    apagados = TokenUsedList.query.filter(TokenUsedList.created_at < limite).delete(synchronize_session=False)
    db.session.commit()
    return apagados


def main() -> int:
    from config.config import create_app

    app = create_app()
    with app.app_context():
        apagados = limpar_tokens_antigos()
    logger.info('Limpeza de tokens: %s registro(s) apagado(s)', apagados, extra={'event': 'manutencao.cleanup_tokens'})
    print(f'{apagados} token(s) revogado(s) com mais de {DIAS_RETENCAO} dias apagado(s).')
    return 0


if __name__ == '__main__':
    sys.exit(main())
