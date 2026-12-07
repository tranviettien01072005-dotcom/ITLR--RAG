const assert=require('node:assert/strict');
const fs=require('node:fs');
const crypto=require('node:crypto');
const {Pool}=require('/home/trantien/ITLR--RAG/web/node_modules/pg');
const {chromium}=require('/home/trantien/.npm/_npx/e41f203b7505f1fb/node_modules/playwright');
(async()=>{
 const pool=new Pool({connectionString:process.env.DATABASE_URL});
 const browser=await chromium.launch({executablePath:'/usr/bin/google-chrome',headless:true,args:['--no-sandbox','--disable-background-networking']});
 const base=process.env.APP_ORIGIN,run=process.env.E2E_RUN;
 const errors=[],failures=[],checks=[];
 const contexts=[];
 async function user(label){
  const context=await browser.newContext();contexts.push(context);const page=await context.newPage();
  page.on('pageerror',e=>errors.push(e.message));page.on('response',r=>{if(r.status()>=500)failures.push({url:new URL(r.url()).pathname,status:r.status()});});
  page.on('dialog',d=>d.accept('Hello from local E2E'));
  const email=`social-${run}-${label}@example.test`,password=crypto.randomUUID()+'!Aa';
  await page.goto(base+'/register');await page.locator('[name=name]').fill('Social '+label);await page.locator('[name=email]').fill(email);await page.locator('[name=password]').fill(password);
  await Promise.all([page.waitForURL('**/dashboard'),page.locator('form[action="/register"] button[type=submit]').click()]);
  const {rows}=await pool.query('SELECT id FROM users WHERE email=$1',[email]);
  return {page,context,email,password,id:rows[0].id};
 }
 async function login(u,password=u.password){await u.page.goto(base+'/login');await u.page.locator('[name=email]').fill(u.email);await u.page.locator('[name=password]').fill(password);await Promise.all([u.page.waitForURL('**/dashboard'),u.page.locator('form[action="/login"] button[type=submit]').click()]);}
 async function logout(u){await u.page.goto(base+'/account');await Promise.all([u.page.waitForURL('**/login?next=*'),u.page.locator('form[action="/logout"] button').first().click()]);}
 try{
  const a=await user('Alice'),b=await user('Bob');checks.push('register two users');
  await logout(a);await login(a);checks.push('logout/login');
  await a.page.goto(base+'/account');await a.page.locator('form[action="/account/profile"] [name=name]').fill('Alice Updated');await Promise.all([a.page.waitForNavigation(),a.page.locator('form[action="/account/profile"] button').click()]);await a.page.reload();assert.equal(await a.page.locator('form[action="/account/profile"] [name=name]').inputValue(),'Alice Updated');checks.push('profile persists after reload');
  await a.page.goto(base+'/u/'+b.id);await a.page.locator('[data-act=request]').click();
  await a.page.locator('.modal-input').fill('Local friendship test');await Promise.all([a.page.waitForResponse(r=>r.url().endsWith('/api/friends/request')&&r.status()===200),a.page.locator('.modal-ok').click()]);
  await b.page.goto(base+'/friends');await Promise.all([b.page.waitForNavigation(),b.page.locator('[data-act=accept][data-user="'+a.id+'"]').click()]);await b.page.locator('a[href="/messages?u='+a.id+'"]').waitFor();checks.push('friend request/accept');
  await a.page.goto(base+'/messages?u='+b.id);const message='Message persisted '+run;await a.page.locator('#dm-input').fill(message);await a.page.locator('#dm-form button[type=submit]').click();await a.page.getByText(message,{exact:true}).waitFor();await a.page.reload();await a.page.getByText(message,{exact:true}).waitFor();await b.page.goto(base+'/messages?u='+a.id);await b.page.getByText(message,{exact:true}).waitFor();checks.push('message send/recipient/reload');
  await a.page.goto(base+'/blog');const post='Local community post '+run;await a.page.locator('#post-content').fill(post);await a.page.locator('#post-form button[type=submit]').click();await a.page.getByText(post,{exact:true}).waitFor();await a.page.reload();await a.page.getByText(post,{exact:true}).waitFor();checks.push('community post/reload');
  await logout(a);await a.page.goto(base+'/forgot');await a.page.locator('[name=email]').fill(a.email);await a.page.locator('form[action="/forgot"] button').click();await a.page.locator('.ok-box').waitFor();checks.push('forgot unavailable-mail neutral response');
  // Fixture token tests browser reset and persistence; no claim of SMTP delivery.
  const token=crypto.randomBytes(32).toString('hex'),hash=crypto.createHash('sha256').update(token).digest('hex');
  await pool.query("INSERT INTO password_resets(user_id,token_hash,expires_at) VALUES($1,$2,now()+interval '5 minutes')",[a.id,hash]);
  const replacement=crypto.randomUUID()+'!Aa';await a.page.goto(base+'/reset/'+token);await a.page.locator('[name=password]').fill(replacement);await a.page.locator('[name=confirm]').fill(replacement);await Promise.all([a.page.waitForNavigation(),a.page.locator('form[action^="/reset/"] button').click()]);await login(a,replacement);await a.page.goto(base+'/reset/'+token);assert.equal(await a.page.locator('form[action^="/reset/"]').count(),0);checks.push('fixture reset token changes password/single-use');
  await pool.query("UPDATE users SET role='admin' WHERE id=$1",[b.id]);await logout(b);await login(b);await b.page.goto(base+'/admin/login');await b.page.locator('[name=passcode]').fill(process.env.ADMIN_PASSCODE);await Promise.all([b.page.waitForURL('**/admin'),b.page.locator('form[action="/admin/login"] button').click()]);checks.push('admin elevation with fixture admin account');
  await b.page.screenshot({path:'social-'+run+'.png',fullPage:true});assert.deepEqual(errors,[]);assert.deepEqual(failures,[]);fs.writeFileSync('social-'+run+'.json',JSON.stringify({checks,pageErrors:errors,http5xx:failures,reset:'fixture token; SMTP delivery not exercised'}));console.log('PASS',run,checks.length,'browser journeys');
 }finally{await browser.close();await pool.end();}
})().catch(e=>{console.error(e);process.exitCode=1;});
