import path from "node:path";
import type { Request, Response, NextFunction } from "express";

const MAX_PIXELS = 25_000_000;

/** Parse SOF dimensions without decoding pixels; null when no valid frame header. */
function jpegDimensions(b: Buffer): [number, number] | null {
  let i = 2;
  while (i + 9 < b.length) {
    if (b[i] !== 0xff) { i++; continue; }
    const marker = b[i + 1];
    if (marker === 0xd8 || marker === 0x01 || (marker >= 0xd0 && marker <= 0xd7)) { i += 2; continue; }
    const length = b.readUInt16BE(i + 2);
    if (length < 2) return null;
    if (marker >= 0xc0 && marker <= 0xcf && marker !== 0xc4 && marker !== 0xc8 && marker !== 0xcc) {
      const height = b.readUInt16BE(i + 5);
      const width = b.readUInt16BE(i + 7);
      return width > 0 && height > 0 ? [width, height] : null;
    }
    i += 2 + length;
  }
  return null;
}

// Files stay in request memory (not public storage) until every file passes.
export function inspectUpload(file: Express.Multer.File): string {
  const b = file.buffer;
  const ext = path.extname(file.originalname).toLowerCase();
  const invalid = () => { throw new Error("File signature, MIME or resource limit is invalid"); };
  if (!b.length || b.length > 20 * 1024 * 1024) return invalid();
  let mime = "";
  if ([".png"].includes(ext) && b.length >= 33 && b.subarray(0, 8).equals(Buffer.from("89504e470d0a1a0a", "hex")) && b.toString("ascii", 12, 16) === "IHDR") {
    if (!b.readUInt32BE(16) || !b.readUInt32BE(20) || b.readUInt32BE(16) * b.readUInt32BE(20) > 25_000_000) return invalid();
    mime = "image/png";
  } else if ([".jpg", ".jpeg"].includes(ext) && b.length > 4 && b[0] === 255 && b[1] === 216 && b[2] === 255 && b[b.length - 2] === 255 && b[b.length - 1] === 217) {
    const dims = jpegDimensions(b);
    if (!dims || dims[0] * dims[1] > MAX_PIXELS) return invalid();
    mime = "image/jpeg";
  }
  else if (ext === ".gif" && b.length >= 13 && /^GIF8[79]a$/.test(b.toString("ascii", 0, 6))) {
    if (!b.readUInt16LE(6) || !b.readUInt16LE(8) || b.readUInt16LE(6) * b.readUInt16LE(8) > 25_000_000) return invalid();
    mime = "image/gif";
  } else if (ext === ".webp" && b.length >= 20 && b.toString("ascii", 0, 4) === "RIFF" && b.toString("ascii", 8, 12) === "WEBP" && b.readUInt32LE(4) + 8 === b.length) mime = "image/webp";
  else if (ext === ".pdf" && b.subarray(0, 5).toString() === "%PDF-" && b.subarray(-1024).includes(Buffer.from("%%EOF"))) mime = "application/pdf";
  if (!mime || (file.mimetype !== mime && file.mimetype !== "application/octet-stream")) return invalid();
  return mime;
}

export function validateUploads(req: Request, res: Response, next: NextFunction): void {
  const files = [ ...(req.file ? [req.file] : []), ...Object.values(req.files || {}).flat() ] as Express.Multer.File[];
  try {
    if (files.reduce((sum, file) => sum + file.size, 0) > 20 * 1024 * 1024) throw new Error("Upload too large");
    files.forEach(file => { file.mimetype = inspectUpload(file); });
    next();
  } catch {
    files.forEach(file => file.buffer.fill(0));
    req.file = undefined; req.files = undefined;
    res.status(415).json({ error: "File không hợp lệ. Chỉ nhận ảnh raster hoặc PDF đã kiểm tra (tổng ≤ 20MB); không nhận video hay Office." });
  }
}
