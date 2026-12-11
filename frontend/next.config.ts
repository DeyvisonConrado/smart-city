import type { NextConfig } from "next";

// RS16: cabeçalhos de segurança do front web.
// A API fica em outro domínio (NEXT_PUBLIC_API_URL): ela precisa estar em connect-src
// (chamadas axios) e img-src (fotos das demandas).
const apiUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:5000";
const apiOrigin = (() => {
  try {
    return new URL(apiUrl).origin;
  } catch {
    return "";
  }
})();

const isDev = process.env.NODE_ENV !== "production";

// Chakra UI (Emotion) injeta estilos inline e o Next.js usa scripts inline de hidratação:
// por isso 'unsafe-inline' em style-src e script-src. 'unsafe-eval' só no modo dev (HMR).
// A fonte Inter vem do Google Fonts (globals.css).
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
  `img-src 'self' data: blob: ${apiOrigin}`.trim(),
  "font-src 'self' data: https://fonts.gstatic.com",
  `connect-src 'self' ${apiOrigin}${isDev ? " ws://localhost:* http://localhost:*" : ""}`.trim(),
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "object-src 'none'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: csp },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "no-referrer" },
  { key: "Strict-Transport-Security", value: "max-age=31536000" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  devIndicators: false,
  poweredByHeader: false,
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
