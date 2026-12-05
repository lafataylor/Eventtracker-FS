import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';
import {
  LAST_CITY_STORAGE_KEY,
  redirectHyphenatedCityPath,
  rootRedirectPath,
} from './utils/locationSlug';

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;

  // "/" and "/es" used to 301 to /mexicocity in next.config. Send home-screen
  // / PWA launches to lastCity when we have it (LAF-184).
  if (
    pathname === '/' ||
    pathname === '/es' ||
    pathname === '/es/'
  ) {
    const stored = request.cookies.get(LAST_CITY_STORAGE_KEY)?.value ?? null;
    let decoded: string | null = stored;
    if (stored) {
      try {
        decoded = decodeURIComponent(stored);
      } catch {
        decoded = stored;
      }
    }
    const url = request.nextUrl.clone();
    url.pathname = rootRedirectPath(pathname, decoded);
    return NextResponse.redirect(url, 307);
  }

  const nextPath = redirectHyphenatedCityPath(pathname);
  if (!nextPath) return NextResponse.next();
  const url = request.nextUrl.clone();
  url.pathname = nextPath;
  return NextResponse.redirect(url, 308);
}

export const config = {
  matcher: [
    '/((?!_next/static|_next/image|favicon.ico|images|static|api/manifest).*)',
  ],
};
