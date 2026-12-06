import { afterEach, expect, it, vi } from "vitest";
import { addClient, isOnline, liveCount, revokeUser, sendToUser } from "./realtime";

afterEach(() => { [905, 906, 907].forEach(revokeUser); vi.useRealTimers(); });

it("ends a live stream at its JWT expiry and cancels the timer on disconnect", () => {
  vi.useFakeTimers();
  const end = vi.fn();
  const res = { destroyed: false, writableEnded: false, write: vi.fn(() => true), end, once: vi.fn(), off: vi.fn() } as never;
  const remove = addClient(905, res, Date.now() + 1000);
  vi.advanceTimersByTime(999);
  expect(end).not.toHaveBeenCalled();
  vi.advanceTimersByTime(1);
  expect(end).toHaveBeenCalledOnce();
  expect(isOnline(905)).toBe(false);
  remove();
  const disconnect = addClient(906, res, Date.now() + 1000);
  disconnect();
  expect(vi.getTimerCount()).toBe(0);
});

it("refuses an already-expired stream instead of retaining an authenticated socket", () => {
  const end = vi.fn();
  addClient(907, { destroyed: false, writableEnded: false, end } as never, Date.now() - 1);
  expect(end).toHaveBeenCalledOnce();
  expect(isOnline(907)).toBe(false);
});

it("drops a slow client instead of buffering without bound", () => {
  const write = vi.fn(() => false);
  const end = vi.fn();
  const res = { destroyed: false, writableEnded: false, write, end } as never;
  addClient(901, res, Date.now() + 10000);
  expect(isOnline(901)).toBe(true);
  sendToUser(901, "post_new", { id: 1 });
  expect(write).toHaveBeenCalledTimes(1);
  expect(end).toHaveBeenCalledTimes(1);
  expect(isOnline(901)).toBe(false);
  expect(liveCount()).toBe(0);
});

it("revokes every live stream for one user without touching others", () => {
  const end = vi.fn();
  const res = { destroyed: false, writableEnded: false, write: vi.fn(() => true), end } as never;
  addClient(903, res, Date.now() + 10000);
  addClient(904, res, Date.now() + 10000);
  revokeUser(903);
  expect(end).toHaveBeenCalledTimes(1);
  expect(isOnline(903)).toBe(false);
  expect(isOnline(904)).toBe(true);
  revokeUser(904);
});

it("removes a client whose socket already ended", () => {
  const res = { destroyed: true, writableEnded: true, write: vi.fn(), end: vi.fn() } as never;
  addClient(902, res, Date.now() + 10000);
  sendToUser(902, "post_new", { id: 2 });
  expect(isOnline(902)).toBe(false);
});
