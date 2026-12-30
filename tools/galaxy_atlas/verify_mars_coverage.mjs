import fs from 'node:fs';
import zlib from 'node:zlib';
import {RouteTrack} from './web/mars-route-track.js';
import {StereoSurface} from './web/mars-mobility.js';
import {stereoRouteSites,sourceSections} from './web/mars-stereo-path.js';
const root=new URL('../../datasets/mars_demo/',import.meta.url),missions=JSON.parse(fs.readFileSync(new URL('journeys/journeys.json',root))).missions;
const all=[...JSON.parse(fs.readFileSync(new URL('stereo_corridor/index.json',root))).sites.map(s=>({...s,mission:'perseverance'})),...JSON.parse(fs.readFileSync(new URL('stereo_corridor/archive-index.json',root))).sites];
const baseline=new Set(['Sol0011_S003D0000_Z34','Sol0052_S003D2046','Sol0072_S003D2346','Sol0078_S003D2430_Z34','Sol0090_S004D0048_Z34','Sol0362_S011D0108','Sol0461_S026D0630','Sol0474_S026D0850','Sol0477_S026D1004','Sol0502_S026D1222','curiosity-sol0022-s3d260','curiosity-sol1100-s49d2902','spirit-sol0016-s3d27','spirit-sol0050-s10d0','spirit-sol1869-s137d0','opportunity-sol0001-s0d0','opportunity-sol0024-s4d0','opportunity-sol0045-s5d122','opportunity-sol4000-s194d835']);
const report={note:'Source envelopes are potential coverage, not a claim of measured ground. Prepared support is tested against actual triangles at one-metre recorded-route samples. Cache entries are evictable.',missions:[],prepared:[]};
for(const mission of missions.filter(m=>m.route_available)){
 const track=new RouteTrack(mission),sites=stereoRouteSites(all.filter(s=>s.mission===mission.id),track),sections=sourceSections(track),old=new Set(),potential=new Set(),observed=new Set(),displayed=new Set();let ready=0;
 for(const site of sites){
  const folder=new URL(site.id==='Sol0011_S003D0000_Z34'?'stereo/':'stereo_corridor/sites/'+site.id+'/',root);let measured=null,visual=null,m=null;
  if(fs.existsSync(new URL('manifest.json',folder))){
   m=JSON.parse(fs.readFileSync(new URL('manifest.json',folder)));const mesh=asset=>{let b=fs.readFileSync(new URL(asset.path,folder));if(asset.encoding==='gzip')b=zlib.gunzipSync(b);return new StereoSurface(b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength));};measured=mesh(m.mesh);visual=m.mesh.sha256===m.render_mesh.sha256?measured:mesh(m.render_mesh);ready++;report.prepared.push({mission:mission.id,id:site.id,measured_area_m2:m.provenance.collision_surface_m2,reconstructed_area_m2:m.provenance.reconstructed_display_area_m2??0});
  }
  const radius=m?.source_radius_m??site.source_radius_m;
  for(let d=Math.max(0,Math.floor(site.cursor_distance_m-radius*3));d<=Math.min(track.length,site.cursor_distance_m+radius*3);d++){
   track.seek(d);if(sections[track.index]!==site.section)continue;const p=track.pose(),e=p.east-site.origin[0],n=p.north-site.origin[1];if(Math.hypot(e,n)>radius)continue;
   const key=site.section+':'+d;potential.add(key);if(baseline.has(site.id)&&Math.hypot(e,n)<=site.source_radius_m)old.add(key);
   if(measured?.height(e,n)!==null&&measured)observed.add(key);if(visual?.height(e,n)!==null&&visual)displayed.add(key);
  }
 }
 report.missions.push({mission:mission.id,route_km:track.length/1000,baseline_stations:sites.filter(s=>baseline.has(s.id)).length,catalogued_stations:sites.length,prepared_stations:ready,baseline_source_envelope_m:old.size,expanded_source_envelope_m:potential.size,prepared_observed_route_samples_m:observed.size,prepared_display_route_samples_m:displayed.size});
}
const target=new URL('../../datasets/galaxy_atlas/verification/mars-expanded-coverage.json',import.meta.url);fs.writeFileSync(target,JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({missions:report.missions,prepared:report.prepared.length},null,2));
