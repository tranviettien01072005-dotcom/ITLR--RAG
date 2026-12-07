// Requires a disposable migrated database, as used by the web-integration CI job.
import assert from "node:assert/strict";
import { randomBytes, randomUUID } from "node:crypto";
import { env } from "../dist/config/env.js";
import { signToken } from "../dist/middleware/auth.js";
const { fetch, URLSearchParams } = globalThis;

export async function checkAdmin(origin, pool) {
  const prior = env.isProd;
  const csrf = randomBytes(32).toString("hex");
  const createAccount = async role => (await pool.query(
    "INSERT INTO users(name,email,password_hash,role) VALUES ('Fixture',$1,'fixture',$2) RETURNING id,role,token_version",
    [randomUUID() + "@example.test", role],
  )).rows[0];
  const operator = await createAccount("admin");
  const learner = await createAccount("user");
  const account = "token=" + signToken(operator);
  const post = (path, cookies, fields) => fetch(origin + path, {
    method: "POST", redirect: "manual",
    headers: { Cookie: ["csrf=" + csrf, ...cookies].join("; "), "X-CSRF-Token": csrf },
    body: new URLSearchParams(fields),
  });
  const elevation = cookies => post("/admin/login", cookies, { passcode: env.adminPasscode });
  const role = () => pool.query("SELECT role,token_version FROM users WHERE id=$1", [learner.id]);
  const audit = () => pool.query("SELECT auth_mode,action,target_id FROM admin_audit_events WHERE actor_user_id=$1 ORDER BY id", [operator.id]);
  try {
    env.isProd = true;
    assert.equal((await elevation(["token=" + signToken(learner)])).status, 403);
    const elevated = await elevation([account]);
    assert.equal(elevated.headers.get("location"), "/admin");
    const adminCookie = elevated.headers.getSetCookie().map(v => v.split(";")[0]).find(v => v.startsWith("adm="));
    assert.ok(adminCookie);
    const cookies = [account, adminCookie];
    const setRole = role => post("/admin/user/" + learner.id + "/role", cookies, { role });
    assert.equal((await setRole("admin")).status, 302);
    assert.equal((await setRole("admin")).status, 302);
    assert.deepEqual((await role()).rows, [{role: "admin", token_version: 1}]);
    assert.deepEqual((await audit()).rows, [{auth_mode:"account", action:"user.grant_admin", target_id:learner.id}]);

    // Deliberately reject one fixture audit insert to check the role change rolls back too.
    await pool.query(`ALTER TABLE admin_audit_events ADD CONSTRAINT integration_audit_rejection
      CHECK (actor_user_id <> ${operator.id} OR action <> 'user.revoke_admin') NOT VALID`);
    try {
      assert.equal((await setRole("user")).status, 500);
      assert.deepEqual((await role()).rows, [{role: "admin", token_version: 1}]);
      assert.equal((await audit()).rowCount, 1);
    } finally {
      await pool.query("ALTER TABLE admin_audit_events DROP CONSTRAINT integration_audit_rejection");
    }
    assert.equal((await setRole("user")).status, 302);
    assert.deepEqual((await role()).rows, [{role: "user", token_version: 2}]);
    await pool.query("UPDATE users SET role='user' WHERE id=$1", [operator.id]);
    const revoked = await setRole("admin");
    assert.equal(revoked.headers.get("location"), "/admin/login");
    assert.equal((await audit()).rowCount, 2);
    assert.deepEqual((await role()).rows, [{role: "user", token_version: 2}]);
  } finally {
    env.isProd = prior;
  }
}
