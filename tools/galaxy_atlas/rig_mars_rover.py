#!/usr/bin/env python3
"""Assign rigid NASA visualization pieces to a documented, approximate mobility rig.
Preserve every source face/UV; split only vertices shared between rigid groups.
"""
from pathlib import Path
import hashlib,json,struct
import numpy as np
import trimesh
ROOT=Path(__file__).resolve().parents[2]/'datasets/mars_demo'

def build():
 source=trimesh.load(ROOT/'sources/perseverance-nasa.glb',force='scene',process=False)
 raw=(ROOT/'rover.mesh').read_bytes();nv,nf=struct.unpack_from('<II',raw,8);v=np.frombuffer(raw,'<f4',count=nv*12,offset=16).reshape(nv,12).copy();f=np.frombuffer(raw,'<u4',offset=16+nv*48).reshape(nf,3)
 # If already rigged, rebuild the pristine source bake before running this tool.
 assert np.all(v[:,11]<=1), 'Run build_mars_rover.py before rig_mars_rover.py'
 face_bone=[]
 for node in source.graph.nodes_geometry:
  transform,key=source.graph[node];m=source.geometry[key];p=trimesh.transform_points(m.vertices,transform);c=p[m.faces].mean(1);side=(c[:,0]>0).astype(int);bone=np.zeros(len(c),dtype=int)
  if node.startswith('Wheels_objs'):
   slot=np.argmin(abs(c[:,2,None]-np.array([1.095,-.09,-1.165])),axis=1);bone=1+side*3+slot
  elif node.startswith('suspension'):
   # Source meshes combine both sides. Mobility booms are grouped about the
   # chassis rocker and rear bogie pivots, small central differential stays put.
   moving=abs(c[:,0])>.72
   # Classify complete front/rear branches by their nearest physical link.
   # A cut by Z alone split the middle-wheel half of the bogie off its parent.
   yz=c[:,[1,2]]
   def distance(a,b):
    a=np.asarray(a);d=np.asarray(b)-a;t=np.clip(((yz-a)*d).sum(1)/np.dot(d,d),0,1)
    return np.linalg.norm(yz-a-t[:,None]*d,axis=1)
   rocker=np.minimum(distance([1.17,0],[.263458,1.094986]),distance([1.17,0],[.65,-.73]))
   bogie=np.minimum(distance([.65,-.73],[.263853,-.090003]),distance([.65,-.73],[.263458,-1.164980]))
   bone=np.where(moving,np.where(bogie<rocker,9+side,7+side),0)
  face_bone.append(bone)
 bones=np.concatenate(face_bone);assert len(bones)==len(f)
 # Unique vertex/part pairs avoid any triangle interpolation across bones.
 keys=f.astype('u8')*16+bones[:,None].astype('u8');unique,inverse=np.unique(keys,return_inverse=True);rigv=v[unique//16].copy();rigv[:,11]=(unique%16)+1;rigf=inverse.reshape(-1,3).astype('<u4')
 target=ROOT/'rover-rig.mesh';target.write_bytes(b'MARSMSH1'+struct.pack('<II',len(rigv),len(rigf))+rigv.tobytes()+rigf.tobytes())
 spec=json.loads((ROOT/'rover.json').read_text());spec.update(path=target.name,sha256=hashlib.sha256(target.read_bytes()).hexdigest(),vertices=len(rigv),triangles=len(rigf),rig=dict(parts=11,part_encoding='vertex colour alpha = rigid part ID + 1; restore material alpha 1 in shader',wheels=[dict(part=1+s*3+i,centre_m=[(-1 if s==0 else 1)*(1.062486 if i!=1 else 1.184485),.264,z],radius_m=.2625) for s in range(2) for i,z in enumerate([1.095,-.09,-1.165])],rocker_pivot_m=[1.0,1.17,0.],bogie_pivot_m=[1.0,.65,-.73],note='Approximate articulation pivots and rigid group assignment derived from visualization geometry; not NASA CAD or validated engineering geometry. All source triangles preserved.'))
 (ROOT/'rover-rig.json').write_text(json.dumps(spec,indent=2)+'\n');print(len(rigv),len(rigf),np.bincount(bones,minlength=11).tolist())
if __name__=='__main__':build()
