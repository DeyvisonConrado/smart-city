# LGPD: inventário, bases legais e retenção (RS14, seção 7)

**Encarregado de dados (DPO), ponto focal:** [PREENCHER: nome e e-mail]
**Controlador:** [PREENCHER: órgão municipal responsável pelo ResolveAí]

## 1. Inventário de dados pessoais (seção 7.1)

| Dado | Onde fica | Titular | Finalidade | Base legal (art. 7º / 11) | Quem acessa |
|---|---|---|---|---|---|
| Nome (`users.username`) | PostgreSQL | Cidadão, gestor | Identificar quem registrou a demanda | Execução de políticas públicas (art. 7º, III) | O próprio titular; gestores (na demanda) |
| E-mail (`users.email`) | PostgreSQL, JWT | Cidadão, gestor | Login e identificação da conta | Execução de políticas públicas (art. 7º, III) | O próprio titular; administradores |
| Hash da senha (`users.password_hash`, bcrypt) | PostgreSQL | Todos | Autenticação | Execução de políticas públicas (art. 7º, III) | Ninguém (só verificação) |
| Push token Expo (`users.push_token`) | PostgreSQL | Cidadão | Avisar sobre mudança de status | Consentimento (art. 7º, I): o app pede a permissão de notificação | Sistema (envio automático) |
| Texto da demanda (título, descrição) | PostgreSQL (`demandas`, `texto_busca`) | Cidadão | Atender a demanda | Execução de políticas públicas (art. 7º, III) | Titular; gestores do departamento |
| Localização / endereço (`demandas.localizacao`, `regiao`) | PostgreSQL | Cidadão (pode revelar onde mora) | Localizar o problema urbano | Execução de políticas públicas (art. 7º, III) | Titular; gestores do departamento |
| Foto da demanda | Disco (`UPLOAD_FOLDER`) | Cidadão (pode conter pessoas, placas) | Evidência do problema | Execução de políticas públicas (art. 7º, III) | Quem tem a URL aleatória (ver risco residual) |
| IP e id do usuário | Logs do Render (JSON), `audit_log` | Todos | Segurança, auditoria, prevenção de fraude | Legítimo interesse / obrigação legal (art. 7º, II e IX) | Equipe técnica |
| Tokens JWT (jti revogados) | `token_used_list` | Todos | Logout e rotação | Execução de políticas públicas | Sistema |

Não há dado pessoal sensível (art. 5º, II) coletado de propósito. Fotos e descrições livres
podem conter dados de terceiros: o app deve orientar o cidadão a não fotografar pessoas.

## 2. Direitos do titular (art. 18)

| Direito | Como é atendido |
|---|---|
| Confirmação e acesso | `GET /auth/me` e `GET /api/demandas` |
| Portabilidade | `GET /auth/me/export`: perfil e demandas em JSON, sem hash de senha (limite de 5 por hora; auditado) |
| Correção | `PATCH /auth/update` (nome e senha); demandas editáveis pelo dono enquanto pendentes |
| Eliminação | `DELETE /auth/me` com `password` e `confirmar: true`: anonimiza a conta (ver seção 3) |
| Informação sobre compartilhamento | Não há compartilhamento com terceiros além dos operadores de `docs/fornecedores.md` |

## 3. Exclusão da conta (decisão 7)

`DELETE /auth/me`:
1. confere a senha atual;
2. troca nome por "Usuário removido" e e-mail por um valor aleatório `removido-<uuid>@anonimizado.invalid`
   (não é um hash do e-mail, então não dá para reverter por dicionário);
3. troca a senha por um hash de valor aleatório descartado e apaga o `push_token`;
4. revoga o token atual; os demais param de valer porque o e-mail não existe mais;
5. grava `auth.account_delete` na auditoria só com o id.

As **demandas continuam** ligadas à conta anonimizada pelo prazo de retenção, porque o
serviço público precisa do histórico. Descrição, localização e foto continuam lá: se o
titular quiser que sumam, ele exclui cada demanda pendente antes de excluir a conta, ou
pede ao DPO.

## 4. Política de retenção

| Dado | Prazo | Como é eliminado |
|---|---|---|
| Demandas ativas e de contas anonimizadas | [PREENCHER: X meses após a conclusão] | Manual, por decisão do controlador |
| Demandas em soft delete (`deleted_at`) | [PREENCHER: X meses] | `flask --app config.config:create_app purge-deleted --days N` (apaga registro e foto; **sem execução automática**) |
| Tokens revogados | 8 dias | `python -m utils.cleanup_tokens` (Cron Job diário) |
| `audit_log` | [PREENCHER: X meses] (sugestão: 5 anos, prazo de prescrição administrativa) | Manual; não há rota de exclusão |
| Logs do Render | Retenção do plano do Render | Automática pelo provedor |
| Backups | 30 dias diários, 12 meses mensais (ver `docs/continuidade.md`) | Expiração no bucket |

## 5. Segurança dos dados (art. 46)

- **Criptografia em trânsito:** HTTPS (Render/Vercel) e HSTS (RS13, RS16).
- **Criptografia em repouso (risco R09, decisão 2):** criptografia de disco do provedor do
  PostgreSQL (Render) e backups criptografados com `age` antes de sair do servidor
  (`backend/scripts/backup_db.py`). Não há criptografia de campo no aplicativo: o
  `texto_busca` guarda título, descrição e localização normalizados em texto puro para a
  busca funcionar.
- **Senhas:** bcrypt com salt (custo 12). O documento da Unidade 1 fala em SHA-256; bcrypt é
  mais forte e o texto do documento deve ser corrigido.
- **Controle de acesso:** cidadão só vê as próprias demandas; gestor só as do seu departamento.
- **Logs sem dado pessoal:** os logs de acesso registram ids e papéis, nunca e-mail, senha,
  token, corpo da requisição ou termo de busca.

## 6. Riscos residuais aceitos

| Risco | Situação |
|---|---|
| Fotos acessíveis por URL com nome aleatório (sem token) | Aceito: o `<Image>` do app não envia token. A URL é um UUID de 128 bits. |
| Token do front web em `localStorage` | Aceito: migrar para cookie `HttpOnly` fica para depois. |
| Enumeração de títulos de demanda (título único) | Aceito (decisão 1). |
| Demandas de contas anonimizadas mantêm texto livre e foto | Aceito pelo prazo de retenção (seção 3). |
