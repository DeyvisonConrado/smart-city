"""Insights da cidade: dados da Central 156 (EMLURB) lidos do Neon.

O Neon é a camada prata da pipeline de dados do grupo (etl-smart-city):
API CKAN -> MongoDB Atlas (bronze) -> transformação -> Neon. Este serviço só lê dali,
em sessão somente leitura, e nunca consulta a API pública diretamente.
"""
import os
import time

import psycopg2

TTL_SEGUNDOS = 600
NAO_INFORMADO = 'Não informado'
RPA_NOMES = {1: 'Centro', 2: 'Norte', 3: 'Noroeste', 4: 'Oeste', 5: 'Sudoeste', 6: 'Sul'}
TOP_SERVICOS = 5
TOP_BAIRROS = 8

TABELA = 'emlurb_156_demandas'


class InsightsIndisponiveis(Exception):
    """Neon não configurado (sem NEON_DATABASE_URL) ou inacessível."""


class InsightsService:
    _cache: dict = {}

    @staticmethod
    def limpar_cache() -> None:
        InsightsService._cache.clear()

    @staticmethod
    def recife(rpa: int | None = None) -> dict:
        agora = time.monotonic()
        em_cache = InsightsService._cache.get(rpa)
        if em_cache and agora - em_cache[0] < TTL_SEGUNDOS:
            return em_cache[1]

        resposta = InsightsService._montar(rpa, InsightsService._consultar(rpa))
        InsightsService._cache[rpa] = (agora, resposta)
        return resposta

    @staticmethod
    def _consultar(rpa: int | None) -> dict:
        url = os.getenv('NEON_DATABASE_URL')
        if not url:
            raise InsightsIndisponiveis('NEON_DATABASE_URL não configurada.')

        filtro, params = ('WHERE rpa = %s', (rpa,)) if rpa is not None else ('', ())

        def contagem(cur, coluna, sql_filtro=filtro, sql_params=params):
            cur.execute(f'SELECT {coluna}, COUNT(*) FROM {TABELA} {sql_filtro} GROUP BY 1 ORDER BY 2 DESC', sql_params)
            return cur.fetchall()

        conn = None
        try:
            # Pior caso: 5 s + 6 consultas x 3 s = 23 s, abaixo dos 30 s do worker do gunicorn
            # (um worker síncrono atende a API toda; estourar o limite derrubaria outras rotas).
            conn = psycopg2.connect(url, connect_timeout=5)
            conn.set_session(readonly=True)
            with conn.cursor() as cur:
                # O pooler do Neon recusa statement_timeout na conexão; vale para esta transação.
                cur.execute('SET LOCAL statement_timeout = 3000')
                brutos = {
                    'situacoes': contagem(cur, 'situacao'),
                    'grupos': contagem(cur, 'grupo_servico'),
                    # Sempre as 6 RPAs, para comparar a filtrada com as demais.
                    'rpas': contagem(cur, 'rpa', '', ()),
                    'bairros': contagem(cur, 'bairro'),
                }
                cur.execute(
                    f"""SELECT COUNT(*),
                               COUNT(*) FILTER (WHERE concluida IS TRUE),
                               COUNT(*) FILTER (WHERE situacao_categoria = 'Em andamento'),
                               COUNT(DISTINCT bairro),
                               MIN(data_ultima_situacao), MAX(data_ultima_situacao)
                        FROM {TABELA} {filtro}""",
                    params,
                )
                brutos['resumo'] = cur.fetchone()
                cur.execute(
                    """SELECT total_bronze, total_final, sem_coordenadas, origem_extracao, carga_id, data_extracao
                       FROM emlurb_156_auditoria ORDER BY data_extracao DESC LIMIT 1"""
                )
                brutos['auditoria'] = cur.fetchone()
            return brutos
        except psycopg2.Error as erro:
            raise InsightsIndisponiveis(str(erro)) from erro
        finally:
            if conn is not None:
                conn.close()

    @staticmethod
    def _montar(rpa: int | None, brutos: dict) -> dict:
        total, atendidas, em_andamento, bairros, inicio, fim = brutos['resumo']
        auditoria = brutos['auditoria'] or (None,) * 6
        total_bronze, total_final, sem_coordenadas, origem, carga_id, extracao = auditoria

        def lista(linhas, campo, limite=None):
            itens = [{campo: valor if valor is not None else NAO_INFORMADO, 'total': n} for valor, n in linhas if n]
            itens.sort(key=lambda item: item['total'], reverse=True)
            return itens[:limite] if limite else itens

        por_rpa = [
            {'rpa': valor, 'nome': RPA_NOMES.get(valor, 'Não informada'), 'total': n}
            for valor, n in brutos['rpas'] if n
        ]
        por_rpa.sort(key=lambda item: (item['rpa'] is None, item['rpa'] or 0))

        return {
            'filtro': {'rpa': rpa, 'rpa_nome': RPA_NOMES.get(rpa) if rpa is not None else None},
            'indicadores': {
                'total': total,
                'atendidas': atendidas,
                'taxa_atendimento': round(atendidas / total, 3) if total else None,
                'em_andamento': em_andamento,
                'bairros': bairros,
            },
            'por_situacao': lista(brutos['situacoes'], 'situacao'),
            'top_servicos': lista(brutos['grupos'], 'grupo', TOP_SERVICOS),
            'por_rpa': por_rpa,
            'top_bairros': lista(brutos['bairros'], 'bairro', TOP_BAIRROS),
            'fonte': {
                'nome': 'Central 156 · EMLURB',
                'periodo_inicio': inicio.date().isoformat() if inicio else None,
                'periodo_fim': fim.date().isoformat() if fim else None,
                'origem_extracao': origem,
                'carga_id': carga_id,
                'data_extracao': extracao.isoformat() if extracao else None,
                'total_bronze': total_bronze,
                'total_final': total_final,
                'sem_coordenadas': sem_coordenadas,
            },
        }
