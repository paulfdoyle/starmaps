import * as THREE from 'three';
import {PhotoStops} from './mars-photo-stops.js';
import {advanceRecordedJourney} from './mars-journey-stops.js';
import {stereoSiteIndex,openStereoCorridor} from './mars-stereo-corridor.js';
import {lookAngles,routeViewFromLook,smoothHandoff,wrapAngle} from './mars-view-handoff.js';
import {StereoTraversal} from './mars-stereo-traversal.js';

const up=new THREE.Vector3(0,1,0);
function cameraPose(camera){return{position:camera.position.clone(),quaternion:camera.quaternion.clone(),fov:camera.fov};}
function aimedPose(position,target,fov){return{position,quaternion:new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().lookAt(position,target,up)),fov};}

export class StereoJourney{
  constructor(owner){
    this.o=owner;this.token=0;this.prepared=new Set();this.sites=[];
    this.panel=document.createElement('section');this.panel.className='mars-stereo-route-controls';
    this.panel.innerHTML=`<h3>Rover stereo sites</h3><p class="mj-terrain-legend">◆ Cyan diamonds: rover stereo sites<br>● Gold dots: real panoramas<br>Route between sites: orbital terrain</p><label><input id="mj-auto-stereo" type="checkbox" checked> Use stereo terrain along the route</label><small>Playback keeps following the recorded path through measured stereo ground. No timed stop. Pause &amp; look around or Drive here when you choose. Use 1–10 m/s to see the detail.</small><label><input id="mj-photo-context" type="checkbox" checked> Recorded distant scenery</label><small>Fixed capture-site photo behind the terrain, including through some gaps. No driveable geometry or translational parallax. Hidden for night/overhead sky.</small><details><summary>Surface reconstruction</summary><label><input id="mj-strict-stereo" type="checkbox"> Show measured samples only</label><small>Small, locally bracketed stereo gaps within 12 cm are reconstructed for display. Larger gaps stay missing. The original measured surface is retained separately.</small></details><label>Inspect a stereo station<select id="mj-stereo-site"></select></label><button id="mj-visit-stereo">Inspect selected stereo site</button><p id="mj-stereo-info"></p>`;
    owner.root.querySelector('aside').insertBefore(this.panel,owner.surface.panel);
    this.$=id=>owner.root.querySelector('#mj-'+id);
    this.autoLabel=this.$('auto-stereo').closest('label');owner.$('photo-pauses').closest('label').after(this.autoLabel);
    this.$('auto-stereo').checked=new URLSearchParams(location.search).get('stereo-visits')!=='0';
    this.$('visit-stereo').onclick=()=>this.visit(this.sites[Number(this.$('stereo-site').value)],false);
    this.badge=document.createElement('div');this.badge.id='mj-terrain-kind';this.badge.className='mj-terrain-kind';this.badge.setAttribute('role','status');owner.$('view').append(this.badge);
    this.legend=document.createElement('div');this.legend.className='mj-stereo-legend';this.legend.innerHTML='<span>◆ Rover stereo sites</span><span>● Real panoramas</span>';owner.$('view').append(this.legend);
    this.gapBanner=document.createElement('div');this.gapBanner.className='mj-route-gap-notice';this.gapBanner.hidden=true;this.gapBanner.setAttribute('role','status');owner.$('view').append(this.gapBanner);
    this.traversal=new StereoTraversal(owner,()=>this.$('auto-stereo').checked);
    this.ready=stereoSiteIndex().then(index=>this.index=index).catch(error=>{this.error=error.message;});
  }

  reset(){
    this.traversal.reset();
    this.token++;this.visiting=null;this.plan=null;this.sites=[];this.glyphs=[];this.prepared.clear();
    if(this.markers){this.markers.parent?.remove(this.markers);this.markers.geometry.dispose();this.markers.material.dispose();this.markers=null;}
  }

  async selectMission(mission){
    this.reset();const token=this.token;await this.ready;if(token!==this.token)return;
    this.sites=(this.index?.sites??[]).filter(s=>(s.mission??'perseverance')===mission.id);
    this.panel.hidden=!this.sites.length;
    this.autoLabel.hidden=!this.sites.length;
    this.$('stereo-site').replaceChildren();
    this.sites.forEach((s,i)=>{const option=document.createElement('option');option.value=i;option.textContent=`Sol ${s.sol} · ${(s.route.distance_m/1000).toFixed(2)} km · ${s.source_radius_m*2} m patch`;this.$('stereo-site').append(option);});
    this.panel.querySelector('small').textContent=mission.id==='perseverance'?'Playback follows the recorded path through measured stereo ground. No timed stop. Pause & look around or Drive here when you choose. Use 1–10 m/s to see the detail.':'Playback follows the recorded path through sparse, original Navcam stereo patches. No timed stop. Pause & look around at any time. Monochrome stereo; real panoramas remain available separately. Local manual driving is currently available in the Perseverance lab.';
    this.$('visit-stereo').textContent=mission.id==='perseverance'?'Inspect selected stereo site':'Go to stereo site on route';
    if(this.sites.length&&this.o.track){
      this.plan=new PhotoStops(this.sites,this.o.track);
      const positions=this.sites.map(s=>{const [e,n]=this.o.track.project(s.lon_lat);return new THREE.Vector3(e,this.o.contextHeight(e,n)+12,-n);});
      const material=new THREE.ShaderMaterial({depthTest:false,depthWrite:false,transparent:true,uniforms:{size:{value:12*this.o.renderer.getPixelRatio()}},vertexShader:'uniform float size;void main(){gl_PointSize=size;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',fragmentShader:'void main(){vec2 p=abs(gl_PointCoord-.5);if(p.x+p.y>.5)discard;gl_FragColor=vec4(.35,.91,1.,1.);\n#include <colorspace_fragment>\n}'});
      this.markers=new THREE.Points(new THREE.BufferGeometry().setFromPoints(positions),material);this.markers.renderOrder=5;this.o.content.add(this.markers);
      const imagery=mission.id==='perseverance'?'Selected patches span about 40 m, using source RGB camera mosaics. Upstream reconstruction and texture repairs remain visible.':'Navcam patches extend up to 48 m across, with incomplete coverage. They use original monochrome stereo imagery.';
      this.$('stereo-info').textContent=`${this.sites.length} source-matched stations, prepared as you approach. ${imagery} Approximate route placement uses the station waypoint and source ENU axes; it is not a jointly registered mission terrain model. Unsupported ground remains labelled orbital terrain.`;
    }else if(this.error)this.$('stereo-info').textContent='Stereo catalogue unavailable; the route remains orbital terrain.';
    this.traversal.reset(this.sites);this.update();
  }

  rebase(){if(this.o.track)this.plan?.rebase(this.o.track);this.gapNotice=null;}

  cancelFlight(){
    if(!this.visiting||!['approaching','departing'].includes(this.visiting.phase))return false;
    this.visiting=null;this.o.playing=false;this.o.last=0;this.update();return true;
  }

  advance(metres){
    const o=this.o;
    const result=advanceRecordedJourney(o.track,metres,o.$('photo-pauses').checked?o.photoStops:null,o.$('gap-pauses').checked);
    if(result.skippedGap)this.gapNotice={...result.skippedGap,until:performance.now()+8000};
    return result;
  }


  async visit(site,automatic){
    const o=this.o;if(!site||!o.track||this.visiting)return;
    if(site.provider==='pds_navcam_xyz'){o.cancelPhotoStop({restore:true});o.track.select(site.route.segment,site.route.offset_m);o.photoStops?.rebase(o.track);this.rebase();o.setView('follow');o.playing=false;o.updateStop();this.update();return;}
    o.cancelPhotoStop({restore:true});
    if(!automatic){
      o.track.select(site.route.segment,site.route.offset_m);o.photoStops?.rebase(o.track);this.rebase();
      this.plan?.markPhoto(this.sites.indexOf(site));
    }
    const view=o.captureRouteView(),token=this.token,pose=o.track.pose(),height=o.height(pose.east,pose.north),anchor=new THREE.Vector3(pose.east,height+1,-pose.north);
    const savedCamera=cameraPose(o.camera),bearing=view.mode==='surface'?pose.heading+view.yaw:-view.yaw,elevation=view.mode==='surface'?view.pitch:-view.pitch;
    const direction=new THREE.Vector3(Math.sin(bearing)*Math.cos(elevation),Math.sin(elevation),-Math.cos(bearing)*Math.cos(elevation)),distance=view.mode==='surface'?1:Math.max(3.5,Math.min(25,view.cameraDistance));
    const destination=view.mode==='surface'?anchor.clone().add(new THREE.Vector3(0,1,0)):anchor.clone().addScaledVector(direction,-distance);
    const look=lookAngles(direction.toArray());
    this.visiting={id:site.id,phase:'approaching',distance:o.track.distance,view,pose,anchor,savedCamera,savedLookTarget:o.lookTarget?.clone(),entry:{...look,heading:pose.heading,distance,mode:view.mode,fov:o.camera.fov}};
    o.playing=false;o.sky.running=false;o.surface.touring=false;o.surface.photoToken++;o.surface.canvas.hidden=true;
    o.root.classList.remove('mars-photo-active');
    o.updateStop();this.update();
    const endpoint=aimedPose(destination,view.mode==='surface'?destination.clone().add(direction):anchor,savedCamera.fov);
    this.fly(endpoint,view.mode==='overview'?4200:2400,()=>{
      if(token!==this.token||!this.visiting||!o.root.open)return;
      const saved=this.visiting;saved.phase='loading';
      o.line.visible=false;o.marker.visible=false;if(o.surface.markers)o.surface.markers.visible=false;
      o.renderer.render(o.scene,o.camera);
      const frame=document.createElement('canvas');frame.width=o.renderer.domElement.width;frame.height=o.renderer.domElement.height;frame.getContext('2d').drawImage(o.renderer.domElement,0,0);
      openStereoCorridor(site.route.distance_m,{
        site,automatic,entry:saved.entry,frame,
        onPhase:phase=>{if(token===this.token&&this.visiting)this.visiting.phase=phase;},
        onBeforeReturn:handoff=>{if(token===this.token&&this.visiting)this.prepareReturn(handoff);},
        onReturn:info=>{if(token===this.token&&this.visiting&&o.root.open)this.returnToRoute(info);},
      }).catch(()=>this.returnToRoute({resume:automatic}));
    });
  }

  fly(to,duration,done){
    this.visiting.flight={from:cameraPose(this.o.camera),to,started:performance.now(),duration:matchMedia('(prefers-reduced-motion: reduce)').matches?0:duration,done};
  }

  tick(now){
    const saved=this.visiting;if(!saved)return;
    const o=this.o,flight=saved.flight;
    if(flight){
      const t=flight.duration?Math.min(1,(now-flight.started)/flight.duration):1,mix=smoothHandoff(t);
      const a=flight.from.position.clone().sub(saved.anchor),b=flight.to.position.clone().sub(saved.anchor),r0=Math.max(.1,a.length()),r1=Math.max(.1,b.length()),radius=Math.exp(THREE.MathUtils.lerp(Math.log(r0),Math.log(r1),mix));
      const radial=a.divideScalar(r0).lerp(b.divideScalar(r1),mix);if(radial.lengthSq()<1e-8)radial.copy(b);
      o.camera.position.copy(saved.anchor).addScaledVector(radial.normalize(),radius);const floor=o.height(o.camera.position.x,-o.camera.position.z);if(floor!==null)o.camera.position.y=Math.max(o.camera.position.y,floor+.6);
      o.camera.quaternion.slerpQuaternions(flight.from.quaternion,flight.to.quaternion,mix);o.camera.fov=THREE.MathUtils.lerp(flight.from.fov,flight.to.fov,mix);o.camera.updateProjectionMatrix();
      if(saved.returnHeading!==undefined&&o.rover)o.rover.rotation.y=Math.PI-(saved.returnHeading+wrapAngle(saved.pose.heading-saved.returnHeading)*mix);
      if(t===1){saved.flight=null;flight.done();}
    }
    if(this.visiting&&o.camera.position.distanceTo(saved.anchor)<1000){o.line.visible=false;o.marker.visible=false;if(o.surface.markers)o.surface.markers.visible=false;}
    if(this.visiting&&['approaching','loading','leaving','departing'].includes(this.visiting.phase))o.renderer.render(o.scene,o.camera);
    this.update();
  }

  prepareReturn(handoff){
    const saved=this.visiting,o=this.o;if(!saved||!handoff)return;
    saved.handoff=handoff;
    o.camera.position.copy(saved.anchor).add(new THREE.Vector3(...handoff.offset));o.camera.quaternion.fromArray(handoff.quaternion);o.camera.fov=handoff.fov;o.camera.updateProjectionMatrix();
    o.rover.rotation.y=Math.PI-handoff.heading;
    o.renderer.render(o.scene,o.camera);
  }

  returnToRoute({resume}){
    const saved=this.visiting,o=this.o;if(!saved||saved.phase==='departing')return;
    const handoff=saved.handoff,entry=saved.entry;
    const changed=handoff&&(Math.abs(wrapAngle(handoff.bearing-entry.bearing))>1e-5||Math.abs(handoff.elevation-entry.elevation)>1e-5||Math.abs(handoff.distance-entry.distance)>.02||handoff.mast!==(entry.mode==='surface'));
    const view=changed&&saved.view.mode!=='overview'?routeViewFromLook(handoff,saved.pose.heading):saved.view;
    o.restoreRouteView(view);saved.phase='departing';saved.returnHeading=handoff?.heading??saved.pose.heading;
    let endpoint;
    if(view.mode==='overview')endpoint=saved.savedCamera;
    else if(view.mode==='surface'){
      const eye=saved.anchor.clone().add(new THREE.Vector3(0,1,0)),bearing=saved.pose.heading+view.yaw,direction=new THREE.Vector3(Math.sin(bearing)*Math.cos(view.pitch),Math.sin(view.pitch),-Math.cos(bearing)*Math.cos(view.pitch));
      endpoint=aimedPose(eye,eye.clone().add(direction),view.fov);
    }else{
      const eye=saved.anchor.clone().add(new THREE.Vector3(Math.sin(view.yaw)*Math.cos(view.pitch),Math.sin(view.pitch),Math.cos(view.yaw)*Math.cos(view.pitch)).multiplyScalar(view.cameraDistance));endpoint=aimedPose(eye,saved.anchor,view.fov);
    }
    this.fly(endpoint,view.mode==='overview'?4200:2400,()=>{
      if(this.visiting!==saved)return;
      o.lookTarget=view.mode==='overview'?(saved.savedLookTarget?.clone()??new THREE.Vector3()):saved.anchor.clone();o.cameraSet=true;
      this.visiting=null;o.last=0;o.playing=resume;o.$('play').disabled=false;window.marsDriveActive=true;this.update();o.updateStop();
    });
    window.marsDriveActive=true;
  }

  pick(event){
    const box=this.o.renderer.domElement.getBoundingClientRect(),x=event.clientX-box.left,y=event.clientY-box.top;
    const hit=this.glyphs?.filter(g=>g.visible&&Math.hypot(g.x-x,g.y-y)<11).sort((a,b)=>Math.hypot(a.x-x,a.y-y)-Math.hypot(b.x-x,b.y-y))[0];
    if(!hit)return false;this.visit(this.sites[hit.index],false);return true;
  }

  update(){
    const o=this.o;
    this.traversal.update();
    this.gapBanner.hidden=!this.gapNotice||performance.now()>this.gapNotice.until;
    if(!this.gapBanner.hidden)this.gapBanner.textContent=`ROUTE DATA GAP · ${this.gapNotice.metres.toFixed(1)} m · advanced to the next recorded position; no path is invented across the missing interval`;
    const panorama=o.viewMode==='panorama'&&!o.sky.overhead;
    this.badge.hidden=!o.track||o.sky.overhead||panorama;
    this.legend.hidden=!this.sites.length||o.viewMode!=='overview'||o.sky.overhead||!!this.visiting;
    this.badge.dataset.kind=this.visiting?'stereo':'orbital';
    this.badge.textContent=this.visiting?`Rover stereo stop · ${{approaching:'approaching on orbital terrain',loading:'loading measured local terrain',departing:'returning to the orbital journey'}[this.visiting.phase]??'recorded route paused'}`:o.pose&&o.surface.height(o.pose.east,o.pose.north)!==null?'ORBITAL TERRAIN · HiRISE DTM · ~1–2 m source heights · no rover stereo between stops':'ORBITAL TERRAIN · coarse MOLA relief · 463 m source pixels · no rover stereo here';
    if(!this.visiting&&this.traversal.alpha>.05){this.badge.dataset.kind='stereo';this.badge.textContent=`${(this.traversal.archiveMode?!this.traversal.archive.supported:!this.traversal.supported)?'PARTIAL ROVER STEREO':'ROVER STEREO TERRAIN'} · sol ${this.traversal.loaded.sol}${this.traversal.archiveMode?' · Navcam mono'+(!o.$('strict-stereo').checked?' · fine gaps reconstructed':' · measured only'):''}${o.$('photo-context').checked?' · photo background':''}`;}
    else if(!this.visiting&&this.traversal.current)this.badge.textContent+=' · '+this.traversal.reason;
    if(this.markers){
      this.markers.visible=o.viewMode==='overview'&&!o.sky.overhead&&!this.visiting;
      const box=o.renderer.domElement.getBoundingClientRect(),positions=this.markers.geometry.attributes.position;
      this.glyphs=this.sites.map((s,index)=>{const v=new THREE.Vector3().fromBufferAttribute(positions,index).project(o.camera);return{id:s.id,sol:s.sol,index,x:(v.x+1)*box.width/2,y:(1-v.y)*box.height/2,visible:this.markers.visible&&v.z>=-1&&v.z<=1&&Math.abs(v.x)<=1&&Math.abs(v.y)<=1};});
    }
    if(!this.visiting&&o.playing&&this.$('auto-stereo').checked&&this.plan){
      const next=this.plan.next(o.track),site=next&&this.sites[next.photos[0]];
      if(site&&site.route.distance_m-o.track.distance<Math.min(1000,Math.max(100,Number(o.$('speed').value)*5))&&!this.prepared.has(site.id)){
        this.prepared.add(site.id);
        fetch('/api/mars-stereo/'+encodeURIComponent(site.id)+'?selected=0').catch(()=>{});
      }
    }
  }

  audit(){return{sites:this.sites.length,enabled:this.$('auto-stereo').checked,traversal:this.traversal.audit(),gap_notice:this.gapNotice&&performance.now()<this.gapNotice.until?this.gapNotice:null,visit:this.visiting?{id:this.visiting.id,phase:this.visiting.phase,distance_m:this.visiting.distance,heading_rad:this.visiting.pose.heading,rover_heading_rad:wrapAngle(Math.PI-(this.o.rover?.rotation.y??Math.PI)),entry:this.visiting.entry,handoff:this.visiting.handoff}:null,terrain:this.visiting?'rover_stereo_stop':this.traversal.alpha>.05?'rover_stereo':'orbital',markers:this.glyphs??[]};}
}
