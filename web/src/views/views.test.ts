import { createRequire } from "node:module";
import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, it } from "vitest";

it("EJS views avoid javascript: URLs blocked by the CSP", () => {
  const root = resolve("src/views");
  const offenders = (readdirSync(root, { recursive: true }) as string[])
    .filter((name) => name.endsWith(".ejs"))
    .filter((name) =>
      /href\s*=\s*["']?\s*javascript:/i.test(readFileSync(resolve(root, name), "utf8")),
    );
  expect(offenders).toEqual([]);
});

const ejs = createRequire(resolve("package.json"))("ejs") as {
  render(template: string, locals: Record<string, unknown>, options: { filename: string }): string;
};

it.each(["/dashboard", "/", "/search", "/learning", "/chat", "/blog", "/friends", "/messages"])(
  "renders the shared workspace and current navigation for %s",
  (path) => {
    const filename = resolve("src/views/partials/header.ejs");
    const html = ejs.render(readFileSync(filename, "utf8"), {
      title: "Learning", path, ASSET_VER: 1, csrfToken: "fixture",
      user: { id: 1, name: "Minh Anh" },
    }, { filename });
    expect(html).toContain("app-workspace");
    expect(html).toContain('/workspace.css?v=1');
    expect(html).toContain('id="workspace-content" tabindex="-1"');
    expect(html).toContain(`href="${path}" class="active" aria-current="page"`);
    expect(html.match(/aria-current="page"/g)).toHaveLength(1);
    expect(html).toContain('action="/logout"');
    expect(html).toContain('name="_csrf"');
  },
);

it("renders themed authentication without the user sidebar", () => {
  const filename = resolve("src/views/partials/header.ejs");
  const html = ejs.render(readFileSync(filename, "utf8"), {
    title: "Login", path: "/login", ASSET_VER: 1, user: null,
  }, { filename });
  expect(html).toContain("app-theme");
  expect(html).toContain('/workspace.css?v=1');
  expect(html).not.toContain('class="dash-sidebar"');
  expect(html).toContain('href="/login"');
});
