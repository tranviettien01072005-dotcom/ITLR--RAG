import { expect, it } from "vitest";
import { inspectUpload, validateUploads } from "./uploads";
const file = (name: string, mime: string, data: Buffer) => ({ originalname: name, mimetype: mime, buffer: data, size: data.length }) as Express.Multer.File;
it("rejects HTML disguised as a PNG", () => {
  expect(() => inspectUpload(file("photo.png", "image/png", Buffer.from("<script>alert(1)</script>")))).toThrow();
});
it("rejects MIME mismatches", () => {
  expect(() => inspectUpload(file("image.png", "text/html", Buffer.from("89504e470d0a1a0a", "hex")))).toThrow();
});
it("identifies PNG from bytes rather than client headers", () => {
  const png = Buffer.alloc(33); Buffer.from("89504e470d0a1a0a", "hex").copy(png); png.write("IHDR", 12); png.writeUInt32BE(10, 16); png.writeUInt32BE(10, 20);
  expect(inspectUpload(file("image.png", "image/png", png))).toBe("image/png");
});
it("quarantines invalid files before invoking the route", () => {
  const req = { file: file("bad.pdf", "application/pdf", Buffer.from("html")) };
  let status = 0, next = false;
  const res = { status(n: number) { status = n; return this; }, json() {} };
  validateUploads(req as never, res as never, (() => { next = true; }) as never);
  expect(status).toBe(415); expect(next).toBe(false); expect(req.file).toBeUndefined();
});
function jpeg(width: number, height: number): Buffer {
  const sof = Buffer.from([0xff, 0xc0, 0x00, 0x11, 0x08, 0, 0, 0, 0, 0x03, 1, 0x22, 0, 2, 0x11, 1, 3, 0x11, 1]);
  sof.writeUInt16BE(height, 5); sof.writeUInt16BE(width, 7);
  return Buffer.concat([Buffer.from([0xff, 0xd8]), sof, Buffer.from([0xff, 0xd9])]);
}
it("accepts a normal JPEG and rejects a decompression bomb by declared dimensions", () => {
  expect(inspectUpload(file("ok.jpg", "image/jpeg", jpeg(800, 600)))).toBe("image/jpeg");
  expect(() => inspectUpload(file("bomb.jpg", "image/jpeg", jpeg(20000, 20000)))).toThrow();
});
it("rejects oversized Office entries before inflation", () => {
  const zip = Buffer.alloc(31); zip.writeUInt32LE(0x04034b50, 0); zip.writeUInt32LE(30_000_000, 22);
  expect(() => inspectUpload(file("bomb.docx", "application/octet-stream", zip))).toThrow();
});
it("rejects legacy Office and active SVG formats", () => {
  expect(() => inspectUpload(file("macro.xls", "application/vnd.ms-excel", Buffer.from("d0cf11e0a1b11ae1", "hex")))).toThrow();
  expect(() => inspectUpload(file("avatar.svg", "image/svg+xml", Buffer.from("<svg onload='alert(1)'/>")))).toThrow();
});
