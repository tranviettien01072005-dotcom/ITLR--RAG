import { Readable } from "node:stream";
import { pipeline } from "node:stream/promises";
import type { Request, Response } from "express";
import { query } from "../db/pool";

const CHUNK_BYTES = 256 * 1024;

export async function sendVideo(req: Request, res: Response, table: "posts" | "direct_messages", id: number) {
  const direct = table === "direct_messages";
  const [video] = await query<{ size: number; mime: string | null; sender_id?: number; recipient_id?: number }>(
    `SELECT octet_length(video_data) AS size, video_mime AS mime${direct ? ", sender_id, recipient_id" : ""}
       FROM ${table} WHERE id = $1 AND video_data IS NOT NULL`, [id],
  );
  if (!video) return res.status(404).send("Not found");
  if (direct && video.sender_id !== req.user!.id && video.recipient_id !== req.user!.id) {
    return res.status(403).send("Forbidden");
  }
  const total = video.size;
  const range = req.headers.range;
  const ranges = range?.startsWith("bytes=") ? req.range(total) : undefined;
  const suffix = /^bytes=-(\d+)$/.exec(range || "");
  let start = 0, end = total - 1, status = 200;
  if (suffix && Number(suffix[1]) >= total && total > 0) {
    status = 206;
  } else if (ranges === -1) {
    status = 416;
  } else if (Array.isArray(ranges) && ranges.length === 1) {
    ({ start, end } = ranges[0]);
    status = 206;
  }

  async function readChunk(offset: number) {
    const length = Math.min(CHUNK_BYTES, end - offset + 1);
    const params = [id, offset + 1, length];
    if (direct) params.push(req.user!.id);
    const [row] = await query<{ data: Buffer }>(
      `SELECT substring(video_data FROM $2 FOR $3) AS data FROM ${table}
        WHERE id = $1${direct ? " AND (sender_id = $4 OR recipient_id = $4)" : ""}`, params,
    );
    return row?.data?.length === length ? row.data : undefined;
  }

  const sendBody = status !== 416 && req.method !== "HEAD" && total > 0;
  const first = sendBody ? await readChunk(start) : undefined;
  if (sendBody && !first) return res.status(404).send("Not found");

  res.status(status).set({
    "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox; default-src 'none'",
    "Cache-Control": "private, no-store", "Content-Type": video.mime || "video/mp4", "Accept-Ranges": "bytes",
  });
  if (status === 416) return res.set("Content-Range", `bytes */${total}`).end();
  if (status === 206) res.set("Content-Range", `bytes ${start}-${end}/${total}`);
  res.set("Content-Length", String(end - start + 1));
  if (!first) return res.end();

  async function* chunks(initialChunk: Buffer) {
    yield initialChunk;
    for (let offset = start + initialChunk.length; offset <= end && !res.destroyed; offset += CHUNK_BYTES) {
      const data = await readChunk(offset);
      if (!data) throw new Error("Video changed during transfer");
      yield data;
    }
  }
  await pipeline(Readable.from(chunks(first)), res);
}
