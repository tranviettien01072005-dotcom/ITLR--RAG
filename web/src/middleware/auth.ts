import { Request, Response, NextFunction } from "express";
import crypto from "node:crypto";
import jwt from "jsonwebtoken";
import { env } from "../config/env";
import { query } from "../db/pool";

export interface AuthUser {
  id: number;
  email: string;
  name: string;
  role: "user" | "admin";
  /** Bumped on password change/reset; older JWTs stop authenticating. */
  token_version?: number;
}

declare global {
  // eslint-disable-next-line @typescript-eslint/no-namespace
  namespace Express {
    interface Request {
      user?: AuthUser;
      /** Verified JWT expiry, used to bound long-lived realtime connections. */
      authExpiresAt?: number;
    }
  }
}

const COOKIE = "token";

export function signToken(user: AuthUser): string {
  const { token_version, ...claims } = user;
  return jwt.sign({ ...claims, tv: token_version ?? 0 }, env.jwtSecret, { expiresIn: "7d" });
}

export function setAuthCookie(res: Response, token: string): void {
  res.cookie(COOKIE, token, {
    httpOnly: true,
    sameSite: "lax",
    secure: env.isProd,
    maxAge: 7 * 24 * 60 * 60 * 1000,
  });
}

export function clearAuthCookie(res: Response): void {
  res.clearCookie(COOKIE);
  res.clearCookie("adm");
}

export async function loadUser(req: Request, res: Response, next: NextFunction): Promise<void> {
  const token = req.cookies?.[COOKIE];
  let userId: number | undefined;
  let tokenVersion = 0;
  let expiresAt: number | undefined;
  if (token) {
    try {
      const payload = jwt.verify(token, env.jwtSecret) as AuthUser & { iat?: number; exp?: number; tv?: number };
      if (Number.isSafeInteger(payload.id) && payload.id > 0) {
        userId = payload.id;
        tokenVersion = Number.isSafeInteger(payload.tv) ? payload.tv! : 0;
        if (Number.isFinite(payload.exp)) expiresAt = payload.exp! * 1000;
      }
    } catch {}
  }
  if (userId !== undefined) {
    const [row] = await query<AuthUser>(
      "SELECT id, email, name, role, token_version FROM users WHERE id = $1",
      [userId],
    );
    // A password change/reset bumps token_version, so previously issued JWTs stop working.
    if (row && (row.token_version ?? 0) === tokenVersion) {
      req.user = row;
      req.authExpiresAt = expiresAt;
    }
  }
  res.locals.user = req.user || null;
  res.locals.path = req.path;
  res.locals.isAdmin = hasAdminAccess(req);
  next();
}

export const ADM_VER = 2;

/** Constant-time compare; hashing equalizes length and avoids leaking it. */
export function passcodeMatches(supplied: unknown): boolean {
  const given = crypto.createHash("sha256").update(String(supplied ?? "")).digest();
  const expected = crypto.createHash("sha256").update(env.adminPasscode).digest();
  return crypto.timingSafeEqual(given, expected);
}

export function hasAdminAccess(req: Request): boolean {
  const c = req.cookies?.adm;
  if (c) {
    try {
      const p = jwt.verify(c, env.jwtSecret) as { adm?: boolean; v?: number; uid?: number; tv?: number };
      if (p.adm !== true || p.v !== ADM_VER) return false;
      if (!env.isProd) return true;
      return req.user?.role === "admin" && p.uid === req.user.id && Number.isInteger(p.tv) && p.tv === req.user.token_version;
    } catch {}
  }
  return false;
}

export function requireAdminAccess(req: Request, res: Response, next: NextFunction): void {
  if (hasAdminAccess(req)) return next();
  res.redirect("/admin/login");
}

export function requireAuth(req: Request, res: Response, next: NextFunction): void {
  if (!req.user) {
    res.redirect("/login?next=" + encodeURIComponent(req.originalUrl));
    return;
  }
  next();
}
