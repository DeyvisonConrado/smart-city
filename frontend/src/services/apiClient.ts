import axios from 'axios';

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

export default apiClient;
