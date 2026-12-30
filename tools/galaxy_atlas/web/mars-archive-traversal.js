import * as THREE from 'three';
import {checkedAsset} from './mars-sky.js';
import {StereoSurface} from './mars-mobility.js';
import {stereoRouteSites,stereoCandidate,localRoutePose} from './mars-stereo-path.js';
import {stereoMesh,RecordedScenery} from './mars-stereo-media.js';

const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const smooth=t=>{t=Math.max(0,Math.min(1,t));return t*t*(3-2*t);};
function geometry(bytes){
  const d=new DataView(bytes),nv=d.getUint32(8,true),nf=d.getUint32(12,true);
  if(new TextDecoder().decode(new Uint8Array(bytes,0,8))!=='MARSMSH1'||nv>2000000||nf>3000000||bytes.byteLength!==16+nv*48+nf*12)throw Error('Invalid archive stereo mesh');
  const v=new Float32Array(bytes,16,nv*12),f=new Uint32Array(bytes,16+nv*48,nf*3),p=new Float32Array(nv*3),uv=new Float32Array(nv*2);
  if(v.some(x=>!Number.isFinite(x))||f.some(x=>x>=nv))throw Error('Invalid stereo coordinates');
  for(let i=0;i<nv;i++){p.set([v[i*12],v[i*12+2],-v[i*12+1]],i*3);uv.set([v[i*12+6],v[i*12+7]],i*2);}
  const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.BufferAttribute(p,3));g.setAttribute('uv',new THREE.BufferAttribute(uv,2));g.setIndex(new THREE.BufferAttribute(f,1));g.computeVertexNormals();g.computeBoundingSphere();return g;
}
async function photo(bytes,type){const url=URL.createObjectURL(new Blob([bytes],{type}));try{const t=await new THREE.TextureLoader().loadAsync(url);t.flipY=false;t.colorSpace=THREE.SRGBColorSpace;t.anisotropy=16;return t;}finally{URL.revokeObjectURL(url);}}

export class ArchiveTraversal{
  constructor(owner,layer){this.o=owner;this.layer=layer;this.token=0;this.failed=new Map();this.tiles=new Map();this.pending=new Set();this.alpha=0;this.reason='No stereo patch here';this.sites=[];this.prepared=new Set();}
  reset(sites){this.token++;this.pending.clear();this.loading=null;this.sites=this.o.track?stereoRouteSites(sites,this.o.track):[];this.failed.clear();this.prepared.clear();this.loaded=null;this.current=null;this.activeRequest=false;this.hide();for(const t of this.tiles.values())this.dispose(t);this.tiles.clear();if(this.rover){this.scene.remove(this.rover);this.rover.geometry.dispose();this.rover.material.dispose();this.rover=null;}}
  init(){
    if(this.renderer)return;
    this.scene=new THREE.Scene();this.camera=new THREE.PerspectiveCamera();this.renderer=new THREE.WebGLRenderer({antialias:true,alpha:true,stencil:true,powerPreference:'low-power'});this.renderer.outputColorSpace=THREE.SRGBColorSpace;this.renderer.setPixelRatio(Math.min(2,devicePixelRatio));this.renderer.setClearColor(0,0);this.renderer.shadowMap.enabled=true;this.renderer.shadowMap.type=THREE.PCFSoftShadowMap;
    this.renderer.domElement.style.position='absolute';this.renderer.domElement.style.inset='0';this.layer.append(this.renderer.domElement);
    this.ambient=new THREE.AmbientLight(0xffffff,2);this.sun=new THREE.DirectionalLight(0xffffff,2);this.sun.castShadow=true;this.sun.shadow.mapSize.set(2048,2048);Object.assign(this.sun.shadow.camera,{left:-7,right:7,top:7,bottom:-7,near:.1,far:50});this.sun.shadow.bias=-.00007;this.sun.shadow.normalBias=.003;this.scene.add(this.ambient,this.sun,this.sun.target);
  }
  hide(){this.alpha=0;this.supported=false;this.layer.hidden=true;if(this.o.rover&&this.o.viewMode!=='surface'&&!this.o.sky.overhead)this.o.rover.visible=true;}
  dispose(tile){this.scene.remove(tile.ground,tile.shadow);tile.ground.geometry.dispose();if(tile.measuredGeometry!==tile.ground.geometry)tile.measuredGeometry.dispose();if(tile.displayGeometry!==tile.ground.geometry)tile.displayGeometry.dispose();tile.ground.material.map.dispose();tile.ground.material.dispose();tile.shadow.material.dispose();tile.scenery?.material.uniforms.photo.value.dispose();tile.scenery?.dispose();}
  async load(site){
    if(this.pending.size>=2||this.pending.has(site.id)||this.tiles.has(site.id)||performance.now()-(this.failed.get(site.id)??-Infinity)<60000)return;
    const token=this.token;this.pending.add(site.id);this.loading=this.pending.values().next().value;let g,texture,context;
    try{
      let base;
      for(let i=0;i<320;i++){
        if(token!==this.token||!this.o.root.open)return;
        const r=await fetch('/api/mars-stereo/'+encodeURIComponent(site.id));if(!r.ok&&r.status!==202)throw Error('Stereo archive unavailable');
        const result=await r.json();if(result.available){base=result.base_url;this.prepared.add(site.id);break;}if(!result.loading)throw Error(result.error||'Stereo unavailable');await wait(750);
      }
      if(base!==`/mars-demo/stereo_corridor/sites/${site.id}/`)throw Error('Unregistered archive stereo path');
      const m=await fetch(base+'manifest.json').then(r=>{if(!r.ok)throw Error('Missing stereo manifest');return r.json();});
      if(m.format!=='starmaps.mars-driving.v1'||m.mission!==site.mission||m.source_item!==site.id||!['pds-navcam-xyz-v1','pds-navcam-fused-v2'].includes(m.provenance.revision)||m.surface.path!=='surface.jpg'||m.grid_shape.join(',')!=='500,500')throw Error('Wrong mission or invalid archive manifest');
      const [bytes,displayBytes,image,backdrop]=await Promise.all([stereoMesh(base,m.mesh),stereoMesh(base,m.render_mesh??m.mesh),checkedAsset(base+'surface.jpg',m.surface.sha256,30000000),m.backdrop?checkedAsset(base+m.backdrop.path,m.backdrop.sha256,12000000):null]);
      if(token!==this.token||!this.o.rover)return;
      site={...site,source_radius_m:m.source_radius_m??site.source_radius_m};const surface=new StereoSurface(bytes),displaySurface=new StereoSurface(displayBytes),measuredGeometry=geometry(bytes);g=geometry(displayBytes);texture=await photo(image,'image/jpeg');if(backdrop)context=await photo(backdrop,'image/webp');
      if(token!==this.token)return;
      this.init();
      if(!this.rover){this.rover=new THREE.Mesh(this.o.rover.geometry.clone(),this.o.rover.material.clone());this.rover.scale.copy(this.o.rover.scale);this.rover.castShadow=true;this.rover.receiveShadow=true;this.scene.add(this.rover);}
      const levels=[];for(let e=-6;e<=6;e+=.5)for(let n=-6;n<=6;n+=.5){if(Math.hypot(e,n)<2.5)continue;const h=surface.height(e,n);if(h!==null)levels.push(h);}
      if(!levels.length)throw Error('No measured station surroundings');levels.sort((a,b)=>a-b);
      let offset=this.o.baseHeight(...site.origin)-levels[Math.floor(levels.length/2)],alignment='orbital_station_height',overlap=0;
      const old=[...this.tiles.values()].find(t=>Math.hypot(t.site.origin[0]-site.origin[0],t.site.origin[1]-site.origin[1])<t.site.source_radius_m+site.source_radius_m);
      if(old){
        const delta=[];for(let e=-20;e<=20;e+=2)for(let n=-20;n<=20;n+=2){const z=surface.height(e,n),h=old.surface.height(e+site.origin[0]-old.site.origin[0],n+site.origin[1]-old.site.origin[1]);if(z!==null&&h!==null)delta.push(old.offset+h-z);}
        if(delta.length>=15){delta.sort((a,b)=>a-b);const fit=delta[Math.floor(delta.length/2)];if(Math.abs(fit-offset)<5){offset=fit;alignment='overlap_median_vertical_display_registration';overlap=delta.length;}}
      }
      const material=new THREE.MeshBasicMaterial({map:texture,transparent:true,side:THREE.FrontSide,stencilWrite:true,stencilRef:1,stencilFunc:THREE.GreaterStencilFunc,stencilZPass:THREE.ReplaceStencilOp});
      // Each visible pixel is drawn by the nearer selected patch once. Observed
      // ground in the previous patch remains visible through the next one's holes.
      const ground=new THREE.Mesh(g,material);ground.position.set(site.origin[0],offset,-site.origin[1]);
      const shadow=new THREE.Mesh(g,new THREE.ShadowMaterial({opacity:.65,side:THREE.FrontSide,depthWrite:false,depthFunc:THREE.EqualDepth}));shadow.position.copy(ground.position);shadow.receiveShadow=true;shadow.renderOrder=10;
      const scenery=context?new RecordedScenery(context):null;if(scenery)this.scene.add(scenery);
      this.scene.add(ground,shadow);this.tiles.set(site.id,{site,surface,displaySurface,measuredGeometry,displayGeometry:ground.geometry,ground,shadow,scenery,manifest:m,offset,alignment,overlap,fade:0});g=texture=context=null;
      if(this.tiles.size>2){const p=this.o.track.pose(),drop=[...this.tiles.values()].sort((a,b)=>Math.hypot(p.east-b.site.origin[0],p.north-b.site.origin[1])-Math.hypot(p.east-a.site.origin[0],p.north-a.site.origin[1]))[0];this.tiles.delete(drop.site.id);this.dispose(drop);}
    }catch{if(token===this.token){this.failed.set(site.id,performance.now());this.reason='Stereo unavailable · orbital playback continues';}}
    finally{g?.dispose();texture?.dispose();context?.dispose();if(token===this.token){this.pending.delete(site.id);this.loading=this.pending.values().next().value??null;}}
  }
  terrainHeight(e,n){
    if(!this.activeRequest||!this.o.root.open||!['follow','surface'].includes(this.o.viewMode)||this.o.sky.overhead)return null;
    let total=0,weighted=0,alpha=0;
    for(const t of this.tiles.values()){
      const x=e-t.site.origin[0],y=n-t.site.origin[1],r=Math.hypot(x,y),blend=(1-smooth((r-(t.site.source_radius_m-3))/3))*t.fade;
      if(blend<.001)continue;const z=(this.o.$('strict-stereo')?.checked?t.surface:t.displaySurface).height(x,y);if(z===null)continue;const w=blend*Math.max(.1,t.site.source_radius_m-r);total+=w;weighted+=(t.offset+z)*w;alpha=Math.max(alpha,blend);
    }
    if(!total)return null;const base=this.o.baseHeight(e,n);return base+(weighted/total-base)*alpha;
  }
  prefetch(){
    if(this.prefetching||performance.now()-(this.lastPrefetch??0)<2000)return;
    const d=this.o.track.distance,next=this.sites.filter(s=>s.cursor_distance_m>d+10&&!this.tiles.has(s.id)).slice(0,2).find(s=>!this.prepared.has(s.id));if(!next||next.cursor_distance_m-d>3000)return;
    this.prefetching=true;this.lastPrefetch=performance.now();fetch('/api/mars-stereo/'+encodeURIComponent(next.id)+'?selected=0').then(r=>r.json()).then(r=>{if(r.available)this.prepared.add(next.id);}).catch(()=>{}).finally(()=>this.prefetching=false);
  }
  update(active){
    this.activeRequest=active;if(!active){this.hide();return;}
    const o=this.o,now=performance.now(),dt=Math.min(.1,(now-(this.last??now))/1000);this.last=now;
    const nearest=stereoCandidate(this.sites,o.track),available=[...this.tiles.values()].filter(t=>stereoCandidate([t.site],o.track));
    available.sort((a,b)=>Math.abs(a.site.cursor_distance_m-o.track.distance)-Math.abs(b.site.cursor_distance_m-o.track.distance));
    const primary=available[0];this.current=primary?.site??nearest;this.loaded=primary?.site??this.loaded;
    const canLoad=s=>!this.tiles.has(s.id)&&!this.pending.has(s.id)&&now-(this.failed.get(s.id)??-Infinity)>=60000;
    // An unavailable nearest capture must not starve an overlapping usable
    // station. Retry failed captures later while other sources keep loading.
    const eligible=this.sites.filter(s=>now-(this.failed.get(s.id)??-Infinity)>=60000);
    const wanted=eligible.filter(s=>stereoCandidate([s],o.track)).sort((a,b)=>Math.abs(a.cursor_distance_m-o.track.distance)-Math.abs(b.cursor_distance_m-o.track.distance)).slice(0,2);
    if(wanted.length<2){const next=eligible.find(s=>s.cursor_distance_m>o.track.distance+5&&!wanted.some(t=>t.id===s.id));if(next&&next.cursor_distance_m-o.track.distance<Math.min(3000,Math.max(180,Number(o.$('speed').value)*180)))wanted.push(next);}
    // Choose the pair before excluding resident tiles. Otherwise a third
    // overlapping station can be loaded, evicted and loaded again every frame.
    const request=wanted.find(canLoad);if(request)this.load(request);
    if(o.playing)this.prefetch();
    for(const t of this.tiles.values()){t.fade=Math.min(1,t.fade+dt/1.2);t.ground.visible=false;t.shadow.visible=false;if(t.scenery)t.scenery.visible=false;}
    if(!primary){this.reason=nearest?(this.failed.has(nearest.id)?'Stereo unavailable · orbital playback continues':'Stereo loading · orbital playback continues'):'No stereo patch here';this.hide();return;}
    const p=o.track.pose(),range=o.camera.position.distanceTo(new THREE.Vector3(p.east,o.height(p.east,p.north)+1,-p.north));if(range>160){this.reason='Orbital terrain · approaching stereo scale';this.hide();return;}
    let alpha=0;
    available.forEach((t,i)=>{const r=Math.hypot(p.east-t.site.origin[0],p.north-t.site.origin[1]),a=(1-smooth((r-(t.site.source_radius_m-3))/3))*(1-smooth((range-80)/80))*t.fade;t.ground.geometry=o.$('strict-stereo')?.checked?t.measuredGeometry:t.displayGeometry;t.shadow.geometry=t.ground.geometry;t.ground.visible=a>.001;t.ground.material.opacity=a;t.ground.renderOrder=i;alpha=Math.max(alpha,a);});
    if(alpha<.001){this.hide();return;}
    this.alpha=alpha;this.layer.hidden=false;this.local=localRoutePose(primary.site,p);this.surface=primary.surface;this.manifest=primary.manifest;
    const width=primary.site.mission==='curiosity'?1.06:.8,length=primary.site.mission==='curiosity'?1.1:.8,sh=Math.sin(p.heading),ch=Math.cos(p.heading),points=[];
    for(const x of [-width,width])for(const y of [-length,0,length]){const e=p.east+x*ch+y*sh,n=p.north-x*sh+y*ch,z=this.terrainHeight(e,n);if(z!==null)points.push([x,y,z]);}
    const centre=this.terrainHeight(p.east,p.north);this.supported=points.length===6&&centre!==null;
    this.rover.visible=this.supported&&alpha>.95&&o.viewMode!=='surface';o.rover.visible=!this.rover.visible&&o.viewMode!=='surface'&&!o.sky.overhead;
    if(this.supported){const left=(points[0][2]+points[1][2]+points[2][2])/3,right=(points[3][2]+points[4][2]+points[5][2])/3,back=(points[0][2]+points[3][2])/2,front=(points[2][2]+points[5][2])/2,dx=(right-left)/(2*width),dy=(front-back)/(2*length),normal=new THREE.Vector3(-dx*ch-dy*sh,1,-dx*sh+dy*ch).normalize();this.rover.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),normal).multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),Math.PI-p.heading));this.rover.position.set(p.east,centre+o.roverOffset,-p.north);primary.shadow.visible=true;}
    this.camera.position.copy(o.camera.position);this.camera.quaternion.copy(o.camera.quaternion);this.camera.fov=o.camera.fov;this.camera.aspect=o.camera.aspect;this.camera.near=o.camera.near;this.camera.far=1600;this.camera.updateProjectionMatrix();
    const box=o.$('view').getBoundingClientRect();if(this.width!==box.width||this.height!==box.height){this.width=box.width;this.height=box.height;this.renderer.setSize(box.width,box.height);}
    this.ambient.intensity=o.ambient.intensity;this.sun.intensity=o.sun.intensity;this.sun.castShadow=o.sun.intensity>0;this.sun.target.position.set(p.east,(centre??o.baseHeight(p.east,p.north))+.8,-p.north);this.sun.position.copy(this.sun.target.position).addScaledVector(o.sun.position.clone().sub(o.sun.target.position).normalize(),20);
    for(const t of available)t.ground.material.color.setScalar(o.ground.material.color.r);primary.scenery?.update(this.camera,o,alpha);
    this.renderer.render(this.scene,this.camera);this.reason='Fused Navcam stereo · monochrome · approximate route alignment'+(this.supported?'':' · partial coverage');o.surface.hud.hidden=true;if(o.line)o.line.visible=false;
  }
  audit(){return{mode:'recorded_route',provider:'pds_navcam_xyz',mission:this.o.mission?.id,loaded:this.loaded?.id,loading:this.loading,current:this.current?.id,alpha:this.alpha,reason:this.reason,tiles:[...this.tiles.values()].map(t=>({id:t.site.id,revision:t.manifest.provenance.revision,fade:t.fade,vertical_alignment:t.alignment,overlap_samples:t.overlap})),route_alignment:'approximate_RMC_translation_SITE_FRAME_NED',local_pose:this.alpha>.001?this.local:null,route_distance_m:this.o.track?.distance,six_point_footprint_support:!!this.supported,rover_model:this.o.mission?.model_key,short_gap_reconstruction:!this.o.$('strict-stereo')?.checked,measured_at_rover:!!(this.o.pose&&[...this.tiles.values()].some(t=>t.surface.height(this.o.pose.east-t.site.origin[0],this.o.pose.north-t.site.origin[1])!==null)),display_at_rover:this.o.pose?this.terrainHeight(this.o.pose.east,this.o.pose.north)!==null:false,recorded_scenery:[...this.tiles.values()].some(t=>t.scenery?.visible),scheduled_pause:false};}
}
