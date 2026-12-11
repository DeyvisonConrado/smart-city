# Impacto das mudanças de segurança nos clientes (app mobile e front web)

O envelope `{data, message, status_code}`, os nomes de campos e o fluxo
`/auth/login` → `/auth/refresh` (com rotação do refresh token) continuam iguais.
Esta lista registra tudo o que um cliente pode perceber de diferente.

| # | Requisito | Mudança | Impacto no app mobile | Ação no app |
|---|---|---|---|---|
| 1 | RS18 | Token de acesso passa de 1 h para **30 min** (`ACCESS_TOKEN_MINUTES`). O refresh continua com 7 dias. | Baixo: o app já renova sozinho no 401 (`src/api/client.ts`). Haverá o dobro de chamadas a `/auth/refresh`. | Nenhuma |
| 2 | RS18 | A assinatura dos JWT passa a usar `JWT_SECRET` em vez de `SECRET_KEY`. | **Todos os usuários são deslogados uma vez** no deploy (os tokens antigos deixam de ser válidos). O app recebe 401 no refresh e volta ao login. | Nenhuma (comportamento já tratado) |
| 3 | RS17 | `PATCH /auth/update` com campo diferente de `username`/`password` (ex.: `role`, `email`, `id`) passa a responder **400** (antes: 403 só para `role`; os outros eram ignorados com 200). | Baixo: o app só envia `username` e `password`. | Conferir que a tela de perfil não envia `email` |
| 4 | RS17 | Senha nova (cadastro e troca) exige **8+ caracteres com maiúscula, minúscula, número e especial**. O login aceita as senhas antigas. | Médio: cadastro com senha fraca recebe 400 com `data.errors.password`. | Mostrar a regra na tela de cadastro e na troca de senha |
| 5 | RS17 | `POST /auth/register` não aceita mais escolher `role` (o campo é descartado, como antes, e a tentativa é registrada). | Nenhum | Nenhuma |
| 6 | RS17 | Corpo JSON acima de **64 KB** responde 413 no envelope padrão. A foto continua com 8 MB. | Nenhum (as demandas têm no máximo ~1,2 KB de texto) | Nenhuma |
| 7 | RS02 | `DELETE /api/demandas/<id>` vira exclusão lógica. Resposta igual (200, "Demanda removida com sucesso."). A demanda some da listagem e o detalhe passa a 404. A foto deixa de ser servida (404). | Nenhum | Nenhuma |
| 8 | RS07 | Status segue a máquina de estados: `PENDING → IN_PROGRESS/REJECTED`, `IN_PROGRESS → RESOLVED/REJECTED/PENDING`; `RESOLVED` e `REJECTED` são finais. Transição inválida = **422** com `data.errors.status`. | Médio para a tela do gestor: não dá mais para ir de `PENDING` direto a `RESOLVED` nem reabrir demanda concluída. | Mostrar só as opções válidas a partir do status atual |
| 9 | Tabela 6.2 | Gestor só altera `status` e `prioridade`. Enviar `titulo`, `descricao`, `categoria`, `localizacao` ou `regiao` como gestor = **403**. Gestor não cria demanda (403), não envia foto (403) e não exclui (403). | Médio: se a tela do gestor envia o objeto inteiro no `PATCH`, passa a receber 403. | Enviar só `status`/`prioridade` no `PATCH` do gestor; esconder "nova demanda", "foto" e "excluir" para gestor |
| 10 | RS14 | Rotas novas: `DELETE /auth/me` (corpo `{"password": "...", "confirmar": true}`; 200, 400 sem confirmação, 403 senha errada) e `GET /auth/me/export` (JSON com `perfil` e `demandas`). Limite de 5 por hora por usuário. | Nenhum (rotas novas) | Ligar `FEATURE_LGPD_ACCOUNT` no app quando a API estiver publicada |
| 11 | RS14 | Depois de excluir a conta, todos os tokens da conta passam a 401 (inclusive o refresh). | Nenhum | Ao receber 200 no `DELETE /auth/me`, limpar a sessão local |
| 12 | RS06 | **Gestor só vê e altera demandas do próprio departamento.** Gestor **sem departamento não vê nenhuma** (listagem vazia, detalhe 403, métricas zeradas). Demanda sem departamento só aparece para o admin. | **Alto para os gestores atuais**: hoje nenhum tem departamento. Até a transição (criar departamentos e vincular os gestores), o painel do gestor fica vazio. | Rodar a transição **antes** do deploy chegar aos gestores (ver relatório final) |
| 13 | RS06/RS11 | `GET /api/demandas?meu_grupo=true` filtra pelo grupo do gestor autenticado. `PATCH /api/demandas/<id>` aceita `grupo_id` (só gestão, grupo ativo do mesmo departamento; senão 422). | Nenhum (opcional) | Filtro "Meu Grupo" na tela do gestor, quando houver |
| 14 | Fase 8 | Respostas de demanda e de usuário ganham `departmentId` e `groupId` (campos novos; nada foi removido). | Nenhum | Nenhuma |
| 15 | RS08/RS09 | Papel novo `admin`. O app deve tratar `role` desconhecido como sem acesso de gestão. | Baixo | Tratar `admin` como gestor (ou ocultar telas) |
