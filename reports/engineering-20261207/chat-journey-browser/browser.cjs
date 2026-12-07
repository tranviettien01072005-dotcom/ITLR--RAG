const assert=require('node:assert/strict');
const fs=require('node:fs');
const {chromium}=require('/home/trantien/.npm/_npx/e41f203b7505f1fb/node_modules/playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:'/usr/bin/google-chrome',headless:true,args:['--no-sandbox','--disable-background-networking']});
 const context=await browser.newContext(); await context.tracing.start({screenshots:true,snapshots:true});
 const page=await context.newPage(); page.setDefaultTimeout(60000);
 const base=process.env.APP_ORIGIN, errors=[],failures=[],events=[]; let passed=false;
 page.on('pageerror',e=>errors.push(e.message)); page.on('response',r=>{if(r.status()>=500)failures.push({url:r.url(),status:r.status()});});
 try {
 await page.goto(base+'/register'); await page.locator('[name=name]').fill('Chat Journey E2E'); await page.locator('[name=email]').fill('chat-'+process.env.E2E_RUN+'@example.test'); await page.locator('[name=password]').fill(require('node:crypto').randomUUID()+'Aa!');
 await Promise.all([page.waitForURL('**/dashboard'),page.locator('form[action="/register"] button[type=submit]').click()]);
 await page.goto(base+'/chat');
 await page.locator('#chatinput').fill('How do Dockerfile parser directives work?');
 const stream=page.waitForResponse(r=>r.url().includes('/api/chat')&&r.request().method()==='POST');
 await page.locator('#chatform button[type=submit]').click(); const response=await stream; assert.equal(response.status(),200);
 await page.locator('#chatstop').waitFor({state:'hidden'});
 await page.locator('.msg.assistant .chat-answer').last().waitFor();
 const answer=await page.locator('.msg.assistant .chat-answer').last().innerText(); assert.ok(answer.length>40);
 const source=page.locator('.msg.assistant a[href^="/courses/"]').first(); await source.waitFor({state:'attached'});
 const href=await source.getAttribute('href'); const conv=page.url(); assert.match(conv,/\?c=/);
 await page.locator('.msg.assistant details summary').first().click(); await source.click(); assert.equal(page.url(),base+href); assert.equal((await page.locator('h1').innerText()).length>0,true);
 await page.goto(conv); assert.equal(await page.locator('.msg.assistant .chat-answer').last().innerText(),answer); assert.equal(await page.locator('.msg.assistant a[href^="/courses/"]').first().getAttribute('href'),href); events.push('chat SSE, source detail navigation and persisted history');
 await page.goto(base+'/journey'); await page.locator('#goal').fill('Xây API Python quản lý chi tiêu');
 for(let i=0;i<3;i++)await page.locator('[name="q'+i+'"]').first().check();
 await Promise.all([page.waitForURL('**/journey?notice=*'),page.locator('#journey-start-form button[type=submit]').click()]);
 await page.locator('#journey-submit-form').waitFor(); const task=await page.locator('[data-task-state]').getAttribute('data-task-id');
 await page.locator('#submission-content').fill('print("hello")');
 await Promise.all([page.waitForNavigation(),page.locator('#journey-submit-form button[type=submit]').click()]);
 assert.equal(await page.locator('[data-task-state]').getAttribute('data-task-state'),'needs_revision'); await page.locator('#eval-heading').waitFor(); events.push('journey start and rejected incomplete submission');
 await page.locator('#chat-message').fill('Tôi cần sửa gì trong bài nộp này?'); await page.locator('#journey-chat-form button[type=submit]').click();
 await page.locator('.journey-message-assistant').last().waitFor(); const coach=await page.locator('.journey-message-assistant .journey-answer').last().innerText(); assert.ok(coach.length>40);
 await page.reload(); assert.equal(await page.locator('[data-task-state]').getAttribute('data-task-id'),task); assert.equal(await page.locator('.journey-message-assistant .journey-answer').last().innerText(),coach); events.push('coach and persisted assessment/messages');
 assert.deepEqual(errors,[]);assert.deepEqual(failures,[]);passed=true;
 } finally {
 await page.screenshot({path:'journey-'+process.env.E2E_RUN+'.png',fullPage:true});
 fs.writeFileSync('journey-'+process.env.E2E_RUN+'.json',JSON.stringify({passed,events,pageErrors:errors,http5xx:failures},null,2));
 await context.tracing.stop({path:'trace-'+process.env.E2E_RUN+'.zip'});await browser.close();
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
