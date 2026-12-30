// One identity per real star; appearance tags remain separate from astrometry.
export function matches(r,f){
  return (f.mode!=='sites'||['landing_site','rover'].includes(r.kind))&&(f.mode!=='spacecraft'||r.kind!=='landing_site')&&
    (!f.group||f.group==='All'||f.group==='Solar system'||r.group===f.group)&&
    (!f.models||!!r.model_key)&&(!f.universe||r.universe_ids?.includes(f.universe))&&
    (!f.work||r.work_ids?.includes(f.work))&&(!f.works?.length||(f.every?f.works.every(w=>r.work_ids?.includes(w)):f.works.some(w=>r.work_ids?.includes(w))))&&
    (!f.query||[r.name,r.id,r.designator,...(r.aliases||[])].join(' ').toLowerCase().includes(f.query.toLowerCase()));
}
export function subset(records,f){return {format:'starmaps.star-subset.v1',star_ids:records.filter(r=>matches(r,f)).map(r=>r.id),universe:f.universe,work:f.work,combined_works:f.works,match_all:f.every};}
