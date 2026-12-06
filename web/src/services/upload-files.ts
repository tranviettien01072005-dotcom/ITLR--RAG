import path from "node:path";

export const PDF_EXTENSIONS: ReadonlySet<string> = new Set([".pdf"]);
export const IMAGE_EXTENSIONS: ReadonlySet<string> = new Set([".jpg", ".jpeg", ".png", ".gif", ".webp"]);

export function uploadExtension(name: string): string {
  return path.extname(name || "").toLowerCase();
}

/** Multipart filenames arrive as Latin-1 bytes; restore their original UTF-8 text. */
export function uploadName(name: string): string {
  return Buffer.from(name, "latin1").toString("utf8");
}
