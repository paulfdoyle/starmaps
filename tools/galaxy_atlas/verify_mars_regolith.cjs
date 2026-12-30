const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const moduleAt=async name=>import('data:text/javascript;base64,'+Buffer.from(fs.readFileSync(path.join(__dirname,'web',name),'utf8')+'\n//# sourceURL='+name).toString('base64'));
(async()=>{try{
 const{Regolith,SIDE,STEP,ORIGIN}=await moduleAt('mars-regolith.js'),{solveContact}=await moduleAt('mars-mobility.js');
 const r=new Regolith(),height=(e,n)=>r.sample(e,n),base=()=>0,position={east:0,north:0,heading:0};let c=solveContact(height,position),start=c.origin[2];
 for(let i=0;i<60;i++){const edit=r.compact(base,null,c,Array(6).fill(0),'sand',0,.1);const next=solveContact(height,position,0,Array(6).fill(0),c);assert.ok(next);c=next;}
 const settled=start-c.origin[2];assert.ok(settled>.008&&settled<.025,'Visible chassis must settle with its six tyres');
 for(const p of c.contact){assert.ok(Math.abs(height(p[0],p[1])-p[2])<1e-8);assert.ok(p[2]<-.005);}
 const travel=Array(6).fill(0);for(let i=0;i<60;i++){const old=c;position.north+=.025;for(let j=0;j<6;j++)travel[j]+=.03;c=solveContact(height,position,0,travel,c);assert.ok(c);const edit=r.compact(base,old,c,Array(6).fill(.03),'sand',.2,.1),next=solveContact(height,position,0,travel,c);if(next)c=next;else r.rollback(edit);}
 assert.ok(r.maxDepth>.025&&r.maxDepth<=.070001);
 const gpuSample=(e,n)=>{const x=(e-ORIGIN)/STEP,y=(n-ORIGIN)/STEP,a=Math.floor(x),b=Math.floor(y),u=x-a,v=y-b,at=(i,j)=>r.values[j*SIDE+i];return(at(a,b)*(1-u)+at(a+1,b)*u)*(1-v)+(at(a,b+1)*(1-u)+at(a+1,b+1)*u)*v;};
 for(const p of c.contact)assert.ok(Math.abs(gpuSample(p[0],p[1])-height(p[0],p[1]))<1e-10,'Vertex and contact samplers agree');
 const max=r.maxDepth;r.clear();assert.equal(r.sample(0,0),0);assert.equal(r.maxDepth,0);assert.equal(r.values.some(v=>v!==0),false);
 assert.equal(r.compact(base,null,c,Array(6).fill(.1),'firm',1,1).length,0);assert.equal(r.compact(()=>null,null,c,Array(6).fill(.1),'sand',1,1).length,0);
 const edit=r.compact(base,null,c,Array(6).fill(.1),'sand',.5,.1);assert.ok(edit.length);r.rollback(edit);assert.equal(r.values.some(v=>v!==0),false);
 const report={ok:true,stationary_chassis_sink_m:settled,driven_max_rut_depth_m:max,field_step_m:STEP,checks:['six tyres settle into the actual height field','forward contact maintained through existing ruts','CPU and GPU bilinear sampling agree','bounded depth','immutable firm ground','unknown ground excluded','rollback restores surface','reset restores base']};fs.writeFileSync(path.resolve(__dirname,'../../datasets/galaxy_atlas/native-verification/mars-regolith-report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
}catch(e){console.error(e.message);process.exitCode=1;}})();
