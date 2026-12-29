/* Optional design QA: node check.cjs (requires Playwright and Chromium). */
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined,args:['--no-sandbox']});
 const page=await browser.newPage({viewport:{width:1440,height:1000},deviceScaleFactor:1});
 const errors=[];page.on('pageerror',e=>errors.push(String(e)));
 const base='file://'+path.join(__dirname,'index.html');
 const screens=['explore','learn','science','missions','rover','experiments','exhibit','presenter','audience'];
 fs.mkdirSync(path.join(__dirname,'screenshots'),{recursive:true});
 for(const mode of screens){
  await page.goto(base+'#'+mode);await page.locator('#main').waitFor();
  await page.waitForTimeout(100);
  assert(await page.locator('body').evaluate(e=>e.scrollWidth<=innerWidth+1),mode+' horizontal overflow');
  await page.screenshot({path:path.join(__dirname,'screenshots',mode+'.jpg'),type:'jpeg',quality:81,fullPage:true});
 }
 await page.goto(base+'#explore');
 await page.getByRole('button',{name:'Mars →',exact:true}).click();
 assert(await page.locator('h1').textContent()==='Explore the universe');
 assert(await page.locator('.scene h2').textContent()==='Mars');
 await page.getByRole('button',{name:'Open rover replay'}).click();
 await page.locator('#waypoint').fill('6');assert.equal(await page.locator('aside .metric strong').first().textContent(),'W07');
 await page.getByRole('button',{name:'Compare alternate route'}).click();assert.equal(await page.getByRole('button',{name:'Hide alternate route'}).getAttribute('aria-pressed'),'true');
 await page.goto(base+'#science');
 let count=await page.locator('#count').textContent();await page.locator('#parallax').fill('20');assert.notEqual(await page.locator('#count').textContent(),count);
 await page.goto(base+'#experiments');await page.locator('#orbit').fill('2');assert.match(await page.locator('#model-result').textContent(),/2.83/);
 await page.goto(base+'#learn');await page.getByRole('button',{name:'Junior Cycle',exact:true}).click();assert.equal(await page.locator('.tile').count(),2);await page.locator('.tile').first().click();await page.getByRole('button',{name:'Next step'}).click();assert.match(await page.locator('.lessonstep.active').textContent(),/Investigate/);
 await page.goto(base+'#exhibit');await page.getByRole('button',{name:'Drive a Mars rover',exact:false}).click();assert.match(await page.locator('.scene h2').textContent(),/Which route/);await page.getByRole('button',{name:'Return home'}).click();assert.equal(await page.locator('.tile').count(),6);
 await page.goto(base+'#presenter');await page.getByRole('button',{name:'Next cue'}).click();assert.match(await page.locator('.scene h2').textContent(),/Earth and Moon/);
 await page.getByRole('button',{name:'Accessibility'}).click();await page.getByRole('button',{name:'High contrast'}).click();assert(await page.locator('body').evaluate(e=>e.classList.contains('high-contrast')));await page.keyboard.press('Escape');
 await page.setViewportSize({width:390,height:844});
 for(const mode of screens){await page.goto(base+'#'+mode);await page.locator('#main').waitFor();assert(await page.locator('body').evaluate(e=>e.scrollWidth<=innerWidth+1),mode+' mobile horizontal overflow');}
 await page.goto(base+'#exhibit');await page.screenshot({path:path.join(__dirname,'screenshots','exhibit-mobile.jpg'),type:'jpeg',quality:81,fullPage:true});
 assert.deepEqual(errors,[]);
 console.log('PASS: 9 desktop and 9 mobile layouts; scene navigation, rover slider/alternate route, science filters, experiment, lessons, exhibit navigation, presenter cue and accessibility; no page errors.');
 await browser.close();
})().catch(e=>{console.error(e);process.exit(1)});
