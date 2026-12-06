import { Response } from "express";

interface Client {
  userId: number;
  res: Response;
  remove: () => void;
}

const clients = new Set<Client>();

export function addClient(userId: number, res: Response, expiresAt: number): () => void {
  if (!Number.isFinite(expiresAt) || expiresAt <= Date.now() || res.destroyed || res.writableEnded) {
    res.end();
    return () => {};
  }
  const remove = () => {
    clients.delete(c);
    clearTimeout(timer);
    res.off?.("close", remove);
  };
  const c: Client = { userId, res, remove };
  clients.add(c);
  const timer = setTimeout(() => close(c), Math.min(expiresAt - Date.now(), 2147483647));
  timer.unref();
  res.once?.("close", remove);
  return remove;
}

function close(c: Client): void {
  c.remove();
  try { c.res.end(); } catch {}
}

function write(c: Client, event: string, data: unknown): void {
  try {
    if (c.res.destroyed || c.res.writableEnded) {
      c.remove();
      return;
    }
    // A slow reader must not grow Node's writable buffer without bound: drop it and let
    // the browser reconnect via SSE's retry instead of retaining a stalled socket.
    const queued = c.res.write(`event: ${event}\n`) === false
      || c.res.write(`data: ${JSON.stringify(data)}\n\n`) === false;
    if (queued) {
      close(c);
    }
  } catch {
    close(c);
  }
}

export function revokeUser(userId: number): void {
  for (const c of clients) {
    if (c.userId !== userId) continue;
    close(c);
  }
}

export function sendToUser(userId: number, event: string, data: unknown): void {
  for (const c of clients) if (c.userId === userId) write(c, event, data);
}

export function broadcast(event: string, data: unknown, exceptUserId?: number): void {
  for (const c of clients) if (c.userId !== exceptUserId) write(c, event, data);
}

export function liveCount(): number {
  return clients.size;
}

export function isOnline(userId: number): boolean {
  for (const c of clients) if (c.userId === userId) return true;
  return false;
}
