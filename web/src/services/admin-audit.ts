import type { Request, Response, NextFunction } from "express";
import { env } from "../config/env";
import { hasAdminAccess } from "../middleware/auth";
import type { QueryFn } from "../db/pool";

export class OperatorRevoked extends Error {}

/** Hold the current production role through commit, including after file extraction. */
export async function lockOperator(q: QueryFn, req: Request) {
  if (!env.isProd) return;
  const user = req.user;
  if (user?.role !== "admin" || !(await q(
    "SELECT id FROM users WHERE id=$1 AND role='admin' AND token_version=$2 FOR SHARE",
    [user.id, user.token_version],
  )).length) throw new OperatorRevoked();
}

export async function recordAdminAction(q: QueryFn, req: Request, action: string, targetId: number, accountSession = false) {
  await q(
    "INSERT INTO admin_audit_events(actor_user_id,auth_mode,action,target_id) VALUES ($1,$2,$3,$4)",
    [req.user?.id ?? null, env.isProd || accountSession ? "account" : "local_passcode", action, targetId],
  );
}

/** Ordinary account routes grant moderation privileges only to an elevated operator in production. */
export function canModerate(req: Request): boolean {
  return req.user?.role === "admin" && (!env.isProd || hasAdminAccess(req));
}

export function handleOperatorRevocation(err: unknown, _req: Request, res: Response, next: NextFunction) {
  if (err instanceof OperatorRevoked) res.status(403).json({ error: "Phiên quản trị đã thay đổi." });
  else next(err);
}
