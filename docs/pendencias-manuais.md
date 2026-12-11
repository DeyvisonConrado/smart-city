# Pendências manuais (fora do código)

Itens que dependem de painéis e contas externas. Nada disso foi executado por esta branch.

## Antes do deploy (bloqueiam a API ou o site)

- [ ] **Render, serviço da API:** criar `JWT_SECRET` com um valor aleatório longo
      (`python -c "import secrets; print(secrets.token_urlsafe(48))"`). **Sem ela a API não
      sobe** (RS18). Trocar a chave desloga todos os usuários uma vez.
- [ ] **Render:** conferir que `DATABASE_URL` existe (obrigatória, RS18).
- [ ] **Render:** criar `CORS_ORIGINS` com a URL do front na Vercel (ex.: `https://seu-front.vercel.app`).
      Sem ela, o front web recebe erro de CORS (RS16). O app mobile não depende disso.
- [ ] **Vercel:** criar `NEXT_PUBLIC_API_URL` com a URL da API (ex.: `https://smart-city-xxxx.onrender.com`)
      e fazer redeploy. Sem ela, o front não encontra a API (RS18).
- [ ] **Render:** mudar o *Start Command* para `gunicorn -c gunicorn.conf.py "app:create_app()"`,
      se o serviço não usa o `Procfile` (RS19).

## Logo depois do deploy

- [ ] **Render:** *Health Check Path* = `/health` (RS19).
- [ ] **Render:** disco persistente montado (ex.: `/var/data`) e `UPLOAD_FOLDER=/var/data/uploads/demandas`.
      Sem isso as fotos somem a cada deploy (RS19, decisão 4). Copie antes as fotos atuais.
- [ ] **Render:** Redis (Key Value) e `REDIS_URL`, para o rate limit valer entre workers (RS15).
- [ ] **Render:** Cron Job diário `python -m utils.cleanup_tokens` (RS19).
- [ ] **UptimeRobot** (ou similar): monitor HTTP em `/health/ready`, a cada 5 min, alerta por e-mail (RS19).
- [ ] **Sentry** (opcional): criar o projeto e `SENTRY_DSN` no Render (RS20).
- [ ] Preencher os `[PREENCHER]` de `docs/resposta-a-incidentes.md`, `docs/lgpd.md`,
      `docs/continuidade.md` e `docs/fornecedores.md` (RS14, RS20, Entregas 2 e 3).
- [ ] Transição dos gestores para departamentos (Fase 8, ver o relatório final): sem
      departamento, o gestor não vê nenhuma demanda.

## Backup (Entrega 2)

- [ ] Criar o bucket (AWS S3, Backblaze B2 ou Cloudflare R2) em provedor diferente do Render,
      com **Object Lock** (modo *compliance*, 30 dias) e versionamento.
- [ ] Regra de ciclo de vida: 30 diárias + 12 mensais.
- [ ] Chave de acesso do bucket **só com permissão de escrita** para o Cron Job de backup; outra
      chave, de leitura, para verificação/restauração.
- [ ] Gerar o par de chaves `age` (`age-keygen -o chave.txt`) numa máquina segura. Só a chave
      **pública** (`age1...`) vai para `BACKUP_AGE_RECIPIENT` no Render. A privada fica com 2
      responsáveis (cofre de senhas + cópia offline).
- [ ] Healthchecks.io: um check para o backup diário e um para a verificação semanal; `HEALTHCHECKS_URL`.
- [ ] Confirmar que o ambiente do Cron Job tem `pg_dump` da mesma versão major do PostgreSQL
      do Render; se não tiver, usar runtime Docker com `postgresql-client` e `age`.
- [ ] Cron Job semanal de verificação (`python -m scripts.verify_backups`) com
      `BACKUP_AGE_IDENTITY_FILE` (Secret File do Render). Avalie se aceita deixar a chave
      privada no Render; a alternativa é verificar manualmente uma vez por semana.
- [ ] Teste de restauração completo uma vez por mês em banco descartável (`docs/continuidade.md`, seção 5).

## Contas e acesso (Entrega 3)

- [ ] **MFA** em todas as contas: GitHub, Render, Vercel, Neon, Expo, provedor do bucket, Sentry.
- [ ] **GitHub, branch protection na `main`:** exigir PR com 1 aprovação, exigir o CI verde
      (jobs `backend`, `frontend`, `segredos`), bloquear `force push` e exclusão.
- [ ] GitHub: ativar *Dependabot alerts*, *Dependabot security updates* e *Secret scanning*.
- [ ] Revisar quem tem acesso aos painéis do Render e da Vercel (mínimo necessário).

## Histórico do git

- [ ] `hardcode_projeto.rar` saiu do índice, mas continua no histórico. Não há credencial real
      nele (ver `docs/status-requisitos.md`), então não há o que rotacionar. Se quiser limpar o
      histórico: `git filter-repo --path hardcode_projeto.rar --invert-paths` em um clone novo,
      seguido de *force push*, combinado antes com o grupo (reescreve o histórico de todos).
