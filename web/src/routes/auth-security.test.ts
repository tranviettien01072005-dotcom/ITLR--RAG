import { expect, it, vi } from "vitest";
import express from "express";
import type { AddressInfo } from "node:net";
vi.mock("bcryptjs", () => ({ default: { compare: async () => true } }));
vi.mock("../config/env", () => ({ env: { appOrigin: "https://app.test", jwtSecret: "x".repeat(40) } }));
vi.mock("../db/pool", () => {
  const query = vi.fn(async (sql: string) =>
    /SELECT id FROM users|INSERT INTO password_resets/.test(sql) ? [{ id: 1 }] : []);
  return { query, withTransaction: (fn: (q: typeof query) => unknown) => fn(query) };
});
vi.mock("../services/mailer", () => ({ isMailConfigured: () => false, mailConfigured: () => false, sendResetLink: async () => false }));
import { authRouter } from "./auth.routes";
import { query } from "../db/pool";
it("does not log a reset token when SMTP is unavailable", async () => {
  const log = vi.spyOn(console, "log").mockImplementation(() => {});
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  try {
    const route = authRouter.stack.filter(layer => layer.route?.path === "/forgot").at(-1)!.route!;
    const handler = route.stack.at(-1)!.handle;
    await handler({ body: { email: "learner@example.org" } } as never, { render: () => {} } as never, (() => {}) as never);
    expect(warn).toHaveBeenCalledOnce();
    expect(JSON.stringify([...log.mock.calls, ...warn.mock.calls])).not.toMatch(/\/reset\/[a-f0-9]{64}/);
  } finally { log.mockRestore(); warn.mockRestore(); }
});

it.each(["/\\evil.example", "//evil.example"])(
  "keeps login redirects on this origin for %j", async (next) => {
    vi.mocked(query).mockResolvedValueOnce([{ id: 1, email: "learner@example.org", name: "Learner", role: "user", password_hash: "hash" }]);
    const route = authRouter.stack.filter(layer => layer.route?.path === "/login").at(-1)!.route!;
    const redirect = vi.fn();
    await route.stack.at(-1)!.handle(
      { body: { email: "learner@example.org", password: "password", next } } as never,
      { cookie: vi.fn(), redirect } as never, (() => {}) as never,
    );
    expect(new URL(redirect.mock.calls[0][0], "https://app.test").origin).toBe("https://app.test");
  },
);

it("preserves a local login destination and query", async () => {
  vi.mocked(query).mockResolvedValueOnce([{ id: 1, email: "learner@example.org", name: "Learner", role: "user", password_hash: "hash" }]);
  const route = authRouter.stack.filter(layer => layer.route?.path === "/login").at(-1)!.route!;
  const redirect = vi.fn();
  await route.stack.at(-1)!.handle(
    { body: { email: "learner@example.org", password: "password", next: "/learning?track=python" } } as never,
    { cookie: vi.fn(), redirect } as never, (() => {}) as never,
  );
  expect(redirect).toHaveBeenCalledWith("/learning?track=python");
});

it("counts reset requests even when the privacy-preserving response is 200", async () => {
  vi.mocked(query).mockClear().mockResolvedValue([]);
  const app = express();
  app.use(express.json());
  app.use((_req, res, next) => {
    res.render = () => { res.status(200).end(); };
    next();
  });
  app.use(authRouter);
  const server = app.listen(0, "127.0.0.1");
  try {
    await new Promise<void>(resolve => server.once("listening", resolve));
    const origin = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
    const reset = () => fetch(origin + "/forgot", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({email: "absent@example.org"}),
    });
    for (let index = 0; index < 20; index++) expect((await reset()).status).toBe(200);
    const blocked = await reset();
    expect(blocked.status).toBe(429);
    await blocked.arrayBuffer();
    expect(query).toHaveBeenCalledTimes(20);
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve, reject) => server.close(err => err ? reject(err) : resolve()));
  }
});
