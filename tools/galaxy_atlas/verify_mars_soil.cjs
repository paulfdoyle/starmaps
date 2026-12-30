const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
(async()=>{try{
 const source=fs.readFileSync(path.join(__dirname,'web/mars-soil.js'),'utf8')+'\n//# sourceURL=mars-soil-verification.js';
 const{traction,SurfaceEffects,MAX_TRACKS,MAX_DUST}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
 const gradient=[0,Math.tan(23*Math.PI/180)],sand=traction('sand',gradient,0,1),firm=traction('firm',gradient,0,1);
 assert.ok(sand.slip>.95&&sand.drift[1]<0&&firm.slip<.3);
 assert.ok(traction('sand',gradient,0,-1).slip<.2);
 assert.deepEqual(traction('sand',gradient,0,0).drift,[0,0]);
 const centres=[[-1.062486,1.094986],[-1.184485,-.090003],[-1.062486,-1.164980],[1.062486,1.094986],[1.184485,-.090003],[1.062486,-1.164980]],pose=d=>({centres:centres.map(p=>[p[0],p[1]+d,.2625]),contact:centres.map(p=>[p[0],p[1]+d,0]),axes:[[-1,0,0],[0,0,1],[0,1,0]]});
 const fx=new SurfaceEffects();for(let i=0;i<1000;i++){const d=i*.001;fx.update(()=>0,pose(d),Array(6).fill(d),'sand',.3,1/60);}
 assert.ok(fx.tracks.length>100&&fx.dust.length>0,'Even 1× driving must accumulate visible marks');
 const count=fx.tracks.length;assert.ok(fx.vertices([0,0,3],true,false).filter((_,i)=>i%12===2).every(z=>Math.abs(z-.003)<1e-8));
 for(let i=0;i<30;i++)fx.update(()=>0,pose(.999),Array(6).fill(.999),'sand',0,.1);
 assert.equal(fx.tracks.length,count);assert.equal(fx.dust.length,0,'Dust must settle after stopping');
 fx.clear();for(let i=0;i<4;i++){const d=i*.05;fx.update(()=>null,pose(d),Array(6).fill(d),'sand',.9,.1);}assert.equal(fx.tracks.length,0,'Unknown ground cannot receive marks');
 for(let i=0;i<600;i++){const d=i*.04;fx.update(()=>0,pose(d),Array(6).fill(d),'sand',.9,.001);}assert.ok(fx.tracks.length<=MAX_TRACKS&&fx.dust.length<=MAX_DUST);
 const retained=fx.tracks.length;fx.update(()=>0,pose(200),Array(6).fill(200),'sand',.9,.1);assert.equal(fx.tracks.length,retained,'Reset cannot paint a connecting trail');
 const report={ok:true,climb_degrees:23,loose_sand_slip:sand.slip,firm_ground_slip:firm.slip,downhill_drift:sand.drift,slow_speed_track_strips:count,budgets:{tracks:MAX_TRACKS,dust:MAX_DUST},checks:['directional traction and reverse recovery','paused brakes','tracks at slow speed','tracks conform to surface','dust settles at rest','unknown-ground gaps','teleport suppression','bounded buffers']};
 fs.writeFileSync(path.resolve(__dirname,'../../datasets/galaxy_atlas/native-verification/mars-soil-report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
}catch(e){console.error(e.message);process.exitCode=1;}})();
