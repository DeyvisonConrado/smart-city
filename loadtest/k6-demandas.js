// Testes 8 e 9 da seção 9.6 (RS15, RS19): carga e excesso de um só IP.
//
// NÃO EXECUTE CONTRA PRODUÇÃO. Use a API local ou um ambiente de homologação.
//
//   k6 run -e BASE_URL=http://localhost:5000 -e EMAIL=teste@example.com -e SENHA='Senha@123' loadtest/k6-demandas.js
//
// Cenário "carga" (teste 9): 50 usuários virtuais por 2 min em GET /api/demandas.
//   Cada VU envia um X-Forwarded-For próprio para simular clientes distintos. Isso só funciona
//   com a API acessada diretamente (TRUSTED_PROXY_COUNT=1, sem proxy na frente). Atrás de um
//   proxy real, o valor enviado é ignorado; nesse caso, rode a carga com RATELIMIT_ENABLED=0 no
//   ambiente de homologação e o cenário de excesso em outra execução.
// Cenário "excesso" (teste 8): um único IP acima de 120 req/min; espera-se 429 com Retry-After.
import http from 'k6/http';
import { check } from 'k6';
import { Counter } from 'k6/metrics';

const BASE_URL = (__ENV.BASE_URL || 'http://localhost:5000').replace(/\/$/, '');
const EMAIL = __ENV.EMAIL;
const SENHA = __ENV.SENHA;

if (/onrender\.com|vercel\.app/.test(BASE_URL) && __ENV.CONFIRMO_NAO_E_PRODUCAO !== '1') {
  throw new Error('BASE_URL parece ser produção. Use homologação/local (ou defina CONFIRMO_NAO_E_PRODUCAO=1).');
}

const limitadas = new Counter('respostas_429');

export const options = {
  scenarios: {
    carga: {
      executor: 'constant-vus',
      vus: 50,
      duration: '2m',
      exec: 'carga',
    },
    excesso: {
      executor: 'constant-arrival-rate',
      rate: 5, // 5 req/s = 300 req/min, acima do limite geral de 120/min por IP
      timeUnit: '1s',
      duration: '1m',
      preAllocatedVUs: 10,
      startTime: '2m10s',
      exec: 'excesso',
    },
  },
  thresholds: {
    // Teste 9: menos de 1% de falhas e p95 abaixo de 800 ms sob carga.
    'http_req_failed{scenario:carga}': ['rate<0.01'],
    'http_req_duration{scenario:carga}': ['p(95)<800'],
    // Teste 8: o excesso é recusado com 429 (e a API não cai: só 200 ou 429).
    'checks{scenario:excesso}': ['rate>0.99'],
    respostas_429: ['count>0'],
  },
};

export function setup() {
  if (!EMAIL || !SENHA) {
    throw new Error('Defina EMAIL e SENHA de uma conta de teste (-e EMAIL=... -e SENHA=...).');
  }
  const resposta = http.post(`${BASE_URL}/auth/login`, JSON.stringify({ email: EMAIL, password: SENHA }), {
    headers: { 'Content-Type': 'application/json' },
  });
  if (resposta.status !== 200) {
    throw new Error(`Login falhou (${resposta.status}). Confira a conta de teste.`);
  }
  return { token: resposta.json('data.access_token') };
}

export function carga(dados) {
  const resposta = http.get(`${BASE_URL}/api/demandas?per_page=10`, {
    headers: {
      Authorization: `Bearer ${dados.token}`,
      'X-Forwarded-For': `10.50.${Math.floor(__VU / 250)}.${__VU % 250}`,
    },
  });
  check(resposta, { 'carga: status 200': (r) => r.status === 200 });
}

export function excesso(dados) {
  const resposta = http.get(`${BASE_URL}/api/demandas?per_page=1`, {
    headers: { Authorization: `Bearer ${dados.token}`, 'X-Forwarded-For': '10.99.99.99' },
  });
  if (resposta.status === 429) {
    limitadas.add(1);
  }
  check(resposta, {
    'excesso: 200 ou 429 (API de pé)': (r) => r.status === 200 || r.status === 429,
    'excesso: 429 traz Retry-After': (r) => r.status !== 429 || Boolean(r.headers['Retry-After']),
  });
}
