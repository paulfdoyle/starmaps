const ENCODE: bool = false;
@group(0) @binding(0) var viewport:texture_2d<f32>;
@group(0) @binding(1) var filtering:sampler;
struct Fullscreen{@builtin(position) clip:vec4<f32>,@location(0) uv:vec2<f32>}
@vertex fn vs_main(@builtin(vertex_index)i:u32)->Fullscreen{var p=array<vec2<f32>,3>(vec2<f32>(-1.,-1.),vec2<f32>(3.,-1.),vec2<f32>(-1.,3.));var o:Fullscreen;o.clip=vec4<f32>(p[i],0.,1.);o.uv=vec2<f32>((p[i].x+1.)*.5,(1.-p[i].y)*.5);return o;}
@fragment fn fs_main(v:Fullscreen)->@location(0)vec4<f32>{let c=textureSample(viewport,filtering,v.uv);if ENCODE {let gamma=select(c.rgb*12.92,1.055*pow(max(c.rgb,vec3<f32>(0.)),vec3<f32>(1./2.4))-.055,c.rgb>vec3<f32>(.0031308));return vec4<f32>(gamma,1.);}return c;}
