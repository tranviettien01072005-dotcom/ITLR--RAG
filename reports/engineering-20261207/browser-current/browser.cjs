const assert = require('node:assert/strict');
const fs = require('node:fs');
const { chromium } = require('/home/trantien/.npm/_npx/e41f203b7505f1fb/node_modules/playwright');
(async () => {
  const browser = await chromium.launch({executablePath: '/opt/google/chrome/chrome', headless: true,
    args: ['--no-sandbox', '--disable-background-networking']});
  try {
    const page = await browser.newPage();
    const base = process.env.APP_ORIGIN;
    const errors=[], failures=[];
    page.on('pageerror', e=>errors.push(e.message));
    page.on('response', r=>{if(r.status()>=500) failures.push({url:r.url(),status:r.status()});});
    await page.route('**/*', route => new URL(route.request().url()).origin === base ? route.continue() : route.abort());
    await page.goto(base + '/register');
    await page.locator('[name=name]').fill('Catalog integration user');
    await page.locator('[name=email]').fill('e2e-'+process.env.E2E_RUN+'@example.test');
    await page.locator('[name=password]').fill(require('node:crypto').randomUUID() + '!Aa');
    await Promise.all([page.waitForURL('**/dashboard'), page.locator('form[action="/register"] button[type=submit]').click()]);
    const expectations = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
    for (const [query, expected] of Object.entries(expectations)) {
      const resultPage = await page.goto(base + query);
      assert.equal(resultPage.status(), 200);
      const links = await page.locator('.grid .card-title a').evaluateAll(nodes => nodes.map(node => node.getAttribute('href')));
      assert.deepEqual(links, expected.map(row => '/courses/' + row.item_id));
      assert.equal(links.length, expected.length);
      for (const [i, row] of expected.entries()) {
        const [navigation] = await Promise.all([
          page.waitForNavigation(),
          page.locator('.grid .card-title a').nth(i).click(),
        ]);
        assert.equal(navigation.status(), 200);
        assert.equal(page.url(), base + links[i]);
        assert.equal(await page.locator('h1').textContent(), row.title);
        assert.equal(await page.locator('a.btn-primary[target="_blank"]').getAttribute('href'), row.link);
        await page.goBack();
      }
      console.log('Chrome ' + query + ': '+expected.length+'/'+expected.length+' course details HTTP 200, correct title and canonical URL');
    }
    await page.screenshot({path:'run-'+process.env.E2E_RUN+'.png',fullPage:true});
    assert.deepEqual(errors,[]); assert.deepEqual(failures,[]);
    fs.writeFileSync('run-'+process.env.E2E_RUN+'.json',JSON.stringify({registration:true,searchAndDetails:true,pageErrors:errors,http5xx:failures}));
  } finally { await browser.close(); }
})().catch(error => {console.error(error); process.exitCode = 1;});
