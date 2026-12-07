"""Run in the repository with both provider keys unset. Only the temporary workspace is writable."""
import csv
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess as sp
import sys
import time
import urllib.request
from contextlib import ExitStack
from pathlib import Path

root = Path.cwd()
work = Path(__file__).resolve().parent
sys.path.insert(0, str(root))
from scripts import refresh_pipeline, verify_web_catalog
from scripts.export_web_catalog import COLS
from itlr import versioning

refresh_pipeline.ROOT = work
candidate = Path(sys.argv[1])
container = 'itlr-gate-' + secrets.token_hex(5)
def available_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]
def start(stack, name, argv, cwd):
    log = stack.enter_context((work / (name+'.log')).open('w'))
    child = sp.Popen(argv, stdout=log, stderr=log, cwd=cwd)
    def stop():
        child.terminate()
        try: child.wait(timeout=10)
        except sp.TimeoutExpired:
            child.kill()
            child.wait()
    stack.callback(stop)
    return child
def ready(url, child):
    end = time.monotonic() + 180
    while time.monotonic() < end:
        if child.poll() is not None: raise RuntimeError('process exited before readiness')
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                if resp.status == 200: return
        except OSError: time.sleep(.3)
    raise RuntimeError('readiness timed out')
def sql(statement, db='postgres'):
    return sp.check_output(['docker', 'exec', container, 'psql','-XAtq','-U','postgres','-d',db,'-c',statement], text=True)
def index_fields(rows):
    indexed = {int(row['item_id']): tuple(str(row[field] or '') for field in COLS[1:]) for row in rows}
    assert len(indexed) == len(rows)
    return indexed

with ExitStack() as stack:
    for key in ('OPENAI_API_KEY','DEEPSEEK_API_KEY'):
        os.environ.pop(key, None)
    artifacts = work/'artifacts'
    version_dir = artifacts/'versions'/candidate.name
    shutil.copytree(candidate, version_dir, dirs_exist_ok=True)
    versioning.activate(artifacts,candidate.name)
    password = secrets.token_hex(24)
    apiport, webport = available_port(), available_port()
    api, web = f'http://127.0.0.1:{apiport}', f'http://127.0.0.1:{webport}'
    os.environ.update(POSTGRES_PASSWORD=password)
    sp.run(['docker','run','--rm','-d','--name',container,'-p','127.0.0.1::5432','-e','POSTGRES_PASSWORD','postgres:16-alpine'],check=True,stdout=sp.DEVNULL)
    stack.callback(lambda: sp.run(['docker','rm','-f','-v',container],stdout=sp.DEVNULL,stderr=sp.DEVNULL))
    for _ in range(100):
        if sp.run(['docker','exec',container,'pg_isready','-U','postgres'],capture_output=True).returncode == 0: break
        time.sleep(.2)
    db_port = sp.check_output(['docker','port',container,'5432/tcp'],text=True).strip().rsplit(':',1)[1]
    catalog = work/'var/data/web_items.csv'
    os.environ.update(DATABASE_URL=f'postgresql://postgres:{password}@127.0.0.1:{db_port}/postgres', ITEMS_CSV=str(catalog),
        ITLR_ARTIFACTS_DIR=str(artifacts), HF_HOME='/tmp/itlr-principal.yZHdjO/hf', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
        ITLR_AGENT_LLM='0', ITLR_DECISION_MODE='off', ITLR_LLM_LOCAL_ONLY='0', USE_OLLAMA='0', DISABLE_RERANKER='1', OMP_NUM_THREADS='1',
        MKL_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', JWT_SECRET=secrets.token_hex(32), ADMIN_PASSCODE=secrets.token_hex(20),
        SMTP_USER='', SMTP_PASS='', NODE_ENV='test', APP_ORIGIN=web, RECOMMENDER_URL=api, PORT=str(webport))
    api_process = start(stack,'api',[sys.executable,'-m','uvicorn','itlr.api.server:app','--host','127.0.0.1','--port',str(apiport)],root)
    sp.run(['npm','run','migrate'], cwd=work/'web', check=True)
    assert int(sql('SELECT count(*) FROM courses')) == 0, 'fresh migration expected'
    summary = {}
    refresh_pipeline._publish_web_catalog(version_dir, True, summary)
    assert summary['sync_web_rc'] == summary['verify_rc'] == summary['export_rc'] == 0
    src = verify_web_catalog.verify_candidate(version_dir)
    with catalog.open(newline='') as f: exported = list(csv.DictReader(f))
    columns = ','.join(COLS)
    statement = f'SELECT json_agg(t ORDER BY item_id) FROM (SELECT {columns} FROM courses_available) t'
    with (work/'var/data/curated_resources.jsonl').open() as f:
        snapshots = [json.loads(line) for line in f]
    assert [r['item_id'] for r in snapshots] == [r['item_id'] for r in sorted(src, key=lambda r: int(r['item_id']))]
    bodies = {r['item_id']:r['full_text'] for r in src}
    assert all(r['full_text'] == bodies[r['item_id']] and
               hashlib.sha256(r['full_text'].encode()).hexdigest()==r['snapshot_text_sha256'] for r in snapshots)
    db = json.loads(sql(statement))
    report = verify_web_catalog.compare(src, db)
    assert report['ok'], report
    assert index_fields(src) == index_fields(exported) == index_fields(db)
    print('all',len(src),'resources across candidate/index, web CSV and PostgreSQL verified; missing=0, identity mismatches=0, metadata mismatches=0',flush=True)
    ready(api+'/ready',api_process)
    os.environ['API_ORIGIN']=api
    proxyport=available_port()
    os.environ['RECOMMENDER_URL']=f'http://127.0.0.1:{proxyport}'
    proxy_process=start(stack,'proxy',[sys.executable,str(work/'proxy.py'),str(proxyport)],work)
    ready(os.environ['RECOMMENDER_URL']+'/ready',proxy_process)
    web_process = start(stack,'web',['node','dist/server.js'],work/'web')
    ready(web+'/ready',web_process)
    expected = {}
    for path,body in [('/search?q=Python&min_pct=0',{'query':'Python','min_pct':0}),('/search?q=Python',{'query':'Python'})]:
        req=urllib.request.Request(api+'/api/search',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=60) as r: found=json.load(r)['results']
        assert 0 < len(found) <= 8 and len({h['item_id'] for h in found})==len(found), (path,len(found))
        by_id={int(r['item_id']):r for r in src}
        expected[path]=[by_id[int(hit['item_id'])] for hit in found]
        print('API',path,len(found),'distinct results',flush=True)
    expected_file=work/'expected.json'
    expected_file.write_text(json.dumps({k:[{f:r[f] for f in ('item_id','title','link')} for r in v] for k,v in expected.items()}))
    for run in (1,2):
        os.environ['E2E_RUN']=str(run)
        sp.run(['node',str(work/'browser.cjs'),str(expected_file)],cwd=work,check=True)
    sp.run(['docker','exec',container,'pg_dump','-Fc','-U','postgres','postgres'],stdout=stack.enter_context((work/'database.dump').open('wb')),check=True)
    sp.run(['docker','exec',container,'createdb','-U','postgres','restored'],check=True)
    with (work/'database.dump').open('rb') as dump:
        sp.run(['docker','exec','-i',container,'pg_restore','-U','postgres','--exit-on-error','-d','restored'],stdin=dump,check=True)
    assert index_fields(json.loads(sql(statement,'restored'))) == index_fields(db)
    print('logical backup restored into separate database, all',len(db),'resources and every projected field match',flush=True)
    print(json.dumps(dict(version=candidate.name,source_sha256=hashlib.sha256((version_dir/'catalog.csv').read_bytes()).hexdigest(),report=report)))
