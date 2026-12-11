# Status dos requisitos de segurança — linha de base (Fase 0)

Levantamento feito na `main` (commit `5b9f389`) antes de qualquer mudança da branch
`seguranca/rs-implementacao`. A versão atualizada, ao fim do trabalho, está na
seção "Status final" no fim deste arquivo.

## Testes antes das mudanças

`cd backend && python -m unittest` → **67 testes, 65 passam, 2 falham** (erros já existentes):

- `test_register.RegisterTestCase.test_register_success`
- `test_register.RegisterTestCase.test_register_duplicate_username_allowed`

Os dois esperam `data.username` na resposta do cadastro, mas o `UserResponseSchema` devolve o
nome em `data.name` (contrato usado pelo app mobile). O teste está desatualizado, não a API.
A suíte leva ~140 s porque o bcrypt usa 12 rodadas em cada login dos testes.

## `hardcode_projeto.rar`

Inspecionado fora do repositório. Contém 46 arquivos, um snapshot antigo de `frontend/`
(abril de 2026). **Nenhuma credencial real** encontrada: sem `.env`, URL de banco, chave de API,
token ou chave privada. O único dado sensível aparente é um mock de usuários com senha fictícia
(`frontend/src/services/api.ts`, senha de teste). Removido do índice com `git rm`; `*.rar` foi
para o `.gitignore`. O arquivo continua no histórico do git (ver relatório final).

## Infraestrutura existente

| Item | Existe? |
|---|---|
| `.github/` | Não |
| `render.yaml` | Não |
| `Dockerfile` | Não |
| `.env.example` (backend ou frontend) | Não |
| `.gitignore` na raiz | Não (só `backend/.gitignore` e `frontend/.gitignore`) |

## Tabela por requisito (linha de base)

| Req. | Status | Evidência |
|---|---|---|
| RS01 Registro de demanda | Parcial | Criação em `services/demandas_service.py:54-80`; sem auditoria de quem criou |
| RS02 Exclusão | Parcial | `demandas_service.py:196-217`: exclusão física (`db.session.delete`), sem registro |
| RS03 Edição | Parcial | `demandas_service.py:142-193`: sem valor anterior/novo gravado |
| RS04 Listagem | Parcial | Escopo por dono em `demandas_service.py:99-101`; sem log de acesso |
| RS05 Detalhe | Parcial | `demandas_service.py:136-137`; acesso negado não é registrado |
| RS06 Painel do gestor por departamento | Pendente | Gestor vê todas as demandas (`demandas_service.py:100`); não há departamento |
| RS07 Mudança de status | Parcial | Só gestor muda status (`demandas_service.py:157`); sem máquina de estados; gestor edita todos os campos (`:32`) |
| RS08 Papel administrador | Pendente | `commands.py:15` só tem `cidadao` e `gestor` |
| RS09 Promoção a gestor | Parcial | Só por CLI (`commands.py:18`); sem departamento nem auditoria |
| RS10 Grupos | Pendente | Não existe modelo |
| RS11 Alocação | Pendente | Não existe modelo |
| RS12 Autenticação | Parcial | JWT tipado e revogação (`middlewares/required_token.py`); 401 não gera evento de segurança |
| RS13 HTTPS | Parcial | Render/Vercel servem HTTPS; API sem HSTS; front com URL fixa (`frontend/src/services/apiClient.ts:2`) |
| RS14 LGPD / isolamento | Parcial | Cidadão só vê as próprias demandas; sem exclusão de conta, exportação, inventário |
| RS15 Rate limit | Pendente | Nenhum limitador |
| RS16 Cabeçalhos / CORS | Pendente | `config/config.py:125` `CORS(app)` aberto; sem cabeçalhos; `frontend/next.config.ts` sem `headers()` |
| RS17 Validação de entrada | Parcial | Marshmallow com limites; `/auth/update` devolve 403 (`controllers/auth_controller.py:129`); `User.update` usa `hasattr` (`models/user.py:481`); senha mínima 6; `role` no schema de cadastro (`schemas/user_schema.py:8`); 8 MB para qualquer corpo (`config.py:118`) |
| RS18 Configuração e segredos | Parcial | `SECRET_KEY` com fallback aleatório (`config.py:113`); `JWT_SECRET` citado no README mas não usado; `debug=True` fixo (`app.py:5`) |
| RS19 Disponibilidade | Pendente | `Procfile` sem parâmetros; `/health` não testa o banco (`routes/main_routes.py:565`); sem `pool_pre_ping`; sem limpeza de `token_used_list` |
| RS20 Logs e monitoramento | Pendente | `print` em `config.py:143` e `middlewares/error_handler.py:254`; sem request id, Sentry ou eventos de segurança |
| RS21 Testes de segurança | Parcial | `test_tokens.py`, `test_perfis.py` existem; sem `test_seguranca.py`, k6 ou CI |
| Entrega 2 (backup, seção 10) | Pendente | Sem scripts nem documentação |
| Entrega 3 (fornecedores e cadeia, seção 11) | Pendente | Sem dependabot, CI, SBOM; `.rar` versionado (resolvido nesta fase) |

## Onde o diagnóstico do prompt estava incompleto

Tudo o que o diagnóstico listou foi confirmado no código. Pontos adicionais:

1. **Dois testes já falhavam** antes de qualquer mudança (`test_register`, ver acima).
2. `backend/utils/error_handlers.py` é uma cópia morta de `middlewares/error_handler.py`
   (com o mesmo `print`). Nada importa esse arquivo.
3. O README cita **`SECRET_KEY` e `JWT_SECRET`**; o código só usa `SECRET_KEY`.
4. `check_db.py` (raiz) imprime e-mail de todos os usuários no terminal. Ferramenta de
   desenvolvimento; não deve ser executada contra produção.
5. `frontend/src/services/api.ts` tem `updateUserRole`, que chama uma rota inexistente
   (`/auth/users/<id>/role`).
6. Gestor também pode **excluir qualquer demanda** (`demandas_service.py:208-212`), o que vai
   além do que a tabela 6.2 permite (status e prioridade).
7. `frontend/.gitignore` ignora `.env*`, o que também ignoraria um `.env.example`.
8. O README aponta a API para `smart-city-z13w.onrender.com`; o front usa `smart-city-0r5m`.
9. `/api/insights/recife` lê dados abertos da Central 156 (Neon), não as demandas do
   sistema. O escopo por departamento (Fase 8) não se aplica a ela.
