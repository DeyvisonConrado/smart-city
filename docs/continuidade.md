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

## 3. Backup (Entrega 2, seções 10.2 e 10.3)

| Item | Como |
|---|---|
| O quê | Banco PostgreSQL inteiro (`pg_dump --format=custom`) |
| Quando | Diário às 05:30 UTC (Cron Job `resolveai-backup-db`, `render.yaml`) |
| Criptografia | `age` com chave **pública** (`BACKUP_AGE_RECIPIENT`). O dump em texto claro nunca sai do diretório temporário e é apagado em seguida. A chave **privada** fica **fora** do Render, com os responsáveis (cofre de senhas e cópia offline). |
| Integridade | SHA-256 de cada arquivo em um manifesto `db-<data>.manifest.json` (`backend/utils/backup_integrity.py`) |
| Destino | Bucket S3 compatível (AWS S3, Backblaze B2, Cloudflare R2), em outro provedor diferente do Render, com **Object Lock** (imutável) e versionamento |
| Retenção | 30 cópias diárias + 12 mensais (regra de ciclo de vida do bucket) |
| Monitoramento | Ping no Healthchecks.io (`HEALTHCHECKS_URL`) ao fim; `/fail` em erro. O Healthchecks alerta se o ping não chegar. |
| Fotos | Cópia do diretório `UPLOAD_FOLDER` (disco persistente). Snapshot do disco do Render + sincronização semanal para o bucket (pendência manual). |

Comandos (sempre a partir de `backend/`):

```bash
python -m scripts.backup_db                          # backup + envio ao bucket (Cron Job)
python -m scripts.backup_db --sem-upload --saida /tmp/bkp   # gera localmente (homologação)
python -m scripts.verify_backups                     # baixa o mais recente e verifica
python -m scripts.verify_backups --local /tmp/bkp/db-...manifest.json
```

## 4. Verificação (seção 10.4)

`scripts/verify_backups.py`, semanal e antes de qualquer restauração:

1. o manifesto e os arquivos existem;
2. tamanho e SHA-256 conferem com o manifesto;
3. o arquivo decripta com a chave privada (`BACKUP_AGE_IDENTITY_FILE`);
4. `pg_restore --list` lê o dump e encontra tabelas.

Se qualquer etapa falhar, o script sai com código 1, registra o problema e avisa o
Healthchecks (`/fail`). Recomendado: um **teste de restauração completo por mês** em banco
descartável (seção 5).

## 5. Restauração (seção 10.5)

**Sempre em um banco NOVO.** Nunca restaure por cima do banco em uso.

1. Crie um banco PostgreSQL novo e vazio (no Render: *New PostgreSQL*).
2. Baixe o backup (manifesto + `.age`) do bucket para uma máquina segura.
3. Rode, com `BACKUP_AGE_IDENTITY_FILE` apontando para a chave privada:
   ```bash
   python -m scripts.restore_db --manifesto /caminho/db-...manifest.json \
       --destino "postgresql://usuario:senha@host:5432/banco_novo"
   ```
   O script recusa se o destino for o mesmo banco de `DATABASE_URL`, se não estiver vazio ou
   se o backup reprovar na verificação.
4. Confira os dados no banco novo (contagem de usuários e demandas, últimas datas).
5. Troque `DATABASE_URL` no Render para o banco novo e faça redeploy. Confira `/health/ready`.
6. Registre a restauração (modelo em `docs/resposta-a-incidentes.md`).

## 6. RTO e RPO

| Indicador | Meta | Base |
|---|---|---|
| **RPO** (perda máxima de dados) | 24 h | Backup diário. Para reduzir: aumentar a frequência ou usar o PITR do plano pago do PostgreSQL do Render. |
| **RTO** (tempo máximo fora do ar) | 4 h | Criar banco novo (~10 min) + baixar e verificar (~15 min) + restaurar (depende do tamanho; minutos hoje) + troca de `DATABASE_URL` e redeploy (~10 min), com folga para diagnóstico. |

## 7. Papéis

| Papel | Responsável | Contato |
|---|---|---|
| Dono do backup (configura e acompanha os alertas) | [PREENCHER] | [PREENCHER] |
| Guarda da chave privada `age` (2 pessoas) | [PREENCHER] | [PREENCHER] |
| Executa a restauração | [PREENCHER] | [PREENCHER] |
| Aprova a troca de `DATABASE_URL` em produção | [PREENCHER] | [PREENCHER] |
