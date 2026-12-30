// Source ENU orientation is retained. The waypoint supplies an approximate
// translation only; no offset is searched to force the path onto good ground.
export function sourceSections(track){let section=0;return track.segments.map(s=>{if(s.gap_before_m>5)section++;return section;});}
export function stereoRouteSites(sites,track){
  const sections=sourceSections(track);
  return sites.map(s=>{const segment=track.segments[s.route.segment];return{...s,section:sections[s.route.segment],cursor_distance_m:segment.start+Math.min(segment.length,s.route.offset_m),origin:track.project(s.lon_lat)};});
}
export function stereoCandidate(sites,track,maxAhead=0){
  const section=sourceSectionsCached(track)[track.index],pose=track.pose();
  return sites.filter(s=>s.section===section&&Math.abs(track.distance-s.cursor_distance_m)<=s.source_radius_m*3+maxAhead&&(maxAhead>0||Math.hypot(pose.east-s.origin[0],pose.north-s.origin[1])<=s.source_radius_m)).sort((a,b)=>Math.abs(a.cursor_distance_m-track.distance)-Math.abs(b.cursor_distance_m-track.distance))[0]??null;
}
const sectionsCache=new WeakMap();
function sourceSectionsCached(track){if(!sectionsCache.has(track))sectionsCache.set(track,sourceSections(track));return sectionsCache.get(track);}
export function localRoutePose(site,pose){return{east:pose.east-site.origin[0],north:pose.north-site.origin[1],heading:pose.heading};}
export function maskClearance(mask,rows,cols,spacing=.1){
  const field=new Float32Array(mask.length),diagonal=Math.SQRT2;
  for(let y=0;y<rows;y++)for(let x=0;x<cols;x++){const i=y*cols+x;field[i]=!mask[i]?0:Math.min(x+1,y+1,cols-x,rows-y);}
  for(let y=0;y<rows;y++)for(let x=0;x<cols;x++){const i=y*cols+x;if(!field[i])continue;if(x)field[i]=Math.min(field[i],field[i-1]+1);if(y){field[i]=Math.min(field[i],field[i-cols]+1);if(x)field[i]=Math.min(field[i],field[i-cols-1]+diagonal);if(x+1<cols)field[i]=Math.min(field[i],field[i-cols+1]+diagonal);}}
  for(let y=rows-1;y>=0;y--)for(let x=cols-1;x>=0;x--){const i=y*cols+x;if(x+1<cols)field[i]=Math.min(field[i],field[i+1]+1);if(y+1<rows){field[i]=Math.min(field[i],field[i+cols]+1);if(x)field[i]=Math.min(field[i],field[i+cols-1]+diagonal);if(x+1<cols)field[i]=Math.min(field[i],field[i+cols+1]+diagonal);}field[i]=Math.max(0,field[i]);}
  for(let i=0;i<field.length;i++)field[i]*=spacing;
  return field;
}
export function coverageBlend(field,shape,contact){
  const[rows,cols]=shape;let clearance=Infinity;
  for(const p of contact){const x=Math.floor((p[0]+25)/50*cols),y=Math.floor((25-p[1])/50*rows);if(x<0||y<0||x>=cols||y>=rows)return 0;clearance=Math.min(clearance,field[y*cols+x]);}
  const t=Math.max(0,Math.min(1,(clearance-.15)/1.35));return t*t*(3-2*t);
}
