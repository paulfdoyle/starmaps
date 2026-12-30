struct Uniforms {
 eye:vec4<f32>, right:vec4<f32>, up:vec4<f32>, forward:vec4<f32>,
 rover_right:vec4<f32>, rover_up:vec4<f32>, rover_back:vec4<f32>, rover_at:vec4<f32>,
 light:vec4<f32>, params:vec4<f32>, bones:array<mat4x4<f32>,11>, contacts:array<vec4<f32>,6>,
}
@group(0) @binding(0) var<uniform> u:Uniforms;
@group(1) @binding(0) var albedo:texture_2d<f32>;
@group(1) @binding(1) var filtering:sampler;
@group(2) @binding(0) var shadow_depth:texture_depth_2d;
@group(2) @binding(1) var shadow_filter:sampler_comparison;
@group(3) @binding(0) var soil_offsets:texture_2d<f32>;
fn soil_height(p:vec2<f32>)->f32{if(u.params.w<.5){return 0.;}let q=(p+vec2<f32>(25.))/.05;if(any(q<vec2<f32>(0.))||any(q>vec2<f32>(1000.))){return 0.;}let a=min(vec2<i32>(floor(q)),vec2<i32>(999));let f=q-vec2<f32>(a);return mix(mix(textureLoad(soil_offsets,a,0).r,textureLoad(soil_offsets,a+vec2<i32>(1,0),0).r,f.x),mix(textureLoad(soil_offsets,a+vec2<i32>(0,1),0).r,textureLoad(soil_offsets,a+vec2<i32>(1,1),0).r,f.x),f.y);}
fn soil_normal(p:vec2<f32>,n:vec3<f32>)->vec3<f32>{let dx=(soil_height(p+vec2<f32>(.05,0.))-soil_height(p-vec2<f32>(.05,0.)))/.1;let dy=(soil_height(p+vec2<f32>(0.,.05))-soil_height(p-vec2<f32>(0.,.05)))/.1;return normalize(n-vec3<f32>(dx,dy,0.)*max(.05,n.z));}
// A moving orthographic light camera covers a 14 metre square at 6.8 mm/texel.
fn shadow_project(p:vec3<f32>)->vec4<f32>{let light=normalize(u.light.xyz);let forward=-light;let right=normalize(cross(forward,vec3<f32>(0.,0.,1.)));let up=cross(right,forward);let delta=p-(u.rover_at.xyz+vec3<f32>(0.,0.,.8));return vec4<f32>(dot(delta,right)/7.,dot(delta,up)/7.,(20.-dot(delta,light))/40.,1.);}
fn sun_visibility(world:vec3<f32>,normal:vec3<f32>)->f32{if(u.params.z<.5){return 1.;}let p=shadow_project(world);let uv=vec2<f32>(p.x*.5+.5,.5-p.y*.5);if(any(uv<vec2<f32>(0.))||any(uv>vec2<f32>(1.))||p.z<0.||p.z>1.){return 1.;}let bias=.00007+.00008*(1.-max(0.,dot(normalize(normal),normalize(u.light.xyz))));var sum=0.;for(var y=-1;y<=1;y++){for(var x=-1;x<=1;x++){sum+=textureSampleCompareLevel(shadow_depth,shadow_filter,uv+vec2<f32>(f32(x),f32(y))/2048.,p.z-bias);}}return sum/9.;}
struct Input{@location(0) p:vec3<f32>,@location(1) n:vec3<f32>,@location(2) uv:vec2<f32>,@location(3) colour:vec4<f32>}
struct Output{@builtin(position) clip:vec4<f32>,@location(0) uv:vec2<f32>,@location(1) normal:vec3<f32>,@location(2) world:vec3<f32>,@location(3) colour:vec4<f32>}
fn project(p:vec3<f32>)->vec4<f32>{let q=p-u.eye.xyz;let z=dot(q,u.forward.xyz);let near=.08;let far=1600.;return vec4<f32>(dot(q,u.right.xyz)/(u.eye.w*u.right.w),dot(q,u.up.xyz)/u.eye.w,far/(far-near)*(z-near),z);}
@vertex fn vs_ground(v:Input)->Output{var o:Output;var p=v.p;p.z+=soil_height(p.xy);o.clip=project(p);o.uv=v.uv;o.normal=v.n;o.world=p;o.colour=v.colour;return o;}
@vertex fn vs_effect(v:Input)->Output{var o:Output;var p=v.p;if(v.colour.a<0.){p+=(u.right.xyz*v.uv.x+u.up.xyz*v.uv.y)*v.n.x;}else{p.z+=soil_height(p.xy);}o.clip=project(p);o.uv=v.uv;o.normal=v.n;o.world=p;o.colour=v.colour;return o;}
@fragment fn fs_effect(v:Output)->@location(0)vec4<f32>{
 var a=v.colour.a;
 if(a<0.){a=-a*pow(max(0.,1.-dot(v.uv,v.uv)),2.);}
 else {let edge=smoothstep(0.,.09,v.uv.x)*smoothstep(0.,.09,1.-v.uv.x);let tread=1.-smoothstep(.15,.43,abs(fract(v.uv.y)-.5));a*=edge*(.24+.76*tread);}
 if(a<.001){discard;}
 return vec4<f32>(haze(v.colour.rgb,v.world),a);
}
@vertex fn vs_rover(v:Input)->Output{var o:Output;let matrix=mat3x3<f32>(u.rover_right.xyz,u.rover_up.xyz,u.rover_back.xyz);let bone=u.bones[min(10u,u32(max(0.,v.colour.a-1.)))];let p=(bone*vec4<f32>(v.p,1.)).xyz;let n=(bone*vec4<f32>(v.n,0.)).xyz;o.world=u.rover_at.xyz+matrix*p;o.clip=project(o.world);o.normal=matrix*n;o.uv=v.uv;o.colour=vec4<f32>(v.colour.rgb,1.);return o;}
@vertex fn vs_shadow_rover(v:Input)->@builtin(position)vec4<f32>{let frame=mat3x3<f32>(u.rover_right.xyz,u.rover_up.xyz,u.rover_back.xyz);let bone=u.bones[min(10u,u32(max(0.,v.colour.a-1.)))];return shadow_project(u.rover_at.xyz+frame*(bone*vec4<f32>(v.p,1.)).xyz);}
fn haze(colour:vec3<f32>,world:vec3<f32>)->vec3<f32>{let distance=length(world-u.eye.xyz);let fog=1.-exp(-distance*.00075);return mix(colour,vec3<f32>(.45,.31,.22),fog);}
@fragment fn fs_ground(v:Output)->@location(0) vec4<f32>{
 var c=textureSample(albedo,filtering,v.uv).rgb;
 let light=normalize(u.light.xyz);let base_n=normalize(v.normal);let rut_n=soil_normal(v.world.xy,base_n);
 let relief_light=clamp((.35+.65*max(0.,dot(rut_n,light)))/(.35+.65*max(0.,dot(base_n,light))),.5,1.35);
 c*=relief_light*(1.-.10*clamp(-soil_height(v.world.xy)/.07,0.,1.));
 // The photograph supplies terrain lighting. Add the actual rover silhouette;
 // terrain does not cast again, avoiding doubled baked-in rock shadows.
 let visibility=sun_visibility(v.world,v.normal);c*=.22+.78*visibility;
 if(u.params.y>.5&&u.params.z>.5){for(var i=0u;i<6u;i++){let q=v.world.xy-u.contacts[i].xy;let dz=abs(v.world.z-u.contacts[i].z);c*=1.-.20*exp(-dot(q,q)/.0036)*exp(-dz*35.);}}

 return vec4<f32>(haze(c,v.world),1.);
}
@fragment fn fs_rover(v:Output,@builtin(front_facing) front:bool)->@location(0)vec4<f32>{
 let tex=textureSample(albedo,filtering,v.uv)*v.colour;if(tex.a<.2){discard;}
 let n=normalize(v.normal)*select(-1.,1.,front);let l=normalize(u.light.xyz);let view=normalize(u.eye.xyz-v.world);let half_vector=normalize(l+view);
 let diffuse=max(0.,dot(n,l));let spec=pow(max(0.,dot(n,half_vector)),40.)*.22;
 let visibility=sun_visibility(v.world,n);
 let c=tex.rgb*(vec3<f32>(.22,.20,.18)+vec3<f32>(.85*diffuse*visibility))+vec3<f32>(spec*visibility);
 return vec4<f32>(haze(c,v.world),1.);
}
struct Fullscreen{@builtin(position) clip:vec4<f32>,@location(0) uv:vec2<f32>}
@vertex fn vs_sky(@builtin(vertex_index)i:u32)->Fullscreen{var p=array<vec2<f32>,3>(vec2<f32>(-1.,-1.),vec2<f32>(3.,-1.),vec2<f32>(-1.,3.));var o:Fullscreen;o.clip=vec4<f32>(p[i],.999999,1.);o.uv=vec2<f32>((p[i].x+1.)*.5,(1.-p[i].y)*.5);return o;}
@fragment fn fs_sky(v:Fullscreen)->@location(0)vec4<f32>{
 if(u.params.x>.5){let xy=vec2<f32>(v.uv.x*2.-1.,1.-v.uv.y*2.);let ray=normalize(u.forward.xyz+u.right.xyz*xy.x*u.eye.w*u.right.w+u.up.xyz*xy.y*u.eye.w);let az=atan2(ray.x,ray.y);let uv=vec2<f32>(fract(az/6.283185307+1.),.5-asin(ray.z)/3.141592654);let photo=textureSample(albedo,filtering,uv).rgb;return vec4<f32>(mix(vec3<f32>(.025,.027,.028),photo,smoothstep(-.45,-.25,ray.z)),1.);}
 return vec4<f32>(mix(vec3<f32>(.40,.26,.18),vec3<f32>(.68,.48,.33),clamp(v.uv.y,0.,1.)),1.);
}
