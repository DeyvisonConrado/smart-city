# Resposta a incidentes de segurança (RS20)

## Contatos

| Papel | Nome | Contato |
|---|---|---|
| Responsável pelo incidente (coordena) | [PREENCHER] | [PREENCHER] |
| Responsável técnico pela API (Render) | [PREENCHER] | [PREENCHER] |
| Responsável pelo front web (Vercel) | [PREENCHER] | [PREENCHER] |
| Responsável pelo app mobile (Expo) | [PREENCHER] | [PREENCHER] |
| Encarregado de dados (DPO, LGPD) | [PREENCHER] | [PREENCHER] |

## Onde olhar

- **Logs do Render** (JSON, um objeto por linha). Busque pelo campo `event`:
  - `security.invalid_token`: token inválido, forjado ou revogado
  - `security.forbidden`: acesso negado a recurso de outra pessoa ou de outro perfil
  - `security.privilege_escalation_attempt`: tentativa de mudar `role`, `email` etc.
  - `security.rate_limited`: 429 (possível força bruta ou DoS)
  - `auth.login_failed`: senha errada
  - `disponibilidade.banco_indisponivel`: banco fora do ar
- Todo log de requisição tem `request_id`. O mesmo valor volta ao cliente no cabeçalho
  `X-Request-ID`: peça esse valor ao usuário que relatar um erro.
- **Tabela `audit_log`** (somente escrita): quem fez o quê, quando, de qual IP, com
  `outcome = denied` para as tentativas bloqueadas.
- **Sentry** (se `SENTRY_DSN` estiver configurado): erros 500 com stack trace, sem dados pessoais.

## As quatro etapas

1. **Detectar**: alerta do monitor (`/health/ready`), do Sentry, pico de eventos `security.*`
   nos logs ou relato de usuário. Anote horário, `request_id` e o que foi observado.
2. **Conter**: limitar o dano antes de investigar a fundo (roteiros abaixo).
3. **Recuperar**: voltar ao funcionamento normal e confirmar com `/health/ready`, login e
   listagem de demandas.
4. **Registrar**: preencher o registro do incidente (modelo no fim) em até 24 h. Se houver
   dado pessoal envolvido, o DPO avalia a comunicação à ANPD e aos titulares (LGPD, art. 48).

## Roteiro 1: ataque de negação de serviço (DoS) ou força bruta

Sinais: muitos `security.rate_limited` ou `auth.login_failed` vindos do mesmo IP ou para o
mesmo e-mail; latência alta; workers reiniciando.

1. Confirme nos logs quais IPs ou rotas concentram o tráfego (`ip`, `rota`).
2. O rate limit já recusa o excesso (429). Confira se `REDIS_URL` está configurado: sem
   Redis, cada worker conta separado e o limite efetivo dobra.
3. Bloqueie os IPs na borda (Render: regras de rede, ou Cloudflare na frente da API, se houver).
4. Se o ataque mira uma conta, avise o titular e sugira trocar a senha.
5. Se necessário, reduza temporariamente os limites em `utils/rate_limit.py` e faça deploy.

## Roteiro 2: vazamento de segredo (`JWT_SECRET`, `DATABASE_URL`, chave de backup)

**`JWT_SECRET`** (quem tem a chave forja tokens de qualquer usuário, inclusive gestor):

1. Gere uma chave nova: `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. Troque `JWT_SECRET` no Render e faça redeploy. **Todos os tokens emitidos deixam de
   valer: todos os usuários são deslogados** (comportamento esperado; o app mobile volta à
   tela de login).
3. Procure no `audit_log` ações de gestor ou admin feitas no período da exposição e
   confira se foram legítimas.

**`DATABASE_URL`**: troque a senha do usuário do banco no provedor, atualize a variável no
Render e faça redeploy. Revise conexões e alterações no período.

**Segredo publicado no git**: rotacione primeiro (o histórico do git é público para quem
tem acesso ao repositório) e depois, se quiser, limpe o histórico com `git filter-repo`.
O gitleaks no CI evita reincidência.

## Roteiro 3: queda do banco de dados

Sinais: `/health/ready` com 503; eventos `disponibilidade.banco_indisponivel`; usuários
recebendo "Serviço temporariamente indisponível".

1. A API continua viva (`/health` 200) e responde 503 sem detalhe técnico. Não reinicie a
   API achando que vai resolver: ela reconecta sozinha (`pool_pre_ping`) quando o banco voltar.
2. Veja o status do provedor do PostgreSQL (painel do Render).
3. Se o banco foi perdido ou corrompido, siga a restauração de `docs/continuidade.md`
   (sempre em um banco **novo**, nunca sobre o atual).
4. Depois de restaurar, aponte `DATABASE_URL` para o banco novo, faça redeploy e confira
   `/health/ready`.

## Modelo de registro do incidente

```
Data/hora de detecção:
Quem detectou e como:
Tipo (DoS, vazamento, indisponibilidade, acesso indevido, outro):
Sistemas afetados (API, front web, app, banco):
Dados pessoais envolvidos? Quais? Quantos titulares?
request_id(s) / evidências:
Ações de contenção (com horário):
Ações de recuperação (com horário):
Causa raiz:
O que muda para não repetir:
Comunicação à ANPD/titulares (sim/não, data):
Responsável pelo registro:
```
