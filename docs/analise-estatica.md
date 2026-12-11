# Achados de análise estática e de dependências (Fase 4, RS21)

Execução local em 11/12/2026, antes de ligar o CI. Regra: listar tudo, corrigir só o que é
trivial e do escopo de segurança desta entrega.

## pip-audit (`backend/requirements.txt`)

| Pacote | Versão | Achados | Ação |
|---|---|---|---|
| PyJWT | 2.13.0 | 15 avisos (PYSEC-2026-4140 a 4152, 4183, GHSA-pxh4-856f-4h89) | **Corrigido**: 2.15.1 |
| Werkzeug | 3.1.8 | PYSEC-2026-4312 | **Corrigido**: 3.1.9 |

Depois da atualização: **nenhuma vulnerabilidade conhecida**. 145 testes passando.

## npm audit (`frontend/`)

Antes: 22 vulnerabilidades (2 críticas, 11 altas, 8 moderadas, 1 baixa). As críticas eram
`next` (≤ 16.4.4) e `cross-spawn`; as altas incluíam `axios`, `postcss`, `sharp`, `form-data`,
`follow-redirects` e `zod`.

Correção: `next` e `eslint-config-next` 16.2.1 → 16.5.1 (mesmo major) e `npm audit fix` **sem**
`--force`. Depois: **0 vulnerabilidades**. `next build` e `eslint` sem erro.

## Bandit (backend, sem testes)

| Regra | Local | Severidade | Avaliação | Ação |
|---|---|---|---|---|
| B104 bind em todas as interfaces | `app.py` (`0.0.0.0`) | Média | Só no `python app.py` de desenvolvimento; produção usa gunicorn | Mantido |
| B105 senha fixa | `auth_service.py` (`'access'`, `'refresh'`), `auth_controller.py` | Baixa | Falso positivo: são nomes de tipo de token | Mantido |
| B110 `try/except/pass` | `middlewares/error_handler.py` (rollback no 503) | Baixa | Intencional: o 503 não pode falhar por causa do rollback | Mantido |
| B608 SQL montado com string | `services/insights_service.py` | Média | Falso positivo: só constantes (nome da tabela/coluna); valores vão por parâmetro (`%s`) | Mantido |
| B310 `urlopen` com esquema livre | `services/notificacoes_service.py` | Média | `EXPO_PUSH_URL` vem do ambiente e poderia ser `file://` | **Corrigido**: só `https://` |

Nenhum achado de severidade alta: o passo do Bandit no CI (`--severity-level high`) passa.

## eslint (frontend)

1 aviso (`'get' is defined but never used` em `src/store/demandStore.ts`), sem erro. Mantido.
