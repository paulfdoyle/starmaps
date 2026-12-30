const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const origin=process.env.ATLAS_ORIGIN||'http://127.0.0.1:8774',out=path.resolve(__dirname,'../../datasets/galaxy_atlas/verification');
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.ATLAS_BROWSER_EXECUTABLE,args:['--enable-webgl','--use-gl=angle','--use-angle='+(process.env.ATLAS_BROWSER_ANGLE||'swiftshader'),'--enable-unsafe-swiftshader']});
 const page=await browser.newPage({viewport:{width:400,height:900}});page.setDefaultTimeout(90000);const report={checks:[],errors:[]};page.on('pageerror',e=>report.errors.push(e.message));
 try{
  await page.goto(origin+'/?explorer=journeys&mission=curiosity&stereo-site=curiosity-sol0335-s8d132&journey-view=surface');await page.waitForFunction(()=>window.marsJourneyState?.ready&&marsJourneyState.stereo.traversal.alpha>.5);
  assert.equal(await page.locator('#mj-mission').inputValue(),'curiosity');assert.match(await page.locator('#mj-stereo-site option:checked').innerText(),/335/);
  await page.locator('[data-surface="detail"]').uncheck();
  const view=await page.locator('#mj-view').boundingBox(),aside=await page.locator('.mars-journeys aside').boundingBox(),header=await page.locator('.mars-journeys header').boundingBox();
  assert.ok(view.width>=398);assert.ok(view.height>=220);assert.ok(aside.y>=view.y+view.height-1);assert.ok(header.y+header.height<=view.y+1);assert.ok(aside.height>=180);
  const start=await page.evaluate(()=>marsJourneyState.distance_m);await page.locator('#mj-play').click();await page.waitForFunction(d=>marsJourneyState.distance_m>d+1,start);await page.locator('#mj-pause-look').click();await page.waitForFunction(()=>!marsJourneyState.playing);assert.equal(await page.evaluate(()=>marsJourneyState.playing),false);
  await page.screenshot({path:path.join(out,'mars-curiosity-narrow-stereo.png')});report.checks.push('400 px app pane keeps a full-width live stereo view above independently scrolling controls; route playback and pause remain usable');
  await page.setViewportSize({width:1360,height:900});await page.waitForTimeout(200);const wideView=await page.locator('#mj-view').boundingBox(),wideAside=await page.locator('.mars-journeys aside').boundingBox();assert.ok(wideView.width>900);assert.ok(wideAside.x>=wideView.x+wideView.width-1);report.checks.push('Desktop retains its side-by-side terrain and controls');
  assert.deepEqual(report.errors,[]);report.ok=true;
 }catch(error){report.ok=false;report.failure=error.stack;await page.screenshot({path:path.join(out,'mars-layout-failure.png')}).catch(()=>{});}
 await browser.close();fs.writeFileSync(path.join(out,'mars-archive-layout-report.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));if(!report.ok)process.exitCode=1;
})().catch(error=>{console.error(error);process.exitCode=1;});
