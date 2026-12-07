// Run after migration, against a disposable PostgreSQL database with empty SMTP settings.
import assert from "node:assert/strict";
const { fetch } = globalThis;
import { checkAdmin } from "./admin.mjs";
import { checkLearning } from "./learning.mjs";
import { checkReadiness } from "./readiness.mjs";
import { once } from "node:events";
import { randomUUID } from "node:crypto";
import { URLSearchParams } from "node:url";
import { app } from "../dist/app.js";
import { pool } from "../dist/db/pool.js";
import { loadJourneyState } from "../dist/services/journey.js";
import { recommender } from "../dist/services/recommender.js";

const server = app.listen(0, "127.0.0.1");
try {
  await once(server, "listening");
  const origin = "http://127.0.0.1:" + server.address().port;
  await checkReadiness(origin);
  await checkLearning(pool);
  await checkAdmin(origin, pool);
  const signup = await fetch(origin + "/register");
  assert.equal(signup.status, 200);
  const csrf = signup.headers.getSetCookie().map(value => value.split(";")[0]).find(cookie => cookie.startsWith("csrf="));
  const email = randomUUID() + "@example.test";
  const headers = { Cookie: csrf, "X-CSRF-Token": csrf.slice(5) };
  const register = await fetch(origin + "/register", {
    method: "POST", headers, redirect: "manual",
    body: new URLSearchParams({ email, name: "Integration", password: randomUUID() + "!A1" }),
  });
  assert.equal(register.status, 302);
  assert.equal(register.headers.get("location"), "/dashboard");
  const token = register.headers.getSetCookie().map(value => value.split(";")[0]).find(cookie => cookie.startsWith("token="));
  const dashboard = await fetch(origin + "/dashboard", { redirect: "manual", headers: { Cookie: token } });
  assert.equal(dashboard.status, 200);
  const requests = await Promise.all(Array.from({ length: 4 }, () => fetch(origin + "/forgot", {
    method: "POST", headers, body: new URLSearchParams({ email }),
  })));
  assert.ok(requests.every(response => response.status === 200));
  const [{ id: user }] = (await pool.query("SELECT id FROM users WHERE email = $1", [email])).rows;
  assert.equal((await pool.query("SELECT id FROM password_resets WHERE user_id=$1 AND used_at IS NULL", [user])).rowCount, 1);

  const [{ id: plan }] = (await pool.query(`INSERT INTO learning_plans
    (user_id,version,project_slug,goal,level,weekly_minutes,summary,request_key)
    VALUES ($1,1,'expense-api','fixture goal','beginner',120,'Fixture','1') RETURNING id`, [user])).rows;
  const [{ id: milestone }] = (await pool.query(`INSERT INTO plan_milestones
    (plan_id,position,title,outcome) VALUES ($1,1,'Milestone','Outcome') RETURNING id`, [plan])).rows;
  const tasks = (await pool.query(`INSERT INTO plan_tasks(plan_id,milestone_id,position,slug,title,brief,deliverable,state)
    SELECT $1,$2,n,'task-'||n,'Task','Brief','Code',CASE WHEN n=1 THEN 'passed' ELSE 'in_progress' END
    FROM generate_series(1,3) n RETURNING id,position`, [plan,milestone])).rows;
  const evaluation = { outcome: "passed", summary: "Passed", execution: "not_run", analysis_mode: "static_ast",
    feedback_mode: "rule_based", limits: [], next_step: { kind: "next_task", title: "Next task", detail: "" },
    criteria: [{ id: "ok", label: "Correct", status: "pass", reason: "Fixture", required: true }] };
  for (const task of tasks) {
    const result = await pool.query(`INSERT INTO task_submissions
      (user_id,task_id,attempt,idempotency_key,content,status,evaluation)
      SELECT $1,$2,n,($2::int)::text||'-'||n,'submission','evaluated',$3 FROM generate_series(1,$4::int) n RETURNING id`,
    [user,task.id,evaluation,task.position === 1 ? 1 : 35]);
    if (task.position === 1) await pool.query("UPDATE plan_tasks SET current_submission_id=$1 WHERE id=$2", [result.rows[0].id,task.id]);
  }
  const state = await loadJourneyState(user);
  assert.equal(state.evidence.length, 1, "passed task evidence survives 70 newer submissions");
  assert.equal(state.evidence[0].submission.id, state.evidence[0].task.current_submission_id);

  const postJSON = (path, body) => fetch(origin + path, {
    method: "POST", headers: {
      ...headers, Cookie: csrf + "; " + token, "Content-Type": "application/json",
    }, body: JSON.stringify(body),
  });
  const diagnostic = await postJSON("/api/learning/diagnostic", {
    track: "web", goal: "Learn accessibility", assessment_version: "v2",
    weekly_minutes: 180, answers: [0, 2, 1, 0, 2, 1],
  });
  assert.equal(diagnostic.status, 200);
  const profile = async () => (await pool.query(
    "SELECT track, goal, score, level, weekly_minutes, survey, updated_at FROM learning_profiles WHERE user_id=$1",
    [user],
  )).rows[0];
  const saved = await profile();
  assert.equal(saved.survey.assessment_version, "v2");
  const agentPlan = recommender.agentPlan;
  recommender.agentPlan = async () => ({
    ok: true, steps: [], result: {
      project_slug: "expense-api", title: "Expense API", summary: "Build an expense API",
      assumptions: [], mode: "rule_based", resource_status: "unavailable", estimated_weeks: 1, limits: [],
      milestones: [{ position: 1, title: "Prepare", outcome: "Create a route", tasks: [{
        slug: "first-post-endpoint", title: "Create route", brief: "Add an expense route", deliverable: "main.py",
        criteria: [{ id: "route-post", label: "POST route", kind: "route", target: "POST /expenses", required: true }],
        evidence_requirements: ["decorator"], hint_ladder: ["Declare a route"], resources: [],
      }] }],
    },
  });
  try {
    const journey = await fetch(origin + "/journey?new=1&project=expense-api", { headers: { Cookie: token } });
    const journeyPage = await journey.text();
    assert.match(journeyPage, /data-assessment-version="v2"/);
    assert.equal((journeyPage.match(/class="journey-question"/g) || []).length, 12);
    const created = await postJSON("/api/journey/start", {
      goal: "Build an expense API", weekly_minutes: 120, self_rating: 1,
      answers: [0, 1, 2], request_id: randomUUID(),
    });
    assert.equal(created.status, 200, "unversioned Journey clients can still create plans");
    assert.deepEqual(await profile(), saved, "creating a plan preserves the account's v2 diagnostic and roadmap");
    const createdV2 = await postJSON("/api/journey/start", {
      goal: "Build a second expense API", weekly_minutes: 150, self_rating: 1,
      assessment_version: "v2", answers: [1, 0, 2, 1, 0, 2], request_id: randomUUID(),
    });
    assert.equal(createdV2.status, 200);
    const createdV2Id = (await createdV2.json()).plan_id;
    const activePlan = (await pool.query(
      "SELECT id, level FROM learning_plans WHERE user_id=$1 AND status='active'", [user],
    )).rows;
    assert.deepEqual(activePlan, [{ id: createdV2Id, level: "intermediate" }]);
    assert.deepEqual(await profile(), saved, "the v2 project quiz also preserves the saved learning diagnostic");
    const learning = await fetch(origin + "/learning?track=web", { headers: { Cookie: token } });
    assert.match(await learning.text(), /6\/6 tình huống/);
  } finally {
    recommender.agentPlan = agentPlan;
  }
} finally {
  server.closeAllConnections();
  await new Promise(resolve => server.close(resolve));
  await pool.end();
}
