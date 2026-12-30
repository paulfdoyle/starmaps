// Test-only comparison display: brighter colour, full opacity and 3px markers.
// Neighbourhood maximum expands visibility without inventing denser peaks.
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
    let pixel=vec2<i32>(min(vec2<u32>(floor(clamp(in.uv,vec2(0.),vec2(1.))*vec2<f32>(dims))),dims-vec2(1u)));
    var total=0u;
    for(var dy=-1;dy<=1;dy++) {for(var dx=-1;dx<=1;dx++) {
        let q=pixel+vec2(dx,dy);
        if any(q<vec2(0))||any(q>=vec2<i32>(dims)){continue;}
        let start=2u+(u32(q.y)*dims.x+u32(q.x))*5u;
        var count=0u;for(var method=0u;method<5u;method++){count+=bins[start+method];}
        total=max(total,count);
    }}
    if total==0u{return vec4(0.);}
    let strength=min(1.,sqrt(log(1.+f32(total))/log(1.+f32(max(bins[1],1u)))));
    return vec4(vec3(0.90,0.95,1.)*strength,strength);
}
