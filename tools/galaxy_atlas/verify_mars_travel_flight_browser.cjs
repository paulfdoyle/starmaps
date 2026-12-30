const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const origin=process.env.ATLAS_ORIGIN||'http://127.0.0.1:8774',out=path.resolve(__dirname,'../../datasets/galaxy_atlas/verification');
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.ATLAS_BROWSER_EXECUTABLE,args:['--use-angle='+(process.env.ATLAS_BROWSER_ANGLE||'metal')]});
 const page=await browser.newPage({viewport:{width:1360,height:900}});page.setDefaultTimeout(180000);const report={errors:[],samples:[]};page.on('pageerror',e=>report.errors.push(e.message));
 const seek=d=>page.locator('#mj-distance-slider').evaluate((e,d)=>{e.value=d;e.dispatchEvent(new Event('input',{bubbles:true}));},d);
 const state=()=>page.evaluate(()=>structuredClone(marsJourneyState));
 try{
  await page.goto(origin+'/mars.html?host=starmaps&explorer=journeys&mission=perseverance&stereo-site=Sol0052_S003D2046&journey-view=surface');
  await page.waitForFunction(()=>window.marsJourneyState?.ready&&marsJourneyState.stereo.traversal.alpha>.8&&marsJourneyState.quality_map.lift===0);
  const centre=(await state()).distance_m;await page.locator('#mj-speed').selectOption('1');
  await seek(1000);await page.waitForFunction(()=>marsJourneyState.quality_map.phase==='zooming_out');
  await page.screenshot({path:path.join(out,'mars-travel-zoom-out.png')});
  await page.waitForFunction(()=>marsJourneyState.quality_map.opacity===1&&marsJourneyState.quality_map.phase==='map');
  const map=await state();assert.ok(map.camera_ground_clearance_m>1000);assert.ok(map.quality_map.source_pixel_scale<=1);
  await seek(centre);await page.waitForFunction(()=>marsJourneyState.quality_map.phase==='zooming_in');
  await page.screenshot({path:path.join(out,'mars-travel-zoom-in.png')});
  await page.waitForFunction(()=>marsJourneyState.quality_map.lift===0&&marsJourneyState.stereo.traversal.alpha>.8);
  await page.locator('#mj-play').click();
  let sawDeparture=false;const start=Date.now();
  while(Date.now()-start<38000){
   await page.waitForTimeout(500);const s=await state();report.samples.push({distance:s.distance_m,playing:s.playing,phase:s.quality_map.phase,lift:s.quality_map.lift,heading:s.pose.heading,bearing:s.quality_map.bearing_rad,camera:s.camera});
   assert.equal(s.playing,true);assert.equal(s.stereo.visit,null);
   if(s.quality_map.phase==='zooming_out'&&s.quality_map.lift>.03){sawDeparture=true;await page.screenshot({path:path.join(out,'mars-travel-recorded-departure.png')});break;}
  }
  assert.ok(sawDeparture,'Recorded playback must start its camera ascent before leaving the loaded patch');
  assert.ok(report.samples.at(-1).distance>centre+1);assert.deepEqual(report.errors,[]);await page.locator('#mj-pause-look').click();report.ok=true;
 }catch(e){report.ok=false;report.failure=e.stack;report.state=await state().catch(()=>null);await page.screenshot({path:path.join(out,'mars-travel-flight-failure.png')}).catch(()=>{});}
 await browser.close();fs.writeFileSync(path.join(out,'mars-travel-flight-report.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({ok:report.ok,failure:report.failure,errors:report.errors,samples:report.samples.length,last:report.samples.at(-1)},null,2));if(!report.ok)process.exitCode=1;
})().catch(e=>{console.error(e);process.exitCode=1;});
