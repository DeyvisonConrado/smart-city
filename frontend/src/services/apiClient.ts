import axios, { AxiosError } from 'axios';
import { useAuthStore } from '@/store/authStore';

// RS18: a URL da API vem do ambiente (NEXT_PUBLIC_API_URL, definida na Vercel).
// O fallback para localhost só vale fora de produção.
const baseURL =
  process.env.NEXT_PUBLIC_API_URL ||
  (process.env.NODE_ENV !== 'production' ? 'http://localhost:5000' : undefined);

if (!baseURL && typeof window !== 'undefined') {
  console.error('NEXT_PUBLIC_API_URL não configurada: o front não sabe onde está a API.');
}

const apiClient = axios.create({
  baseURL,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Interceptor para adicionar o token em todas as requisições
apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Rotas em que 401 significa "credenciais erradas", não "sessão expirada".
const ROTAS_DE_LOGIN = ['/auth/login', '/auth/register'];

/** Mensagem amigável para mostrar ao usuário a partir de um erro do axios. */
export function mensagemDeErro(erro: unknown, padrao: string): string {
  const e = erro as AxiosError<{ message?: string }> & { mensagemAmigavel?: string };
  return e?.mensagemAmigavel || e?.response?.data?.message || padrao;
}

apiClient.interceptors.response.use(
  (response) => response,
  (erro: AxiosError<{ message?: string }> & { mensagemAmigavel?: string }) => {
    const status = erro.response?.status;
    const rota = erro.config?.url ?? '';

    // RS12 / decisão 6: sessão expirada ou inválida. Limpa a sessão e volta ao login (sem refresh).
    if (status === 401 && !ROTAS_DE_LOGIN.some((r) => rota.includes(r))) {
      useAuthStore.getState().logout();
      erro.mensagemAmigavel = 'Sua sessão expirou. Entre novamente.';
      if (typeof window !== 'undefined' && !window.location.pathname.startsWith('/login')) {
        window.location.replace('/login');
      }
    }

    // RS15: limite de requisições. Mostra quanto tempo esperar (Retry-After, em segundos).
    if (status === 429) {
      const segundos = Number(erro.response?.headers?.['retry-after']);
      const espera =
        Number.isFinite(segundos) && segundos > 0
          ? segundos >= 60
            ? `${Math.ceil(segundos / 60)} minuto(s)`
            : `${segundos} segundo(s)`
          : 'alguns instantes';
      erro.mensagemAmigavel = `Muitas tentativas. Aguarde ${espera} e tente novamente.`;
    }

    // RS19: API ou banco fora do ar.
    if (status === 503) {
      erro.mensagemAmigavel = 'Serviço temporariamente indisponível. Tente novamente em instantes.';
    }

    // Sem resposta (rede, CORS, API fora do ar).
    if (!erro.response) {
      erro.mensagemAmigavel = 'Não foi possível conectar ao servidor. Verifique sua conexão.';
    }

    return Promise.reject(erro);
  },
);

export default apiClient;
