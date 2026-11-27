from flask import request

from services.insights_service import InsightsIndisponiveis, InsightsService
from utils.responses import standard_response


class InsightsController:
    @staticmethod
    def recife():
        """Insights da Central 156 lidos do Neon (a rota já exige perfil gestor)."""
        valor = request.args.get('rpa')
        rpa = None
        if valor is not None:
            if not valor.isdigit() or not 1 <= int(valor) <= 6:
                return standard_response(message='Parâmetro rpa deve ser um número de 1 a 6.', status_code=400)
            rpa = int(valor)

        try:
            return standard_response(data=InsightsService.recife(rpa), status_code=200)
        except InsightsIndisponiveis:
            return standard_response(
                message='Dados da pipeline indisponíveis no momento. Tente novamente em instantes.',
                status_code=503,
            )
