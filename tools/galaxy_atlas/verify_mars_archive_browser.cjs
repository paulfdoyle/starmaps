const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const origin=process.env.ATLAS_ORIGIN||'http://127.0.0.1:8774',out=path.resolve(__dirname,'../../datasets/galaxy_atlas/verification');
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.ATLAS_BROWSER_EXECUTABLE,args:['--enable-webgl','--use-gl=angle','--use-angle='+(process.env.ATLAS_BROWSER_ANGLE||'swiftshader'),'--enable-unsafe-swiftshader']});
 const page=await browser.newPage({viewport:{width:1360,height:900}});page.setDefaultTimeout(90000);
 const report={checks:[],errors:[],missions:[]};page.on('pageerror',e=>report.errors.push(e.message));page.on('console',m=>{if(m.type()==='error')report.errors.push(m.text());});
 const state=()=>page.evaluate(()=>structuredClone(marsJourneyState));
 const seek=async d=>page.locator('#mj-distance-slider').evaluate((e,d)=>{e.value=d;e.dispatchEvent(new Event('input',{bubbles:true}));},d);
 try{
  fs.mkdirSync(out,{recursive:true});await page.goto(origin+'/?explorer=journeys');await page.waitForFunction(()=>window.marsJourneyState?.ready||window.marsJourneyState?.error);
  await page.locator('[data-surface="detail"]').uncheck();await page.locator('#mj-follow').click();await seek(6);await page.waitForFunction(()=>marsJourneyState.stereo.traversal.alpha>.5);
  const index=await page.evaluate(()=>fetch('/mars-demo/stereo_corridor/archive-index.json').then(r=>r.json()));
  const missions=process.env.MARS_TEST_MISSIONS?.split(',')||['curiosity','spirit','opportunity'];
  for(const mission of missions){
   await page.locator('#mj-mission').selectOption(mission);await page.waitForFunction(m=>marsJourneyState?.ready&&marsJourneyState.mission===m,mission);
   await page.locator('[data-surface="detail"]').uncheck();await page.locator('#mj-follow').click();await page.locator('#mj-speed').selectOption('1');
   assert.ok(await page.locator('#mj-auto-stereo').isChecked());assert.equal(await page.locator('#mj-photo-pauses').isChecked(),false);assert.equal(await page.locator('#mj-gap-pauses').isChecked(),false);
   const site=index.sites.find(s=>s.mission===mission&&(!process.env.MARS_TEST_STATION||s.id===process.env.MARS_TEST_STATION));assert.ok(site,'Registered real stereo site for '+mission);
   await seek(Math.max(0,site.route.distance_m-5));
   await page.waitForFunction(id=>marsJourneyState.stereo.traversal.tiles.some(t=>t.id===id),site.id);
   await page.waitForFunction(()=>marsJourneyState.stereo.traversal.alpha>.5);
   await page.locator('#mj-play').click();await page.waitForFunction(()=>marsJourneyState.playing);
   assert.equal(await page.locator('#mj-pause-look').isVisible(),true);
   const start=(await state()).distance_m,samples=[],began=Date.now(),until=began+45000;
   while(Date.now()<until&&(Date.now()<began+14000||(await state()).distance_m<start+13)){const s=await state();assert.equal(s.playing,true);assert.equal(s.stereo.visit,null);assert.equal(s.stereo.traversal.scheduled_pause,false);assert.equal(s.stereo.traversal.mission,mission);samples.push({d:s.distance_m,alpha:s.stereo.traversal.alpha,support:s.stereo.traversal.six_point_footprint_support});await page.waitForTimeout(300);}
   let s=await state();assert.ok(s.distance_m>start+12);assert.ok(samples.some(x=>x.alpha>.5));assert.equal(s.stereo.traversal.rover_model,mission==='spirit'?'opportunity':mission);assert.match(await page.locator('#mj-terrain-kind').innerText(),/STEREO|ORBITAL/);
   await page.locator('#mj-pause-look').click();const paused=(await state()).distance_m;await page.waitForTimeout(500);assert.equal((await state()).distance_m,paused);
   await seek(site.route.distance_m+3);await page.waitForFunction(()=>marsJourneyState.stereo.traversal.alpha>.1);await page.screenshot({path:path.join(out,'mars-'+mission+'-recorded-stereo.png')});
   await page.locator('#mj-panorama').click();await page.waitForFunction(()=>marsJourneyState.view==='panorama');assert.equal((await state()).playing,false);assert.equal((await state()).stereo.traversal.alpha,0);assert.ok((await state()).surface.photo_stops>0);await page.waitForFunction(()=>!!marsJourneyState.surface.photo_size);await page.locator('#mj-return-photo').click();await page.waitForFunction(()=>marsJourneyState.view==='follow');assert.ok(Math.abs((await state()).distance_m-(site.route.distance_m+3))<.2);
   const length=(await state()).route_length_m,fallback=[site.route.distance_m+500,site.route.distance_m-500,length/2].find(d=>d>=0&&d<length-20&&index.sites.filter(s=>s.mission===mission).every(s=>Math.abs(s.route.distance_m-d)>s.source_radius_m*4));assert.ok(fallback!==undefined);
   await seek(fallback);await page.locator('#mj-play').click();await page.waitForFunction(d=>marsJourneyState.distance_m>d,fallback+1);assert.equal((await state()).playing,true);assert.equal((await state()).stereo.traversal.alpha,0);await page.locator('#mj-pause-look').click();
   report.missions.push({mission,site:site.id,frames:site.frames.length,samples});report.checks.push(mission+': original stereo terrain, correct rover model, >12 s uninterrupted playback, explicit pause, on-demand panorama, and moving orbital fallback');
  }
  await page.route('**/api/mars-stereo/curiosity-sol0022-*',r=>r.fulfill({status:200,contentType:'application/json',body:JSON.stringify({available:false,error:'Test unavailable archive data'})}));await page.locator('#mj-mission').selectOption('curiosity');await page.waitForFunction(()=>marsJourneyState.ready&&marsJourneyState.mission==='curiosity');await page.locator('#mj-follow').click();await seek(25);await page.waitForFunction(()=>marsJourneyState.stereo.traversal.reason.includes('unavailable'));await page.locator('#mj-play').click();await page.waitForFunction(()=>marsJourneyState.distance_m>27);assert.equal((await state()).playing,true);assert.equal((await state()).stereo.traversal.alpha,0);await page.locator('#mj-pause-look').click();report.checks.push('Unavailable archive stereo keeps labelled orbital playback moving');
  await page.locator('#mj-mission').selectOption('perseverance');await page.waitForFunction(()=>marsJourneyState.ready&&marsJourneyState.mission==='perseverance');assert.ok((await state()).stereo.sites>=10);assert.notEqual((await state()).stereo.traversal.provider,'pds_navcam_xyz');assert.deepEqual(report.errors,[]);report.ok=true;
 }catch(error){report.ok=false;report.failure=error.stack;report.state=await state().catch(()=>null);await page.screenshot({path:path.join(out,'mars-archive-failure.png')}).catch(()=>{});}
 await browser.close();fs.writeFileSync(path.join(out,process.env.MARS_TEST_STATION?'mars-archive-'+process.env.MARS_TEST_STATION+'-browser-report.json':'mars-archive-browser-report.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({ok:report.ok,checks:report.checks,errors:report.errors,failure:report.failure,state:report.ok?undefined:report.state},null,2));if(!report.ok)process.exitCode=1;
})().catch(error=>{console.error(error);process.exitCode=1;});
