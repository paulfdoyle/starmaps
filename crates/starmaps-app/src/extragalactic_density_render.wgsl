struct Uniforms {
    right:vec4<f32>, down:vec4<f32>, forward:vec4<f32>,
    target_scale:vec4<f32>, viewport_mode:vec4<f32>, appearance:vec4<f32>,
};
@group(0) @binding(0) var<uniform> u:Uniforms;
@group(0) @binding(1) var<storage,read> bins:array<u32>;
struct Output {@builtin(position) position:vec4<f32>,@location(0) uv:vec2<f32>};
@vertex fn vertex(@builtin(vertex_index) i:u32)->Output{
    let p=array<vec2<f32>,3>(vec2(-1.,-1.),vec2(3.,-1.),vec2(-1.,3.));
    var out:Output;out.position=vec4(p[i],0.5,1.);out.uv=vec2((p[i].x+1.)*0.5,(1.-p[i].y)*0.5);return out;
}
@fragment fn fragment(in:Output)->@location(0) vec4<f32>{
    let dims=vec2<u32>(clamp(ceil(u.viewport_mode.xy),vec2(1.),vec2(2048.)));
    let pixel=min(vec2<u32>(floor(clamp(in.uv,vec2(0.),vec2(1.))*vec2<f32>(dims))),dims-vec2(1u));
    let start=2u+(pixel.y*dims.x+pixel.x)*5u;
    let colours=array<vec3<f32>,5>(vec3(0.52,0.60,0.68),vec3(0.30,0.58,0.95),vec3(0.25,0.76,0.60),vec3(0.95,0.46,0.20),vec3(0.68,0.57,0.79));
    var total=0u;var rgb=vec3(0.);
    for(var method=0u;method<5u;method++){let count=bins[start+method];total+=count;rgb+=colours[method]*f32(count);}
    if total==0u {return vec4(0.);}
    let strength=sqrt(log(1.+f32(total))/log(1.+f32(max(bins[1],1u))));
    let alpha=strength*u.appearance.y;
    return vec4(rgb/f32(total)*alpha,alpha);
}
