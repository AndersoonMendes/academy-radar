import { NextResponse, type NextRequest } from "next/server";

// Redireciona para /login quando não há cookie de sessão. A validade real do cookie é
// conferida pela API (401 → login), aqui só evitamos renderizar telas autenticadas à toa.
const PUBLIC_PATHS = ["/login", "/offline"];

export function middleware(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  if (PUBLIC_PATHS.some((p) => pathname.startsWith(p))) return NextResponse.next();
  if (req.cookies.has("ra_session")) return NextResponse.next();
  const url = req.nextUrl.clone();
  url.pathname = "/login";
  url.search = `?next=${encodeURIComponent(pathname + search)}`;
  return NextResponse.redirect(url);
}

export const config = {
  // Ignora API (proxy), assets do Next, service worker, manifesto e ícones.
  matcher: ["/((?!api|_next|sw.js|swe-worker|manifest.webmanifest|icons|favicon.ico|share-target).*)"],
};
