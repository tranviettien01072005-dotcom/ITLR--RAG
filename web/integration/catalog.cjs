// Run against a freshly migrated, disposable database (see the web-integration CI job).
async function main() {
  const { default: assert } = await import('node:assert/strict');
  const fs = await import('node:fs/promises');
  const { mkdtemp, writeFile } = fs;
  const { tmpdir } = await import('node:os');
  const path = await import('node:path');
  const { pool } = await import('../dist/db/pool.js');
  const { syncCourses } = await import('../dist/db/sync-courses.js');
  const { BASE_COLUMNS } = await import('../dist/services/catalog-csv.js');

  const dir = await mkdtemp(path.join(tmpdir(), 'catalog-regression-'));
  try {
    const csv = path.join(dir, 'catalog.csv');
    const {
      rows: [user],
    } = await pool.query(
      "INSERT INTO users(email,password_hash,name) VALUES ('catalog@example.test','fixture','Test') RETURNING id",
    );
    const id = 800002;
    await pool.query("INSERT INTO courses(item_id,title) VALUES ($1,'Original')", [id]);
    await pool.query('INSERT INTO enrollments(user_id,course_id) VALUES ($1,$2)', [user.id, id]);
    await writeFile(csv, BASE_COLUMNS + '\n800001,First,doc,,,,,,,\n800002,Replacement,doc,,,,,,,\n');
    await assert.rejects(syncCourses(csv), /identity/i);
    const { rows } = await pool.query(
      'SELECT c.title FROM enrollments e JOIN courses c ON c.item_id=e.course_id WHERE e.user_id=$1',
      [user.id],
    );
    assert.deepEqual(rows, [{ title: 'Original' }]);
    assert.equal((await pool.query('SELECT 1 FROM courses WHERE item_id=800001')).rowCount, 0);
    // Legacy blank-link rows have no external source key: identical display
    // metadata alone cannot authorize replacement of the document body.
    await writeFile(csv, BASE_COLUMNS + '\n800002,Original,,,different document,,,,,\n');
    await assert.rejects(syncCourses(csv), /identity/i);
    // PostgreSQL COPY distinguishes an unquoted NULL from an explicitly empty cell.
    // Both are the same absent metadata in the catalog format.
    await writeFile(csv, BASE_COLUMNS + '\n800002,Original,"","","","","","","",""\n');
    await syncCourses(csv);
    const { PROVENANCE_COLUMNS } = await import('../dist/services/catalog-csv.js');
    const withOrigin = BASE_COLUMNS + ',' + PROVENANCE_COLUMNS + '\n';
    const crawl = ['70', 'Crawl', 'doc', '', 'body', '', '', '', '', 'https://example.test/page'];
    await writeFile(csv, withOrigin + [...crawl, 'crawl:test', '', '', '', '', ''].join(',') + '\n');
    await syncCourses(csv);
    await writeFile(csv, withOrigin + [70, 'Before release', ...crawl.slice(2), 'crawl:test', '', '', '', '', ''].join(',') + '\n');
    await syncCourses(csv);
    assert.equal((await pool.query('SELECT title FROM courses WHERE item_id=70')).rows[0].title, 'Before release');
    await writeFile(csv, withOrigin + [...crawl, 'crawl:test', '', '', '', '', ''].join(',') + '\n');
    const release = (version) => ({ version, manifestSha256: 'a'.repeat(64) });
    await syncCourses(csv, release('original'));
    await pool.query('INSERT INTO enrollments(user_id,course_id) VALUES ($1,70)', [user.id]);
    const otherCrawl = [...crawl];
    otherCrawl[0] = '72';
    otherCrawl[9] = 'https://example.test/other';
    await writeFile(csv, withOrigin + [...otherCrawl, 'crawl:test', '', '', '', '', ''].join(',') + '\n');
    await syncCourses(csv, release('withdrawn'));
    assert.equal((await pool.query('SELECT 1 FROM courses_available WHERE item_id=70')).rowCount, 0);
    assert.equal(
      (await pool.query('SELECT 1 FROM enrollments WHERE course_id=70 AND user_id=$1', [user.id])).rowCount,
      1,
    );
    await writeFile(csv, BASE_COLUMNS + '\n' + ['71', ...crawl.slice(1)].join(',') + '\n');
    await assert.rejects(syncCourses(csv), /identity/i); // legacy header cannot alias the same URL
    await writeFile(
      csv,
      withOrigin + [70, 'Updated', ...crawl.slice(2), 'crawl:test', '', '', '', '', ''].join(',') + '\n',
    );
    await syncCourses(csv, release('restored'));
    assert.deepEqual(
      (
        await pool.query(
          'SELECT c.item_id,c.title FROM enrollments e JOIN courses c ON c.item_id=e.course_id WHERE e.user_id=$1 AND c.item_id=70',
          [user.id],
        )
      ).rows,
      [{ item_id: 70, title: 'Updated' }],
    );

    assert.equal((await pool.query('SELECT 1 FROM courses_available WHERE item_id=70')).rowCount, 1);

    const currentCrawl = [...crawl];
    currentCrawl[1] = 'Updated';
    const legacy = ['73', 'Legacy', 'doc', '', '', '', '', '', '', ''];
    const provenance = ['crawl:test', '', '', '', '', ''];
    for (const [header, row] of [
      [BASE_COLUMNS + '\n', crawl],
      [withOrigin, [...currentCrawl, 'crawl:test', '', '', 'obsolete-hash', '', '']],
      [withOrigin, ['74', ...crawl.slice(1, 9), 'https://example.test/obsolete', ...provenance]],
      [withOrigin, [...otherCrawl, ...provenance]],
    ]) {
      const unrelated = header === withOrigin ? [...legacy, 'legacy:synthetic', '', '', '', '', ''] : legacy;
      await writeFile(csv, header + unrelated.join(',') + '\n' + row.join(',') + '\n');
      await assert.rejects(syncCourses(csv), /coordinated release/i);
      assert.equal((await pool.query('SELECT 1 FROM courses WHERE item_id IN (73,74)')).rowCount, 0);
      assert.deepEqual((await pool.query("SELECT item_id,title,crawl_hash FROM courses_available WHERE origin='crawl:test'")).rows,
        [{ item_id: 70, title: 'Updated', crawl_hash: '' }]);
      assert.equal((await pool.query('SELECT version FROM catalog_sync_release')).rows[0].version, 'restored');
    }

    // The projector owns edits and withdrawal, even when a concurrent import sees an older CSV.
    const { queuePublication, flushPublications } = await import('../dist/services/catalog-publication.js');
    const { withTransaction } = await import('../dist/db/pool.js');
    const payload = { title: 'Published', description: 'A', instructor: 'Learner', platform: 'Community' };
    const key = 'community:attachment:140';
    // Legacy and CSV-only IDs at the head of the new descending sequence are occupied.
    await pool.query("INSERT INTO courses(item_id,title) VALUES (2147483647,'Enrolled legacy item')");
    await pool.query('INSERT INTO enrollments(user_id,course_id) VALUES ($1,2147483647)', [user.id]);
    await writeFile(csv, BASE_COLUMNS + '\n' + currentCrawl.join(',') + '\n800001,First,doc,,,,,,,\n2147483646,CSV only,doc,,,,,,,\n');
    await withTransaction((q) => queuePublication(q, key, payload));
    await Promise.all([flushPublications(csv), flushPublications(csv)]);
    // The upgraded CSV must still import against the enrolled crawl resource.
    await syncCourses(csv);
    const first = (await pool.query('SELECT item_id,title FROM courses WHERE origin=$1', [key])).rows;
    assert.equal(first.length, 1);
    assert.equal(first[0].item_id, 2147483645);
    assert.deepEqual(
      (
        await pool.query(
          'SELECT c.title FROM enrollments e JOIN courses c ON c.item_id=e.course_id WHERE c.item_id=2147483647 AND e.user_id=$1',
          [user.id],
        )
      ).rows,
      [{ title: 'Enrolled legacy item' }],
    );
    await pool.query('INSERT INTO enrollments(user_id,course_id) VALUES ($1,$2)', [user.id, first[0].item_id]);
    const stale = path.join(dir, 'stale.csv');
    await fs.copyFile(csv, stale);
    await Promise.all([
      withTransaction((q) => queuePublication(q, key, { ...payload, title: 'Renamed' })),
      syncCourses(csv),
    ]);
    await flushPublications(csv);
    await syncCourses(stale);
    assert.equal(
      (await pool.query('SELECT title FROM courses WHERE item_id=$1', [first[0].item_id])).rows[0].title,
      'Renamed',
    );
    await withTransaction((q) => queuePublication(q, key, null));
    await flushPublications(csv);
    assert.ok(!(await fs.readFile(csv, 'utf8')).includes(key));
    assert.equal(
      (await pool.query('SELECT 1 FROM courses_available WHERE item_id=$1', [first[0].item_id])).rowCount,
      0,
    );
    await assert.rejects(syncCourses(stale), /retired|identity/i);
    await withTransaction((q) => queuePublication(q, key, payload));
    await flushPublications(csv);
    const restored = await pool.query(
      'SELECT c.item_id,c.title FROM enrollments e JOIN courses c ON c.item_id=e.course_id WHERE e.user_id=$1 AND c.origin=$2',
      [user.id, key],
    );
    assert.deepEqual(restored.rows, [{ item_id: first[0].item_id, title: 'Published' }]);

    // A deferred error is raised at COMMIT, after rename has already succeeded.
    const crashKey = 'community:post:141';
    await withTransaction((q) => queuePublication(q, crashKey, payload));
    const beforeCommit = await fs.readFile(csv, 'utf8');
    await pool.query(`CREATE FUNCTION fail_courses_commit() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'injected courses commit failure'; END; $$;
    CREATE CONSTRAINT TRIGGER fail_courses AFTER INSERT ON courses
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.origin = 'community:post:141')
      EXECUTE FUNCTION fail_courses_commit()`);
    await assert.rejects(flushPublications(csv), /injected courses commit failure/);
    assert.equal(await fs.readFile(csv, 'utf8'), beforeCommit, 'DB commit failure must leave CSV intact');
    assert.equal((await pool.query('SELECT pending FROM catalog_publications WHERE source_key=$1', [crashKey])).rows[0].pending, true);
    await pool.query('DROP TRIGGER fail_courses ON courses');
    await pool.query(`CREATE FUNCTION fail_publication_commit() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'injected projection commit failure'; END; $$;
    CREATE CONSTRAINT TRIGGER fail_publication AFTER UPDATE ON catalog_publications
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NOT NEW.pending)
      EXECUTE FUNCTION fail_publication_commit()`);
    await assert.rejects(flushPublications(csv), /injected projection commit failure/);
    const reserved = (
      await pool.query('SELECT item_id,pending FROM catalog_publications WHERE source_key=$1', [crashKey])
    ).rows[0];
    assert.equal(reserved.pending, true);
    assert.ok((await fs.readFile(csv, 'utf8')).includes(crashKey));
    assert.equal((await pool.query('SELECT item_id FROM courses WHERE origin=$1', [crashKey])).rows[0].item_id,
      reserved.item_id, 'an acknowledgment failure leaves the DB projection available for retry');
    await pool.query('DROP TRIGGER fail_publication ON catalog_publications');
    await flushPublications(csv);
    assert.equal(
      (await pool.query('SELECT item_id FROM courses WHERE origin=$1', [crashKey])).rows[0].item_id,
      reserved.item_id,
    );
    assert.equal((await fs.readFile(csv, 'utf8')).split(crashKey).length, 2);

    // Restore an earlier copy of the actual projection after the outbox is drained.
    // Startup/retry must reconcile durable source rows, including tombstones.
    const beforeRestore = await fs.readFile(csv, 'utf8');
    await fs.copyFile(stale, csv);
    await flushPublications(csv);
    assert.equal(await fs.readFile(csv, 'utf8'), beforeRestore, 'repair a stale CSV after DB commit');

    await withTransaction(q => queuePublication(q, crashKey, null));
    await flushPublications(csv);
    const retired = await fs.readFile(csv, 'utf8');
    await writeFile(csv, beforeRestore);
    await flushPublications(csv);
    assert.equal(await fs.readFile(csv, 'utf8'), retired, 'restoring an old file cannot resurrect a tombstone');
    const alias = retired.replace(String(first[0].item_id) + ',', '66,');
    await writeFile(csv, alias);
    await assert.rejects(flushPublications(csv), /identity/, 'stale publication cannot bind one source key to a new ID');
    assert.equal(await fs.readFile(csv, 'utf8'), alias);
    await writeFile(csv, retired);
    await flushPublications(csv);

    const { submitOnce } = await import('../dist/services/catalog-publication.js');
    const run = (digest) =>
      submitOnce(
        'actor:fixture',
        'req-12345',
        digest,
        async (q) =>
          (await q("INSERT INTO posts(user_id,content) VALUES ($1,'dedup fixture') RETURNING id", [user.id]))[0],
      );
    const duplicate = await Promise.all([run('digest-a'), run('digest-a')]);
    assert.deepEqual(duplicate[0].result, duplicate[1].result);
    assert.equal(duplicate.filter((r) => r.created).length, 1);
    assert.equal((await run('digest-b')).conflict, true);
    assert.equal((await pool.query("SELECT id FROM posts WHERE content='dedup fixture'")).rowCount, 1);

    const concurrentKey = 'community:attachment:149';
    await withTransaction(q => queuePublication(q, concurrentKey, { ...payload, title: 'First version' }));
    // Simulate another writer arriving at the filesystem boundary. It must
    // acquire both the catalog row and an unrelated courses write without waiting
    // for this flush. The first flush must not acknowledge the new payload.
    const originalRename = fs.default.rename;
    fs.default.rename = async (...args) => {
      await withTransaction(async q => {
        await q("SET LOCAL lock_timeout='1s'");
        await q("INSERT INTO courses(item_id,title) VALUES (85,'Independent writer')");
        await queuePublication(q, concurrentKey, { ...payload, title: 'Second version' });
      });
      await originalRename(...args);
    };
    try {
      await flushPublications(csv);
    } finally {
      fs.default.rename = originalRename;
    }
    assert.equal((await pool.query('SELECT pending FROM catalog_publications WHERE source_key=$1', [concurrentKey])).rows[0].pending, true);
    await flushPublications(csv);
    assert.equal((await pool.query('SELECT title FROM courses WHERE origin=$1', [concurrentKey])).rows[0].title,
      'Second version');

    const { pruneSubmissionRequests } = await import('../dist/services/catalog-publication.js');
    await pool.query(`INSERT INTO catalog_submission_requests(scope,request_key,digest,created_at)
      VALUES ('actor:fixture','expired','expired',now() - interval '25 hours')`);
    assert.equal(await pruneSubmissionRequests(), 1);
    assert.deepEqual((await pool.query("SELECT request_key FROM catalog_submission_requests WHERE scope='actor:fixture'")).rows,
      [{ request_key: 'req-12345' }]);

    const { spawn, execFileSync } = await import('node:child_process');
    const { once } = await import('node:events');
    const process = await import('node:process');
    const workers = Array.from({ length: 10 }, (_, i) => `community:attachment:${300 + i}`);
    await Promise.all(
      workers.map((key) =>
        withTransaction((q) => queuePublication(q, key, { ...payload, title: '=Example', description: '@Test' })),
      ),
    );
    const code = `const {flushPublications} = require('./dist/services/catalog-publication');
    const {pool} = require('./dist/db/pool');
    flushPublications(process.argv[1]).finally(() => pool.end());`;
    await Promise.all(
      [1, 2].map(async () => {
        const child = spawn(process.execPath, ['-e', code, csv], { stdio: 'inherit' });
        assert.deepEqual(await once(child, 'exit'), [0, null]);
      }),
    );
    const occupied = await pool.query('SELECT item_id,title FROM courses WHERE origin=ANY($1::text[])', [workers]);
    assert.equal(new Set(occupied.rows.map((r) => r.item_id)).size, 10);
    assert.ok(occupied.rows.every((r) => r.title === "'=Example"));
    const after = await fs.readFile(csv, 'utf8');
    for (const source of workers) assert.equal(after.split(source).length, 2);
    const releases = path.join(dir, '.catalog.csv.releases');
    const crawlCsv = path.join(dir, 'crawl.csv');
    const snapshot = path.join(dir, 'snapshot.jsonl');
    await writeFile(
      crawlCsv,
      withOrigin.trim() +
        ',full_text\n' +
        [...currentCrawl, 'crawl:test', '', '', '', '', '', 'Fixture body'].join(',') +
        '\n',
    );
    const refresh = () =>
      execFileSync('python3', [
        '../scripts/export_web_catalog.py',
        '--source',
        crawlCsv,
        '--dest',
        csv,
        '--snapshot',
        snapshot,
        '--refresh',
      ]);
    refresh();
    const previous = await fs.readlink(path.join(releases, 'current'));
    const snapshotBefore = await fs.readFile(snapshot);
    const interrupted = 'community:attachment:315';
    await withTransaction((q) => queuePublication(q, interrupted, payload));
    const crash = spawn(
      process.execPath,
      [
        '-e',
        `
    const fs = require('node:fs').promises;
    const rename = fs.rename;
    fs.rename = async (from, to) => {
      await rename(from, to);
      if (to === process.argv[2]) process.kill(process.pid, 'SIGKILL');
    };
    ` + code,
        csv,
        path.join(releases, 'current'),
      ],
      { stdio: 'inherit' },
    );
    assert.deepEqual(await once(crash, 'exit'), [null, 'SIGKILL']);
    assert.notEqual(await fs.readlink(path.join(releases, 'current')), previous);
    assert.equal((await fs.lstat(csv)).isSymbolicLink(), true);
    assert.equal((await fs.lstat(snapshot)).isSymbolicLink(), true);
    assert.equal((await fs.readFile(csv, 'utf8')).split(interrupted).length, 2);
    assert.deepEqual(await fs.readFile(snapshot), snapshotBefore);
    assert.equal((await pool.query('SELECT 1 FROM courses WHERE origin=$1', [interrupted])).rowCount, 1);
    const saved = (
      await pool.query('SELECT pending,item_id FROM catalog_publications WHERE source_key=$1', [interrupted])
    ).rows[0];
    assert.equal(saved.pending, true);
    assert.equal(await fs.readFile(csv + '.lock', 'utf8'), '+1');
    await flushPublications(csv);
    const reconciled = (await pool.query('SELECT item_id FROM courses WHERE origin=$1', [interrupted])).rows;
    assert.deepEqual(reconciled, [{ item_id: saved.item_id }]);
    assert.deepEqual(
      (await fs.readdir(releases)).filter(name => name.startsWith('g-')),
      [await fs.readlink(path.join(releases, 'current'))],
      'retry removes generations abandoned by a killed projector',
    );
    refresh();
    await syncCourses(csv);
    assert.equal((await fs.readFile(csv, 'utf8')).split(interrupted).length, 2);
    assert.deepEqual(await fs.readFile(snapshot), snapshotBefore);
    const broken = path.join(dir, 'broken.csv');
    await writeFile(broken, 'item_id,title,unknown\n');
    await withTransaction((q) => queuePublication(q, 'community:attachment:320', payload));
    await assert.rejects(flushPublications(broken), /Unsupported/);
    assert.equal(await fs.readFile(broken, 'utf8'), 'item_id,title,unknown\n');
    await flushPublications(csv);
    const { stdout } = await import('node:process');
    stdout.write('catalog identity, retirement, retry, concurrency and enrollment checks passed\n');
  } finally {
    await pool.end();
    await fs.rm(dir, { recursive: true, force: true });
  }
}
void main();
