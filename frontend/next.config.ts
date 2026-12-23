import { randomUUID } from "node:crypto";
import withSerwistInit from "@serwist/next";
import type { NextConfig } from "next";

// A API FastAPI fica atrás do proxy do Next: navegador, cookie de sessão e API
// compartilham a mesma origem (sem CORS). Ver design D3.
const API_URL = process.env.API_URL ?? "http://localhost:8000";

const withSerwist = withSerwistInit({
  swSrc: "src/app/sw.ts",
  swDest: "public/sw.js",
  // A página offline é gerada estaticamente; uma revisão por build garante cache novo.
  additionalPrecacheEntries: [{ url: "/offline", revision: randomUUID() }],
  // Em dev o service worker atrapalha o hot reload; teste o PWA com `npm run build && npm start`.
  disable: process.env.NODE_ENV === "development",
});

const nextConfig: NextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
};

export default withSerwist(nextConfig);
