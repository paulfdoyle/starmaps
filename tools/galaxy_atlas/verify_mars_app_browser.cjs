const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const origin=process.env.ATLAS_ORIGIN||'http://127.0.0.1:8774',out=path.resolve(__dirname,'../../datasets/galaxy_atlas/verification');
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.ATLAS_BROWSER_EXECUTABLE,args:['--use-angle='+(process.env.ATLAS_BROWSER_ANGLE||'metal')]});
 const page=await browser.newPage({viewport:{width:1360,height:900}});page.setDefaultTimeout(180000);const report={checks:[],errors:[],missions:[],galaxy_requests:[]};
 page.on('pageerror',e=>report.errors.push(e.message));page.on('request',r=>{if(/\/(galaxies\.json|models\/pgc-|images\/quality-)/.test(r.url()))report.galaxy_requests.push(r.url());});
 const state=()=>page.evaluate(()=>structuredClone(marsJourneyState));
 const seek=d=>page.locator('#mj-distance-slider').evaluate((e,d)=>{e.value=d;e.dispatchEvent(new Event('input',{bubbles:true}));},d);
 try{
  await page.goto(origin+'/mars.html?host=starmaps&explorer=journeys&mission=perseverance&stereo-site=Sol0011_S003D0000_Z34&journey-view=surface');
  await page.waitForFunction(()=>window.marsJourneyState?.ready&&marsJourneyState.stereo.traversal.alpha>.8&&!marsJourneyState.quality_map.visible);
  assert.equal(await page.locator('.mars-journeys>header').isVisible(),false);assert.equal(await page.locator('#mj-pause-look').isVisible(),true);
  await page.screenshot({path:path.join(out,'mars-app-real-stereo.png')});report.checks.push('Dedicated embedded Mars entry opens real stereo without loading a second galaxy map');
  const index=await page.evaluate(()=>Promise.all(['/mars-demo/stereo_corridor/index.json','/mars-demo/stereo_corridor/archive-index.json'].map(u=>fetch(u).then(r=>r.json()))).then(a=>a.flatMap(x=>x.sites)));
  for(const mission of ['perseverance','curiosity','spirit','opportunity']){
   if(mission!=='perseverance'){await page.locator('#mj-mission').selectOption(mission);await page.waitForFunction(m=>marsJourneyState.ready&&marsJourneyState.mission===m,mission);}
   await page.locator('#mj-surface').click();const length=(await state()).route_length_m,sites=index.filter(s=>(s.mission??'perseverance')===mission);
   let gap;for(let d=1000;d<length-20;d+=997)if(sites.every(s=>Math.abs(s.route.distance_m-d)>220)){gap=d;break;}assert.ok(gap);
   await seek(gap);await page.waitForFunction(()=>marsJourneyState.quality_map.visible&&marsJourneyState.quality_map.opacity===1);
   await page.locator('#mj-play').click();await page.waitForFunction(d=>marsJourneyState.playing&&marsJourneyState.distance_m>d+1,gap);
   const s=await state();assert.ok(s.quality_map.source_pixel_scale<=1);assert.equal(s.stereo.visit,null);assert.ok(s.surface.photo_stops>0);assert.match(await page.locator('#mj-terrain-kind').innerText(),/ORBITAL ROUTE MAP/);
   await page.locator('#mj-pause-look').click();await page.waitForFunction(()=>!marsJourneyState.playing);await page.screenshot({path:path.join(out,'mars-app-'+mission+'-sharp-map.png')});report.missions.push({mission,distance_m:s.distance_m,scale:s.quality_map.source_pixel_scale,photos:s.surface.photo_stops});
  }
  report.checks.push('All four journeys keep moving through stereo gaps using labelled orbital maps, with no image pixel enlarged beyond one canvas pixel');
  await page.locator('#mj-play').click();await page.waitForFunction(()=>marsJourneyState.playing);await page.evaluate(()=>{window.starmapsHostSuspended=true;window.dispatchEvent(new Event('starmaps-host-pause'));});
  const frozen=(await state()).distance_m;await page.waitForTimeout(300);assert.equal((await state()).distance_m,frozen);await page.evaluate(()=>window.starmapsHostSuspended=false);await page.waitForFunction(()=>!marsJourneyState.playing);assert.equal((await state()).distance_m,frozen);report.checks.push('Hiding the native Mars view pauses the journey and preserves its route cursor');
  await page.goto(origin+'/mars.html?host=starmaps&explorer=mars-stereo-route');await page.waitForFunction(()=>window.marsStereoCorridorState?.ready);await page.locator('#mc-prefetch').uncheck();
  assert.ok(await page.locator('#mc-station option').count()>=36);assert.equal(await page.locator('.mars-stereo-corridor>header').isVisible(),false);assert.equal(await page.evaluate(()=>marsStereoCorridorState.continuous_driving_between_sites),false);await page.screenshot({path:path.join(out,'mars-app-local-driving-sites.png')});
  report.checks.push('Local driving sites remain a separate 36-station selector with explicit transfers across missing terrain');assert.deepEqual(report.galaxy_requests,[]);assert.deepEqual(report.errors,[]);report.ok=true;
 }catch(error){report.ok=false;report.failure=error.stack;await page.screenshot({path:path.join(out,'mars-app-failure.png')}).catch(()=>{});}
 await browser.close();fs.writeFileSync(path.join(out,'mars-app-browser-report.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));if(!report.ok)process.exitCode=1;
})().catch(e=>{console.error(e);process.exitCode=1;});
