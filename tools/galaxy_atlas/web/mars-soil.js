// Assumed soil presets, never a classification inferred from the source photograph.
export const soils={firm:{label:'Firm ground',grip:.8,resistance:.015,base:.01,softness:.12},mixed:{label:'Mixed regolith',grip:.55,resistance:.045,base:.055,softness:.55},sand:{label:'Loose sand',grip:.36,resistance:.075,base:.16,softness:1}};
export function traction(soil,gradient,heading,throttle){
 const s=soils[soil]||soils.mixed,[e,n]=gradient,grade=Math.hypot(e,n),slope=Math.atan(grade);
 if(Math.abs(throttle)<1e-10)return{slip:0,slope,drift:[0,0]};
 const along=(e*Math.sin(heading)+n*Math.cos(heading))*Math.sign(throttle),cross=Math.abs(e*Math.cos(heading)-n*Math.sin(heading)),demand=Math.max(0,along)+s.resistance+cross*.25;
 const slip=s.base+(1-s.base)*Math.min(1,(demand/s.grip)**3),slide=Math.min(.7,Math.max(0,(grade-s.grip)*1.5));
 return{slip,slope,drift:grade>1e-9?[-e/grade*slide,-n/grade*slide]:[0,0]};
}
export const MAX_TRACKS=8192,MAX_DUST=192;
const tread=Math.PI*2*.2625/48;
export class SurfaceEffects{
 constructor(){this.clear();}
 clear(){this.tracks=[];this.dust=[];this.previous=null;this.phase=Array(6).fill(0);this.markPhase=Array(6).fill(0);this.dustDistance=Array(6).fill(0);this.serial=0;}
 update(height,c,travel,soil,slip,dt,enabled=true){
  for(const d of this.dust)d.age+=Math.min(.1,Math.max(0,dt));this.dust=this.dust.filter(d=>d.age<d.life);
  if(!c){this.previous=null;return;}
  const old=this.previous,advance=!enabled||!old||c.centres.some((p,i)=>Math.hypot(p[0]-old.centres[i][0],p[1]-old.centres[i][1])>=.025),soft=(soils[soil]||soils.mixed).softness;
  if(old)for(let i=0;i<6;i++){
   const a=old.centres[i],b=c.centres[i],distance=Math.hypot(b[0]-a[0],b[1]-a[1]),spun=Math.abs(travel[i]-this.phase[i]);if(distance>.6)continue;
   if(enabled&&advance&&distance>.002){const steps=Math.ceil(distance/.04);for(let j=0;j<steps;j++)for(let strip=0;strip<4;strip++){
    const u0=strip/4,u1=(strip+1)/4,points=[],uv=[];let valid=true;
    for(const[along,across]of[[j/steps,u0],[j/steps,u1],[(j+1)/steps,u1],[(j+1)/steps,u0]]){
     const axle=[0,1].map(k=>(old.axes[0][k]*Math.cos(old.steering?.[i]??0)+old.axes[2][k]*Math.sin(old.steering?.[i]??0))*(1-along)+(c.axes[0][k]*Math.cos(c.steering?.[i]??0)+c.axes[2][k]*Math.sin(c.steering?.[i]??0))*along),e=a[0]+(b[0]-a[0])*along+(across-.5)*.30*axle[0],n=a[1]+(b[1]-a[1])*along+(across-.5)*.30*axle[1],z=height(e,n),support=old.contact[i][2]*(1-along)+c.contact[i][2]*along;
     if(z===null||z===undefined||Math.abs(z-support)>=.075)valid=false;
     points.push([e,n,(z??0)+.003]);uv.push([across,(this.markPhase[i]+(travel[i]-this.markPhase[i])*along)/tread]);
    }
    if(valid)this.tracks.push({points,uv,opacity:Math.min(.4,.1+.18*soft+.12*slip)});
   }}
   if(enabled){this.dustDistance[i]+=spun*soft*(.25+slip*1.5);if(this.dustDistance[i]>.09&&spun>1e-7){this.dustDistance[i]%=.09;const seed=Math.min(1,Math.max(0,Math.sin(++this.serial*2.39996323)*.5+.5));this.dust.push({at:[c.contact[i][0],c.contact[i][1],c.contact[i][2]+.025],age:0,life:1.2+seed*.8,seed,strength:(.055+.065*slip)*soft});}}
  }
  if(this.tracks.length>MAX_TRACKS)this.tracks.splice(0,this.tracks.length-MAX_TRACKS);if(this.dust.length>MAX_DUST)this.dust.splice(0,this.dust.length-MAX_DUST);
  if(advance){this.previous=c;this.markPhase=travel.slice();}this.phase=travel.slice();
 }
 vertices(eye,tracks=true,dust=true){
  const out=[],vertex=(p,n,uv,c)=>out.push(...p,...n,...uv,...c);
  if(tracks)for(const t of this.tracks)for(const i of[0,1,2,0,2,3])vertex(t.points[i],[0,0,1],t.uv[i],[.12,.085,.055,t.opacity]);
  if(dust){const dist=p=>p.reduce((v,x,i)=>v+(x-eye[i])**2,0);for(const d of this.dust.slice().sort((a,b)=>dist(b.at)-dist(a.at))){const t=d.age/d.life,p=[d.at[0]+d.age*(.025+(d.seed-.5)*.06),d.at[1]+d.age*.018,d.at[2]+.1*(1-Math.exp(-d.age*3))-.025*d.age];for(const uv of[[-1,-1],[1,-1],[1,1],[-1,-1],[1,1],[-1,1]])vertex(p,[.045+d.age*.09,0,0],uv,[.46,.32,.21,-d.strength*(1-t)**2]);}}
  return out;
 }
}
