import * as THREE from 'three';
import {StereoDrive} from './mars-stereo-drive.js';
import {ArchiveTraversal} from './mars-archive-traversal.js';
import {RecordedScenery} from './mars-stereo-media.js';
import {solveContact} from './mars-mobility.js';
import {lookAngles,routeViewFromLook} from './mars-view-handoff.js';
import {stereoRouteSites,stereoCandidate,localRoutePose,maskClearance,coverageBlend} from './mars-stereo-path.js';

const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));

// Render the SAME advancing mission cursor on verified stereo triangles. Local
// ENU translation is associated by RMC, with its uncertainty explicitly shown.
export class StereoTraversal{
  constructor(owner,enabled){
    this.o=owner;this.enabled=enabled;this.sites=[];this.token=0;this.failed=new Map();this.alpha=0;this.reason='No stereo patch here';
    this.layer=document.createElement('div');this.layer.className='mj-stereo-traversal';this.layer.hidden=true;owner.$('view').append(this.layer);this.archive=new ArchiveTraversal(owner,this.layer);
    this.controls=document.createElement('div');this.controls.className='md-buttons mj-traversal-controls';
    this.controls.innerHTML='<button id="mj-pause-look">Pause &amp; look around</button><button id="mj-drive-here" disabled>Drive here</button>';
    owner.$('play').after(this.controls);
    this.controls.querySelector('#mj-pause-look').onclick=()=>{owner.playing=false;owner.sky.running=false;};
    this.controls.querySelector('#mj-drive-here').onclick=()=>this.driveHere();
  }

  reset(sites=[]){
    this.scenery?.dispose();this.scenery=null;this.archive.reset(sites.filter(s=>s.provider==='pds_navcam_xyz'));this.archiveMode=sites.some(s=>s.provider==='pds_navcam_xyz');if(this.archiveMode&&this.drive&&!this.drive.loading)this.drive.unloadSite();this.loaded=null;this.token++;this.sites=this.o.track?stereoRouteSites(sites,this.o.track):[];this.failed.clear();this.alpha=0;this.current=null;this.lastDistance=null;this.layer.hidden=true;this.setVisible(0);this.reason='No stereo patch here';
  }

  ensureDrive(){
    if(this.drive)return;
    this.drive=new StereoDrive(()=>{}, {
      embedded:true,
      embeddedActive:()=>!this.archiveMode&&this.active(),
      beforeFrame:drive=>this.beforeFrame(drive),
      alignCamera:drive=>this.alignCamera(drive),
      beforeRender:drive=>{drive.scene.background=null;drive.photoSky.visible=false;drive.sky.group.visible=false;if(drive.rover)drive.rover.visible=!!this.supported&&this.alpha>.95&&this.o.viewMode!=='surface';drive.renderer.setClearColor(0x000000,0);this.scenery?.update(drive.camera,this.o,this.alpha);},
      onState:(_drive,state)=>{state.mode=this.free?'free':'recorded_route';state.route_alignment='approximate_RMC_translation_ENU_orientation';},
      viewport:()=>this.free?this.drive.$('view').getBoundingClientRect():this.o.$('view').getBoundingClientRect(),
      onClose:()=>this.returnFromDrive(),
    });
    this.drive.motionPaused=true;this.drive.soil='firm';this.drive.$('soil').value='firm';this.drive.$('tracks').checked=false;this.drive.$('dust').checked=false;
    this.layer.append(this.drive.renderer.domElement);
    this.drive.$('back').textContent='‹ Return to recorded route';this.drive.$('journeys').textContent='Return to recorded route';
    this.drive.$('back').onclick=this.drive.$('journeys').onclick=()=>this.drive.close();this.drive.$('regional').hidden=true;
  }

  active(){
    const o=this.o;return!!(o.root.open&&o.track&&this.sites.length&&this.enabled()&&!this.free&&!o.stereo.visiting&&!o.photoStop&&!o.sky.overhead&&['follow','surface'].includes(o.viewMode));
  }

  update(){
    const o=this.o;if(this.free)return;
    if(this.drive)this.drive.renderer.domElement.hidden=this.archiveMode;
    if(this.archive.renderer)this.archive.renderer.domElement.hidden=!this.archiveMode;
    this.controls.querySelector('#mj-drive-here').hidden=this.archiveMode;
    this.controls.hidden=!o.track;
    if(this.archiveMode){this.archive.update(this.active());for(const k of ['alpha','loaded','current','reason'])this[k]=this.archive[k];return;}
    if(!this.active()){this.current=null;this.setVisible(0);return;}
    const nearest=stereoCandidate(this.sites,o.track),retained=this.loaded&&stereoCandidate([this.loaded],o.track);
    this.current=nearest?.id===this.loaded?.id?nearest:retained??nearest;
    const ahead=stereoCandidate(this.sites,o.track,Math.min(1000,Math.max(120,Number(o.$('speed').value)*5)));
    if(ahead)this.load(ahead);
    if(o.playing&&this.loaded)this.prepareNext();
    if(!this.current){this.reason='No stereo patch here';this.setVisible(0);return;}
    if(this.loaded?.id!==this.current.id){this.reason=this.failed.has(this.current.id)?'Stereo unavailable · orbital playback continues':'Stereo loading · orbital playback continues';this.setVisible(0);}
    else this.setVisible(this.alpha);
  }

  async load(site){
    this.wanted=site.id;
    if(this.loading||this.loaded?.id===site.id||performance.now()-(this.failed.get(site.id)??-Infinity)<60000)return;
    this.ensureDrive();const token=this.token;this.loading=site.id;
    try{
      let ready=null;
      for(let attempt=0;attempt<240;attempt++){
        if(token!==this.token||!this.active()||(this.wanted!==site.id&&!stereoCandidate([site],this.o.track)))return;
        const r=await fetch('/api/mars-stereo/'+encodeURIComponent(site.id));
        if(!r.ok&&r.status!==202)throw Error('Stereo acquisition unavailable');
        const result=await r.json();if(result.available){ready=result;break;}if(!result.loading)throw Error(result.error||'No stereo data');await wait(750);
      }
      if(!ready)throw Error('Stereo preparation timed out');
      const expected=site.id==='Sol0011_S003D0000_Z34'?'/mars-demo/stereo/':`/mars-demo/stereo_corridor/sites/${site.id}/`;
      if(ready.base_url!==expected)throw Error('Unregistered stereo asset path');
      if(token!==this.token||!this.active()||(this.wanted!==site.id&&!stereoCandidate([site],this.o.track)))return;
      this.setVisible(0);this.loaded=null;
      const ok=await this.drive.open(ready.base_url);
      if(token!==this.token||!ok){if(token!==this.token&&this.archiveMode)this.drive.unloadSite();if(!ok)throw Error('Stereo asset verification failed');return;}
      this.drive.motionPaused=true;this.drive.soil='firm';this.drive.regolith.clear();this.drive.effects.clear();
      this.scenery?.dispose();this.scenery=new RecordedScenery(this.drive.photoSky.material.uniforms.photo.value);this.drive.scene.add(this.scenery);
      this.loaded=site;const levels=Array.from(this.drive.heights).filter((h,i)=>this.drive.mask[i]&&h<-1);levels.sort((a,b)=>a-b);this.worldOffset=this.o.baseHeight(...site.origin)-levels[Math.floor(levels.length/2)];this.clearance=maskClearance(this.drive.mask,...this.drive.manifest.grid_shape);this.lastDistance=null;this.drive.resize();
      // Fade only the displayed patch rim into the orbital renderer. The source
      // triangles and collider are untouched, and holes remain transparent.
      this.rimFade={value:1};
      for(const mat of [this.drive.ground.material,this.drive.shadowReceiver.material]){
        const compile=mat.onBeforeCompile,cacheKey=mat.customProgramCacheKey();mat.transparent=true;
        mat.onBeforeCompile=shader=>{compile(shader);shader.uniforms.routeRim={value:site.source_radius_m};shader.uniforms.routeRimEnabled=this.rimFade;shader.fragmentShader=shader.fragmentShader.replace('#include <common>','#include <common>\nuniform float routeRim;uniform float routeRimEnabled;'+(shader.fragmentShader.includes('varying vec2 soilXY')?'':'varying vec2 soilXY;')).replace('#include <colorspace_fragment>','gl_FragColor.a*=mix(1.,1.-smoothstep(routeRim-3.,routeRim-.5,length(soilXY)),routeRimEnabled);\n#include <colorspace_fragment>');};mat.customProgramCacheKey=()=>cacheKey+'-route-rim-v1';mat.needsUpdate=true;
      }
    }catch{if(token===this.token){this.failed.set(site.id,performance.now());this.reason='Stereo unavailable · orbital playback continues';this.setVisible(0);}}
    finally{if(this.loading===site.id)this.loading=null;}
  }

  async prepareNext(){
    this.prepared??=new Set();const site=this.sites.filter(s=>s.cursor_distance_m>Math.max(this.loaded.cursor_distance_m,this.o.track.distance)).slice(0,2).find(s=>!this.prepared.has(s.id));
    if(!site||this.prefetched===site.id||this.prefetching||performance.now()-(this.lastPrefetch??-Infinity)<1000)return;
    this.prefetching=true;this.lastPrefetch=performance.now();
    try{const r=await fetch('/api/mars-stereo/'+encodeURIComponent(site.id)+'?selected=0'),result=await r.json();if(result.available){this.prefetched=site.id;this.prepared.add(site.id);}}catch{}finally{this.prefetching=false;}
  }

  beforeFrame(drive){
    const o=this.o,site=this.current;
    if(!site||site.id!==this.loaded?.id||!drive.surface||!o.track){this.setVisible(0);return false;}
    const p=o.track.pose(),local=localRoutePose(site,p),distance=o.track.distance,delta=this.lastDistance===null?0:Math.min(10,Math.abs(distance-this.lastDistance));
    // Prescribed route playback is not a prediction of mission slip or soil
    // history. Only the current measured six-wheel support is used.
    const travel=drive.travel.map(v=>v+delta),contact=solveContact(drive.baseHeight,local,0,travel,drive.contact);
    this.lastDistance=distance;
    this.supported=!!contact;
    drive.pose=local;if(contact)drive.contact=contact;drive.travel=travel;drive.distance=distance;drive.motionPaused=true;drive.steer=0;drive.demo=false;drive.keys.clear();drive.mouseDrive=drive.mouseSteer=0;
    drive.mast=o.viewMode==='surface';drive.rutsView=false;
    const angle=lookAngles(o.camera.getWorldDirection(new THREE.Vector3()).toArray());drive.yaw=angle.bearing-local.heading;drive.pitch=-angle.elevation;drive.mastPitch=angle.elevation;
    const h=o.height(p.east,p.north),range=o.camera.position.distanceTo(new THREE.Vector3(p.east,h+1,-p.north));
    if(range>160){this.reason='Orbital terrain · approaching stereo scale';this.setVisible(0);return false;}
    drive.cameraDistance=Math.max(1,range);drive.camera.fov=o.camera.fov;drive.camera.updateProjectionMatrix();
    drive.sky.enabled=o.sky.enabled;drive.sky.unix=o.sky.unix;drive.sky.running=false;drive.sky.overhead=false;drive.sky.dirty=true;
    const radius=site.source_radius_m,t=Math.max(0,Math.min(1,(radius-Math.hypot(local.east,local.north))/3)),weight=t*t*(3-2*t);
    this.reason=weight>.05?(contact?'Stereo terrain · approximate route alignment':'Partial stereo · orbital rover support'):'Stereo coverage edge · using orbital terrain';this.setVisible(weight);return weight>.001;
  }

  alignCamera(drive){
    const o=this.o,site=this.loaded;
    drive.camera.position.copy(o.camera.position).sub(new THREE.Vector3(site.origin[0],this.worldOffset,-site.origin[1]));drive.camera.quaternion.copy(o.camera.quaternion);drive.camera.fov=o.camera.fov;drive.camera.aspect=o.camera.aspect;drive.camera.updateProjectionMatrix();
  }

  setVisible(alpha){
    this.alpha=alpha;this.layer.style.opacity='1';this.layer.hidden=alpha<=.001;
    if(this.drive?.ground){this.drive.ground.material.opacity=alpha;this.drive.shadowReceiver.material.opacity=.78*alpha;if(this.drive.rover)this.drive.rover.visible=!!this.supported&&alpha>.95&&this.o.viewMode!=='surface';}
    if(this.o.rover&&this.o.viewMode!=='surface'&&!this.o.sky.overhead)this.o.rover.visible=!this.supported||alpha<=.95;
    if(alpha>.05){this.o.surface.hud.hidden=true;if(this.o.line)this.o.line.visible=false;}
    this.controls.querySelector('#mj-drive-here').disabled=alpha<=.05||!this.supported||!this.current||this.free;
  }

  driveHere(){
    if(this.alpha<=.05||!this.supported||!this.drive?.contact||this.free)return;this.scenery.visible=false;
    const o=this.o;o.playing=false;o.sky.running=false;this.free=true;this.layer.hidden=true;
    this.drive.$('view').prepend(this.drive.renderer.domElement);this.drive.root.querySelector('header strong').textContent=`Local free driving · sol ${this.loaded.sol}`;
    this.drive.root.querySelector('header span').textContent='Mission route paused · local exploration is separate';
    this.drive.root.querySelector('aside > h2').textContent='Drive from this route position';
    this.drive.root.querySelector('aside > h2').nextElementSibling.textContent='Approximate waypoint alignment · retained stereo triangles only';
    this.drive.$('rock').hidden=true;this.drive.$('reset').hidden=true;this.drive.$('pause').hidden=true;
    this.drive.soil='mixed';this.drive.$('soil').value='mixed';this.drive.$('tracks').checked=true;this.drive.$('dust').checked=true;
    this.rimFade.value=0;
    this.drive.distance=0;this.drive.groundSpeed=this.drive.wheelSpeed=0;
    this.drive.motionPaused=false;this.drive.last=0;this.drive.root.showModal();this.drive.resize();window.marsDriveActive=true;
    this.drive.rover.visible=true;this.drive.ground.material.opacity=1;this.drive.shadowReceiver.material.opacity=.78;
  }

  returnFromDrive(){
    if(!this.free)return;
    const o=this.o,d=this.drive,look=lookAngles(d.camera.getWorldDirection(new THREE.Vector3()).toArray()),anchor=new THREE.Vector3(d.pose.east,(d.height(d.pose.east,d.pose.north)??d.contact.origin[2])+1,-d.pose.north);
    const view=routeViewFromLook({...look,mast:d.mast,distance:d.camera.position.distanceTo(anchor),fov:d.camera.fov},o.track.pose().heading);
    o.restoreRouteView(view);o.playing=false;o.last=0;this.free=false;d.motionPaused=true;d.regolith.clear();d.rutTexture.needsUpdate=true;d.effects.clear();d.soil='firm';d.$('soil').value='firm';d.$('tracks').checked=false;d.$('dust').checked=false;this.lastDistance=null;
    this.layer.append(d.renderer.domElement);d.resize();window.marsDriveActive=o.root.open;this.update();
    this.rimFade.value=1;
  }

  terrainHeight(e,n){
    if(this.archiveMode)return this.archive.terrainHeight(e,n);
    if(!this.active()||!this.loaded||this.current?.id!==this.loaded.id||!this.drive?.surface||this.alpha<.001)return null;
    const z=this.drive.baseHeight(e-this.loaded.origin[0],n-this.loaded.origin[1]);if(z===null)return null;
    const base=this.o.baseHeight(e,n);return base+(this.worldOffset+z-base)*this.alpha;
  }

  readyForSurface(){
    if(this.archiveMode)return [...this.archive.tiles.values()].some(t=>stereoCandidate([t.site],this.o.track));
    return !!(this.loaded&&this.drive?.surface&&stereoCandidate([this.loaded],this.o.track));
  }

  audit(){if(this.archiveMode)return this.archive.audit();return{mode:this.free?'local_free_drive':'recorded_route',loaded:this.loaded?.id,loading:this.loading,current:this.current?.id,alpha:this.alpha,reason:this.reason,route_alignment:'approximate_RMC_translation_ENU_orientation',route_distance_m:this.o.track?.distance,local_pose:this.alpha>.001?{...this.drive.pose}:null,six_wheel_support:this.alpha>.001&&!!this.supported,rover_visible:!!this.drive?.rover?.visible,recorded_scenery:!!this.scenery?.visible,scheduled_pause:false};}
}
