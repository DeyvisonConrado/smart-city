# Smart City API (ResolveAí)
**Documentação Técnica — Seção 3**

A especificação completa (OpenAPI 3.0) está em [`backend/swagger.yaml`](backend/swagger.yaml) e
interativa em `/docs` no servidor. Este resumo lista as rotas e as regras de segurança.

## Convenções

- **Envelope:** toda resposta é `{"data": ..., "message": "...", "status_code": N}`.
- **Autenticação:** `Authorization: Bearer <access_token>`. O access token dura **30 min**; o
  refresh, 7 dias, e só vale uma vez (rotação em `POST /auth/refresh`).
- **`X-Request-ID`:** toda resposta traz este cabeçalho. Informe-o ao suporte.
- **Erros comuns:** 400 validação · 401 sem token ou token inválido · 403 sem permissão ·
  404 não encontrado · 413 corpo grande demais (64 KB para JSON; 8 MB na foto) · 422 regra de
  negócio · 429 limite de requisições (`Retry-After` em segundos) · 503 indisponível.
- **Mensagens de erro** são genéricas: nunca trazem stack trace, SQL ou caminho de arquivo.

## Papéis

| Papel | Pode |
|---|---|
| `cidadao` | Cadastrar-se, criar demandas, ver/editar/excluir as próprias (edição e exclusão só enquanto pendentes), exportar os dados e excluir a conta |
| `gestor` | Ver as demandas do **próprio departamento**; alterar só `status`, `prioridade` e `grupo_id`; métricas e insights; gerenciar grupos do departamento |
| `admin` | Gerenciar departamentos, promover cidadão a gestor, ver todas as demandas e métricas. Criado só por CLI (`flask create-admin`) |

## Rotas

### Autenticação e conta

| Método | Rota | Acesso | Observações |
|---|---|---|---|
| POST | `/auth/register` | público | Sempre cria `cidadao`. Senha: 8+ com maiúscula, minúscula, número e especial. 5/h por IP |
| POST | `/auth/login` | público | 5/min por IP e 10/h por e-mail. Mensagem igual para e-mail inexistente e senha errada |
| POST | `/auth/refresh` | refresh token | Rotação: o refresh usado é revogado |
| GET | `/auth/logout` | token | Revoga o access token e desliga o push do aparelho |
| GET | `/auth/me` | token | Perfil |
| PATCH | `/auth/update` | token | Só `username` e `password`; outro campo = **400** e evento de segurança |
| DELETE | `/auth/me` | token | **LGPD:** `{"password": "...", "confirmar": true}`; anonimiza a conta. 5/h |
| GET | `/auth/me/export` | token | **LGPD:** perfil e demandas em JSON. 5/h |
| PUT/DELETE | `/auth/push-token` | token | Expo push token do aparelho |

### Demandas

| Método | Rota | Acesso | Observações |
|---|---|---|---|
| POST | `/api/demandas` | cidadão | Recebe o departamento pela categoria. 20/h por usuário |
| GET | `/api/demandas` | token | Cidadão: as próprias. Gestor: as do departamento (`meu_grupo=true` filtra pelo grupo dele). Admin: todas. Filtros `q`, `status`, `categoria`, `prioridade`, `regiao`, `page`, `per_page` (até 100) |
| GET | `/api/demandas/{id}` | dono, gestor do depto., admin | Fora do escopo = 403 (auditado) |
| PATCH | `/api/demandas/{id}` | dono (conteúdo, se pendente) · gestão (`status`, `prioridade`, `grupo_id`) | Máquina de estados: PENDING → IN_PROGRESS/REJECTED; IN_PROGRESS → RESOLVED/REJECTED/PENDING; finais sem saída (422) |
| DELETE | `/api/demandas/{id}` | dono, se pendente | Exclusão lógica: some das consultas; purga com `flask purge-deleted --days N` |
| PUT | `/api/demandas/{id}/foto` | dono, se pendente | multipart, campo `foto`, até 8 MB; tipo pela assinatura do arquivo. 20/h por usuário |
| GET | `/api/demandas/fotos/{nome}` | público | Nome aleatório (UUID); `nosniff` e `Content-Type` pela extensão |
| GET | `/api/demandas/metricas` | gestor, admin | Do departamento do gestor (admin: cidade toda). Acesso auditado |
| GET | `/api/insights/recife` | gestor, admin | Dados abertos da Central 156 (Neon) |

### Administração (somente `admin`)

| Método | Rota | Observações |
|---|---|---|
| GET | `/api/admin/departamentos` | Com o impacto (gestores, grupos, demandas) de cada um |
| POST | `/api/admin/departamentos` | `{"nome", "descricao", "categorias": [...]}`; nome duplicado = 409 |
| PATCH | `/api/admin/departamentos/{id}` | Inativar exige `"confirmar": true` (senão 422 com o impacto). Lógico: nada é apagado |
| POST | `/api/admin/usuarios/{id}/promover` | `{"departamento_id"}`: só cidadão (409), só departamento ativo (422) |
| GET | `/api/admin/gestores` | Revisão periódica: departamento, grupo, quem promoveu e quando |

### Grupos (somente `gestor`, no próprio departamento)

| Método | Rota | Observações |
|---|---|---|
| GET | `/api/grupos` | `?incluir_inativos=true` |
| POST | `/api/grupos` | `{"nome"}`; o departamento vem do gestor |
| PATCH | `/api/grupos/{id}` | `{"nome"}` e/ou `{"ativo"}` |
| DELETE | `/api/grupos/{id}` | Lógico; com pessoas ou demandas = 409 com a contagem |
| POST | `/api/grupos/{id}/membros` | `{"usuario_id"}`: só gestor do mesmo departamento, grupo ativo |
| DELETE | `/api/grupos/{id}/membros/{usuario_id}` | Desaloca |

### Saúde

| Método | Rota | Observações |
|---|---|---|
| GET | `/health` | Liveness (não consulta o banco) |
| GET | `/health/ready` | Readiness (`SELECT 1`; 503 se o banco cair) |

## Comandos de administração (CLI)

```bash
cd backend
flask --app config.config:create_app create-admin --email ... --nome ... --senha ...
flask --app config.config:create_app create-gestor --email ... [--nome ... --senha ...]
flask --app config.config:create_app create-departamento --nome Obras --categorias ROAD_MAINTENANCE
flask --app config.config:create_app set-departamento gestor@prefeitura.gov.br 1
flask --app config.config:create_app purge-deleted --days 180
python -m utils.cleanup_tokens
```

*Documentação gerada com base no contrato OpenAPI 3.0 (`swagger.yaml`) — versão 1.1.0*
