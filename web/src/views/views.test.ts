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

it("preserves withdrawn enrollment history and only links to available resources", () => {
  const filename = resolve("src/views/dashboard.ejs");
  const saved = [
    { item_id: 71, title: "Archived lesson", progress: 42, status: "in_progress", available: false },
    { item_id: 72, title: "Current lesson", progress: 0, status: "saved", available: true },
  ];
  const html = ejs.render(readFileSync(filename, "utf8"), {
    saved, forYou: [], recError: false, savedIds: new Set(), path: "/dashboard",
    user: { id: 1, name: "Minh" }, csrfToken: "fixture", ASSET_VER: 1, title: "Dashboard",
  }, { filename });
  expect(html).toContain("Archived lesson");
  expect(html).toContain("42%");
  expect(html).not.toContain('href="/courses/71"');
  expect(html).toContain('href="/courses/72"');
  expect(html).toContain("Ngừng cung cấp");
});

it('links roadmap practice to its supported project', () => {
  const filename = resolve('src/views/learning.ejs');
  const html = ejs.render(readFileSync(filename, 'utf8'), {
    title: 'Learning', path: '/learning', ASSET_VER: 1, csrfToken: 'fixture', user: {id: 1, name: 'Test'},
    profile: {track:'devops', goal:'Deploy Node.js', score:0, level:'beginner'},
    track:'devops', tracks:{devops:'DevOps'}, quiz:[], assessment:null,
    roadmap:[{title:'Deploy', outcome:'Deploy', prerequisite:'Docker', suggestion:'Practice', resources:[], practice:'Deploy', deliverable:'README', estimatedMinutes:120, schedule:'Tuần 1', goalContext:'Deploy <script>unsafe</script>', projectUrl:'/journey?new=1&project=deploy-app'}],
  }, {filename});
  expect(html).toContain('href="/journey?new=1&amp;project=deploy-app"');
  expect(html).not.toContain('<script>unsafe</script>');
});

it.each(['deploy-app', 'expense-api'])('preselects the linked project %s', (selectedProject) => {
  const filename = resolve('src/views/journey.ejs');
  const html = ejs.render(readFileSync(filename, 'utf8'), {
    title:'Journey', path:'/journey', ASSET_VER:1, csrfToken:'fixture', user:{id:1,name:'Test'},
    notice:'', plan:null, profile:null, quiz:[], deploymentQuiz:[], quizVersion:'v2', selectedProject,
  }, {filename});
  expect(html).toContain(`value="${selectedProject}" selected`);
  expect(html).toContain('data-assessment-version="v2"');
});

it.each([null, { results: [] }])('keeps search controls focused on learning needs (results: %j)', (data) => {
  const filename = resolve('src/views/search.ejs');
  const html = ejs.render(readFileSync(filename, 'utf8'), {
    title: 'Search', path: '/search', ASSET_VER: 1, csrfToken: 'fixture', user: { id: 1, name: 'Test' },
    q: 'Docker', type: '', level: '', levels: ['Beginner'], minPct: 84,
    savedIds: new Set(), recError: false, data,
  }, { filename });
  expect(html).toContain('name="q"');
  expect(html).toContain('name="type"');
  expect(html).toContain('name="level"');
  expect(html).not.toContain('name="min_pct"');
  expect(html).not.toContain('type="range"');
  expect(html).not.toContain('cosine');
  expect(html).not.toContain('Mức độ tương đồng');
});
