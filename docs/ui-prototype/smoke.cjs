/* Dependency-free checks for view generation and fixture logic; not a browser test. */
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const path=require("node:path");
const root=__dirname;
const src=fs.readFileSync(path.join(root,"app.js"),"utf8");
const ctx=vm.createContext({
 document:{querySelector:()=>({addEventListener(){}}),addEventListener(){}},
 location:{hash:"#explore"},
 matchMedia:()=>({matches:false}),
 addEventListener(){},
 console,
});
vm.runInContext(src.replace(/\nrender\(\);\s*$/,"\n"),ctx);
const evalIn=code=>vm.runInContext(code,ctx);
for(const [mode, fn] of Object.entries({explore:"explore",learn:"learn",science:"science",missions:"missionAtlas",rover:"rover",experiments:"experiments",exhibit:"expo",presenter:"presenter",audience:"audience"})){
 const out=evalIn('S.mode="'+mode+'";'+fn+'()');
 assert.match(out,/id="main"/,mode);
 assert(!out.includes("undefined"),mode);
}
for(let i=0;i<5;i++){assert.match(evalIn("S.scene="+i+";explore()"),/Illustrative/);}
for(let i=0;i<8;i++){assert.match(evalIn("S.lesson="+i+";S.step=1;learn()"),/Investigate/);}
for(let i=0;i<6;i++){assert.match(evalIn("S.expo="+i+";expo()"),/Show learning takeaway/);}
for(let i=0;i<7;i++){assert.match(evalIn("S.cue="+i+";presenter()"),/Private presenter notes/);}
assert.equal(evalIn("sampleStars().length"),360);
assert.equal(evalIn("JSON.stringify(sampleStars())===JSON.stringify(sampleStars())"),true);
assert.equal(evalIn("S.filter='Rover';missionAtlas().includes('4</strong>')"),true);
assert.equal(evalIn("Math.pow(2,1.5).toFixed(2)"),"2.83");
for(const name of ["galaxy","mars","rover","earth","deep","sky"])assert(fs.statSync(path.join(root,"assets",name+".jpg")).size>1000);
console.log("PASS: nine view templates; five atlas scales; eight lesson detail templates; six exhibit experiences; seven presenter cues; deterministic fixtures; mission filter; asset files.");
