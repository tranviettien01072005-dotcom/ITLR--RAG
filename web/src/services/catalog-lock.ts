import { spawn } from "node:child_process";
import { once } from "node:events";
import { constants, promises as fs } from "node:fs";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";

/** Linux flock uses the open file description shared by Node and its child.
 * Closing the last descriptor releases the guard, including after process exit.
 * PID 1 exists in each Linux PID namespace, so legacy writers on a different
 * container will not mistake the marker for a dead process. */
export async function withCatalogLock<T>(csv: string, fn: () => Promise<T>): Promise<T> {
  await fs.mkdir(path.dirname(csv), { recursive: true });
  const guard = await fs.open(csv + ".flock", constants.O_RDONLY | constants.O_CREAT, 0o644);
  try {
    const child = spawn("flock", ["-x", "-w", "30", "3"], { stdio: ["ignore", "ignore", "ignore", guard.fd] });
    const [code] = await once(child, "exit").catch((err: NodeJS.ErrnoException) => {
      if (err.code === "ENOENT") throw new Error("Catalog CSV lock requires the flock executable");
      throw err;
    });
    if (code !== 0) throw new Error("Catalog CSV lock timeout");
    const lock = csv + ".lock";
    const deadline = Date.now() + 30_000;
    for (;;) {
      const marker = await fs.open(lock, "wx").catch((err: NodeJS.ErrnoException) => {
        if (err.code !== "EEXIST") throw err;
        return null;
      });
      if (marker) {
        try {
          await marker.writeFile("+1");
          return await fn();
        } finally {
          await marker.close();
          await fs.unlink(lock);
        }
      }
      try {
        const owner = (await fs.readFile(lock, "utf8")).trim();
        // A signed marker can only be owned under the flock we now hold.
        // Container PID 1 (or any other recycled PID) is irrelevant here.
        if (/^\+[0-9]+$/.test(owner)) { await fs.unlink(lock); continue; }
        if (Date.now() - (await fs.stat(lock)).mtimeMs > 30_000) {
          const pid = Number(owner);
          let alive = Number.isSafeInteger(pid) && pid > 0;
          if (alive) {
            try { process.kill(pid, 0); }
            catch (err) {
              if ((err as NodeJS.ErrnoException).code !== "ESRCH") throw err;
              alive = false;
            }
          }
          if (!alive) { await fs.unlink(lock); continue; }
        }
      } catch (err) {
        if ((err as NodeJS.ErrnoException).code !== "ENOENT") throw err;
      }
      if (Date.now() >= deadline) throw new Error("Catalog CSV lock timeout");
      await delay(25);
    }
  } finally {
    await guard.close();
  }
}
