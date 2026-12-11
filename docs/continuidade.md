# Continuidade do serviço (RS19 e Entrega 2, seção 10)

## 1. Disponibilidade da API

| Item | Configuração | Onde |
|---|---|---|
| Servidor | gunicorn, 2 workers `gthread` × 4 threads, timeout 30 s, `max_requests` 1000 com jitter 100 | `backend/gunicorn.conf.py`, `backend/Procfile` |
| Liveness | `GET /health`: não consulta o banco, sempre 200 enquanto o processo está vivo | `backend/routes/main_routes.py` |
| Readiness | `GET /health/ready`: `SELECT 1`; 503 no envelope padrão se o banco falhar | idem |
| Conexões | `pool_pre_ping=True`, `pool_recycle=280`; no PostgreSQL `statement_timeout=10s` e `connect_timeout=5s` | `backend/config/config.py` |
| Banco fora do ar | `OperationalError` responde 503 (sem detalhe técnico) e a API volta sozinha quando o banco volta | `backend/middlewares/error_handler.py` |
| Limpeza | `python -m utils.cleanup_tokens` apaga tokens revogados com mais de 8 dias (Cron Job diário) | `backend/utils/cleanup_tokens.py` |

**Monitor externo** (manual, ver `docs/pendencias-manuais.md`): apontar o UptimeRobot (ou similar)
para `/health/ready` a cada 5 minutos, com alerta por e-mail.

No Render, configure o **Health Check Path** do serviço web como `/health` (liveness). Usar
`/health/ready` faria o Render reiniciar a API sempre que o banco oscilasse, sem resolver nada.

## 2. Fotos das demandas

As fotos ficam em disco (decisão 4 de `docs/decisoes.md`). **`UPLOAD_FOLDER` deve apontar para
o disco persistente da hospedagem** (no Render: um *Persistent Disk* montado, por exemplo, em
`/var/data/uploads`). Sem isso, as fotos somem a cada deploy ou reinício, porque o sistema de
arquivos do contêiner é efêmero.

- As rotas (`PUT /api/demandas/<id>/foto`, `GET /api/demandas/fotos/<nome>`) e o campo
  `photoUrl` não mudam.
- Com disco persistente, o Render limita o serviço a **uma instância**. Escalar
  horizontalmente exigirá armazenamento de objetos (S3/B2), registrado como trabalho futuro.
- O backup das fotos é a cópia do diretório `UPLOAD_FOLDER` (ver seção 3).
