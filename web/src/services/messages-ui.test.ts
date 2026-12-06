import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import vm from "node:vm";
import { expect, it } from "vitest";

class Element {
  children: Element[] = []; attrs: Record<string, string> = {}; className = "";
  textContent = ""; innerHTML = ""; value = ""; hidden = false; disabled = false;
  files: unknown[] = []; scrollTop = 0; dataset = {}; style = {};
  listeners: Record<string, () => void> = {};
  get scrollHeight() { return this.children.length * 40; }
  get firstChild() { return this.children[0]; }
  getAttribute(name: string) { return this.attrs[name] ?? null; }
  setAttribute(name: string, value: string) { this.attrs[name] = value; }
  addEventListener(name: string, fn: () => void) { this.listeners[name] = fn; }
  matches(selectors: string) { return selectors.split(",").some(s => this.className.split(" ").includes(s.trim().slice(1))); }
  appendChild(child: Element) { this.children.push(child); }
  insertBefore(child: Element, before: Element) { this.children.splice(this.children.indexOf(before), 0, child); }
  querySelectorAll(selector: string) {
    if (selector === ".dm") return this.children;
    if (selector === ".dm.me") return this.children.filter(c => c.className.includes("me"));
    return [];
  }
  querySelector(selector: string) { return this.children.find(c => selector.includes(`data-id="${c.attrs["data-id"]}"`)) ?? null; }
}
function browser(page = "messages") {
  const events: Record<string, ((event: { data: string }) => void)[]> = {};
  const connections: string[] = [], requests: { url: string; body?: string }[] = [];
  const body = new Element(); body.className = `app-theme page-${page}`; body.attrs["data-user-id"] = "1";
  const log = new Element(); log.attrs["data-user"] = "2";
  for (const [id, mine] of [[201, false], [202, true]] as const) {
    const m = new Element(); m.attrs["data-id"] = String(id); m.className = mine ? "dm me" : "dm them"; log.children.push(m);
  }
  const nodes: Record<string, Element> = {};
  if (page === "messages") {
    for (const id of ["dm-form", "dm-seen", "dm-typing", "dm-image", "dm-video", "dm-doc", "dm-input", "dm-files", "dm-older"]) nodes[id] = new Element();
    nodes["dm-form"].attrs["data-user"] = "2"; nodes["dm-log"] = log;
  }
  const context = vm.createContext({ URL, Number, Array, Date, Promise,
    setInterval() {}, clearInterval() {}, setTimeout() {},
    fetch: async (url: string, opts?: { body: string }) => {
      requests.push({ url, body: opts?.body });
      return { ok: true, json: async () => url.includes("?before=") ? {
        me: 1, messages: [{ id: 1, sender_id: 1, content: "older own" }, { id: 2, sender_id: 2, content: "older incoming" }], next_before: null,
      } : {} };
    },
    window: { matchMedia: () => ({ matches: true }), addEventListener() {},
      EventSource: class {
        constructor(url: string) { connections.push(url); }
        addEventListener(name: string, cb: (event: { data: string }) => void) { (events[name] ??= []).push(cb); }
      },
    },
    document: { body, cookie: "", getElementById: (id: string) => nodes[id] ?? null,
      querySelector: () => null, querySelectorAll: () => [], createElement: () => new Element(), addEventListener() {},
    },
  });
  // app.js checks window.EventSource then constructs it through the browser global.
  vm.runInContext("EventSource = window.EventSource", context);
  vm.runInContext(readFileSync(resolve(__dirname, "../public/app.js"), "utf8"), context);
  return { nodes, log, connections, requests, emit: (event: string, data: unknown) => events[event]?.forEach(cb => cb({ data: JSON.stringify(data) })) };
}

it("sends only rendered message IDs and prepends an older page without gaps or changing the newest read indicator", async () => {
  const ui = browser();
  const reads = () => ui.requests.filter(r => r.url.endsWith("/read")).map(r => JSON.parse(r.body!));
  expect(reads()[0]).toEqual({ ids: [201, 202] });
  ui.nodes["dm-older"].listeners.click();
  await expect.poll(() => ui.nodes["dm-older"].disabled).toBe(false);
  expect(ui.log.children.map(c => c.attrs["data-id"])).toEqual([1, 2, "201", "202"]);
  expect(ui.nodes["dm-older"].hidden).toBe(true);
  expect(reads().at(-1)).toEqual({ ids: [1, 2] });
  ui.emit("dm_read", { by: 2, ids: [1] });
  expect(ui.nodes["dm-seen"].textContent).toBe("");
  ui.emit("dm_read", { by: 2, ids: [202] });
  expect(ui.nodes["dm-seen"].textContent).toContain("Đã xem");
});

it("does not open realtime merely because a page uses the shared visual theme", () => {
  expect(browser("search").connections).toEqual([]);
  expect(browser("messages").connections).toEqual(["/api/realtime"]);
  expect(browser("u").connections).toEqual(["/api/realtime"]);
});
