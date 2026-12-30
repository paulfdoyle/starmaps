import {openMarsDemo} from './mars-drive.js';
import {FictionHighlights} from './fiction-main.js';
import {openExplorer} from './explorer.js';
import * as THREE from 'three';
import { OrbitControls } from './vendor/OrbitControls.js';
import { makeModel, imageModel, disposeImageModel, sortModelFaces, modelPose, overviewDiameter, overviewPointCount, OVERVIEW_POINT_BUDGET, OVERVIEW_DETAIL_LIMIT } from './models.js';
import {milkyWayModel,galacticToIcrs,MW_CENTRE,MW_CENTRE_ICRS,MW_RADIUS_MPC,MW_DIAMETER_KPC} from './milky-way.js';
import {nearbyGaia} from './nearby.js';
import {stellarSurface,stellarRadius,stellarExtent} from './stellar.js';
import {systemRadius,systemExtent,planetRadius,planetExtent,planetPosition,systemQuaternion,planetaryScene,moonPosition,moonExtent,interpolateStates,mapped,bodyBasis,moonInspectionBasis,orbitOffset,AU_MPC} from './planets.js';
import {solarDetailsScene} from './solar-details.js';
import {cameraPose,blendPose,applyPose,FLIGHT_MS,RETURN_FLIGHT_MS} from './camera.js';

const $ = id => document.getElementById(id);
let solarPending=null;
async function focusSolarSystem(){
  if(fly||!state.nearbyActive)return;
  try{solarPending??=fetch('/solar-system.json').then(r=>{if(!r.ok)throw Error('Solar System reference unavailable');return r.json();});
    const data=await solarPending;if(data.format!=='starmaps.solar-system.v1'||data.star?.source_id!=='Sun'||data.star.planetary_system.length!==13)throw Error('Invalid Solar System reference');
    if(fly||!state.nearbyActive)return;state.solarData=data;state.solarEpoch=data.epoch;focusStar(-1,data.star);
  }catch(e){solarPending=null;$('scene-subtitle').textContent=String(e);}
}

const state = { mode: 'map', selected: null, galaxies: [], visible: [], metadata: null, sprites: new Map(), models: new Map(), textures: 0, failedTextures: [], ready: false, modelsLoaded:0, failedModels:[], inspection:false, nearbyActive:false, selectedStar:null, selectedPlanet:null,moonSystemActive:false,selectedMoon:null,moonIndex:null,selectedCraft:null,photosphereFocus:false, milkyWaySelected:false, detailReady:false };
window.atlasState = state;
const fmt = (n, digits = 2) => Number.isFinite(n) ? n.toFixed(digits) : 'Not available';
const scene = new THREE.Scene();
scene.background = new THREE.Color('#080f18');
let camera = new THREE.PerspectiveCamera(43, 1, 0.0001, 2000);
camera.up.set(0, 1, 0);
let renderer;
try {
  renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: 'low-power' });
} catch (error) {
  $('error').hidden = false;
  $('error').textContent = 'This browser could not start WebGL. The original images and database are still available in Image gallery.';
  $('error').insertAdjacentHTML('beforeend', '<a href="/download/galaxies.json">Download the galaxy collection</a><button id="fallback-gallery">Open image gallery</button>');
}
const host = $('scene');
const fictionHighlights=new FictionHighlights(host,fitFictionStars,r=>{const index=nearbyData?.stars.findIndex(s=>s.source_id===r.identifiers?.gaia_source_id);if(index>=0&&!fly&&!state.selectedStar)focusStar(index);});
window.addEventListener('starmaps-fiction-selection',e=>showFictionSubset(e.detail).catch(error=>{$('scene-subtitle').textContent=String(error);}));
const controls = renderer ? new OrbitControls(camera, renderer.domElement) : null;
if(controls){const update=controls.update.bind(controls);controls.update=(...args)=>{const pivot=controls.target.clone();const changed=update(...args);controls.target.copy(pivot);return changed;};} // Preserve fixed physical pivots at stellar/planetary precision.
if (renderer) {
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  host.prepend(renderer.domElement);
  controls.enablePan = false;
  controls.enableZoom = false;
  controls.enableDamping = false;
  controls.dampingFactor = 0.075;
  controls.minDistance = 0; // Wheel limits are handled explicitly; physical stellar radii are far below a parsec.
  controls.maxDistance = 400;
  controls.zoomSpeed = 0.75;
  controls.addEventListener('change',()=>{sortDirty=true;});
}
const mappedPosition = g => new THREE.Vector3(g.x_mpc, g.z_mpc, -g.y_mpc);
const galaxyGroup = new THREE.Group();
const uncertaintyGroup = new THREE.Group();
const referenceGroup = new THREE.Group();
const modelGroup = new THREE.Group();
scene.add(galaxyGroup, uncertaintyGroup, referenceGroup, modelGroup);
const milkyWay=milkyWayModel();modelGroup.add(milkyWay);
const raycaster = new THREE.Raycaster();
const pointer = new THREE.Vector2();
const labels = new Map();
let fly = null;
const overviewCache=new Map(),overviewFailed=new Set();let overviewWanted=[],overviewPending=null;
state.overviewCache=overviewCache;
let bookmark=null, detailMesh=null, detailGeneration=0, sortDirty=true;
let nearbyParent=null,nearbyMesh=null,nearbyData=null,nearbyPending=null,inspectionEntrySpan=0.027,starParent=null,bodyParent=null,systemDays=0,systemPlaying=false,lastSystemTime=0;
const selectedSurface=stellarSurface(scene);
const selectedSystem=planetaryScene(scene,$('labels'),selectedSurface,({index,moonIndex})=>{if(moonIndex!==null)focusMoon(moonIndex);else focusPlanet(index);});
const selectedSolarDetails=solarDetailsScene(scene,$('labels'));
let moonParent=null;

let startPointer = null;
let selectedMarker,earthMarker;
const originLabel = document.createElement('div');
originLabel.className = 'map-label origin';
originLabel.textContent = 'MILKY WAY · GALACTIC CENTRE';
originLabel.title='30 kpc reference disc in the Galactic plane; illustrative bar, arms and colours';
const starLabel=document.createElement('div');starLabel.className='map-label star-reference';starLabel.hidden=true;$('labels').append(starLabel);
const sunLabel=document.createElement('div');sunLabel.className='map-label sun-reference';sunLabel.textContent='⊙ Sun / Solar System';sunLabel.hidden=true;$('labels').append(sunLabel);
$('labels').append(originLabel);

function makeReference() {
  const material = new THREE.LineBasicMaterial({ color: '#304455', transparent: true, opacity: 0.45 });
  for (const r of [5, 10, 20, 40, 60]) {
    const points = Array.from({ length: 129 }, (_, i) => new THREE.Vector3(Math.cos(i / 128 * Math.PI * 2) * r, 0, Math.sin(i / 128 * Math.PI * 2) * r));
    referenceGroup.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), material));
  }
  const axes = new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(-65, 0, 0), new THREE.Vector3(65, 0, 0),
    new THREE.Vector3(0, -40, 0), new THREE.Vector3(0, 40, 0),
    new THREE.Vector3(0, 0, -65), new THREE.Vector3(0, 0, 65),
  ]);
  referenceGroup.add(new THREE.LineSegments(axes, material));
  const earth = new THREE.Mesh(new THREE.SphereGeometry(0.13, 16, 16), new THREE.MeshBasicMaterial({ color: '#f0d7a4' }));
  earthMarker=earth;referenceGroup.add(earth);
  const ring = new THREE.RingGeometry(0.287, 0.29, 96);
  selectedMarker = new THREE.Mesh(ring, new THREE.MeshBasicMaterial({ color: '#e5cc91', side: THREE.DoubleSide, transparent: true, opacity: 0.8, depthTest: false }));
  selectedMarker.renderOrder = 10;
  scene.add(selectedMarker);
}

let markerTexture;
function imageTexture(g) {
  // Shared four-pixel catalogue marker. Astronomical photos are never mapped
  // onto scene sprites; the real observations remain in the information panel.
  if(!markerTexture){const canvas=document.createElement('canvas');canvas.width=canvas.height=8;const ctx=canvas.getContext('2d');ctx.fillStyle='white';ctx.beginPath();ctx.arc(4,4,3.2,0,Math.PI*2);ctx.fill();markerTexture=new THREE.CanvasTexture(canvas);}
  state.textures++;return markerTexture;
}

async function loadModels() {
  let next=0;
  await Promise.all(Array.from({length:4},async()=>{
    while(next<state.galaxies.length) {const g=state.galaxies[next++];
      try {const mesh=await imageModel(g);if(mesh){const model=state.models.get(g.pgc);model.geometry.dispose();model.material.dispose();modelGroup.remove(model);mesh.position.copy(mappedPosition(g));mesh.visible=false;modelGroup.add(mesh);state.models.set(g.pgc,mesh);if(!state.milkyWaySelected&&state.selected?.pgc===g.pgc&&state.inspection)loadDetail(g);}}
      catch(e){state.failedModels.push({pgc:g.pgc,error:String(e)});console.error(e);}
      state.modelsLoaded++;
    }
  }));
}
async function loadDetail(g) {
  if(detailMesh?.userData.pgc===g.pgc){state.detailReady=true;state.activeModel=detailMesh;return;}
  const generation=++detailGeneration;state.detailReady=false;
  if(detailMesh){modelGroup.remove(detailMesh);disposeImageModel(detailMesh);detailMesh=null;state.activeModel=null;}
  if(!g.details?.image_model)return;
  try {const mesh=await imageModel(g,true);if(generation!==detailGeneration||!state.inspection||state.milkyWaySelected){disposeImageModel(mesh);return;}
    detailMesh=mesh;state.activeModel=mesh;mesh.position.copy(mappedPosition(g));modelGroup.add(mesh);state.detailReady=true;state.detailInfo={...Object.fromEntries(Object.entries(mesh.userData).filter(([key])=>!['originalIndices','components'].includes(key))),vertices:mesh.geometry.attributes.position.count};sortDirty=true;
  }catch(e){state.failedModels.push({pgc:g.pgc,error:String(e)});console.error(e);}
}
async function loadOverviewDetail() {
  for(const [pgc,model]of overviewCache)if(!overviewWanted.includes(pgc)){modelGroup.remove(model);disposeImageModel(model);overviewCache.delete(pgc);}
  if(overviewPending!==null)return;
  const pgc=overviewWanted.find(id=>!overviewCache.has(id)&&!overviewFailed.has(id));if(pgc===undefined)return;
  overviewPending=pgc;state.overviewPending=pgc;
  try {const g=state.galaxies.find(g=>g.pgc===pgc),model=await imageModel(g,true);
    if(!overviewWanted.includes(pgc)){disposeImageModel(model);return;}
    model.visible=false;model.position.copy(mappedPosition(g));overviewCache.set(pgc,model);modelGroup.add(model);sortDirty=true;
  }catch(error){overviewFailed.add(pgc);state.failedModels.push({pgc,error:String(error)});console.error(error);}
  finally{overviewPending=null;state.overviewPending=null;}
}
function overviewModels() {
  const height=host.clientHeight,entries=[];
  for(const g of state.visible){if(fly&&(state.milkyWaySelected||g.pgc!==state.selected?.pgc)&&flightFocus()>0.999)continue;const centre=mappedPosition(g),pos=projected(centre),depth=-centre.clone().applyMatrix4(camera.matrixWorldInverse).z;
    if(depth<=0||pos.x< -200||pos.x>host.clientWidth+200||pos.y< -200||pos.y>height+200)continue;
    const m=camera.projectionMatrix.elements,w=-m[11]*depth+m[15],physical=g.physical_diameter_kpc/1000*height*.5*m[5]/w;
    if(Number.isFinite(physical)&&physical>0)entries.push({g,pos,physical});
  }
  for(const e of entries){let spacing=Infinity;for(const other of entries)if(e!==other)spacing=Math.min(spacing,Math.hypot(e.pos.x-other.pos.x,e.pos.y-other.pos.y));e.diameter=overviewDiameter(e.physical,spacing);e.wanted=overviewPointCount(e.diameter);if(fly&&!state.milkyWaySelected&&e.g.pgc===state.selected?.pgc)e.wanted=Math.max(e.wanted,Math.round(100000*flightFocus()**4));}
  entries.sort((a,b)=>b.diameter-a.diameter);
  overviewWanted=entries.filter(e=>e.wanted>1536).slice(0,OVERVIEW_DETAIL_LIMIT).map(e=>e.g.pgc);if(!fly)loadOverviewDetail();
  const mwPos=projected(MW_CENTRE),mwDepth=-MW_CENTRE.clone().applyMatrix4(camera.matrixWorldInverse).z,mwMatrix=camera.projectionMatrix.elements;
  const mwPhysical=MW_DIAMETER_KPC/1000*height*.5*mwMatrix[5]/(-mwMatrix[11]*mwDepth+mwMatrix[15]);
  const mwCount=mwDepth>0&&mwPhysical>0&&mwPos.x> -mwPhysical&&mwPos.x<host.clientWidth+mwPhysical&&mwPos.y> -mwPhysical&&mwPos.y<height+mwPhysical?Math.max(overviewPointCount(mwPhysical),fly&&state.milkyWaySelected?Math.round(100000*flightFocus()**4):0):0;
  milkyWay.visible=mwCount>0;milkyWay.material.opacity=(state.milkyWaySelected?1:1-flightFocus())*(1-nearbyMix());milkyWay.material.size=state.milkyWaySelected ? .8+flightFocus()*(Number($('point-size').value)-.8) : .8;
  if(mwCount&&(sortDirty||milkyWay.userData.drawCount!==mwCount))sortModelFaces(milkyWay,camera,mwCount);
  milkyWay.geometry.setDrawRange(0,mwCount);milkyWay.userData.drawCount=mwCount;
  state.milkyWayModel={visible:milkyWay.visible,points:mwCount,diameterKpc:MW_DIAMETER_KPC,radiusMpc:MW_RADIUS_MPC,centreMpc:MW_CENTRE_ICRS,diameterPixels:mwPhysical,sizeBoost:1,illustrative:true};
  let remaining=Math.max(0,OVERVIEW_POINT_BUDGET-entries.length*96-mwCount-(state.nearbyActive?(nearbyData?.stars.length||0):0)),pointsDrawn=mwCount;
  state.overviewLod=[];
  for(const e of entries){const model=detailMesh?.userData.pgc===e.g.pgc?detailMesh:overviewCache.get(e.g.pgc)||state.models.get(e.g.pgc),available=model.geometry.attributes.position.count,count=Math.min(e.wanted,available,96+remaining);remaining-=Math.max(0,count-96);
    const radius=e.g.physical_diameter_kpc/2000*e.diameter/e.physical;
    model.visible=count>0;model.scale.setScalar(radius);const selected=!state.milkyWaySelected&&e.g.pgc===state.selected?.pgc,mix=flightFocus();model.material.size=selected ? .8+mix*(Number($('point-size').value)-.8):.8;model.material.opacity=selected?1:1-mix;
    if(count&&(sortDirty||model.userData.drawCount!==count))sortModelFaces(model,camera,count);
    model.geometry.setDrawRange(0,count);model.userData.drawCount=count;pointsDrawn+=count;
    state.overviewLod.push({pgc:e.g.pgc,points:count,diameter:e.diameter,physicalDiameter:e.physical,displayRadius:radius,x:e.pos.x,y:e.pos.y});
  }
  state.overviewPoints=pointsDrawn;state.overviewPointBudget=OVERVIEW_POINT_BUDGET;state.overviewDetailLimit=OVERVIEW_DETAIL_LIMIT;
}
function createObjects() {
  makeReference();
  referenceGroup.position.copy(MW_CENTRE);
  for (const g of state.galaxies) {
    const material = new THREE.SpriteMaterial({ map: imageTexture(g), transparent: true, depthWrite: false, alphaTest: 0.02 });
    const sprite = new THREE.Sprite(material);
    sprite.position.copy(mappedPosition(g));
    sprite.userData = g;
    galaxyGroup.add(sprite);
    state.sprites.set(g.pgc, sprite);
    const model = makeModel(g);
    model.position.copy(mappedPosition(g));
    modelGroup.add(model);
    state.models.set(g.pgc, model);
    const label = document.createElement('div');
    label.className = 'map-label';
    $('labels').append(label);
    labels.set(g.pgc, label);
    if (g.distance_lo68_mpc > 0 && g.distance_hi68_mpc >= g.distance_mpc && g.distance_lo68_mpc <= g.distance_mpc) {
      const direction = sprite.position.clone().normalize();
      const points = [direction.clone().multiplyScalar(g.distance_lo68_mpc), direction.clone().multiplyScalar(g.distance_hi68_mpc)];
      const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({ color: '#b6a170', transparent: true, opacity: 0.35 }));
      line.userData.pgc = g.pgc;
      uncertaintyGroup.add(line);
    }
  }
}

function filterCollection() {
  const query = $('search').value.toLowerCase().trim();
  const type = $('type').value;
  const bar = $('bar').value;
  const max = Number($('distance').value);
  $('distance-value').textContent = max + ' Mpc';
  state.visible = state.galaxies.filter(g => g.distance_mpc <= max && (!type || g.morphology === type) && (!bar || g.details?.classification?.bar === bar) && `${g.name} ${g.display_name} ${g.pgc} PGC${g.pgc} ${(g.details?.aliases || []).join(' ')}`.toLowerCase().includes(query));
  const ids = new Set(state.visible.map(g => g.pgc));
  if(state.inspection&&!state.milkyWaySelected&&!ids.has(state.selected?.pgc))leaveInspection(true,false);
  for (const [pgc, sprite] of state.sprites) sprite.visible = ids.has(pgc);
  for (const [pgc, model] of state.models) model.visible = false;
  for(const model of overviewCache.values())model.visible=false;
  for (const line of uncertaintyGroup.children) line.visible = ids.has(line.userData.pgc);
  $('list-count').textContent = `${state.visible.length} / ${state.galaxies.length}`;
  $('total-count').textContent = state.galaxies.length;
  $('empty').hidden = state.visible.length > 0;
  renderList();
  renderGallery();
  if (!state.milkyWaySelected&&(!state.selected || !ids.has(state.selected.pgc))) {
    if (state.visible.length) selectGalaxy(state.visible[0], false);
    else {
      state.selected = null;
      if (selectedMarker) selectedMarker.visible = false;
      document.querySelector('.inspector').style.visibility = 'hidden';
    }
  }
}

function renderList() {
  const fragment = document.createDocumentFragment();
  for (const g of state.visible) {
    const button = document.createElement('button');
    button.className = 'galaxy-row' + (!state.milkyWaySelected&&state.selected?.pgc === g.pgc ? ' selected' : '');
    button.dataset.pgc = g.pgc;
    button.setAttribute('aria-label', `${g.display_name}, ${fmt(g.distance_mpc)} megaparsecs`);
    const img = document.createElement('img');
    img.src = '/' + g.image_path;
    img.alt = '';
    img.loading = 'lazy';
    const text = document.createElement('span');
    const name = document.createElement('strong');
    name.textContent = g.display_name;
    const detail = document.createElement('small');
    detail.textContent = `${g.name}  ·  ${fmt(g.distance_mpc, g.distance_mpc < 1 ? 3 : 1)} Mpc`;
    text.append(name, detail);
    button.append(img, text);
    button.addEventListener('click', () => selectGalaxy(g));
    fragment.append(button);
  }
  $('galaxy-list').replaceChildren(fragment);
}

function renderGallery() {
  if (state.mode !== 'gallery') return;
  const fragment = document.createDocumentFragment();
  for (const g of state.visible) {
    const button = document.createElement('button');
    button.className = 'gallery-card' + (!state.milkyWaySelected&&state.selected?.pgc === g.pgc ? ' selected' : '');
    button.dataset.pgc = g.pgc;
    const img = document.createElement('img');
    img.src = '/' + g.image_path;
    img.alt = `Survey image of ${g.display_name}`;
    img.loading = 'lazy';
    const body = document.createElement('span');
    body.className = 'card-body';
    const title = document.createElement('strong');
    title.textContent = g.display_name;
    const detail = document.createElement('small');
    detail.textContent = `${g.morphology} · ${fmt(g.distance_mpc, g.distance_mpc < 1 ? 3 : 1)} Mpc`;
    const credit = document.createElement('small');
    credit.textContent = g.credit;
    credit.style.fontSize = '9px';
    body.append(title, detail, credit);
    button.append(img, body);
    button.addEventListener('click', () => selectGalaxy(g));
    fragment.append(button);
  }
  $('gallery').replaceChildren(fragment);
  $('visible-count').textContent = state.visible.length;
}

function selectGalaxy(g, shouldMove = true) {
  const wasMilkyWay=state.milkyWaySelected;
  state.moonSystemActive=false;moonParent=null;state.selectedMoon=null;state.moonIndex=null;state.selectedCraft=null;state.selectedStar=null;starParent=null;bodyParent=null;state.selectedPlanet=null;state.planetIndex=null;state.photosphereFocus=false;systemPlaying=false;document.querySelector('.catalogue').classList.remove('show-nearby');
  state.nearbyActive=false;nearbyParent=null;
  state.milkyWaySelected=false;document.querySelector('.inspector').classList.remove('milky-way-selection','nearby-selection','star-selection');$('nearby-inspector').hidden=true;$('milky-way-inspector').hidden=true;
  const changed=state.selected?.pgc!==g.pgc;
  state.selected = g;
  document.querySelector('.inspector').style.visibility = 'visible';
  $('detail-name').textContent = g.display_name;
  $('detail-id').textContent = `${g.name} / PGC ${g.pgc}`;
  $('detail-distance').textContent = `${fmt(g.distance_mpc)} Mpc`;
  $('detail-lightyears').textContent = `${fmt(g.distance_mpc * 3.26156, 1)} million light-years`;
  const photos = observations(g);
  $('observation-select').replaceChildren(...photos.map((p,i)=>{const option=document.createElement('option');option.value=i;option.textContent=p.title;return option;}));
  $('observation-select').value='0';
  showObservation();
  $('selection-index').textContent = `${String(state.galaxies.indexOf(g) + 1).padStart(2, '0')} / ${state.galaxies.length}`;
  const entries = [
    ['Morphology', g.details?.classification?.display || g.morphology],
    ['Stellar bar', g.details?.classification?.bar || 'Unknown'],
    ['Outer structure', g.details?.classification?.ring || 'Not recorded'],
    ['RC3 code', g.details?.classification?.code || 'Not available'],
    ['HECATE numeric T', fmt(g.hubble_t,1)],
    ['68% distance interval', g.distance_lo68_mpc !== null && g.distance_hi68_mpc !== null ? `${fmt(g.distance_lo68_mpc)}–${fmt(g.distance_hi68_mpc)} Mpc` : 'Not available'],
    ['Right ascension', fmt(g.ra_deg, 4) + '°'], ['Declination', fmt(g.dec_deg, 4) + '°'],
    ['Angular diameter (D25)', fmt(2 * g.semi_major_arcmin, 2) + ' arcmin'],
    ['Estimated diameter', fmt(g.physical_diameter_kpc, 1) + ' kpc'],
    ['Apparent B magnitude', fmt(g.b_mag, 2)], ['Distance measurements', String(g.distance_measurements)],
  ];
  $('measurements').replaceChildren(...entries.map(([key, value]) => {
    const row = document.createElement('div');
    const dt = document.createElement('dt'); dt.textContent = key;
    const dd = document.createElement('dd'); dd.textContent = value;
    row.append(dt, dd); return row;
  }));
  $('distance-method').textContent = 'HECATE v1.1 · ' + (state.metadata.distance_methods[g.distance_method] || g.distance_method) + '. Distance estimates carry uncertainty.';
  $('galaxy-description').textContent = g.details?.description || '';
  $('morphology-source').textContent = g.details?.classification?.source || 'HECATE morphology';
  $('morphology-source').href = g.details?.classification?.source_url || 'https://hecate.ia.forth.gr/catalog.php';
  $('native-fields').textContent = JSON.stringify(JSON.parse(g.native_json), null, 2);
  $('ned-link').href = 'https://ned.ipac.caltech.edu/byname?objname=' + encodeURIComponent('PGC ' + g.pgc);
  for (const element of document.querySelectorAll('[data-pgc]')) element.classList.toggle('selected', Number(element.dataset.pgc) === g.pgc);
  if (state.mode === 'sky') pointSkyAt(g);
  if (shouldMove && (wasMilkyWay || changed || !state.inspection || fly?.returning)) focusGalaxy();

}

function observations(g) {
  return g.details?.observations?.length ? g.details.observations : [{title:'Legacy Surveys optical cutout',band:'Optical composite',path:g.image_path,credit:g.credit,policy_url:g.policy_url,source_page:g.image_url,coverage:'Observed survey cutout; foreground objects and survey artefacts may be present.'}];
}
function showObservation() {
  const g=state.selected;if(!g)return;
  const p=observations(g)[Number($('observation-select').value)||0];
  $('detail-image').src='/'+p.path;
  $('detail-image').alt=`Observed image of ${g.display_name}. ${p.credit}`;
  $('image-tag').textContent=p.band;
  $('image-coverage').textContent=p.coverage;
  $('image-source').href=p.source_page||p.policy_url;$('image-source').textContent=p.credit;
  $('image-license').textContent=p.license_label||'Image terms';$('image-license').href=p.license_url||p.policy_url;
  $('full-image').href='/'+p.path;
}

function pointSkyAt(g) {
  if (!controls) return;
  camera.position.set(0, 0, 0);
  controls.target.copy(mappedPosition(g).normalize().multiplyScalar(15));
  camera.fov = 55;
  camera.updateProjectionMatrix();
  controls.update();
}

function resetView() {
  if (!controls) return;
  if(state.inspection){focusGalaxy(false);return;}
  leaveInspection(true,false);
  if (state.mode === 'sky') {
    pointSkyAt(state.selected || state.visible[0]);
    return;
  }

  controls.target.copy(MW_CENTRE);
  camera.position.copy(MW_CENTRE).add(new THREE.Vector3(49,39,67));
  camera.fov = 43;
  camera.updateProjectionMatrix();
  controls.update();
}

function syncControlsKeepingPose(){
  const position=camera.position.clone(),quaternion=camera.quaternion.clone(),up=camera.up.clone(),target=controls.target.clone(),zoom=camera.zoom;
  controls.update();camera.position.copy(position);camera.quaternion.copy(quaternion);camera.up.copy(up);camera.zoom=zoom;controls.target.copy(target);camera.updateProjectionMatrix();camera.updateMatrixWorld();
}
function flushControls() {
  if(!controls)return;
  const damping=controls.enableDamping;controls.enableDamping=false;syncControlsKeepingPose();controls.enableDamping=damping;
}
function flightFocus(){return fly?1-fly.current.perspective:state.inspection?1:0;}
function snapshotView(){return {camera:camera.clone(),target:controls.target.clone()};}
function beginFlight(destination,returning=false){
  $('hover').hidden=true;
  const from=fly?fly.current:cameraPose(camera,controls.target),to=cameraPose(destination.camera,destination.target);
  fly={from,to,duration:returning||to.span>from.span?RETURN_FLIGHT_MS:FLIGHT_MS,current:from,destination,returning,toPlanet:returning&&Boolean(moonParent),toSystem:returning&&Boolean(bodyParent),toSun:returning&&Boolean(state.selectedStar)&&!bodyParent,toMilkyWay:returning&&state.nearbyActive&&!state.selectedStar,anchor:state.selectedCraft!==null&&state.selectedCraft!==undefined?craftPosition(state.selectedCraft):state.selectedMoon?moonPosition(state.selectedStar,state.planetIndex,state.moonIndex,systemDays):state.selectedPlanet?planetPosition(state.selectedStar,state.selectedPlanet,state.planetIndex,systemDays):state.selectedStar?starPosition(state.selectedStar):state.nearbyActive?new THREE.Vector3():state.milkyWaySelected?MW_CENTRE.clone():mappedPosition(state.selected),started:performance.now()};
  camera=new THREE.PerspectiveCamera();controls.object=camera;controls.enabled=false;
  applyPose(camera,from,host.clientWidth/host.clientHeight);
  state.transitionDurationMs=fly.duration;state.transitioning=true;state.transitionProgress=0;state.transitionDirection=returning?(moonParent?'planet':bodyParent?'system':state.selectedStar?'sun':state.nearbyActive?'milky-way':'overview'):(state.selectedCraft!==null&&state.selectedCraft!==undefined?'spacecraft':state.selectedMoon?'moon':state.selectedPlanet?'planet':state.photosphereFocus?'photosphere':state.selectedStar?'star':state.nearbyActive?'nearby':'inspection');state.transitionSamples=[{progress:0,position:camera.position.toArray(),quaternion:camera.quaternion.toArray(),target:from.target.toArray(),span:from.span,perspective:from.perspective}];
}
function finishFlight(){
  const destination=fly.destination,returning=fly.returning,toMilkyWay=fly.toMilkyWay,toSun=fly.toSun,toSystem=fly.toSystem,toPlanet=fly.toPlanet;
  camera=destination.camera;controls.object=camera;controls.target.copy(destination.target);fly=null;
  const damping=controls.enableDamping;controls.enableDamping=false;controls.enabled=true;syncControlsKeepingPose();controls.enableDamping=damping;
  if(returning&&toPlanet){
    state.selectedMoon=null;state.moonIndex=null;moonParent=null;inspectionEntrySpan=cameraPose(camera,controls.target).span;showPlanetInfo();
  }else if(returning&&toSystem){
    state.moonSystemActive=false;
    state.selectedMoon=null;state.moonIndex=null;moonParent=null;state.selectedCraft=null;
    state.selectedPlanet=null;state.planetIndex=null;state.photosphereFocus=false;bodyParent=null;inspectionEntrySpan=(systemExtent(state.selectedStar)||stellarExtent(state.selectedStar))/Math.min(1,host.clientWidth/host.clientHeight);showStarInfo();
  }else if(returning&&toSun){
    state.selectedStar=null;starParent=null;state.inspection=true;state.detailReady=true;state.activeModel=nearbyMesh;inspectionEntrySpan=.0000675/Math.min(1,host.clientWidth/host.clientHeight);showNearbyInfo();renderStarList();
  }else if(returning&&toMilkyWay){
    state.nearbyActive=false;nearbyParent=null;state.inspection=true;state.detailReady=true;state.activeModel=milkyWay;inspectionEntrySpan=.027/Math.min(1,host.clientWidth/host.clientHeight);
    showMilkyWayInfo();$('map-tab').textContent='Overview';$('scene-title').textContent='Milky Way';$('scene-subtitle').textContent='Drag to orbit the Galactic Centre · click Sun for nearby Gaia stars · scroll out to return to overview';$('back').textContent='← Overview';
  }else if(returning){state.inspection=false;state.detailReady=false;state.activeModel=null;bookmark=null;showOverviewControls();}
  state.transitioning=false;state.transitionProgress=1;resize();sortDirty=true;
}
function advanceFlight(time){
  if(!fly)return;
  const progress=Math.min(1,Math.max(0,(time-fly.started)/fly.duration));fly.current=blendPose(fly.from,fly.to,fly.anchor,progress);
  applyPose(camera,fly.current,host.clientWidth/host.clientHeight);controls.target.copy(fly.current.target);sortDirty=true;
  state.transitionProgress=progress;
  if(state.transitionSamples.length<127||progress>=1)state.transitionSamples.push({progress,position:camera.position.toArray(),quaternion:camera.quaternion.toArray(),target:fly.current.target.toArray(),span:fly.current.span,perspective:fly.current.perspective});
  if(progress>=1)finishFlight();
}
function showOverviewControls(){
  $('map-tab').textContent='Overview';
  $('back').hidden=true;$('observed-angle').hidden=true;$('model-angle').hidden=true;$('point-size-control').hidden=true;
  $('scene-title').textContent='Galaxy overview';$('scene-subtitle').textContent='Orbit centred on the Milky Way · click a galaxy to inspect · scroll out to return';
}
function leaveInspection(restore=true,animated=true){
  if(moonParent&&restore&&animated){if(fly?.returning)return;if(!fly)flushControls();beginFlight({camera:moonParent.camera.clone(),target:moonParent.target.clone()},true);return;}
  if(!animated){state.moonSystemActive=false;moonParent=null;state.selectedMoon=null;state.moonIndex=null;state.selectedCraft=null;}

  if(bodyParent&&restore&&animated){if(fly?.returning)return;if(!fly)flushControls();beginFlight({camera:bodyParent.camera.clone(),target:bodyParent.target.clone()},true);return;}
  if(!animated){bodyParent=null;state.selectedPlanet=null;state.planetIndex=null;state.photosphereFocus=false;systemPlaying=false;}

  if(state.selectedStar&&restore&&animated&&starParent){if(fly?.returning)return;if(!fly)flushControls();beginFlight({camera:starParent.camera.clone(),target:starParent.target.clone()},true);return;}
  if(!animated){state.selectedStar=null;starParent=null;}
  if(state.nearbyActive&&restore&&animated&&nearbyParent){if(fly?.returning)return;if(!fly)flushControls();beginFlight({camera:nearbyParent.camera.clone(),target:nearbyParent.target.clone()},true);return;}
  if(!animated){state.nearbyActive=false;nearbyParent=null;}
  if(!state.inspection&&!fly)return;
  if(animated&&restore&&bookmark){if(fly?.returning)return;if(!fly)flushControls();beginFlight({camera:bookmark.camera.clone(),target:bookmark.target.clone()},true);return;}
  if(!fly)flushControls();
  const destination=restore&&bookmark?bookmark:fly?.destination;
  fly=null;state.transitioning=false;state.inspection=false;state.detailReady=false;state.activeModel=null;++detailGeneration;
  if(destination){camera=destination.camera.clone();controls.object=camera;controls.target.copy(destination.target);}
  controls.enabled=true;bookmark=null;showOverviewControls();controls.update();resize();sortDirty=true;
}
function focusGalaxy(observed=false){
  if(state.selectedMoon){focusMoon(state.moonIndex);return;}
  if(state.selectedPlanet){if(state.moonSystemActive)focusMoonSystem();else focusPlanet(state.planetIndex);return;}
  if(state.photosphereFocus){focusPhotosphere();return;}

  if(state.selectedStar){focusStar(state.starIndex);return;}
  if(state.milkyWaySelected){focusMilkyWay();return;}
  if(!state.selected||!controls)return;
  if(state.mode!=='map')setMode('map');
  if(!fly)flushControls();
  if(!state.inspection)bookmark=snapshotView();
  const g=state.selected,target=mappedPosition(g),a=g.ra_deg*Math.PI/180,d=g.dec_deg*Math.PI/180,direction=target.clone().normalize(),north=new THREE.Vector3(-Math.sin(d)*Math.cos(a),Math.cos(d),Math.sin(d)*Math.sin(a));
  const extent=Math.max(.0005,g.physical_diameter_kpc/1000*.90),pose=observed?{forward:direction,up:north}:modelPose(g),aspect=host.clientWidth/host.clientHeight,e=extent/Math.min(1,aspect);
  const destination=new THREE.OrthographicCamera(-e*aspect,e*aspect,e,-e,.000001,10);destination.userData.extent=extent;
  destination.position.copy(target).addScaledVector(pose.forward,-Math.max(.05,g.physical_diameter_kpc/1000*8));destination.up.copy(pose.up);destination.lookAt(target);
  state.inspection=true;$('back').hidden=false;$('observed-angle').hidden=false;$('point-size-control').hidden=false;$('model-angle').hidden=false;
  $('scene-title').textContent=g.display_name;$('scene-subtitle').textContent='100,000 photo-coloured points · drag to rotate · scroll to zoom · depth estimated';
  inspectionEntrySpan=cameraPose(destination,target).span;
  beginFlight({camera:destination,target},false);loadDetail(g);
}

function focusMilkyWay(){
  if(state.nearbyActive){focusSun(true);return;}
  if(!controls)return;
  if(state.mode!=='map')setMode('map');
  if(!fly)flushControls();
  if(!state.inspection)bookmark=snapshotView();
  state.milkyWaySelected=true;++detailGeneration;
  for(const element of document.querySelectorAll('[data-pgc]'))element.classList.remove('selected');
  showMilkyWayInfo();
  const map=v=>{const p=galacticToIcrs(v);return new THREE.Vector3(p[0],p[2],-p[1]);};
  const s=Math.sin(.25),c=Math.cos(.25),su=Math.sin(.65),cu=Math.cos(.65),forward=map([s*cu,su,-c*cu]),up=map([-s*su,cu,c*su]);
  const extent=.027,aspect=host.clientWidth/host.clientHeight,e=extent/Math.min(1,aspect);
  const destination=new THREE.OrthographicCamera(-e*aspect,e*aspect,e,-e,.000001,10);destination.userData.extent=extent;
  destination.position.copy(MW_CENTRE).addScaledVector(forward,-.24);destination.up.copy(up);destination.lookAt(MW_CENTRE);
  state.inspection=true;state.detailReady=true;state.activeModel=milkyWay;
  $('back').hidden=false;$('observed-angle').hidden=true;$('point-size-control').hidden=false;$('model-angle').hidden=false;
  $('scene-title').textContent='Milky Way';$('scene-subtitle').textContent='Drag to orbit the Galactic Centre · click Sun for nearby Gaia stars · scroll out to return to overview';$('back').textContent='← Overview';
  inspectionEntrySpan=cameraPose(destination,MW_CENTRE).span;
  beginFlight({camera:destination,target:MW_CENTRE.clone()},false);
}

function showMilkyWayInfo(){
  document.querySelector('.catalogue').classList.remove('show-nearby');$('star-inspector').hidden=true;
  const panel=document.querySelector('.inspector');panel.style.visibility='visible';panel.classList.remove('nearby-selection','star-selection');panel.classList.add('milky-way-selection');$('milky-way-inspector').hidden=false;$('nearby-inspector').hidden=true;
}
const starPosition=s=>new THREE.Vector3(s.position_pc[0]/1e6,s.position_pc[2]/1e6,-s.position_pc[1]/1e6);
const starName=s=>s.names?.[0]||`Gaia ${s.source_id}`;
function showNearbyInfo(){
  $('point-size-control').hidden=false;
  const panel=document.querySelector('.inspector');panel.classList.remove('star-selection');panel.classList.add('milky-way-selection','nearby-selection');$('star-inspector').hidden=true;$('milky-way-inspector').hidden=true;$('nearby-inspector').hidden=false;
  document.querySelector('.catalogue').classList.add('show-nearby');
  $('nearby-count').textContent=nearbyData.stars.length.toLocaleString();$('nearby-epoch').textContent=nearbyData.epoch;
  $('map-tab').textContent='Milky Way';$('scene-title').textContent='Nearby Gaia stars';$('scene-subtitle').textContent='Click a Gaia point or search for a source · orbit the Sun · scroll out to the Milky Way';$('back').hidden=false;$('back').textContent='← Milky Way';
}
function renderStarList(){
  if(!nearbyData)return;
  const query=$('star-search').value.trim().toLowerCase(),rows=[];
  nearbyData.stars.forEach((s,i)=>{if(rows.length<150&&(!query||s.source_id.includes(query)||s.names?.some(n=>n.toLowerCase().includes(query))))rows.push([s,i]);});
  $('star-list-count').textContent=`Showing ${rows.length} of ${nearbyData.stars.length.toLocaleString()} sources`;
  const fragment=document.createDocumentFragment();for(const [s,i]of rows){const button=document.createElement('button');button.className='star-row'+(state.selectedStar?.source_id===s.source_id?' selected':'');button.dataset.sourceId=s.source_id;const name=document.createElement('strong'),distance=document.createElement('small');name.textContent=starName(s);distance.textContent=`${fmt(s.distance_pc,3)} pc · Gaia ${s.source_id}`;button.append(name,distance);button.onclick=()=>focusStar(i);fragment.append(button);}$('star-list').replaceChildren(fragment);
}
function focusStar(index,reference=null){
  const chosen=reference||(index===-1?state.selectedStar:nearbyData?.stars[index]);
  if(fly||!state.nearbyActive||!chosen)return;
  flushControls();if(!state.selectedStar)starParent=snapshotView();
  const star=chosen,target=starPosition(star);if(state.selectedStar?.source_id!==star.source_id)systemDays=star.source_id==='Sun'?(state.solarData?.epoch_days||0):0;
  state.moonSystemActive=false;moonParent=null;state.selectedMoon=null;state.moonIndex=null;state.selectedCraft=null;state.selectedStar=star;state.starIndex=index;state.selectedPlanet=null;state.planetIndex=null;state.photosphereFocus=false;bodyParent=null;systemPlaying=false;
  state.starParentPose={position:starParent.camera.position.toArray(),quaternion:starParent.camera.quaternion.toArray(),target:starParent.target.toArray(),zoom:starParent.camera.zoom};
  const radius=stellarRadius(star),aspect=host.clientWidth/host.clientHeight,extent=systemExtent(star)||stellarExtent(star),e=extent/Math.min(1,aspect),destination=new THREE.OrthographicCamera(-e*aspect,e*aspect,e,-e,systemRadius(star)?extent*.00001:radius?radius*.01:.00000000001,systemRadius(star)?extent*10000:radius?radius*10000:.1);destination.userData.extent=extent;
  destination.quaternion.copy(systemRadius(star)?systemQuaternion(star):camera.quaternion);destination.up.set(0,1,0).applyQuaternion(destination.quaternion);destination.position.set(0,0,systemRadius(star)?extent*10:radius?radius*12:.001).applyQuaternion(destination.quaternion).add(target);destination.lookAt(target);
  inspectionEntrySpan=cameraPose(destination,target).span;
  showStarInfo();
  renderStarList();beginFlight({camera:destination,target},false);
}
function showStarInfo(){const star=state.selectedStar;if(!star)return;
  const panel=document.querySelector('.inspector');panel.classList.add('star-selection');$('star-inspector').hidden=false;$('nearby-inspector').hidden=true;
  document.querySelector('#star-inspector .eyebrow').textContent=star.source_id==='Sun'?'OUR SOLAR SYSTEM':'GAIA · SELECTED SOURCE';$('star-name').textContent=starName(star);$('star-id').textContent=star.source_id==='Sun'?'Our Solar System · JPL reference':`Gaia ${star.source_id}`;$('star-distance').textContent=`${fmt(star.distance_pc,5)} pc · ${fmt(star.distance_pc*3.26156,4)} light-years from the Sun`;
  $('star-aliases').textContent=star.names?.length?star.names.join(' · '):'No common name is supplied by the linked local catalogues.';
  const value=(n,unit)=>Number.isFinite(n)?`${fmt(n,5)} ${unit}`:'Not provided';
  const entries=[['Right ascension',value(star.ra_deg,'°')],['Declination',value(star.dec_deg,'°')],['Gaia G',value(star.g_mag,'mag')],['Gaia BP',value(star.bp_mag,'mag')],['Gaia RP',value(star.rp_mag,'mag')],['Parallax',value(star.parallax_mas,'mas')],['Parallax error',value(star.parallax_error_mas,'mas')],['Formal distance σ',value(star.formal_sigma_pc,'pc')],['Review distance allowance',value(star.review_sigma_pc,'pc')]];
  $('star-fields').replaceChildren(...entries.map(([key,text])=>{const row=document.createElement('div'),dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=key;dd.textContent=text;row.append(dt,dd);return row;}));
  $('point-size-control').hidden=Boolean(stellarRadius(star));
  showStellarProperties(star);
  $('star-name-source').textContent=star.name_source||'Gaia catalogue designation';renderPlanetList();$('star-epoch').textContent=star.source_id==='Sun'?state.solarEpoch:nearbyData.epoch;
  $('map-tab').textContent=bodyParent?'Star system':'Sun neighbourhood';$('scene-title').textContent=starName(star)+(systemRadius(star)&&!state.photosphereFocus?' · planetary system':'');$('scene-subtitle').textContent=state.photosphereFocus?'Stellar photosphere · scroll out to the saved star system':'Click a planet or the star · phase and ascending node illustrative · scroll out to the Sun';$('back').textContent=bodyParent?'← Star system':'← Sun neighbourhood';$('star-back').textContent=bodyParent?'Back to star system':'Back to Sun neighbourhood';
  for(const id of ['star-distance','star-aliases','star-fields','star-physical','star-name-source','star-epoch','star-caveat'])$(id).hidden=false;$('planet-detail').hidden=true;
  if(star.source_id==='Sun'){
    $('star-name').textContent='Solar System';$('star-distance').hidden=true;$('star-fields').hidden=true;
    $('star-caveat').textContent='Dated JPL Horizons geometric ICRF states with bounded interpolation. Physical ellipsoids and spacecraft maps; texture registration and spin are approximate. Belt points illustrate populations, not individually catalogued objects.';
    $('scene-subtitle').textContent='Physical planet sizes and orbits · click a planet · scroll out to the Sun neighbourhood';
  }else $('star-caveat').textContent='Distances follow the reviewed corrected-parallax policy. A source may represent an unresolved system. Photosphere texture and glow are illustrative.';
  updateSystemControls();
}
function showStellarProperties(star){
  const panel=$('star-physical'),p=star.stellar_parameters;panel.replaceChildren();
  const row=text=>{const el=document.createElement('p');el.textContent=text;panel.append(el);};
  const reference=value=>{if(!value)return;const a=document.createElement('a');a.textContent=value.reference;if(value.reference_url?.startsWith('https://')){a.href=value.reference_url;a.target='_blank';a.rel='noopener noreferrer';}panel.append(a);};
  if(p?.radius_solar){const r=p.radius_solar;row(`Radius: ${fmt(r.value,4)} R☉ · ${fmt(r.value*695700,0)} km`);if(r.error_plus!==null&&r.error_minus!==null)row(`+${fmt(r.error_plus,4)} / −${fmt(Math.abs(r.error_minus),4)} R☉`);reference(r);}else row('Radius unavailable · unresolved point');
  if(p?.temperature_k){row(`Effective temperature: ${fmt(p.temperature_k.value,0)} K`);reference(p.temperature_k);}
  if(p?.spectral_types?.length)row(`Published spectral type: ${p.spectral_types.join(' / ')}`);
  row(star.colour_source||'Colour unavailable');
}
function updateSystemControls(){
  const star=state.selectedStar,has=Boolean(systemRadius(star));for(const id of ['solar-inner','solar-outer','solar-probes'])$(id).hidden=star?.source_id!=='Sun'||Boolean(bodyParent);$('system-view').hidden=!has;$('star-photosphere').hidden=!has||!stellarRadius(star);$('orbit-controls').hidden=!has||Boolean(bodyParent);$('orbit-play').textContent=systemPlaying?'Pause orbits':'Play orbits · 1 day/s';$('orbit-clock').textContent=`${star?.source_id==='Sun'?state.solarEpoch:'Illustrative phase'} · +${fmt(star?.source_id==='Sun'?systemDays-(state.solarData?.epoch_days||0):systemDays,2)} days`;
}
function renderPlanetList(){
  const fragment=document.createDocumentFragment();for(const [index,p]of((state.selectedStar?.source_id==='Sun'&&(state.selectedPlanet||state.selectedCraft!==null))?[]:(state.selectedStar?.planetary_system||[])).entries()){const button=document.createElement('button');button.className='planet-row';button.dataset.planetIndex=index;if(index===8&&state.selectedStar?.source_id==='Sun'){const heading=document.createElement('h3');heading.textContent='Dwarf planets';fragment.append(heading);}button.textContent=p.name+(p.semi_major_au?` · ${fmt(p.semi_major_au.value,5)} AU`:' · orbital distance unavailable');button.disabled=!p.semi_major_au;button.onclick=()=>focusPlanet(index);fragment.append(button);}
  if(state.selectedPlanet?.moons?.length){const list=state.selectedMoon?document.createElement('details'):fragment;if(state.selectedMoon){const summary=document.createElement('summary');summary.textContent=`Other moons of ${state.selectedPlanet.name}`;list.append(summary);fragment.append(list);}const heading=document.createElement('h3');heading.textContent=`Moons of ${state.selectedPlanet.name}`;list.append(heading);const fit=document.createElement('button');fit.id='moon-system';fit.textContent='View moon orbits';fit.onclick=focusMoonSystem;list.append(fit);for(const [i,moon]of state.selectedPlanet.moons.entries()){const button=document.createElement('button');button.className='planet-row';button.dataset.moonIndex=i;button.textContent=moon.name;button.onclick=()=>focusMoon(i);list.append(button);}}
  if(state.selectedStar?.source_id==='Sun'&&!bodyParent){const heading=document.createElement('h3');heading.textContent='Spacecraft · dated positions';fragment.append(heading);for(const [i,craft]of(state.solarData?.spacecraft||[]).entries()){const button=document.createElement('button');button.className='planet-row';button.dataset.craftIndex=i;button.textContent=craft.name;button.onclick=()=>focusCraft(i);fragment.append(button);}const note=document.createElement('p');note.textContent=state.solarData?.belt_note||'';fragment.append(note);for(const craft of state.solarData?.unavailable_spacecraft||[]){const text=document.createElement('small');text.textContent=`${craft.name}: no trajectory for this date`;fragment.append(text);}}
  $('star-planets').replaceChildren(fragment);
}
function focusInnerPlanets(){if(fly||state.selectedStar?.source_id!=='Sun'||bodyParent)return;flushControls();const target=new THREE.Vector3(),destination=bodyCamera(target,2.3*4.84813681109536e-12);inspectionEntrySpan=cameraPose(destination,target).span;beginFlight({camera:destination,target},false);}
function fitSolarExtent(au){if(fly||bodyParent||state.selectedStar?.source_id!=='Sun')return;flushControls();const target=new THREE.Vector3(),destination=bodyCamera(target,au*AU_MPC);inspectionEntrySpan=cameraPose(destination,target).span;beginFlight({camera:destination,target},false);}
function focusMoon(index){if(fly||!state.selectedPlanet?.moons?.[index])return;flushControls();if(!moonParent)moonParent=snapshotView();systemPlaying=false;state.selectedCraft=null;state.selectedMoon=state.selectedPlanet.moons[index];state.moonIndex=index;const target=moonPosition(state.selectedStar,state.planetIndex,index,systemDays),destination=bodyCamera(target,planetExtent(state.selectedMoon));if(state.selectedMoon.surface_model){const b=moonInspectionBasis(state.selectedMoon.surface_model,orbitOffset(state.selectedStar,state.selectedMoon,index,systemDays),planetRadius(state.selectedPlanet)/AU_MPC).map(mapped);destination.up.copy(b[1]);destination.position.copy(target).addScaledVector(b[2],planetExtent(state.selectedMoon)*4);destination.lookAt(target);}inspectionEntrySpan=cameraPose(destination,target).span;showPlanetInfo();beginFlight({camera:destination,target},false);}
function focusMoonSystem(){if(fly||!state.selectedPlanet)return;state.moonSystemActive=true;const extent=moonExtent(state.selectedPlanet);if(!extent)return;flushControls();state.selectedMoon=null;state.moonIndex=null;moonParent=null;const target=planetPosition(state.selectedStar,state.selectedPlanet,state.planetIndex,systemDays),destination=bodyCamera(target,extent);inspectionEntrySpan=cameraPose(destination,target).span;showPlanetInfo();beginFlight({camera:destination,target},false);}
function craftPosition(index){const offset=interpolateStates(state.solarData.spacecraft[index].states,systemDays);return offset?mapped(offset).multiplyScalar(AU_MPC):null;}
function focusCraft(index){if(state.solarData?.spacecraft[index]){openExplorer('spacecraft',state.solarData.spacecraft[index].name);return;}if(fly||!state.solarData?.spacecraft[index]||state.selectedStar?.source_id!=='Sun')return;flushControls();if(!bodyParent)bodyParent=snapshotView();state.selectedPlanet=null;state.planetIndex=null;state.selectedMoon=null;state.moonIndex=null;moonParent=null;state.selectedCraft=index;systemPlaying=false;const target=craftPosition(index),destination=bodyCamera(target,.02*AU_MPC);inspectionEntrySpan=cameraPose(destination,target).span;showCraftInfo();beginFlight({camera:destination,target},false);}
function showCraftInfo(){const p=state.solarData.spacecraft[state.selectedCraft];$('star-name').textContent=p.name;$('star-id').textContent=`${state.solarEpoch} + ${fmt(systemDays-state.solarData.epoch_days,3)} days`;for(const id of ['star-distance','star-aliases','star-fields','star-physical','star-name-source','star-epoch','star-caveat'])$(id).hidden=true;const panel=$('planet-detail');panel.hidden=false;panel.replaceChildren();const at=craftPosition(state.selectedCraft),text=document.createElement('p');text.textContent=`${fmt(at.length()/AU_MPC,3)} AU from Sun. ${p.note}`;const source=document.createElement('a');source.textContent='JPL Horizons trajectory';source.href=p.source.url;source.target='_blank';source.rel='noopener noreferrer';panel.append(text,source);$('scene-title').textContent=p.name;$('scene-subtitle').textContent='Dated spacecraft location · symbolic marker · scroll out to Solar System';$('back').textContent='← Solar System';$('star-back').textContent='Back to Solar System';renderPlanetList();updateSystemControls();}
function bodyCamera(target,extent){const aspect=host.clientWidth/host.clientHeight,e=extent/Math.min(1,aspect),c=new THREE.OrthographicCamera(-e*aspect,e*aspect,e,-e,extent*.001,extent*10000);c.userData.extent=extent;c.quaternion.copy(camera.quaternion);c.up.copy(camera.up);c.position.set(0,0,extent*4).applyQuaternion(c.quaternion).add(target);c.lookAt(target);return c;}
function focusPlanet(index){
  if(fly||!state.selectedStar)return;const star=state.selectedStar,p=star.planetary_system?.[index];if(!p?.semi_major_au)return;
  flushControls();if(!bodyParent)bodyParent=snapshotView();state.moonSystemActive=false;moonParent=null;state.selectedMoon=null;state.moonIndex=null;state.selectedCraft=null;systemPlaying=false;state.selectedPlanet=p;state.planetIndex=index;state.photosphereFocus=false;
  const target=planetPosition(star,p,index,systemDays),destination=bodyCamera(target,planetExtent(p));
  if(p.body_class==='dwarf planet'){destination.position.copy(starPosition(star)).sub(target).applyAxisAngle(new THREE.Vector3(0,1,0),Math.PI/6).normalize().multiplyScalar(planetExtent(p)*4).add(target);destination.lookAt(target);}
  inspectionEntrySpan=cameraPose(destination,target).span;
  showPlanetInfo();beginFlight({camera:destination,target},false);
}
function focusPhotosphere(){
  if(fly||!state.selectedStar||!stellarRadius(state.selectedStar))return;
  flushControls();if(systemRadius(state.selectedStar)&&!bodyParent)bodyParent=snapshotView();state.moonSystemActive=false;moonParent=null;state.selectedMoon=null;state.moonIndex=null;state.selectedCraft=null;systemPlaying=false;state.selectedPlanet=null;state.planetIndex=null;state.photosphereFocus=Boolean(bodyParent);
  const target=starPosition(state.selectedStar),destination=bodyCamera(target,stellarExtent(state.selectedStar));inspectionEntrySpan=cameraPose(destination,target).span;showStarInfo();beginFlight({camera:destination,target},false);
}
function showPlanetInfo(){
  const star=state.selectedStar,p=state.selectedMoon||state.selectedPlanet;$('star-name').textContent=p.name;$('star-id').textContent=star.source_id==='Sun'?`Host: ${p.host_name} · Solar System`:`Host: ${starName(star)} · Gaia ${star.source_id}`;
  for(const id of ['star-distance','star-aliases','star-fields','star-physical','star-name-source','star-epoch','star-caveat'])$(id).hidden=true;
  const panel=$('planet-detail');panel.hidden=false;panel.replaceChildren();
  if(['Moon','Mars','Venus','Titan'].includes(p.name)&&state.selectedStar?.source_id==='Sun'){const sites=document.createElement('button');sites.textContent='Explore landing sites';sites.onclick=()=>openExplorer('sites',p.name);panel.append(sites);if(p.name==='Mars'){const drive=document.createElement('button');drive.textContent='Drive Jezero terrain demo';drive.onclick=()=>openMarsDemo();panel.append(drive);}}
  for(const missing of (state.solarData?.unavailable_moons||[])){if(missing.parent===p.name){const note=document.createElement('p');note.textContent=missing.reason;panel.append(note);}}
  if(p.surface_model){const source=document.createElement('a');source.textContent=p.surface_model.credit;source.href=p.surface_model.source_page;source.target='_blank';source.rel='noopener noreferrer';panel.append(source);}
  if(p.body_class||p.surface_note){const text=document.createElement('p');text.textContent=[p.body_class,p.surface_note].filter(Boolean).join(' · ');panel.append(text);}
  if(p.orbit_center_name){const text=document.createElement('p');text.textContent='Orbit centre: '+p.orbit_center_name;panel.append(text);}
  const map=p.observation||p.texture;
  if(map){const image=document.createElement('img');image.className='solar-surface-map';image.alt=`${p.name} observational image`;image.src='/solar-assets/'+map.path.split('/').at(-1);const credit=document.createElement('a');credit.textContent=map.credit;credit.href=map.source_page;credit.target='_blank';credit.rel='noopener noreferrer';const note=document.createElement('p');note.textContent=map.note;panel.append(image,credit,note);}
  if(p.state_source?.url){const source=document.createElement('a');source.textContent='Dated JPL Horizons positions';source.href=p.state_source.url;source.target='_blank';source.rel='noopener noreferrer';panel.append(source);}
  if(p.name==='Saturn'&&state.solarData?.rings){const source=document.createElement('a');source.textContent='Saturn ring dimensions';source.href=state.solarData.rings.source;source.target='_blank';source.rel='noopener noreferrer';panel.append(source);}
  if(p.shape_axes_km){const text=document.createElement('p');text.textContent=`Published reference semi-axes: ${p.shape_axes_km.map(v=>fmt(v,1)).join(' × ')} km`;panel.append(text);}
  if(p.shape_reference){const source=document.createElement('a');source.textContent='Published shape dimensions';source.href=p.shape_reference;source.target='_blank';source.rel='noopener noreferrer';panel.append(source);}
  for(const [label,unit,q]of[['Radius','R⊕',p.radius_earth],['Semi-major axis','AU',p.semi_major_au],['Orbital period','days',p.period_days],['Eccentricity','',p.eccentricity],['Inclination','°',p.inclination_deg],[p.mass_kind==='Msini'?'Minimum mass (M sin i)':'Archive mass','M⊕',p.mass_earth]]){const row=document.createElement('p');row.textContent=q?`${label}: ${fmt(q.value,5)} ${unit}${q.origin==='shape_derived'?' · radius from archived mesh volume':q.origin==='archive_calculated'?' · archive estimate, not measured':''}`:`${label}: not supplied`;panel.append(row);if(q){if(q.error_plus!==null&&q.error_minus!==null){const errors=document.createElement('small');errors.textContent=`+${fmt(q.error_plus,5)} / −${fmt(Math.abs(q.error_minus),5)} ${unit}`;panel.append(errors);}const a=document.createElement('a');a.textContent=q.reference;if(q.reference_url?.startsWith('https://')){a.href=q.reference_url;a.target='_blank';a.rel='noopener noreferrer';}panel.append(a);}}
  const note=document.createElement('p');note.textContent=p.solar_orbit?'Dated JPL Horizons positions. Moon orbital distances are relative to the named parent. Physical axes and orbits share one scale; locators are enlarged for picking. Body spin and map registration are approximate. Titan is shown in near-infrared; map gaps are preserved.':'Orbital orientation and phase are illustrative; published inclination is used where available. Missing inclination uses a diagram plane; missing eccentricity uses a circular guide. Neutral surface and lighting are illustrative. Body radii and orbital distances share one scale; locator rings are enlarged for picking.';panel.append(note);
  $('star-back').textContent=moonParent?'Back to planet':'Back to star system';$('map-tab').textContent=moonParent?'Planet':'Star system';$('back').textContent=moonParent?'← Planet':'← Star system';$('scene-title').textContent=p.name;$('scene-subtitle').textContent=state.moonSystemActive&&!state.selectedMoon?`${p.moons.length} included moons · scroll out again for Solar System`:state.selectedMoon?'Drag to orbit this moon · scroll out to the saved planet view':p.moons?.length?'Drag to orbit · scroll out for the full moon system':'Drag to orbit this body · scroll out to the saved host system';$('point-size-control').hidden=true;renderPlanetList();updateSystemControls();
}
function pickStar(event){
  if(!state.nearbyActive||!nearbyData||fly)return null;
  const bounds=renderer.domElement.getBoundingClientRect();let best=8,index=null;
  nearbyData.stars.forEach((s,i)=>{const p=projected(starPosition(s));if(!p.inView)return;const d=Math.hypot(event.clientX-bounds.left-p.x,event.clientY-bounds.top-p.y);if(d<best){best=d;index=i;}});return index;
}
function nearbyMix(){
  if(!state.nearbyActive||!nearbyParent)return 0;
  const span=fly?fly.current.span:cameraPose(camera,controls.target).span,parent=Math.max(.000135,cameraPose(nearbyParent.camera,nearbyParent.target).span),end=.0000675/Math.min(1,host.clientWidth/host.clientHeight);
  return THREE.MathUtils.clamp(Math.log(parent/span)/Math.log(parent/end),0,1);
}
async function focusSun(reset=false){
  if(state.selectedStar){focusStar(state.starIndex);return;}
  if(!controls||fly||state.mode!=='map'||(state.nearbyActive&&!reset))return;
  try {
    if(!nearbyMesh){
      $('scene-subtitle').textContent='Loading the verified local Gaia stars…';
      nearbyPending??=nearbyGaia();const loaded=await nearbyPending;
      if(!nearbyMesh){nearbyMesh=loaded.model;nearbyData=loaded.data;modelGroup.add(nearbyMesh);}
    }
    flushControls();
    if(!state.inspection)bookmark=snapshotView();
    if(!state.nearbyActive){
      if(state.inspection&&state.milkyWaySelected)nearbyParent=snapshotView();
      else{
        const parent=new THREE.OrthographicCamera(-.027*camera.aspect,.027*camera.aspect,.027,-.027,.000001,10);parent.userData.extent=.027;parent.position.copy(MW_CENTRE).addScaledVector(new THREE.Vector3(-.72,.123,.59).normalize(),.24);parent.lookAt(MW_CENTRE);nearbyParent={camera:parent,target:MW_CENTRE.clone()};
      }
    }
    state.nearbyParentPose={position:nearbyParent.camera.position.toArray(),target:nearbyParent.target.toArray(),quaternion:nearbyParent.camera.quaternion.toArray(),zoom:nearbyParent.camera.zoom};
    state.nearbyActive=true;state.milkyWaySelected=true;state.inspection=true;state.detailReady=true;state.activeModel=nearbyMesh;
    const aspect=host.clientWidth/host.clientHeight,extent=.0000675,e=extent/Math.min(1,aspect),target=new THREE.Vector3(),destination=new THREE.OrthographicCamera(-e*aspect,e*aspect,e,-e,.00000001,.1);destination.userData.extent=extent;
    destination.quaternion.copy(camera.quaternion);destination.up.copy(camera.up);destination.position.set(0,0,.001).applyQuaternion(camera.quaternion);destination.lookAt(target);
    inspectionEntrySpan=cameraPose(destination,target).span;
    showNearbyInfo();renderStarList();
    $('back').hidden=false;$('back').textContent='← Milky Way';$('observed-angle').hidden=true;$('model-angle').hidden=false;$('point-size-control').hidden=false;
    beginFlight({camera:destination,target},false);
  }catch(error){nearbyPending=null;$('scene-subtitle').textContent=String(error);state.nearbyError=String(error);}
}

function setMode(mode) {
  if (!renderer && mode !== 'gallery') return;
  if(state.inspection&&mode==='map'){leaveInspection();return;}
  leaveInspection(true,false);
  state.mode = mode;
  if(mode!=='map'&&state.milkyWaySelected){state.milkyWaySelected=false;if(state.selected)selectGalaxy(state.selected,false);}
  $('scene').hidden = mode === 'gallery';
  $('gallery').hidden = mode !== 'gallery';
  if(mode!=='map'){selectedSurface.surface.visible=selectedSurface.glow.visible=false;document.querySelector('.catalogue').classList.remove('show-nearby');$('star-world').toggleAttribute('hidden',true);starLabel.hidden=true;$('sun-world').toggleAttribute('hidden',true);sunLabel.hidden=true;}
  $('home-locator').hidden=mode!=='map';$('home-world').toggleAttribute('hidden',mode!=='map');if(mode!=='map')state.homeReference={visible:false,worldMarkerVisible:false};
  for (const [id, value] of [['map-tab', 'map'], ['sky-tab', 'sky'], ['gallery-tab', 'gallery']]) $(id).setAttribute('aria-selected', String(mode === value));
  if (controls) {
    controls.enableRotate = mode === 'map';
    controls.enablePan = false;
    controls.enableZoom = false;
    referenceGroup.visible = mode === 'map';
  }
  $('scene-kicker').textContent = mode === 'sky' ? 'OBSERVER AT EARTH / EQUATORIAL J2000' : 'OBSERVER-CENTRED / EQUATORIAL J2000';
  $('scene-title').textContent = mode === 'sky' ? 'Sky positions · from Earth' : 'Galaxy overview';
  $('scene-subtitle').textContent = mode === 'sky' ? 'Select a galaxy to look toward it · scroll to change the field of view' : 'Orbit centred on the Milky Way · click a galaxy to inspect · scroll out to return';
  $('locate').textContent = mode === 'map' ? 'Centre neighbourhood' : 'Locate in 3D';
  if (mode === 'gallery') renderGallery(); else { resetView(); resize(); }
}

function resize() {
  if (!renderer || state.mode === 'gallery') return;
  const width = host.clientWidth, height = host.clientHeight;
  if (!width || !height) return;
  renderer.setSize(width, height);
  if(fly){applyPose(camera,fly.current,width/height);return;}
  camera.aspect = width / height;
  if(camera.isOrthographicCamera){const e=camera.userData.extent/Math.min(1,camera.aspect);camera.left=-e*camera.aspect;camera.right=e*camera.aspect;camera.top=e;camera.bottom=-e;}
  camera.updateProjectionMatrix();
}

function projected(position) {
  const point = position.clone().project(camera);
  return { x: (point.x + 1) / 2 * host.clientWidth, y: (1 - point.y) / 2 * host.clientHeight, inView: point.z > -1 && point.z < 1 && Math.abs(point.x) < 1 && Math.abs(point.y) < 1 };
}

function animate(time) {
  requestAnimationFrame(animate);
  if(!renderer||!state.ready||state.mode==='gallery'||document.hidden||window.marsDriveActive)return;
  if(systemPlaying&&!fly&&!bodyParent&&lastSystemTime)systemDays+=Math.min(.1,(time-lastSystemTime)/1000);lastSystemTime=time;
  if(state.selectedStar?.source_id==='Sun'&&systemDays>=(state.solarData?.valid_days?.[1]||18262.5)){systemDays=state.solarData?.valid_days?.[1]||18262.5;systemPlaying=false;}
  state.simulationDays=systemDays;state.systemPlaying=systemPlaying;if(state.selectedStar)updateSystemControls();
  if(fly)advanceFlight(time);else{controls.enableDamping=false;camera.updateMatrixWorld();}
  state.cameraPosition=camera.position.toArray();state.cameraQuaternion=camera.quaternion.toArray();state.cameraZoom=camera.zoom;state.cameraTarget=controls.target.toArray();state.cameraProjection=camera.projectionMatrix.toArray();state.cameraView=camera.matrixWorldInverse.toArray();
  state.representation=fly?'transitioning_volumetric_points':state.inspection?'volumetric_points':state.mode==='map'?'adaptive_volumetric_points':'catalogue_markers';state.photoSurfacesInScene=0;
  modelGroup.visible=state.mode==='map';referenceGroup.visible=(!state.inspection||Boolean(fly))&&state.mode==='map'&&camera.position.distanceTo(controls.target)>2;
  const focus=flightFocus();referenceGroup.traverse(object=>{if(object.material){object.material.userData.baseOpacity??=object.material.opacity;object.material.transparent=true;object.material.opacity=object===earthMarker?1:object.material.userData.baseOpacity*(1-focus)**8;}});
  const originDepth=-new THREE.Vector3().applyMatrix4(camera.matrixWorldInverse).z;
  if(earthMarker){const m=camera.projectionMatrix.elements,w=-m[11]*originDepth+m[15];earthMarker.scale.setScalar(5*2*Math.max(w,.000001)/(m[5]*host.clientHeight*.26));earthMarker.visible=false;}
  for(const model of state.models.values())model.visible=false;
  for(const model of overviewCache.values())model.visible=false;
  for(const label of labels.values())label.hidden=true;
  if(detailMesh)detailMesh.visible=false;
  milkyWay.visible=false;state.milkyWayModel={visible:false,points:0};sunLabel.hidden=true;
  if((!state.inspection||fly)&&state.mode==='map')overviewModels();
  else{state.overviewLod=[];state.overviewPoints=0;
    if(state.inspection&&state.milkyWaySelected&&state.mode==='map'){
      milkyWay.visible=true;milkyWay.material.size=Number($('point-size').value);milkyWay.material.opacity=1-nearbyMix();milkyWay.visible=milkyWay.material.opacity>.001;
      if(sortDirty||milkyWay.userData.drawCount!==100000)sortModelFaces(milkyWay,camera,100000);
      milkyWay.geometry.setDrawRange(0,100000);milkyWay.userData.drawCount=100000;
      state.activeModel=milkyWay;state.detailReady=true;
      state.milkyWayModel={visible:true,points:100000,diameterPixels:MW_DIAMETER_KPC/1000*host.clientHeight*.5*camera.projectionMatrix.elements[5],diameterKpc:30,radiusMpc:MW_RADIUS_MPC,centreMpc:MW_CENTRE_ICRS,sizeBoost:1,illustrative:true};
    }
  }
  const selectedPosition=!state.milkyWaySelected&&state.selected?projected(mappedPosition(state.selected)):null;
  const homePosition=projected(MW_CENTRE),homeInView=!state.nearbyActive&&state.mode==='map'&&(state.milkyWaySelected||((!state.inspection||Boolean(fly))&&focus<.7))&&homePosition.inView;
  const height=host.clientHeight,occupied=[];let visibleCount=0;
  for(const g of state.visible){
    const sprite=state.sprites.get(g.pgc),selected=!state.milkyWaySelected&&g.pgc===state.selected?.pgc,shown=!state.inspection||Boolean(fly);
    sprite.visible=shown&&state.mode==='sky';
    const depth=-sprite.position.clone().applyMatrix4(camera.matrixWorldInverse).z;
    if(state.mode==='sky'){const worldPerPixel=2*Math.max(depth,.001)*Math.tan(THREE.MathUtils.degToRad(camera.fov/2))/height;sprite.scale.setScalar(worldPerPixel*(selected?7:4));sprite.material.opacity=1;sprite.material.color.set(selected?'#ecd39b':'#8fa6bb');}
    const model=state.models.get(g.pgc);
    if(state.inspection&&!fly&&selected){model.visible=!detailMesh;model.scale.setScalar(g.physical_diameter_kpc/2000);model.geometry.setDrawRange(0,model.geometry.attributes.position.count);model.material.size=Number($('point-size').value);model.material.opacity=1;
      if(detailMesh){detailMesh.visible=true;detailMesh.scale.copy(model.scale);detailMesh.material.size=Number($('point-size').value);detailMesh.material.opacity=1;if(sortDirty)sortModelFaces(detailMesh,camera);}
    }
    const pos=projected(sprite.position);if(pos.inView&&shown)visibleCount++;
    const label=labels.get(g.pgc);const clear=(!homeInView||Math.hypot(pos.x-homePosition.x,pos.y-homePosition.y)>130)&&(!selectedPosition||Math.hypot(pos.x-selectedPosition.x,pos.y-selectedPosition.y)>120)&&!occupied.some(p=>Math.hypot(pos.x-p.x,pos.y-p.y)<100);
    label.hidden=!(shown&&pos.inView&&$('labels-toggle').checked&&(selected||([2557,17223,3085].includes(g.pgc)&&homeInView&&Math.hypot(pos.x-homePosition.x,pos.y-homePosition.y)>30)||(g.b_mag<10&&occupied.length<8&&clear)));
    if(!label.hidden){occupied.push(pos);label.style.left=(pos.x+8)+'px';label.style.top=(pos.y+(g.pgc===3085?16:-15))+'px';label.textContent=g.display_name;label.style.opacity=String(1-focus);}
  }
  state.sunMarker={visible:false};$('sun-world').toggleAttribute('hidden',true);
  if(state.selectedStar?.source_id!=='Sun'&&(state.nearbyActive||milkyWay.visible)&&((state.milkyWaySelected&&state.inspection)||state.milkyWayModel.diameterPixels>35)){
    const sun=projected(new THREE.Vector3()),x=THREE.MathUtils.clamp(sun.x,8,Math.max(8,host.clientWidth-8)),y=THREE.MathUtils.clamp(sun.y,8,Math.max(8,host.clientHeight-8)),offscreen=!sun.inView||Math.hypot(sun.x-x,sun.y-y)>1;
    sunLabel.hidden=false;sunLabel.textContent=offscreen?'Sun · off screen':'Sun / Solar System';sunLabel.style.left=Math.max(6,Math.min(host.clientWidth-sunLabel.offsetWidth-6,x+(x<homePosition.x?-sunLabel.offsetWidth-10:10)))+'px';sunLabel.style.top=Math.max(6,Math.min(host.clientHeight-30,y+(y<homePosition.y?-28:7)))+'px';
    $('sun-world').toggleAttribute('hidden',false);$('sun-world').setAttribute('viewBox',`0 0 ${host.clientWidth} ${host.clientHeight}`);$('sun-mark').setAttribute('transform',`translate(${x} ${y})`);
    $('sun-edge-arrow').toggleAttribute('hidden',!offscreen);if(offscreen){const v=new THREE.Vector2(sun.x-x,sun.y-y).normalize().multiplyScalar(15);$('sun-edge-arrow').setAttribute('d',`M${x} ${y}l${v.x} ${v.y}`);}
    state.sunMarker={visible:true,worldPositionMpc:[0,0,0],x:sun.x,y:sun.y,markerX:x,markerY:y,offscreen};
  }
  state.stellarSurface=selectedSurface.update(state.selectedStar,camera,cameraPose(camera,controls.target).span,host.clientHeight,state.mode==='map'&&state.nearbyActive);
  state.systemPlanets=selectedSystem.update(state.selectedStar,camera,cameraPose(camera,controls.target).span,host.clientWidth,host.clientHeight,systemDays,state.mode==='map'&&state.nearbyActive,state.planetIndex,state.moonIndex);
  state.moonModels=selectedSystem.moons();state.textureFailures=selectedSystem.failures();state.spacecraftMarkers=selectedSolarDetails.update(state.solarData,camera,systemDays,host.clientWidth,host.clientHeight,state.mode==='map'&&state.selectedStar?.source_id==='Sun',cameraPose(camera,controls.target).span,!!bodyParent);state.beltPoints=selectedSolarDetails.beltCount();
  if(nearbyMesh){const precise=Boolean(state.selectedStar)&&cameraPose(camera,controls.target).span<1e-9;nearbyMesh.material.uniforms.hiddenIndex.value=precise||state.stellarSurface.visible?state.starIndex:-1;nearbyMesh.material.uniforms.surfaceFade.value=precise?1:state.stellarSurface.opacity;}
  $('star-world').toggleAttribute('hidden',true);starLabel.hidden=true;state.starMarker={visible:false};
  if(state.selectedStar){const p=projected(starPosition(state.selectedStar));if(p.inView){$('star-world').toggleAttribute('hidden',false);$('star-world').setAttribute('viewBox',`0 0 ${host.clientWidth} ${host.clientHeight}`);$('star-mark').setAttribute('transform',`translate(${p.x} ${p.y})`);$('star-precise-core').setAttribute('r',state.stellarSurface.opacity<1?1.8:0);$('star-mark').querySelector('circle').setAttribute('r',Math.max(7,(state.stellarSurface.visible?state.stellarSurface.radiusPixels:0)+7));starLabel.hidden=false;starLabel.textContent=starName(state.selectedStar);starLabel.style.left=Math.min(host.clientWidth-220,p.x+Math.max(12,(state.stellarSurface.visible?state.stellarSurface.radiusPixels:0)+14))+'px';starLabel.style.top=(p.y+12)+'px';state.starMarker={visible:true,sourceId:state.selectedStar.source_id,worldPositionMpc:state.selectedStar.position_pc.map(v=>v/1e6),x:p.x,y:p.y};}}
  if(nearbyMesh){nearbyMesh.visible=state.nearbyActive;nearbyMesh.material.opacity=nearbyMix();nearbyMesh.material.size=Number($('point-size').value)*1.6;}
  if(state.nearbyActive){state.activeModel=nearbyMesh;state.detailReady=true;}
  state.nearbyGaia={active:state.nearbyActive,stars:nearbyData?.stars.length||0,radiusPc:50,mix:nearbyMix(),provenance:nearbyData?.provenance};state.orbitPivot=controls.target.toArray();state.scrollOutReturns=true;
  sortDirty=false;
  uncertaintyGroup.visible=$('uncertainty').checked&&!state.inspection&&!fly;selectedMarker.visible=false;
  updateHomeReference(homePosition,homeInView,selectedPosition);
  $('visible-count').textContent=state.nearbyActive?(nearbyData?.stars.length||0):state.inspection?1:visibleCount;$('visible-kind').textContent=state.nearbyActive?'Gaia sources loaded':'galaxies in view';$('collection-summary').hidden=state.nearbyActive;
  $('scale').textContent=state.selectedPlanet?`View height ${fmt(cameraPose(camera,controls.target).span*2/4.84813681109536e-12,7)} AU`:state.selectedStar&&systemRadius(state.selectedStar)&&!state.photosphereFocus?`View height ${fmt(cameraPose(camera,controls.target).span*2/4.84813681109536e-12,4)} AU`:state.selectedStar&&stellarRadius(state.selectedStar)?`View height ${fmt(cameraPose(camera,controls.target).span*2/2.2546101516664447e-14,2)} R☉`:state.nearbyActive?`View width ${fmt((cameraPose(camera,controls.target).span*2*camera.aspect)*1e6,1)} pc`:state.mode==='sky'?`Field of view ${fmt(camera.fov,0)}°`:camera.isOrthographicCamera?`View width ${fmt((camera.right-camera.left)/camera.zoom*1000,1)} kpc`:`View width ≈ ${fmt(2*camera.position.distanceTo(controls.target)*Math.tan(THREE.MathUtils.degToRad(camera.fov/2))*camera.aspect,1)} Mpc`;
  $('render-note').textContent=state.selectedPlanet?(state.selectedStar?.source_id==='Sun'?((state.selectedMoon||state.selectedPlanet).surface_model?'Dated Horizons position · physical irregular mesh · source photographs in panel':'Dated Horizons position · physical ellipsoid · surface image sources in panel'):'Catalogue orbit · radius provenance in panel · illustrative surface'):state.selectedStar&&systemRadius(state.selectedStar)&&!bodyParent?(state.selectedStar.source_id==='Sun'?'Dated JPL positions · physical ellipsoids · spacecraft surface maps':'Physical orbit scale · illustrative orientation and phase · click planet locators'):state.selectedStar?(state.stellarSurface.visible?'Published radius · temperature/photometry colour · illustrative photosphere':'Unresolved Gaia source · radius unavailable or below pixel scale'):state.nearbyActive?'Verified local Gaia stars · fixed catalogue positions':state.inspection&&state.milkyWaySelected?'Milky Way · illustrative point model · Sun marked':state.inspection?'Volumetric points · colours from the photograph · depth estimated':state.mode==='map'?`Point models · adaptive detail · ${state.overviewPoints.toLocaleString()} points`:'Sky positions · catalogue markers';
  state.fictionSubset=fictionHighlights.paint(camera,state.nearbyActive&&!state.selectedStar&&!fly);
  renderer.render(scene,camera);
}

function updateHomeReference(origin,inView,selectedPosition){
  originLabel.hidden=!inView;$('home-world').toggleAttribute('hidden',!inView);
  if(inView){
    const width=host.clientWidth,height=host.clientHeight;$('home-world').setAttribute('viewBox',`0 0 ${width} ${height}`);
    const markScale=(state.milkyWayModel?.diameterPixels||(state.inspection?100:0))>4?.25:1;
    $('home-mark').setAttribute('transform',`translate(${origin.x} ${origin.y}) scale(${markScale})`);
    originLabel.style.left=Math.max(6,Math.min(width-215,origin.x+Math.max(12,(state.milkyWayModel?.diameterPixels||0)*.52)))+'px';originLabel.style.top=Math.min(height-35,origin.y+14)+'px';
    const linked=selectedPosition?.inView&&Math.hypot(origin.x-selectedPosition.x,origin.y-selectedPosition.y)>30;
    $('home-link').toggleAttribute('hidden',!linked);
    if(linked)for(const [key,value]of Object.entries({x1:origin.x,y1:origin.y,x2:selectedPosition.x,y2:selectedPosition.y}))$('home-link').setAttribute(key,value);
  }
  const g=state.selected,shown=state.mode==='map'&&!state.milkyWaySelected&&Boolean(g);$('home-locator').hidden=!shown;
  if(!shown){state.homeReference={visible:false,worldMarkerVisible:inView};return;}
  const distance=MW_CENTRE.distanceTo(mappedPosition(g));
  const v=MW_CENTRE.clone().sub(mappedPosition(g)).normalize().applyQuaternion(camera.quaternion.clone().invert());
  const direction=[v.x,-v.y,-v.z],plane=Math.hypot(direction[0],direction[1]),angle=Math.atan2(direction[1],direction[0])*180/Math.PI;
  const depth=direction[2]<-.1?'Towards viewer':direction[2]>.1?'Away from viewer':'In the view plane';
  $('home-distance').textContent=`${fmt(distance,3)} Mpc · ${fmt(distance*3.26156,2)} Mly`;$('home-bearing').textContent=depth;
  $('home-arrow').toggleAttribute('hidden',plane<=.1);$('home-arrow').setAttribute('transform',`rotate(${angle} 16 16)`);
  $('home-depth-symbol').toggleAttribute('hidden',plane>.1);
  $('home-depth-symbol').innerHTML=direction[2]<0?'<circle cx="16" cy="16" r="2.5" fill="#f1c977"/>':'<path d="M12 12L20 20M12 20L20 12" stroke-width="1.7"/>';
  state.homeReference={visible:true,worldMarkerVisible:inView,label:'Milky Way centre',originMpc:MW_CENTRE_ICRS,sunOriginMpc:[0,0,0],distanceMpc:distance,directionRightDownForward:direction,depth};
}

function pick(event) {
  if(!renderer||state.inspection||fly)return null;
  const bounds=renderer.domElement.getBoundingClientRect();let best=1,chosen=null;
  const models=new Map((state.overviewLod||[]).map(e=>[e.pgc,e]));
  for(const g of state.visible){const p=projected(mappedPosition(g));if(state.mode==='sky'?!p.inView:!models.has(g.pgc))continue;const distance=Math.hypot(event.clientX-bounds.left-p.x,event.clientY-bounds.top-p.y),radius=state.mode==='map'?Math.max(8,(models.get(g.pgc)?.diameter||0)*.7):9,score=distance/radius;if(score<best){best=score;chosen=g;}}
  if(state.mode==='map'&&state.milkyWayModel?.visible){const p=projected(MW_CENTRE),score=Math.hypot(event.clientX-bounds.left-p.x,event.clientY-bounds.top-p.y)/Math.max(8,(state.milkyWayModel.diameterPixels||0)*.7);if(p.inView&&score<best)chosen={milkyWay:true};}
  return chosen;
}

if (renderer) {
  renderer.domElement.addEventListener('wheel',event=>{
    if(state.mode!=='map'||fly)return;
    event.preventDefault();event.stopImmediatePropagation();flushControls();
    const delta=THREE.MathUtils.clamp(event.deltaY,-200,200),ratio=Math.exp(delta*(delta>0?.001:.002));
    if(state.inspection&&camera.isOrthographicCamera){
      camera.zoom=THREE.MathUtils.clamp(camera.zoom/ratio,.05,100);camera.updateProjectionMatrix();
      if(delta>0&&cameraPose(camera,controls.target).span>inspectionEntrySpan*1.6){if(state.selectedPlanet?.moons?.length&&!state.selectedMoon&&!state.moonSystemActive)focusMoonSystem();else leaveInspection();}
    }else{
      const distance=camera.position.distanceTo(controls.target),desired=THREE.MathUtils.clamp(distance*ratio,.00005,400);
      camera.position.sub(controls.target).multiplyScalar(desired/distance).add(controls.target);controls.update();
    }
    sortDirty=true;
  },{passive:false,capture:true});
  renderer.domElement.addEventListener('pointerdown', e => { startPointer = fly?null:{ x: e.clientX, y: e.clientY }; });
  renderer.domElement.addEventListener('pointerup', e => {
    if(startPointer&&Math.hypot(e.clientX-startPointer.x,e.clientY-startPointer.y)<5&&!fly){
      const bounds=renderer.domElement.getBoundingClientRect(),sun=state.sunMarker,hitSun=sun?.visible&&Math.hypot(e.clientX-bounds.left-sun.markerX,e.clientY-bounds.top-sun.markerY)<10;
      const planet=state.selectedStar?selectedSystem.pick(e,bounds):null;
      if(planet!==null){if(planet.moonIndex!==null)focusMoon(planet.moonIndex);else focusPlanet(planet.index);}
      else if(state.selectedStar?.source_id==='Sun'&&selectedSolarDetails.pick(e,bounds)!==null){focusCraft(selectedSolarDetails.pick(e,bounds));}
      else if(hitSun){if(state.selectedStar)leaveInspection();else if(state.nearbyActive)focusSolarSystem();else focusSun();}
      else if(state.selectedStar?.source_id==='Sun'&&state.starMarker?.visible&&Math.hypot(e.clientX-bounds.left-state.starMarker.x,e.clientY-bounds.top-state.starMarker.y)<10){focusPhotosphere();}
      else if(state.nearbyActive){const index=pickStar(e);if(index!==null){if(state.starIndex===index&&state.selectedStar&&systemRadius(state.selectedStar)&&!bodyParent)focusPhotosphere();else if(state.starIndex!==index||!state.selectedStar)focusStar(index);}}
      else{const g=pick(e);if(g?.milkyWay)focusMilkyWay();else if(g)selectGalaxy(g);}
    }startPointer=null;
  });
  renderer.domElement.addEventListener('pointermove', e => {
    if(state.nearbyActive){const index=!e.buttons?pickStar(e):null;state.hoveredStar=index===null?null:{source_id:nearbyData.stars[index].source_id,name:starName(nearbyData.stars[index]),distance_pc:nearbyData.stars[index].distance_pc};$('hover').hidden=index===null;if(index!==null){const star=nearbyData.stars[index],bounds=renderer.domElement.getBoundingClientRect();$('hover').textContent=`${starName(star)} · ${fmt(star.distance_pc,3)} pc`;$('hover').style.left=Math.min(e.clientX-bounds.left+15,host.clientWidth-260)+'px';$('hover').style.top=(e.clientY-bounds.top+16)+'px';}return;}
    const g = pick(e);
    $('hover').hidden = !g || Boolean(e.buttons);
    if (g) {
      const bounds = renderer.domElement.getBoundingClientRect();
      $('hover').textContent = g.milkyWay?'Milky Way · inspect 3D model':`${g.display_name} · ${fmt(g.distance_mpc)} Mpc`;
      $('hover').style.left = `${Math.min(e.clientX - bounds.left + 15, host.clientWidth - 210)}px`;
      $('hover').style.top = `${e.clientY - bounds.top + 16}px`;
    }
  });
  renderer.domElement.addEventListener('pointerleave', () => { $('hover').hidden = true; startPointer = null; });
  renderer.domElement.addEventListener('wheel', e => {
    if (state.mode === 'sky') { e.preventDefault(); camera.fov = THREE.MathUtils.clamp(camera.fov * Math.exp(e.deltaY * 0.001), 0.1, 120); camera.updateProjectionMatrix(); }
  }, { passive: false });
}
for (const id of ['search', 'type', 'bar', 'distance']) $(id).addEventListener('input', filterCollection);
function clearFilters(){ $('search').value = ''; $('type').value = ''; $('bar').value=''; $('distance').value = 80; filterCollection(); }
$('clear-filters').onclick = clearFilters;
$('observation-select').onchange=showObservation;

$('all-galaxies').onclick=()=>{leaveInspection(true,false);clearFilters();if(state.mode!=='map')setMode('map');resetView();};
$('local-group').onclick=()=>{leaveInspection(true,false);clearFilters();$('distance').value=1.5;filterCollection();setMode('map');if(controls){
  flushControls();const radius=Math.max(.2,...state.visible.map(g=>mappedPosition(g).distanceTo(MW_CENTRE))),angle=Math.atan(Math.tan(THREE.MathUtils.degToRad(camera.fov/2))*Math.min(1,camera.aspect)),distance=radius*1.15/Math.sin(angle);
  controls.target.copy(MW_CENTRE);camera.position.copy(MW_CENTRE).addScaledVector(new THREE.Vector3(.9,.7,1.1).normalize(),distance);controls.update();
}};
$('milky-way').onclick=()=>{leaveInspection(true,false);clearFilters();$('distance').value=.15;filterCollection();setMode('map');if(controls){flushControls();controls.target.copy(MW_CENTRE);camera.position.copy(MW_CENTRE).addScaledVector(new THREE.Vector3(-.72,.123,.59).normalize(),.20);controls.update();}};
for(const button of document.querySelectorAll('[data-neighbour]'))button.onclick=()=>{clearFilters();const g=state.galaxies.find(g=>g.pgc===Number(button.dataset.neighbour));if(g){if(state.mode!=='map')setMode('map');selectGalaxy(g);}};
for (const [id, mode] of [['map-tab', 'map'], ['sky-tab', 'sky'], ['gallery-tab', 'gallery']]) $(id).onclick = () => setMode(mode);
$('reset').onclick = resetView;
$('milky-way-focus').onclick=focusMilkyWay;
$('system-view').onclick=()=>bodyParent?leaveInspection():focusStar(state.starIndex);$('star-photosphere').onclick=focusPhotosphere;$('orbit-play').onclick=()=>{systemPlaying=!systemPlaying;};$('orbit-reset').onclick=()=>{systemDays=state.selectedStar?.source_id==='Sun'?(state.solarData?.epoch_days||0):0;systemPlaying=false;};
$('star-search').oninput=renderStarList;$('star-back').onclick=()=>leaveInspection();
$('solar-inner').onclick=focusInnerPlanets;$('solar-outer').onclick=()=>fitSolarExtent(65);$('solar-probes').onclick=()=>fitSolarExtent(250);$('solar-focus').onclick=()=>focusSolarSystem();$('sun-focus').onclick=()=>focusSun();$('nearby-back').onclick=()=>leaveInspection();
$('focus').onclick = ()=>focusGalaxy(false);
$('observed-angle').onclick=()=>focusGalaxy(true);
$('model-angle').onclick=()=>focusGalaxy(false);
$('back').onclick=()=>leaveInspection();
$('locate').onclick = () => {const wasInspection=state.inspection;leaveInspection();if(state.mode!=='map')setMode('map');else if(!wasInspection)resetView();};
$('about-open').onclick = () => $('about').showModal();
$('about-close').onclick = () => $('about').close();
$('about').addEventListener('click', event => { if (event.target === $('about')) { const r = $('about').getBoundingClientRect(); if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) $('about').close(); } });
new ResizeObserver(resize).observe(host);
document.addEventListener('keydown', e => {if(e.key==='Escape'&&state.inspection){leaveInspection();} if (e.key.toLowerCase() === 'r' && !['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement.tagName)) resetView(); });

try {
  const response = await fetch('/api/atlas');
  if (!response.ok) throw new Error('The local database could not be opened. Build it with atlas.py build.');
  const payload = await response.json();
  state.metadata = payload.metadata;
  state.galaxies = payload.galaxies;
  if (!state.galaxies.length) throw new Error('The galaxy collection is empty.');
  if (renderer) createObjects();
  state.ready = true;
  if(renderer)loadModels();
  filterCollection();
  const initial = state.galaxies.find(g => g.pgc === 2557) || state.galaxies[0];
  selectGalaxy(initial,false);
  $('catalogue-status').textContent = `${state.galaxies.length} galaxies · HECATE v1.1`;
  if (renderer) { resize(); resetView(); requestAnimationFrame(animate); }
  else { setMode('gallery'); $('fallback-gallery').onclick = () => { $('error').hidden = true; setMode('gallery'); }; }
} catch (error) {
  $('error').hidden = false;
  $('error').textContent = error.message;
  console.error(error);
}

async function waitForFlight(){while(fly)await new Promise(resolve=>requestAnimationFrame(resolve));}
async function showFictionSubset(filter){
  state.fictionSubsetTransitioning=true;
  try{await fictionHighlights.apply(filter);await waitForFlight();
    if(!state.nearbyActive||state.selectedStar){leaveInspection(true,false);if(state.mode!=='map')setMode('map');await focusSun();await waitForFlight();}
    fitFictionStars(fictionHighlights.records);await waitForFlight();
  }finally{state.fictionSubsetTransitioning=false;}
}
function fitFictionStars(records){
  if(!controls||fly||!state.nearbyActive)return;const points=records.filter(r=>r.position_pc).map(r=>mapped(r.position_pc.map(v=>v/1e6)));if(!points.length)return;
  const box=new THREE.Box3().setFromPoints(points),target=box.getCenter(new THREE.Vector3());const radius=Math.max(1e-6,...points.map(p=>p.distanceTo(target)))*1.3;const aspect=host.clientWidth/host.clientHeight,e=radius/Math.min(1,aspect);const destination=new THREE.OrthographicCamera(-e*aspect,e*aspect,e,-e,1e-9,.1);destination.userData.extent=radius;destination.quaternion.copy(camera.quaternion);destination.up.copy(camera.up);destination.position.copy(target).add(new THREE.Vector3(0,0,radius*6).applyQuaternion(camera.quaternion));destination.lookAt(target);inspectionEntrySpan=cameraPose(destination,target).span;beginFlight({camera:destination,target},false);
}
window.applyFictionSubset=showFictionSubset;
