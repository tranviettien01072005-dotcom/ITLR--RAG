const assert=require('node:assert/strict');
const fs=require('node:fs');
const {chromium}=require('/home/trantien/.npm/_npx/e41f203b7505f1fb/node_modules/playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:'/usr/bin/google-chrome',headless:true,args:['--no-sandbox','--disable-background-networking']});
 const context=await browser.newContext();
 const page=await context.newPage(); page.setDefaultTimeout(30000);
 const base=process.env.APP_ORIGIN, errors=[],failures=[],events=[]; let passed=false;
 const watch=p=>{p.on('pageerror',e=>errors.push(e.message));p.on('response',r=>{if(r.status()>=500)failures.push({path:new URL(r.url()).pathname,status:r.status()});});}; watch(page);
 const solutions=JSON.parse(fs.readFileSync('solutions.json'));
 try {
 await page.goto(base+'/register'); await page.locator('[name=name]').fill('Journey Progress E2E'); await page.locator('[name=email]').fill('progress-'+process.env.E2E_RUN+'@example.test'); await page.locator('[name=password]').fill(require('node:crypto').randomUUID()+'Aa!');
 await Promise.all([page.waitForURL('**/dashboard'),page.locator('form[action="/register"] button[type=submit]').click()]);
 // Start traces only after registration; raw traces remain private because session cookies are captured.
 await context.tracing.start({screenshots:true,snapshots:true});
 await page.goto(base+'/journey'); await page.locator('#goal').fill('Xây API Python quản lý chi tiêu');
 for(let i=0;i<3;i++)await page.locator('[name="q'+i+'"]').first().check();
 await Promise.all([page.waitForURL('**/journey?notice=*'),page.locator('#journey-start-form button[type=submit]').click()]);
 await page.locator('#journey-submit-form').waitFor(); const first=await page.locator('[data-task-state]').getAttribute('data-task-id');
 await page.locator('#submission-content').fill(solutions['first-post-endpoint']);
 const result=page.waitForResponse(r=>r.url().endsWith('/submit')&&r.request().method()==='POST');
 await Promise.all([page.waitForNavigation(),page.locator('#journey-submit-form button[type=submit]').click()]);
 const response=await result; assert.equal(response.status(),200);
 assert.equal(await page.locator('.journey-task.journey-state-passed').count(),1);
 assert.equal(await page.locator('[data-task-state]').getAttribute('data-task-state'),'available');
 const second=await page.locator('[data-task-state]').getAttribute('data-task-id'); assert.notEqual(second,first);
 await page.reload(); assert.equal(await page.locator('[data-task-state]').getAttribute('data-task-id'),second);
 const request=response.request(), headers=await request.allHeaders();
 const replay=await context.request.post(request.url(),{data:request.postDataJSON(),headers:{'x-csrf-token':headers['x-csrf-token']||'',origin:base}});
 assert.equal(replay.status(),200); const replayBody=await replay.json();assert.equal(replayBody.duplicate,true);assert.equal(replayBody.evaluation.outcome,'passed');const replayAgain=await context.request.post(request.url(),{data:request.postDataJSON(),headers:{'x-csrf-token':headers['x-csrf-token']||'',origin:base}});assert.equal(replayAgain.status(),200);assert.deepEqual(await replayAgain.json(),replayBody);
 await page.reload();assert.equal(await page.locator('.journey-task.journey-state-passed').count(),1);assert.equal(await page.locator('[data-task-state]').getAttribute('data-task-id'),second);
 events.push('real static rubric passed; next task available; reload persisted; exact submission replay duplicate with identical evaluation and no double advancement');
 await page.screenshot({path:'progress-'+process.env.E2E_RUN+'.png',fullPage:true});
 fs.rmSync('delay-started',{force:true});fs.writeFileSync('delay-evaluate','6 second bounded delay');
 await page.locator('#submission-content').fill(solutions['first-get-endpoint']);
 const lateResponse=page.waitForResponse(r=>r.url().endsWith('/submit')&&r.request().method()==='POST');
 await page.locator('#journey-submit-form button[type=submit]').click();
 for(let i=0;i<100&&!fs.existsSync('delay-started');i++)await new Promise(r=>setTimeout(r,50));assert.ok(fs.existsSync('delay-started'),'proxy fault injection activated');
 const cancelPage=await context.newPage();watch(cancelPage);await cancelPage.goto(base+'/journey');await cancelPage.locator('[data-cancel-run]').waitFor();
 const cancelResponse=cancelPage.waitForResponse(r=>r.url().includes('/cancel')&&r.request().method()==='POST');
 await Promise.all([cancelPage.waitForNavigation(),cancelPage.locator('[data-cancel-run]').click()]);
 assert.equal((await cancelResponse).status(),200);
 const late=await lateResponse;assert.equal(late.status(),409);assert.equal((await late.json()).error,'run_cancelled');
 fs.rmSync('delay-evaluate',{force:true});await cancelPage.reload();assert.equal(await cancelPage.locator('[data-task-state]').getAttribute('data-task-id'),second);assert.equal(await cancelPage.locator('[data-task-state]').getAttribute('data-task-state'),'in_progress');assert.equal(await cancelPage.locator('.journey-task.journey-state-passed').count(),1);assert.equal(await cancelPage.locator('[data-cancel-run]').count(),0);
 events.push('fault injection: bounded six-second upstream evaluation delay; UI cancellation; late real assessment rejected with expected 409; task remained in_progress after reload');
 await cancelPage.screenshot({path:'cancel-'+process.env.E2E_RUN+'.png',fullPage:true});await cancelPage.close();
 await page.reload();await page.locator('#submission-content').fill(solutions['first-get-endpoint']);
 await Promise.all([page.waitForNavigation(),page.locator('#journey-submit-form button[type=submit]').click()]);
 assert.equal(await page.locator('.journey-task.journey-state-passed').count(),2);await page.reload();assert.equal(await page.locator('.journey-task.journey-state-passed').count(),2);
 events.push('retry after cancellation passed real rubric and persisted two passed tasks');
 assert.deepEqual(errors,[]);assert.deepEqual(failures,[]);passed=true;
 } finally {
 fs.rmSync('delay-evaluate',{force:true});
 await page.screenshot({path:'journey-'+process.env.E2E_RUN+'.png',fullPage:true});
 fs.writeFileSync('journey-'+process.env.E2E_RUN+'.json',JSON.stringify({passed,events,pageErrors:errors,http5xx:failures},null,2));
 await context.tracing.stop({path:'private-trace-'+process.env.E2E_RUN+'.zip'});await browser.close();
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
