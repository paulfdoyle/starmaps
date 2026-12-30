// Screen-space nameplates only. Physical body positions and sizes never move.
export const overlaps=(a,b,pad=3)=>a[0]<b[0]+b[2]+pad&&a[0]+a[2]+pad>b[0]&&a[1]<b[1]+b[3]+pad&&a[1]+a[3]+pad>b[1];
export const contains=(r,x,y)=>r&&x>=r[0]&&x<=r[0]+r[2]&&y>=r[1]&&y<=r[1]+r[3];
export function placeBodyLabel(x,y,marker,w,h,viewport,occupied){
  const [vx,vy,vw,vh]=viewport,left=vx+8,top=vy+8,right=vx+vw-8,bottom=vy+vh-8;
  if(w>right-left||h>bottom-top)return null;
  const preferRight=x>=(left+right)/2;
  for(let step=0;step<49;step++){
    const dy=step===0?0:Math.ceil(step/2)*(h+5)*(step%2?-1:1);
    for(const side of [preferRight,!preferRight]){
      const a=side?x+marker+10:x-marker-10-w;
      const r=[Math.max(left,Math.min(right-w,a)),Math.max(top,Math.min(bottom-h,y-h/2+dy)),w,h];
      if(occupied.every(b=>!overlaps(r,b)))return r;
    }
  }
  return null;
}
