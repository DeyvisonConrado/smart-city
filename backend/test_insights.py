import datetime
import os
import unittest
from unittest import mock

from services.insights_service import InsightsIndisponiveis, InsightsService

BRUTOS = {
    'situacoes': [('Atendida', 7662), ('Execucao', 1439), ('Cadastrada', 1333), ('Preparacao', 722),
                  ('Pendencia', 208), ('Fiscalizacao', 10), (None, 0)],
    'grupos': [('Iluminacao Publica', 4118), ('Limpeza Urbana', 2584), ('Escadaria', 1257), ('Arborizacao', 969),
               ('Drenagem', 850), ('Pavimentacao', 336), (None, 2)],
    'rpas': [(1, 1177), (2, 2060), (3, 2213), (4, 1566), (5, 1562), (6, 2796), (None, 0)],
    'bairros': [(f'Bairro {i}', 900 - i * 10) for i in range(10)] + [(None, 1)],
    'resumo': (11374, 7662, 3712, 94, datetime.datetime(2026, 1, 1), datetime.datetime(2026, 1, 30)),
    'auditoria': (11374, 11374, 5291, 'API CKAN', '493f0d45',
                  datetime.datetime(2026, 10, 23, 22, 15, 51, tzinfo=datetime.timezone.utc)),
}


class InsightsServiceTestCase(unittest.TestCase):
    def setUp(self):
        InsightsService.limpar_cache()

    def _com_brutos(self, **kwargs):
        return mock.patch.object(InsightsService, '_consultar', **({'return_value': BRUTOS} | kwargs))

    def test_monta_indicadores_e_listas(self):
        with self._com_brutos():
            r = InsightsService.recife()

        self.assertEqual(r['filtro'], {'rpa': None, 'rpa_nome': None})
        self.assertEqual(r['indicadores'], {
            'total': 11374, 'atendidas': 7662, 'taxa_atendimento': round(7662 / 11374, 3),
            'em_andamento': 3712, 'bairros': 94,
        })
        self.assertEqual(r['por_situacao'][0], {'situacao': 'Atendida', 'total': 7662})
        self.assertNotIn('Não informado', [s['situacao'] for s in r['por_situacao']])  # total 0 some

        self.assertEqual(len(r['top_servicos']), 5)
        totais = [s['total'] for s in r['top_servicos']]
        self.assertEqual(totais, sorted(totais, reverse=True))
        self.assertEqual(r['top_servicos'][0], {'grupo': 'Iluminacao Publica', 'total': 4118})

        self.assertEqual(len(r['top_bairros']), 8)
        self.assertEqual(r['top_bairros'][0], {'bairro': 'Bairro 0', 'total': 900})

        self.assertEqual(r['por_rpa'][0], {'rpa': 1, 'nome': 'Centro', 'total': 1177})
        self.assertEqual(r['por_rpa'][5], {'rpa': 6, 'nome': 'Sul', 'total': 2796})
        self.assertEqual(len(r['por_rpa']), 6)

        self.assertEqual(r['fonte']['periodo_inicio'], '2026-01-01')
        self.assertEqual(r['fonte']['periodo_fim'], '2026-01-30')
        self.assertEqual(r['fonte']['data_extracao'], '2026-10-23T22:15:51+00:00')
        self.assertEqual(r['fonte']['total_bronze'], 11374)
        self.assertEqual(r['fonte']['total_final'], 11374)
        self.assertEqual(r['fonte']['sem_coordenadas'], 5291)
        self.assertEqual(r['fonte']['origem_extracao'], 'API CKAN')
        self.assertEqual(r['fonte']['nome'], 'Central 156 · EMLURB')

    def test_nulos_viram_nao_informado(self):
        brutos = dict(BRUTOS, situacoes=[(None, 3)], grupos=[(None, 3)], bairros=[(None, 3)],
                      rpas=[(None, 3)])
        with self._com_brutos(return_value=brutos):
            r = InsightsService.recife()
        self.assertEqual(r['por_situacao'], [{'situacao': 'Não informado', 'total': 3}])
        self.assertEqual(r['top_servicos'], [{'grupo': 'Não informado', 'total': 3}])
        self.assertEqual(r['top_bairros'], [{'bairro': 'Não informado', 'total': 3}])
        self.assertEqual(r['por_rpa'], [{'rpa': None, 'nome': 'Não informada', 'total': 3}])

    def test_filtro_rpa_tem_nome(self):
        with self._com_brutos() as consultar:
            r = InsightsService.recife(6)
        consultar.assert_called_once_with(6)
        self.assertEqual(r['filtro'], {'rpa': 6, 'rpa_nome': 'Sul'})

    def test_total_zero_tem_taxa_nula(self):
        brutos = dict(BRUTOS, resumo=(0, 0, 0, 0, None, None), auditoria=None)
        with self._com_brutos(return_value=brutos):
            r = InsightsService.recife(1)
        self.assertIsNone(r['indicadores']['taxa_atendimento'])
        self.assertIsNone(r['fonte']['periodo_inicio'])
        self.assertIsNone(r['fonte']['periodo_fim'])
        self.assertIsNone(r['fonte']['total_bronze'])

    def test_cache_por_rpa(self):
        with self._com_brutos() as consultar:
            InsightsService.recife(6)
            InsightsService.recife(6)
            self.assertEqual(consultar.call_count, 1)
            InsightsService.recife(None)
            self.assertEqual(consultar.call_count, 2)

    def test_cache_expira(self):
        with self._com_brutos() as consultar, mock.patch('services.insights_service.time.monotonic') as agora:
            agora.return_value = 1000.0
            InsightsService.recife()
            agora.return_value = 1000.0 + 601
            InsightsService.recife()
        self.assertEqual(consultar.call_count, 2)

    def test_falha_nao_e_cacheada(self):
        with self._com_brutos(side_effect=[InsightsIndisponiveis('fora do ar'), BRUTOS]):
            with self.assertRaises(InsightsIndisponiveis):
                InsightsService.recife()
            self.assertEqual(InsightsService.recife()['indicadores']['total'], 11374)

    def test_sem_url_indisponivel(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(InsightsIndisponiveis):
                InsightsService.recife()

    def test_erro_do_banco_vira_indisponivel(self):
        import psycopg2
        with mock.patch.dict(os.environ, {'NEON_DATABASE_URL': 'postgresql://x'}), \
                mock.patch('services.insights_service.psycopg2.connect', side_effect=psycopg2.OperationalError('timeout')):
            with self.assertRaises(InsightsIndisponiveis):
                InsightsService.recife()


if __name__ == '__main__':
    unittest.main()
