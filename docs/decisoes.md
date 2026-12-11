# Decisões de implementação (segurança)

Registro das escolhas feitas durante a implementação dos RS01 a RS21. As decisões 1 a 9
vieram prontas no planejamento; as demais surgiram de conflitos entre o documento de
requisitos e o código, e seguem a regra "a opção mais simples que atende ao documento".

## Decisões tomadas no planejamento

| # | Tema | Decisão | Consequência / risco residual |
|---|---|---|---|
| 1 | Título único de demanda | Mantida a restrição `unique=True` e a mensagem "Já existe uma demanda com este título". | **Risco conhecido (R01, enumeração):** qualquer cidadão consegue testar se um título já foi usado por outra pessoa. Tratamento futuro: unicidade por usuário ou remover a unicidade. Demandas em soft delete continuam reservando o título. |
| 2 | Criptografia em repouso (R09) | Criptografia de disco do provedor do PostgreSQL + backups criptografados com `age` (Fase 7). Sem criptografia de campo. | `texto_busca` guarda título, descrição e localização em texto puro, o que inviabilizaria criptografia de campo sem perder a busca. Ver `docs/lgpd.md`. |
| 3 | Expiração por inatividade | Access token de 30 min (`ACCESS_TOKEN_MINUTES`) e refresh de 7 dias com rotação. | Não há expiração por inatividade real: quem renova a cada 7 dias mantém a sessão. |
| 4 | Fotos | Continuam em disco (`UPLOAD_FOLDER` no disco persistente). Sem S3 agora. | Escala horizontal exigirá armazenamento de objetos. Fotos acessíveis por URL com nome aleatório (UUID). |
| 5 | Gestor criar demanda | Não pode: só o cidadão cria (tabela 6.2). Gestor e admin recebem 403. | — |
| 6 | Front web e 401 | Limpa a sessão e redireciona ao login. Sem refresh no front web. | Com o token de 30 min, o usuário web precisa entrar de novo a cada 30 min de uso. |
| 7 | Exclusão de conta | Anonimiza a conta e mantém as demandas (ligadas à conta anonimizada) pelo prazo de retenção. | — |
| 8 | `hardcode_projeto.rar` | Removido do índice, sem reescrever o histórico. | O arquivo continua no histórico (sem segredos reais, ver `docs/status-requisitos.md`). |
| 9 | Departamentos | Desenho simples da Fase 8: roteamento de demanda por categoria. | — |

## Decisões tomadas durante a implementação

### D10. Auditoria: tabela só de escrita (RS03 e transversais)

`audit_log` não tem rota de leitura pública, atualização nem exclusão. A aplicação só faz
`INSERT`. Uma falha ao gravar a auditoria é registrada no log e **não derruba** a
requisição (disponibilidade acima da completude do log).

Proposta (não aplicada) de trigger para PostgreSQL, que bloqueia alterações mesmo de quem
tiver acesso direto ao banco com o usuário da aplicação:

```sql
CREATE OR REPLACE FUNCTION audit_log_somente_insercao() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'audit_log é somente escrita (% bloqueado)', TG_OP;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_log_sem_update_delete
  BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_log_somente_insercao();

-- Opcional: impedir TRUNCATE também
CREATE TRIGGER audit_log_sem_truncate
  BEFORE TRUNCATE ON audit_log
  FOR EACH STATEMENT EXECUTE FUNCTION audit_log_somente_insercao();
```

A exclusão definitiva de contas (`flask purge-deleted`) não apaga registros de auditoria.

### D11. Eventos de segurança persistidos

Eventos de segurança vão para o log (WARNING, campo `event`) e para `audit_log` com
`outcome = denied`. Exceções, que só vão para o log: requisição **sem** token
(401 "Token não fornecido") e token **expirado** (o app mobile recebe esse 401 a cada
30 min e renova sozinho, o que encheria a tabela). Token inválido (assinatura errada),
refresh usado como access e token revogado são persistidos.

### D12. Máquina de estados das demandas (RS07)

| De \ Para | PENDING | IN_PROGRESS | RESOLVED | REJECTED |
|---|---|---|---|---|
| PENDING (`aberto`) | — | sim | não | sim |
| IN_PROGRESS (`em_andamento`) | sim | — | sim | sim |
| RESOLVED (`concluido`) | não | não | — | não |
| REJECTED (`cancelado`) | não | não | não | — |

- Valores legados do banco são convertidos por `STATUS_POR_VALOR_ARMAZENADO` antes da regra.
- Enviar o mesmo status atual não é transição e é aceito.
- Transição inválida: **422** com a lista das transições permitidas.
- Estados finais não reabrem. Reabrir exige uma demanda nova.
- A tabela fica em `schemas/demandas_schema.py` (`TRANSICOES_STATUS`).

### D13. RBAC da tabela 6.2

- Gestor só altera `status` e `prioridade` (e, na Fase 8, `grupo_id`). Qualquer outro
  campo no `PATCH` de um gestor responde 403 e gera `security.forbidden`.
- Gestor **não envia foto** nem **exclui** demanda: a tabela 6.2 só permite status e
  prioridade. Antes, ele podia as duas coisas em qualquer demanda.
- Edição de conteúdo e foto: só o dono, enquanto a demanda está pendente.
- Exclusão: só o dono, enquanto pendente (soft delete).

### D14. Soft delete (RS02)

`DELETE /api/demandas/<id>` preenche `deleted_at`. A demanda some de listagem, detalhe,
métricas, edição e foto (404 para todos). O arquivo da foto continua no disco até
`flask purge-deleted --days N`, que apaga em definitivo registro e foto. O contrato da
resposta (200, "Demanda removida com sucesso.") não mudou.

### D15. Logs de acesso (RS04, RS05)

Listagem e detalhe geram log INFO (`event=demanda.list` / `demanda.view`) com id do usuário,
papel, filtros usados (só os nomes) e total, sem dado pessoal. Na tabela `audit_log` só
entram os acessos de gestor/admin a demandas de terceiros, para não gravar uma linha por
consulta do próprio cidadão.

### D16. Rate limit (RS15)

- Chave "por usuário" (criação de demanda e foto) = e-mail do JWT, que é o identificador
  único gravado no token (o token não carrega o id numérico). Sem token válido, cai no IP.
- Sem `REDIS_URL`, os contadores ficam na memória de **cada worker** do gunicorn: com 2
  workers, o limite efetivo pode chegar ao dobro. Em produção, configure o Redis.
- 429 vai só para o log (`event=security.rate_limited`), não para `audit_log`, para que um
  ataque de volume não encha o banco.
- `RATELIMIT_ENABLED=0` desliga o limitador (usado só nos testes, que fazem centenas de
  logins); o padrão é ligado. `test_seguranca.py` liga o limitador explicitamente.
- `/health` e `/health/ready` ficam fora do limite.

### D17. Front web (Fase 6)

- 401 fora do login: limpa `localStorage` e o estado, e volta ao `/login` (decisão 6, sem refresh).
- 429 mostra quanto esperar a partir do `Retry-After`; 503 mostra "serviço indisponível".
- **Token em `localStorage`: não migrado agora (risco residual aceito).** Um XSS poderia ler o
  token. Mitigações: CSP, ausência de `dangerouslySetInnerHTML` (o CI falha se alguém usar) e
  token de 30 min. Migração futura: cookie `HttpOnly; Secure; SameSite=Strict` emitido pela API.
- A tela de demandas só oferece as transições de status válidas (D12) e o cidadão tem botão
  "Excluir" com confirmação explícita (`window.confirm`) nas próprias demandas pendentes.
- CSP em modo de bloqueio, validada com `next build` + `next start` e Edge headless (login,
  cadastro, demandas, dashboard): nenhuma violação depois de liberar o Google Fonts.

### D18. Promoção a gestor: seção 6.2 × RS17/RS09 (Fase 8)

O documento se contradiz: a tabela 6.2 sugere que o perfil pode ser alterado na edição de
usuário, enquanto o RS17 proíbe mudar `role` por `PATCH /auth/update` e o RS09 pede promoção
controlada por administrador. **Vale a rota administrativa:**
`POST /api/admin/usuarios/<id>/promover` (só admin, só cidadão, só departamento existente e
ativo, auditada). `PATCH /auth/update` continua recusando `role` com 400.

Transição dos gestores atuais (que não têm departamento e, com o escopo da Fase 8, deixam de
ver demandas): `flask create-departamento` e `flask set-departamento EMAIL ID` (CLI, sem token,
auditado). Gestor já existente não passa pela rota de promoção (ela só aceita cidadão).

### D19. Escopo do gestor e do admin (Fase 8)

- Gestor vê e altera só demandas com `departamento_id` igual ao seu; sem departamento, não vê
  nenhuma. O filtro vem sempre do usuário autenticado, nunca de parâmetro do cliente.
- Admin vê todas, inclusive as sem departamento, e pode mudar status/prioridade (tabela 6.2
  vale para ele também: não edita conteúdo, não cria, não exclui).
- Departamento inativo: deixa de receber demandas novas, mas seus gestores continuam vendo as
  demandas já ligadas a ele (inativação preserva vínculos).
- `/api/insights/recife` são dados abertos da cidade (Neon), não demandas do sistema: não há
  escopo por departamento; liberado para gestor e admin.
- Grupos: só gestor gerencia, no próprio departamento (o `departamento_id` vem do usuário).
  Admin não gerencia grupos nesta versão. Um gestor pertence a no máximo um grupo.
