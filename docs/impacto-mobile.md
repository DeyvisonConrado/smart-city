# Impacto das mudanças de segurança nos clientes (app mobile e front web)

O envelope `{data, message, status_code}`, os nomes de campos e o fluxo
`/auth/login` → `/auth/refresh` (com rotação do refresh token) continuam iguais.
Esta lista registra tudo o que um cliente pode perceber de diferente.

| # | Requisito | Mudança | Impacto no app mobile | Ação no app |
|---|---|---|---|---|
| 1 | RS18 | Token de acesso passa de 1 h para **30 min** (`ACCESS_TOKEN_MINUTES`). O refresh continua com 7 dias. | Baixo: o app já renova sozinho no 401 (`src/api/client.ts`). Haverá o dobro de chamadas a `/auth/refresh`. | Nenhuma |
| 2 | RS18 | A assinatura dos JWT passa a usar `JWT_SECRET` em vez de `SECRET_KEY`. | **Todos os usuários são deslogados uma vez** no deploy (os tokens antigos deixam de ser válidos). O app recebe 401 no refresh e volta ao login. | Nenhuma (comportamento já tratado) |
