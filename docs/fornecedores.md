# Fornecedores e cadeia de suprimentos (Entrega 3, seção 11.2)

## Serviços de terceiros

| Fornecedor | Uso no ResolveAí | Dados que trata | Papel LGPD | Controles exigidos | Responsável | Plano de saída |
|---|---|---|---|---|---|---|
| **Render** | Hospeda a API Flask, o PostgreSQL, o disco das fotos e os Cron Jobs | Todos os dados pessoais (banco, fotos, logs) | Operador | HTTPS, criptografia de disco, MFA na conta, acesso restrito ao painel, logs de acesso | [PREENCHER] | Backup diário no bucket externo permite subir em outro provedor (qualquer PostgreSQL + gunicorn) |
| **Vercel** | Hospeda o front web Next.js | Nenhum dado persistido (o navegador fala direto com a API) | Operador (tráfego) | HTTPS, MFA, variáveis só `NEXT_PUBLIC_*` sem segredo | [PREENCHER] | `next build` roda em qualquer host Node |
| **Neon** | Camada prata dos dados abertos da Central 156 (`/api/insights/recife`) | Dados públicos, sem dado pessoal do ResolveAí | — | Acesso somente leitura, `NEON_DATABASE_URL` só no Render | [PREENCHER] | Recurso opcional: a API responde 503 nessa rota se o Neon sair |
| **Expo (Push API)** | Envia as notificações de mudança de status | Push token, título da demanda e novo status | Operador | HTTPS, `EXPO_PUSH_URL` só `https://` | [PREENCHER] | Notificação é opcional; desligar com `PUSH_NOTIFICATIONS_DISABLED=1` |
| **Bucket S3 compatível** (AWS S3 / Backblaze B2 / Cloudflare R2) | Guarda os backups | Backup criptografado com `age` (o fornecedor não lê o conteúdo) | Operador | Object Lock, versionamento, chave de acesso só de escrita no Cron Job, MFA | [PREENCHER] | Cliente S3 padrão (`BACKUP_S3_ENDPOINT_URL`): trocar de provedor é trocar variáveis |
| **Healthchecks.io** | Alerta quando o backup não roda | Nenhum dado pessoal (só o ping) | — | URL secreta só no Render | [PREENCHER] | Qualquer monitor de cron |
| **UptimeRobot** (ou similar) | Monitora `/health/ready` | Nenhum | — | Alerta por e-mail | [PREENCHER] | Qualquer monitor HTTP |
| **Sentry** (opcional) | Erros 500 com stack trace | IP e dados técnicos; `send_default_pii=False`, sem Authorization/Cookie/corpo | Operador | Só ativado com `SENTRY_DSN` | [PREENCHER] | Desligar removendo `SENTRY_DSN` |
| **Redis** (opcional, ex.: Render Key Value) | Contadores do rate limit | IP e e-mail normalizado como chave, com expiração curta | Operador | Rede privada do Render | [PREENCHER] | Sem Redis a API usa memória local |
| **GitHub** | Código, CI, Dependabot | Código (sem segredos; gitleaks no CI) | — | MFA, branch protection na `main`, revisão obrigatória | [PREENCHER] | Repositório git é portável |

## Dependências de software

| Controle | Onde |
|---|---|
| Versões fixadas | `backend/requirements.txt` (todas com `==`), `frontend/package-lock.json` |
| Atualização automática | `.github/dependabot.yml` (pip, npm, github-actions, semanal) |
| Vulnerabilidades conhecidas | CI: `pip-audit --strict` e `npm audit --audit-level=high` (falham em alta/crítica) |
| Análise estática | CI: Bandit (falha em severidade alta) |
| Segredos no código | CI: gitleaks em todo o histórico |
| Inventário (SBOM) | CI: CycloneDX do backend e do frontend, guardado como artefato por 90 dias |
| Actions do GitHub | Fixadas por hash completo do commit em `.github/workflows/ci.yml` |
| Achados da primeira execução | `docs/analise-estatica.md` |

## Revisão periódica

A cada [PREENCHER: 6 meses], o responsável revisa esta tabela: fornecedores ainda em uso,
mudanças nos termos de tratamento de dados, incidentes divulgados, MFA ativo nas contas e
quem tem acesso a cada painel.
