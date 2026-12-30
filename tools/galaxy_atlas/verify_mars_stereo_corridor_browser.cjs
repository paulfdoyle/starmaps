const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const origin=process.env.ATLAS_ORIGIN||'http://127.0.0.1:8774';
const out=path.resolve(__dirname,'../../datasets/galaxy_atlas/verification');
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.ATLAS_BROWSER_EXECUTABLE,args:['--enable-webgl','--use-gl=angle','--use-angle='+(process.env.ATLAS_BROWSER_ANGLE||'swiftshader'),'--enable-unsafe-swiftshader']});
 const page=await browser.newPage({viewport:{width:1360,height:900}});page.setDefaultTimeout(120000);
 const report={checks:[],errors:[],external_requests:[]};let failSite=false;
 page.on('pageerror',e=>report.errors.push(e.message));
 await page.route('**/*',r=>{
  const u=r.request().url();
  if(failSite&&u.includes('/api/mars-stereo/Sol0078_'))return r.fulfill({status:200,contentType:'application/json',body:JSON.stringify({available:false,error:'Test: missing source coverage'})});
  if(u.startsWith(origin+'/')||/^(data:|blob:)/.test(u))return r.continue();
  report.external_requests.push(u);return r.abort();
 });
 const ready=async id=>{await page.waitForFunction(id=>window.marsStereoCorridorState?.selected===id&&(marsStereoCorridorState.ready||marsStereoCorridorState.error),id);const s=await page.evaluate(()=>marsStereoCorridorState);assert.ok(s.ready,s.error);assert.equal(s.loaded,id);};
 try{
  fs.mkdirSync(out,{recursive:true});
  await page.goto(origin+'/?explorer=journeys');await page.waitForFunction(()=>window.marsJourneyState?.ready);
  await page.locator('#mj-stereo-route').click();await ready('Sol0011_S003D0000_Z34');
  await page.locator('#mc-prefetch').uncheck();
  let state=await page.evaluate(()=>structuredClone(marsStereoCorridorState));assert.equal(state.station_count,10);assert.equal(state.continuous_driving_between_sites,false);assert.equal(await page.locator('#mc-station option').count(),10);assert.match(await page.locator('#mc-gap').innerText(),/272 m/);
  report.checks.push('Journey opens the indexed stereo sites; intervening coverage is explicitly a gap');
  await page.locator('#mc-next').click();await ready('Sol0052_S003D2046');
  state=await page.evaluate(()=>({corridor:structuredClone(marsStereoCorridorState),drive:structuredClone(marsDemoState)}));
  assert.ok(state.corridor.station_distance_m>250);assert.equal(state.drive.wheel_contact_count,6);assert.ok(state.drive.contact_residual_m<.015);assert.equal(state.corridor.active_meshes,1);
  await page.screenshot({path:path.join(out,'mars-stereo-route-sol52.png')});
  const before=state.drive.distance_m;await page.locator('[data-drive="Drive"]').click();
  await page.waitForFunction(d=>marsDemoState.distance_m>d+.2||marsDemoState.blocked,before);
  await page.locator('[data-drive="Stop"]').click();assert.ok((await page.evaluate(()=>marsDemoState.distance_m))>before+.1);
  report.checks.push({new_site:state.corridor.loaded,mission_route_distance_m:state.corridor.station_distance_m,contact_residual_m:state.drive.contact_residual_m});
  await page.locator('#mc-next').click();await ready('Sol0072_S003D2346');
  state=await page.evaluate(()=>({corridor:structuredClone(marsStereoCorridorState),drive:structuredClone(marsDemoState)}));assert.ok(state.corridor.station_distance_m>300);assert.equal(state.drive.distance_m,0);assert.equal(state.drive.mouse_drive,0);assert.equal(state.drive.wheel_contact_count,6);assert.equal(state.corridor.active_meshes,1);
  await page.locator('#ms-overview').click();await page.screenshot({path:path.join(out,'mars-stereo-route-sol72.png')});
  report.checks.push('A second new reconstruction loads, resets local soil/commands, and retains exact six-wheel contact');
  // Later selection wins when a previous scene is still decoding.
  await page.locator('#mc-station').selectOption('1');await page.locator('#mc-station').selectOption('2');await ready('Sol0072_S003D2346');
  await page.waitForTimeout(1000);assert.equal(await page.evaluate(()=>marsStereoCorridorState.loaded),'Sol0072_S003D2346');
  report.checks.push('Rapid selection does not let a stale site replace the latest choice');
  failSite=true;await page.locator('#mc-next').click();await page.waitForFunction(()=>window.marsStereoCorridorState?.ready===false&&!!marsStereoCorridorState.error);
  assert.ok(await page.locator('#mc-retry').isVisible());assert.match(await page.locator('#mc-loading').innerText(),/remains a gap/);
  const stopped=await page.evaluate(()=>marsDemoState.distance_m);await page.locator('[data-drive="Drive"]').click();await page.waitForTimeout(500);assert.equal(await page.evaluate(()=>marsDemoState.distance_m),stopped);
  await page.locator('#mc-prev').click();await ready('Sol0072_S003D2346');assert.equal(await page.evaluate(()=>marsDemoState.mouse_drive),0);
  report.checks.push('Missing stereo data is a visible, motion-blocking gap with retry and alternate-site navigation');
  await page.locator('#ms-journeys').click();await page.waitForFunction(()=>marsJourneyState.ready&&window.marsDriveActive);assert.ok(await page.locator('#mj-stereo-route').isVisible());assert.equal(await page.locator('#mc-station').isVisible(),false);
  await page.keyboard.press('Escape');assert.equal(await page.evaluate(()=>window.marsDriveActive),false);
  assert.deepEqual(report.errors,[]);assert.deepEqual(report.external_requests,[]);report.ok=true;
 }catch(error){report.ok=false;report.failure=error.stack;report.state=await page.evaluate(()=>({corridor:window.marsStereoCorridorState,drive:window.marsDemoState})).catch(()=>null);await page.screenshot({path:path.join(out,'mars-stereo-route-failure.png')}).catch(()=>{});}
 await browser.close();fs.writeFileSync(path.join(out,'mars-stereo-corridor-browser-report.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));if(!report.ok)process.exitCode=1;
})().catch(e=>{console.error(e);process.exitCode=1;});
