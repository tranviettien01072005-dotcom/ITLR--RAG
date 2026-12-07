const assert=require('node:assert/strict');const fs=require('node:fs');const {chromium}=require('/home/trantien/.npm/_npx/e41f203b7505f1fb/node_modules/playwright');
(async()=>{const browser=await chromium.launch({executablePath:'/usr/bin/google-chrome',headless:true,args:['--no-sandbox']});const context=await browser.newContext();const page=await context.newPage();page.setDefaultTimeout(30000);const errors=[],failures=[];page.on('pageerror',e=>errors.push(e.message));page.on('response',async r=>{if(r.status()>=500)failures.push({path:new URL(r.url()).pathname,status:r.status()})});const base=process.env.APP_ORIGIN;try{
 await page.goto(base+'/register');await page.locator('[name=name]').fill('Deploy journey test');await page.locator('[name=email]').fill('deploy-'+process.env.E2E_RUN+'@example.test');await page.locator('[name=password]').fill(require('node:crypto').randomUUID()+'Aa!');await Promise.all([page.waitForURL('**/dashboard'),page.locator('form[action="/register"] button[type=submit]').click()]);

 for (const width of [1440,390,320]) {
   await page.setViewportSize({width,height:900});
   for(const route of ['/dashboard','/learning','/chat','/journey']) {
     await page.goto(base+route);await page.evaluate(()=>document.fonts.ready);
     const sizes=await page.evaluate(()=>({scroll:document.documentElement.scrollWidth,inner:window.innerWidth}));
     assert.ok(sizes.scroll<=sizes.inner+1,route+' overflow at '+width+': '+JSON.stringify(sizes));
     if(width===1440||width===390)await page.screenshot({path:'ui-'+route.slice(1)+'-'+width+'-'+process.env.E2E_RUN+'.png',fullPage:true});
   }
 }
 await page.emulateMedia({reducedMotion:'reduce'});
 await page.setViewportSize({width:390,height:844});await page.goto(base+'/dashboard');
 const menu=page.locator('.dash-navigation');assert.equal(await menu.getAttribute('open'),null);
 await menu.locator('summary').click();await menu.locator('a[href="/learning"]').click();
 assert.match(page.url(),/learning/);
 await page.locator('input[name=q0]').first().focus();await page.keyboard.press('Space');
 assert.equal(await page.locator('input[name=q0]').first().isChecked(),true);
 await page.setViewportSize({width:1440,height:1000});
 await page.goto(base+'/journey');
 await page.locator('#project-slug').selectOption('expense-api');await page.locator('#goal').fill('Xây API quản lý chi tiêu');
 for(let i=0;i<3;i++)await page.locator('input[name="python-q'+i+'"]').first().check();
 await Promise.all([page.waitForURL('**/journey?notice=*'),page.locator('#journey-start-form button[type=submit]').click()]);
 assert.match(await page.locator('.journey-summary').innerText(),/expense-api/);
 await page.goto(base+'/learning?track=devops');
 await page.locator('#goal').fill('Tôi muốn thực hành deploy ứng dụng Node.js có sẵn');
 for(let i=0;i<6;i++)await page.locator('input[name="q'+i+'"][value="3"]').check();
 await Promise.all([page.waitForNavigation(),page.locator('#diagnostic-form button[type=submit]').click()]);
 const link=page.locator('a[href="/journey?new=1&project=deploy-app"]');
 await link.click();
 assert.equal(await page.locator('#project-slug').inputValue(),'deploy-app');
 await page.reload();
 assert.equal(await page.locator('#project-slug').inputValue(),'deploy-app');

 await page.locator('#goal').fill('Tôi muốn thực hành deploy ứng dụng Node.js có sẵn');
 assert.equal(await page.locator('[data-quiz-track="devops"]').isVisible(),true);
 for(let i=0;i<3;i++)await page.locator('input[name="devops-q'+i+'"]').first().check();
 await Promise.all([page.waitForURL('**/journey?notice=*'),page.locator('#journey-start-form button[type=submit]').click()]).catch(async e=>{console.log('UI_ERROR',await page.locator('#journey-message').innerText());throw e});await page.locator('#journey-submit-form').waitFor();
 assert.match(await page.locator('.journey-summary').innerText(),/deploy-app/);assert.match(await page.locator('.journey-plan').innerText(),/Docker|Đóng gói/);assert.doesNotMatch(await page.locator('.journey-plan').innerText(),/POST \/expenses|FastAPI/);
 assert.equal(await page.locator('#submission-language').inputValue(),'text');
 await page.reload();assert.match(await page.locator('.journey-summary').innerText(),/deploy-app/);
 await page.locator('#submission-content').fill('runtime: Node.js 22\nstart_command: npm start\nport: 3000\nhealth_path: /health\npersistent_data: none\n');
 await Promise.all([page.waitForNavigation(),page.locator('#journey-submit-form button[type=submit]').click()]);
 assert.equal(await page.locator('.journey-task.journey-state-passed').count(),1);
 await page.reload();assert.equal(await page.locator('.journey-task.journey-state-passed').count(),1);
 await page.screenshot({path:'deploy-'+process.env.E2E_RUN+'.png',fullPage:true});assert.deepEqual(errors,[]);assert.deepEqual(failures,[]);
 fs.writeFileSync('deploy-result-'+process.env.E2E_RUN+'.json',JSON.stringify({pass:true,mode:'real static rubric, no generation',cases:['auto deploy routing','devops quiz','no FastAPI tasks','persisted deploy project','text submission','static review passes first task','next task/reload'],page_errors:errors,http5xx:failures},null,2));console.log('DEPLOY_BROWSER_PASS',process.env.E2E_RUN);
 }finally{await browser.close()}})().catch(e=>{console.error(e);process.exitCode=1});
