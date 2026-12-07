// A single transaction uses session-local fixtures and leaves the catalog untouched.
import assert from "node:assert/strict";
import { buildRoadmap, loadRoadmapResources } from "../dist/services/learning.js";

export async function checkLearning(pool) {
  const client = await pool.connect();
  const q = async (sql, args) => (await client.query(sql, args)).rows;
  try {
    await q("BEGIN");
    await q("CREATE TEMP TABLE courses_available AS SELECT * FROM public.courses_available WITH NO DATA");
    await q("CREATE TEMP TABLE enrollments AS SELECT * FROM public.enrollments WITH NO DATA");
    const names = ["Python basics", "Python functions", "Python testing", "CSS Beginner", "TypeScript Web",
      "Advanced backend", "Linux DevOps", "Container basic", "Linux CI/CD", "HTML intro", "Unrelated"];
    for (let count = 1; count <= 8; count++) {
      await q(`INSERT INTO courses_available(item_id,title,topics,level,platform,link,origin)
        SELECT $1*100+n, title, CASE WHEN n%2=0 THEN 'DevOps web' END,
               CASE WHEN n%2=0 THEN 'Nâng cao' ELSE 'Cơ bản' END, 'Fixture',
               'https://example.test/' || n, 'crawl:fixture'
        FROM unnest($2::text[]) WITH ORDINALITY f(title,n)`, [count,names]);
      await q("INSERT INTO enrollments(user_id,course_id,status,progress) VALUES(1,$1,'in_progress',42)", [count*100+1]);
      const rows = await q(`SELECT c.*, e.progress, e.status FROM courses_available c
        LEFT JOIN enrollments e ON c.item_id=e.course_id AND e.user_id=1`);
      for (const track of ["python", "devops", "web"]) {
        const candidates = await loadRoadmapResources(q, 1, track);
        assert.ok(candidates.length <= 18, "the candidate transfer must remain bounded across three stages");
        const result = input => buildRoadmap(track, "intermediate", input)
          .map(stage => stage.resources.map(({item_id,progress,status}) => ({item_id,progress,status})));
        assert.deepEqual(result(candidates), result(rows), track + " ranking and enrollment parity");
      }
    }
  } finally {
    await q("ROLLBACK");
    client.release();
  }
}
