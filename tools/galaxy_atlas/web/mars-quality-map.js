import * as THREE from 'three';
import {stereoCandidate} from './mars-stereo-path.js';
import {lookAngles} from './mars-view-handoff.js';
import {ease,stepLift,flightPose} from './mars-travel-flight.js';
// Orbital photographs are maps between stereo patches, never stretched into
// a wheel-scale landscape. One image pixel occupies at most one canvas pixel.
export class QualityTravelMap {
 constructor(owner){
  this.o=owner;this.opacity=0;this.canvas=document.createElement('canvas');this.canvas.className='mj-quality-map';this.canvas.hidden=true;this.canvas.setAttribute('aria-label','Orbital route map between detailed stereo sites');
  this.note=document.createElement('div');this.note.className='mj-quality-map-note';this.note.hidden=true;this.note.innerHTML='<strong>Orbital route map</strong><span>Real stereo terrain is not available here. The recorded journey continues.</span>';
  this.canvas.style.pointerEvents='none';owner.$('view').append(this.canvas,this.note);
  const label=document.createElement('label');label.innerHTML='<input id="mj-sharp-travel" type="checkbox" checked> Smooth zoom to a sharp route map between stereo sites';
  owner.$('route-controls').insertBefore(label,owner.$('distance-slider').parentElement);
  this.toggle=label.querySelector('input');
 }
 reset(){this.restoreCamera();this.near=null;this.lift=null;this.probe=null;this.active=false;this.image=null;this.map=null;this.opacity=0;this.canvas.hidden=this.note.hidden=true;}
 setImage(image){
  this.image=image;const o=this.o,map=document.createElement('canvas');map.width=image.width;map.height=image.height;const c=map.getContext('2d');c.drawImage(image,0,0);
  const [w,s,e,n]=o.bounds;c.strokeStyle='#ffcb6b';c.lineWidth=2;c.lineJoin='round';
  const xy=p=>[(p[0]-w)/(e-w)*map.width,(n-p[1])/(n-s)*map.height];
  c.beginPath();for(const segment of o.mission.segments){segment.coordinates.forEach((p,i)=>{const [x,y]=xy(p);if(i)c.lineTo(x,y);else c.moveTo(x,y);});}c.stroke();
  for(const site of o.stereo.sites){const [x,y]=xy(site.lon_lat);c.fillStyle='#73e6f4';c.fillRect(x-2,y-2,4,4);}
  this.map=map;this.lastDraw=0;
 }
 requested(){const o=this.o;return !!(this.map&&o.track&&this.toggle.checked&&['surface','follow'].includes(o.viewMode)&&!o.sky.overhead&&!o.photoStop&&!o.stereo.visiting&&!o.stereo.traversal.free);}
 restoreCamera(){if(this.near){this.o.camera.position.copy(this.near.position);this.o.camera.quaternion.copy(this.near.quaternion);this.near=null;}}
 moveCamera(dt){
  const o=this.o;if(!this.requested()){this.lift=null;if(o.ground){o.ground.material.opacity=1;o.ground.material.transparent=false;}return;}
  const traversal=o.stereo.traversal,ready=traversal.readyForSurface();
  let target=ready?0:1;
  if(ready&&o.playing){
   // Probe an independent cursor along the actual line, never a straight-line
   // guess. Only already loaded stereo sources count as surface coverage.
   const sites=traversal.archiveMode?[...traversal.archive.tiles.values()].map(t=>t.site):[traversal.loaded];
   this.probe??=Object.assign(Object.create(Object.getPrototypeOf(o.track)),o.track);
   const speed=Number(o.$('speed').value),span=Math.min(1200,speed*6),step=Math.max(.5,span/128);
   let edge=span;
   for(let ahead=step;ahead<=span;ahead+=step){this.probe.seek(o.track.distance+ahead);if(!stereoCandidate(sites,this.probe)){edge=ahead;break;}}
   target=ease(1-edge/Math.max(.001,span));
  }
  this.lift=this.lift===null||this.lift===undefined?(ready?0:1):stepLift(this.lift,target,dt);
  this.phase=this.lift<.001?'surface':this.lift>.999?'map':target>this.lift?'zooming_out':'zooming_in';
  this.near={position:o.camera.position.clone(),quaternion:o.camera.quaternion.clone()};
  const direction=o.camera.getWorldDirection(new THREE.Vector3()),angles=lookAngles(direction.toArray());this.bearing=angles.bearing;
  const box=o.$('view').getBoundingClientRect(),ratio=Math.min(devicePixelRatio,2),width=box.width*ratio,height=box.height*ratio;
  const scale=Math.min(1,Math.max(width/this.map.width,height/this.map.height));
  const texel=Math.max(o.extent[0]/this.map.width,o.extent[1]/this.map.height);
  this.mapDistance=texel*height/(2*Math.tan(THREE.MathUtils.degToRad(o.camera.fov/2))*scale);
  const p=o.track.pose(),anchor=[p.east,o.baseHeight(p.east,p.north),-p.north];
  const pose=flightPose(this.near.position.toArray(),anchor,angles.bearing,angles.elevation,this.lift,this.mapDistance);
  o.camera.position.fromArray(pose.position);o.camera.lookAt(o.camera.position.clone().add(new THREE.Vector3(...pose.direction)));
  // Orbital pixels are revealed only at their useful viewing scale. This
  // prevents a blurry orbital floor during either side of the camera flight.
  const metresPerPixel=Math.max(0,o.camera.position.y-anchor[1])*2*Math.tan(THREE.MathUtils.degToRad(o.camera.fov/2))/Math.max(1,height);
  o.ground.material.transparent=true;o.ground.material.opacity=ease((metresPerPixel/texel-.65)/.35);
  this.groundOpacity=o.ground.material.opacity;this.metresPerPixel=metresPerPixel;
 }
 update(){
  const o=this.o,requested=this.requested();
  // Introduce the crisp context map before the camera clears sparse
  // stereo, so holes do not become an empty/blurred transition frame.
  this.opacity=requested?ease(((this.lift??0)-.025)/.175):0;
  const visible=this.opacity>.001;this.canvas.hidden=this.note.hidden=!visible;
  this.canvas.style.opacity=this.note.style.opacity=String(this.opacity);this.active=visible;
  if(!requested)return;
  const loading=o.stereo.traversal.loading||o.stereo.traversal.archive?.loading;
  this.note.querySelector('span').textContent=loading?'Preparing real stereo terrain. The recorded journey continues on the map.':'No ready stereo patch at this position. The recorded journey continues on the map.';
  if((this.lift??0)>.05){o.stereo.badge.dataset.kind='orbital';o.stereo.badge.textContent=this.phase==='zooming_out'?'ZOOMING OUT · locating the rover on the recorded route':this.phase==='zooming_in'?'ZOOMING INTO REAL STEREO TERRAIN · heading retained':'ORBITAL ROUTE MAP · source image resolution · no close-up terrain invented';}
  if(!visible)return;
  const box=o.$('view').getBoundingClientRect(),ratio=Math.min(devicePixelRatio,2),width=Math.round(box.width*ratio),height=Math.round(box.height*ratio);
  if(!width||!height)return;
  if(this.canvas.width!==width||this.canvas.height!==height){this.canvas.width=width;this.canvas.height=height;this.lastDraw=0;}
  const c=this.canvas.getContext('2d'),im=this.map,[w,s,e,n]=o.bounds,p=o.track.pose();
  const px=(p.lonLat[0]-w)/(e-w)*im.width,py=(n-p.lonLat[1])/(n-s)*im.height;
  const ppm=Math.min(this.map.width/o.extent[0],this.map.height/o.extent[1],height/(2*this.mapDistance*Math.tan(THREE.MathUtils.degToRad(o.camera.fov/2))));
  const sx=o.extent[0]*ppm/im.width,sy=o.extent[1]*ppm/im.height;this.scale=Math.max(sx,sy);
  c.fillStyle='#070c12';c.fillRect(0,0,width,height);c.imageSmoothingEnabled=true;
  c.save();c.translate(width/2,height/2);c.rotate(-this.bearing);c.scale(sx,sy);c.drawImage(im,-px,-py);c.restore();
  c.save();c.translate(width/2,height/2);c.rotate(p.heading-this.bearing);c.scale(ratio,ratio);c.strokeStyle='#162431';c.lineWidth=3;c.fillStyle='#ffef9b';c.beginPath();c.moveTo(0,-12);c.lineTo(7,8);c.lineTo(0,4);c.lineTo(-7,8);c.closePath();c.stroke();c.fill();c.restore();
 }
 audit(){return{enabled:this.toggle.checked,visible:!!this.active,opacity:this.opacity,source_pixel_scale:this.scale??null,phase:this.phase,lift:this.lift,bearing_rad:this.bearing,map_distance_m:this.mapDistance,orbital_opacity:this.groundOpacity,policy:'sharp-map-gaps-v1',transition:'continuous-camera-flight-v1'};}
}
