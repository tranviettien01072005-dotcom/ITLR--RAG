import { afterAll, beforeAll, expect, it, vi } from 'vitest';
import 'express-async-errors';
import express, { type Request, type Response, type NextFunction } from 'express';
import type { Server } from 'node:http';
import type { AddressInfo } from 'node:net';

const database = vi.hoisted(() => ({ query: vi.fn() }));
vi.mock('../db/pool', () => ({ query: database.query }));
vi.mock('../middleware/auth', () => ({
  requireAuth: (req: Request, _res: Response, next: NextFunction) => {
    req.user = { id: 1, email: 'fixture@example.org', name: 'Fixture', role: 'user' };
    next();
  },
  signToken: vi.fn(),
  setAuthCookie: vi.fn(),
}));
import { apiRouter } from './api.routes';
import { socialRouter } from './social.routes';

let server: Server;
let origin: string;
beforeAll(async () => {
  const app = express();
  app.use('/api', apiRouter);
  app.use(socialRouter);
  await new Promise<void>(resolve => { server = app.listen(0, '127.0.0.1', resolve); });
  origin = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
afterAll(async () => {
  server.closeAllConnections();
  await new Promise<void>((resolve, reject) => server.close(err => err ? reject(err) : resolve()));
});

function videoFixture(bytes: Buffer) {
  database.query.mockReset().mockImplementation(async (sql: string, params: number[]) => {
    if (sql.includes("octet_length(video_data)")) {
      return [{ size: bytes.length, mime: "video/mp4", sender_id: 1, recipient_id: 2 }];
    }
    if (sql.includes("substring(video_data")) {
      return [{ data: bytes.subarray(params[1] - 1, params[1] - 1 + params[2]) }];
    }
    throw new Error("Video query loads the entire payload");
  });
}

it.each(['/api/media/post/1/video', '/api/messages/media/1/video'])(
  'clamps oversized range end to actual bytes at %s', async path => {
    const bytes = Buffer.from('fixture-video');
    videoFixture(bytes);
    const response = await fetch(origin + path, {
      headers: { Range: 'bytes=0-999999' }, signal: AbortSignal.timeout(3000),
    });
    try {
      expect(response.status).toBe(206);
      expect(response.headers.get('content-range')).toBe(`bytes 0-${bytes.length - 1}/${bytes.length}`);
      expect(Number(response.headers.get('content-length'))).toBe(bytes.length);
      expect(Buffer.from(await response.arrayBuffer())).toEqual(bytes);
    } finally {
      if (!response.bodyUsed) await response.body?.cancel();
    }
  });

it.each(['/api/media/post/1/video', '/api/messages/media/1/video'].flatMap(path =>
  [
    { range: 'bytes=-5', status: 206, body: 'video' },
    { range: 'bytes=-999', status: 206, body: 'fixture-video' },
    { range: 'widgets=99-', status: 200, body: 'fixture-video' },
    { range: 'bytes=8-', status: 206, body: 'video' },
    { range: 'bytes=99-', status: 416, body: '' },
    { range: 'bytes=-0', status: 416, body: '' },
    { range: 'invalid', status: 200, body: 'fixture-video' },
    { range: 'bytes=0-1,5-6', status: 200, body: 'fixture-video' },
  ].map(test => ({ path, ...test }))
))('handles $range at $path', async ({ path, range, status, body }) => {
  const bytes = Buffer.from('fixture-video');
  videoFixture(bytes);
  const response = await fetch(origin + path, {
    headers: { Range: range }, signal: AbortSignal.timeout(3000),
  });
  expect(response.status).toBe(status);
  expect(await response.text()).toBe(body);
});

it.each(['/api/media/post/1/video', '/api/messages/media/1/video'])(
  'reads a large range in bounded database slices at %s', async path => {
    const chunkSize = 256 * 1024;
    const bytes = Buffer.alloc(3 * chunkSize, '0123456789abcdef');
    videoFixture(bytes);
    const end = 2 * chunkSize + 42;
    const response = await fetch(origin + path, { headers: { Range: 'bytes=17-' + end } });
    expect(response.status).toBe(206);
    expect(Buffer.compare(Buffer.from(await response.arrayBuffer()), bytes.subarray(17, end + 1))).toBe(0);
    const reads = database.query.mock.calls.filter(([sql]) => sql.includes('substring(video_data'));
    expect(reads.map(([, params]) => params.slice(1, 3))).toEqual([
      [18, chunkSize], [18 + chunkSize, chunkSize], [18 + 2 * chunkSize, 26],
    ]);
  });

it('checks DM membership before reading any video bytes', async () => {
  database.query.mockReset().mockResolvedValue([{ size: 300000, mime: 'video/mp4', sender_id: 2, recipient_id: 3 }]);
  const response = await fetch(origin + '/api/messages/media/1/video');
  expect(response.status).toBe(403);
  expect(database.query).toHaveBeenCalledTimes(1);
  expect(database.query.mock.calls[0][0]).toContain('octet_length(video_data)');
});

it('returns 404 if a video disappears between lookup and its first slice', async () => {
  database.query.mockReset().mockResolvedValueOnce([{ size: 300000, mime: 'video/mp4' }]).mockResolvedValueOnce([]);
  const response = await fetch(origin + '/api/media/post/1/video', { headers: { Range: 'bytes=0-99' } });
  expect(response.status).toBe(404);
  expect(response.headers.get('content-range')).toBeNull();
  expect(await response.text()).toBe('Not found');
});

it('aborts a partial transfer when later video slices disappear', async () => {
  database.query.mockReset().mockResolvedValueOnce([{ size: 300000, mime: 'video/mp4' }])
    .mockResolvedValueOnce([{ data: Buffer.alloc(256 * 1024) }]).mockResolvedValueOnce([]);
  const response = await fetch(origin + '/api/media/post/1/video');
  expect(response.status).toBe(200);
  await expect(response.arrayBuffer()).rejects.toThrow();
});

it.each(['attachments', 'posts'])('returns 404 if the owner loses a concurrent %s delete', async table => {
  database.query.mockReset().mockResolvedValueOnce([{ user_id: 1 }]).mockResolvedValueOnce([]);
  const response = await fetch(origin + `/api/${table}/1`, { method: 'DELETE' });
  expect(response.status).toBe(404);
  expect(database.query.mock.calls[1][0]).toMatch(/user_id = \$2 RETURNING id/);
});
