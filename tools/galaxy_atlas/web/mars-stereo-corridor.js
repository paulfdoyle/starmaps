import * as THREE from 'three';
import {StereoDrive} from './mars-stereo-drive.js';
import {lookAngles,smoothHandoff} from './mars-view-handoff.js';

const rootURL='/mars-demo/stereo_corridor/';
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const km=m=>(m/1000).toFixed(2)+' km';
let instance;
let indexPromise;
export function stereoSiteIndex(){
  indexPromise??=fetch(rootURL+'index.json').then(r=>{if(!r.ok)throw Error('Missing local stereo station index');return r.json();}).then(index=>{
    if(index.format!=='starmaps.mars-stereo-corridor.v1'||!index.sites.length||index.sites.length>500)throw Error('Invalid stereo station index');
    return fetch(rootURL+'archive-index.json').then(r=>{if(r.status===404)return{sites:[]};if(!r.ok)throw Error('Stereo archive catalogue unavailable');return r.json();}).then(archive=>{if(!Array.isArray(archive.sites)||archive.sites.length>500)throw Error('Invalid archive stereo index');return{...index,sites:[...index.sites.map(s=>({...s,mission:s.mission??'perseverance'})),...archive.sites]};});
  }).catch(error=>{indexPromise=null;throw error;});
  return indexPromise;
}
export async function openStereoCorridor(routeDistance=0,visit=null){
  instance??=new StereoCorridor();
  await instance.open(routeDistance,visit);
}

class StereoCorridor{
  constructor(){
    this.drive=new StereoDrive(()=>window.openRegionalMarsDemo?.(),{
      onState:(drive,state)=>this.audit(drive,state),
      onEscape:()=>this.visit?this.finishVisit(false):this.drive.close(),
      onClose:()=>{this.active=false;this.generation++;this.drive.motionPaused=false;const visit=this.visit;this.visit=null;clearTimeout(this.visitTimer);this.visitBanner.hidden=true;this.drive.root.classList.remove('mc-journey-visit');this.drive.root.style.opacity='';this.drive.renderer.domElement.style.opacity='1';this.drive.root.querySelector('aside').inert=false;this.drive.renderer.domElement.style.pointerEvents='';if(this.routeFrame){this.routeFrame.remove();this.routeFrame.width=this.routeFrame.height=0;this.routeFrame=null;}if(visit)visit.onReturn({resume:!!visit.resume,reason:visit.reason||'closed'});},
    });
    this.generation=0;
    this.active=false;
    this.drive.root.classList.add('mars-stereo-corridor');
    this.drive.root.querySelector('header strong').textContent='Perseverance · stereo driving sites';
    this.drive.root.querySelector('header span').textContent='Measured terrain · gaps remain gaps';
    this.visitBanner=document.createElement('section');this.visitBanner.className='mc-visit-banner';this.visitBanner.hidden=true;
    this.visitBanner.innerHTML='<div><strong id="mc-visit-title"></strong><p id="mc-visit-status" role="status" aria-live="polite"></p></div><button id="mc-visit-hold">Stay &amp; drive</button><button id="mc-visit-continue">Continue journey →</button>';
    this.drive.$('view').append(this.visitBanner);
    this.visitBanner.querySelector('#mc-visit-hold').onclick=()=>this.holdVisit();
    this.visitBanner.querySelector('#mc-visit-continue').onclick=()=>this.finishVisit(true);
    for(const event of ['pointerdown','wheel','keydown'])this.drive.root.addEventListener(event,e=>{if(this.visit&&!this.visitBanner.contains(e.target))this.holdVisit();},{capture:true});
    const back=this.drive.$('back').onclick,journeys=this.drive.$('journeys').onclick;
    this.drive.$('back').onclick=()=>this.visit?this.finishVisit(false):back();
    this.drive.$('journeys').onclick=()=>this.visit?this.finishVisit(true):journeys();
    const regional=this.drive.$('regional').onclick;
    this.drive.$('regional').onclick=()=>{if(this.visit)this.finishVisit(false);else regional();};
    const panel=document.createElement('section');
    panel.className='mars-stereo-sites';
    panel.innerHTML=`<h2>Drive along the journey</h2><label>Recorded stereo station<select id="mc-station"></select></label><p id="mc-location"></p><div class="md-buttons"><button id="mc-prev">‹ Previous site</button><button id="mc-next">Transfer to next site →</button></div><p id="mc-gap" class="mc-gap"></p><p id="mc-loading" role="status" aria-live="polite"></p><button id="mc-retry" hidden>Retry selected site</button><label><input id="mc-prefetch" type="checkbox" checked> Prepare the next stereo site as I explore</label><p><small>One detailed patch is displayed at a time. Orange edges and dark map areas mark missing stereo ground. Wheels stop at unsupported ground. Transfers across gaps are explicit; they are not recorded or simulated drives.</small></p><details><summary>Detailed coverage along the route</summary><ol id="mc-sites"></ol><small>Station markers indicate separate stereo patches, not a continuous corridor. Positions are matched by NASA site/drive; meshes are not jointly registered.</small></details>`;
    this.drive.root.querySelector('aside').prepend(panel);
    this.$=id=>panel.querySelector('#mc-'+id);
    this.$('station').onchange=()=>this.select(Number(this.$('station').value));
    this.$('prev').onclick=()=>this.select(this.selected-1);
    this.$('next').onclick=()=>this.select(this.selected+1);
    this.$('retry').onclick=()=>this.select(this.selected,true);
    this.$('prefetch').onchange=()=>{if(this.$('prefetch').checked)this.prefetch(this.generation);};
    const oldHeading=this.drive.root.querySelector('aside > h2');
    oldHeading.textContent='Selected terrain patch';
    oldHeading.nextElementSibling.textContent='Independent local stereo frame';
    oldHeading.nextElementSibling.nextElementSibling.textContent='True-scale rover relief · original source RGB mosaic';
  }

  async open(distance=0,visit=null){
    clearTimeout(this.visitTimer);
    this.visit=visit?{...visit,phase:'loading',resume:false,deadline:null,auto:false}:null;
    this.visitBanner.hidden=!this.visit;this.visitBanner.querySelector('#mc-visit-hold').hidden=true;
    this.drive.root.classList.toggle('mc-journey-visit',!!this.visit);
    this.drive.root.style.opacity='1';
    this.drive.renderer.domElement.style.opacity=this.visit?'0':'1';
    this.drive.renderer.domElement.style.transition='none';
    if(this.visit?.frame){this.routeFrame=this.visit.frame;this.routeFrame.className='mc-route-frame';this.routeFrame.setAttribute('aria-hidden','true');this.drive.$('view').append(this.routeFrame);}
    this.drive.$('back').textContent=this.visit?'‹ Return to route paused':'‹ Back to Starmaps';
    this.drive.$('journeys').textContent=this.visit?'Continue journey →':'Rover journeys';
    this.drive.$('regional').hidden=!!this.visit;
    this.drive.root.querySelector('.md-hint').textContent=this.visit?'WASD drive · drag orbit · scroll chase distance · Esc returns to the paused route':'WASD drive · drag orbit · scroll chase distance · Esc returns to Starmaps';
    if(this.visit){
      this.visitBanner.querySelector('#mc-visit-title').textContent=`Rover stereo stop · sol ${visit.site.sol}`;
      this.visitBanner.querySelector('#mc-visit-status').textContent='The recorded journey is paused while this local reconstruction loads.';
      this.visitBanner.querySelector('#mc-visit-hold').disabled=false;
      this.visitBanner.querySelector('#mc-visit-continue').disabled=false;
      this.visit.onPhase?.('loading');
    }
    this.active=true;
    if(!this.drive.root.open)this.drive.root.showModal();
    window.marsDriveActive=true;
    this.drive.resize();
    try{
      if(!this.index){
        this.index={...await stereoSiteIndex()};this.index.sites=this.index.sites.filter(s=>s.mission==='perseverance');
        for(const [i,s]of this.index.sites.entries()){
          const option=document.createElement('option');option.value=i;option.textContent=`Sol ${s.sol} · ${km(s.route.distance_m)} · ${s.rmc}`;this.$('station').append(option);
          const row=document.createElement('li'),button=document.createElement('button');button.textContent=`Sol ${s.sol} · ${km(s.route.distance_m)} · stereo patch`;button.onclick=()=>this.select(i);row.append(button);
          if(s.next_id){const gap=document.createElement('small');gap.textContent=` → ${s.next_station_distance_m.toFixed(0)} m along the route to the next station; intervening coverage unverified`;row.append(gap);}
          this.$('sites').append(row);
        }
      }
      const nearest=this.visit?this.index.sites.findIndex(s=>s.id===this.visit.site.id):this.index.sites.reduce((best,s,i)=>Math.abs(s.route.distance_m-distance)<Math.abs(this.index.sites[best].route.distance_m-distance)?i:best,0);
      await this.select(nearest);
    }catch(error){this.$('loading').textContent=String(error);if(this.visit){this.visit.phase='failed';this.visit.deadline=null;this.visit.onPhase?.('failed');this.drive.root.style.opacity='1';this.tickVisit();}}
  }

  async available(site,generation,retry=false){
    const deadline=performance.now()+240000;
    let first=true;
    while(this.active&&generation===this.generation){
      const response=await fetch('/api/mars-stereo/'+encodeURIComponent(site.id)+(retry&&first?'?retry=1':''));first=false;
      if(!response.ok&&response.status!==202)throw Error('Stereo acquisition service unavailable');
      const result=await response.json();
      if(result.available)return result;
      if(!result.loading)throw Error(result.error||'No usable stereo reconstruction');
      this.$('loading').textContent=result.active_id===site.id?'Downloading and preparing real stereo terrain…':'Waiting for the current stereo download to finish…';
      if(performance.now()>deadline)throw Error('Stereo preparation is taking longer than expected. Retry to check its progress.');
      await wait(1000);
    }
    throw new DOMException('Site selection changed','AbortError');
  }

  async select(index,retry=false){
    if(!this.index||index<0||index>=this.index.sites.length)return;
    const generation=++this.generation;
    this.selected=index;
    this.error=null;
    this.prepared=null;
    this.$('station').value=index;
    const s=this.index.sites[index];
    this.$('prev').disabled=index===0;
    this.$('next').disabled=!s.next_id;
    this.$('station').disabled=!!this.visit;
    if(this.visit){this.$('prev').disabled=true;this.$('next').disabled=true;}
    for(const button of this.$('sites').querySelectorAll('button'))button.disabled=!!this.visit;
    this.$('location').textContent=`Sol ${s.sol} · site/drive ${s.rmc} · ${km(s.route.distance_m)} along published route · ${s.source_radius_m*2} m source diameter`;
    this.$('gap').textContent=s.next_id?`Gap to next station: ${s.next_station_distance_m.toFixed(0)} m along the route between station centres. Detailed coverage between patches is unverified. Use “Transfer to next site” to cross it.`:'End of indexed stereo sites. The remaining mission route has no detailed driving coverage in this catalogue.';
    if(this.visit)this.$('gap').textContent='Local stereo coverage only. Continue journey returns to this same recorded station and follows the published route over clearly labelled orbital terrain between patches.';
    this.$('retry').hidden=true;
    this.$('loading').textContent='Checking selected stereo terrain…';
    this.drive.motionPaused=true;this.drive.mouseDrive=0;this.drive.mouseSteer=0;this.drive.demo=false;this.drive.keys.clear();
    this.drive.$('status').hidden=false;this.drive.$('status').textContent='Preparing selected stereo site…';
    try{
      const ready=await this.available(s,generation,retry);
      if(!this.active||generation!==this.generation||this.visit?.phase==='leaving')return;
      // Serialise scene mutations even when selection changes during a decode.
      while(this.applying){await wait(50);if(!this.active||generation!==this.generation)return;}
      this.applying=true;
      let ok;
      try{ok=await this.drive.open(ready.base_url);}finally{this.applying=false;}
      if(!this.active||generation!==this.generation||this.visit?.phase==='leaving')return;
      if(!ok)throw Error(window.marsDemoState?.error||'Stereo patch could not be opened');
      this.loaded=index;
      if(this.visit?.entry){this.drive.alignJourneyView(this.visit.entry);this.visit.aligned=true;}
      this.drive.$('rock').hidden=true;
      this.drive.$('boundary').textContent='Stopped at unsupported stereo ground or a suspension limit. Reverse or steer away. Cross-site gaps require the transfer button.';
      this.drawBoundary();
      this.drive.motionPaused=false;
      this.drive.$('status').hidden=true;
      this.$('loading').textContent='Measured stereo terrain ready · no ground is filled across gaps.';
      if(this.visit){
        this.visit.phase='entering';this.visit.started=performance.now();this.visit.deadline=null;this.drive.motionPaused=true;
        this.visit.onPhase?.('entering');this.drive.root.style.opacity='1';
      }
      this.prefetch(generation);
    }catch(error){
      if(generation!==this.generation||!this.active||this.visit?.phase==='leaving')return;
      this.error=error.message;
      this.$('loading').textContent='Selected site unavailable: '+error.message+' The missing terrain remains a gap.';
      this.$('retry').hidden=false;
      this.drive.$('status').textContent='Stereo site unavailable · retry or select another station';
      this.drive.$('status').hidden=false;
      window.marsStereoCorridorState={ready:false,selected:s.id,error:error.message,gap:true};
      if(this.visit){this.visit.phase='failed';this.visit.deadline=null;this.visit.onPhase?.('failed');this.drive.root.style.opacity='1';this.tickVisit();}
    }
  }

  holdVisit(){
    if(!this.visit||this.visit.phase==='leaving')return;
    this.visit.auto=false;this.visit.deadline=null;this.tickVisit();
  }

  tickVisit(){
    const visit=this.visit;if(!visit)return;
    if(visit.phase==='entering'){
      const progress=matchMedia('(prefers-reduced-motion: reduce)').matches?1:Math.min(1,(performance.now()-visit.started)/2600);
      visit.opacity=smoothHandoff(progress);this.drive.renderer.domElement.style.opacity=String(visit.opacity);
      if(progress===1){visit.phase='viewing';this.drive.motionPaused=false;visit.deadline=null;visit.onPhase?.('viewing');if(this.routeFrame)this.routeFrame.style.visibility='hidden';}
    }
    const seconds=visit.deadline===null?null:Math.max(0,Math.ceil((visit.deadline-performance.now())/1000));
    const text=visit.phase==='leaving'?'Returning with the same camera direction to the orbital route…':visit.phase==='entering'?'Blending into rover stereo terrain · heading and camera direction matched':visit.phase==='loading'?'Loading real rover stereo terrain. The route stays paused.':visit.phase==='failed'?'Stereo data unavailable here. Continue returns to orbital playback.':'Route paused · look around or drive locally. Continue returns to the same recorded position.';
    const status=this.visitBanner.querySelector('#mc-visit-status');if(status.textContent!==text)status.textContent=text;
    this.visitBanner.querySelector('#mc-visit-hold').disabled=!visit.auto||visit.phase==='leaving';
    if(seconds===0)this.finishVisit(true);

  }

  finishVisit(resume){
    const visit=this.visit;if(!visit||visit.phase==='leaving')return;
    visit.onBeforeReturn?.(this.captureHandoff());
    visit.resume=resume;visit.reason=resume?'continue':'paused';visit.phase='leaving';visit.deadline=null;visit.onPhase?.('leaving');
    this.drive.motionPaused=true;this.drive.keys.clear();this.drive.mouseDrive=this.drive.mouseSteer=0;this.drive.demo=false;
    this.drive.root.querySelector('aside').inert=true;this.drive.renderer.domElement.style.pointerEvents='none';
    this.visitBanner.querySelector('#mc-visit-continue').disabled=true;this.tickVisit();
    this.drive.root.style.opacity='0';
    clearTimeout(this.visitTimer);this.visitTimer=setTimeout(()=>{if(this.visit===visit)this.drive.close();},matchMedia('(prefers-reduced-motion: reduce)').matches?0:2600);
  }

  captureHandoff(){
    const drive=this.drive;if(!this.visit?.aligned||!drive.contact)return null;
    const h=drive.height(drive.pose.east,drive.pose.north)??drive.contact.origin[2],anchor=new THREE.Vector3(drive.pose.east,h+1,-drive.pose.north),direction=drive.camera.getWorldDirection(new THREE.Vector3());
    return{...lookAngles(direction.toArray()),heading:drive.pose.heading,offset:drive.camera.position.clone().sub(anchor).toArray(),quaternion:drive.camera.quaternion.toArray(),fov:drive.camera.fov,distance:drive.camera.position.distanceTo(anchor),mast:drive.mast};
  }

  async prefetch(generation){
    if(!this.active||generation!==this.generation||!this.$('prefetch').checked)return;
    const next=this.index.sites[this.selected+1];
    if(!next)return;
    try{
      // One request only: server prepares this one successor in its bounded disk
      // cache. No mission-wide queue and no second decoded mesh on the GPU.
      const r=await fetch('/api/mars-stereo/'+encodeURIComponent(next.id)+'?selected=0');
      const result=await r.json();
      if(generation===this.generation)this.prepared={id:next.id,status:result.available?'cached':result.loading?'preparing':'unavailable'};
    }catch{if(generation===this.generation)this.prepared={id:next.id,status:'unavailable'};}
  }

  drawBoundary(){
    if(this.boundary){this.drive.scene.remove(this.boundary);this.boundary.geometry.dispose();this.boundary.material.dispose();}
    const drive=this.drive,[rows,cols]=drive.manifest.grid_shape,step=5,lines=[];
    const valid=(i,j)=>i>=0&&j>=0&&i<cols&&j<rows&&drive.mask[j*cols+i]===1;
    for(let j=0;j<rows;j+=step)for(let i=0;i<cols;i+=step){
      if(!valid(i,j))continue;
      for(const [dx,dy]of[[step,0],[0,step],[-step,0],[0,-step]]){
        if(valid(i+dx,j+dy))continue;
        const e=(i+.5)/cols*50-25,n=25-(j+.5)/rows*50;
        const h=drive.baseHeight(e,n);if(h===null)continue;
        const half=step/cols*25;
        if(dx)lines.push(e+Math.sign(dx)*half,h+.035,-n-half,e+Math.sign(dx)*half,h+.035,-n+half);
        else lines.push(e-half,h+.035,-n-Math.sign(dy)*half,e+half,h+.035,-n-Math.sign(dy)*half);
      }
    }
    const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(lines,3));
    this.boundary=new THREE.LineSegments(g,new THREE.LineBasicMaterial({color:0xffaa55,transparent:true,opacity:.75}));this.drive.scene.add(this.boundary);
  }

  audit(drive,state){
    this.tickVisit();
    const s=this.index?.sites[this.loaded];
    if(!s)return;
    state.motion_paused=!!drive.motionPaused;
    window.marsStereoCorridorState={ready:!drive.motionPaused,active:this.active,error:this.error,visit:this.visit?{phase:this.visit.phase,opacity:this.visit.opacity,automatic:this.visit.auto,route_distance_m:this.visit.site.route.distance_m,entry:this.visit.entry}:null,selected:this.index.sites[this.selected].id,loaded:s.id,station_count:this.index.sites.length,station_distance_m:s.route.distance_m,rmc:s.rmc,next_id:s.next_id,gap_to_next_station_m:s.next_station_distance_m,connection:s.connection,continuous_driving_between_sites:false,active_meshes:1,cache_budget_bytes:this.index.cache_budget_bytes,prefetch:this.prepared,blocked:state.blocked,coverage_boundaries:true};
  }
}
