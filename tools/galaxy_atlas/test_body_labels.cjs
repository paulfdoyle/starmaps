const fs=require('fs'),assert=require('node:assert/strict');
(async()=>{const source=fs.readFileSync(__dirname+'/web/body-labels.js','utf8'),{placeBodyLabel,overlaps,contains}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
for(const [x,y]of[[400,300],[10,10],[790,610]]){const occupied=[[x-8,y-8,16,16]];for(let i=0;i<9;i++){const r=placeBodyLabel(x,y,5,65+i,24,[0,0,800,620],occupied);assert.ok(r);assert.ok(r[0]>=0&&r[1]>=0&&r[0]+r[2]<=800&&r[1]+r[3]<=620);assert.ok(occupied.every(b=>!overlaps(r,b)));assert.ok(contains(r,r[0]+r[2]/2,r[1]+r[3]/2));occupied.push(r);}}
console.log('PASS: clustered and edge labels remain separate and clickable');})();
