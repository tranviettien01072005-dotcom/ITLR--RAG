import { expect, it } from "vitest";
import { IMAGE_EXTENSIONS, PDF_EXTENSIONS, uploadExtension, uploadName } from "./upload-files";

it.each([
  ["TAI-LIEU.PDF", ".pdf"], ["photo.JPEG", ".jpeg"], ["archive.pdf.exe", ".exe"],
  ["", ""], [".pdf", ""], ["no-extension", ""],
])("reads the final filename extension without changing the upload allowlist: %s", (name, expected) => {
  expect(uploadExtension(name)).toBe(expected);
});

it("keeps document and raster image extension policies distinct", () => {
  expect([...PDF_EXTENSIONS]).toEqual([".pdf"]);
  expect([...IMAGE_EXTENSIONS]).toEqual([".jpg", ".jpeg", ".png", ".gif", ".webp"]);
  expect(IMAGE_EXTENSIONS.has(".svg")).toBe(false);
});

it("restores Vietnamese multipart filenames while preserving ASCII names", () => {
  const name = "Tài liệu lập trình.pdf";
  expect(uploadName(Buffer.from(name, "utf8").toString("latin1"))).toBe(name);
  expect(uploadName("guide.pdf")).toBe("guide.pdf");
});
