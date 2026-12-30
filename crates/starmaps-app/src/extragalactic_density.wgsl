struct Uniforms {
    right:vec4<f32>, down:vec4<f32>, forward:vec4<f32>,
    target_scale:vec4<f32>, viewport_mode:vec4<f32>, appearance:vec4<f32>,
};
@group(0) @binding(0) var<uniform> u:Uniforms;
@group(0) @binding(1) var<storage,read> points:array<vec4<f32>>;
// Header: total visible records, largest pixel count; then five method counts/pixel.
@group(0) @binding(2) var<storage,read_write> bins:array<atomic<u32>>;
fn grid()->vec2<u32>{return vec2<u32>(clamp(ceil(u.viewport_mode.xy),vec2(1.),vec2(2048.)));}
@compute @workgroup_size(256) fn accumulate(@builtin(global_invocation_id) id:vec3<u32>){
    if id.x>=arrayLength(&points){return;}
    let input=points[id.x];if input.w<0.{return;}
    var v=input.xyz;let sky=u.viewport_mode.z>0.5;if !sky {v-=u.target_scale.xyz;}
    let q=vec3(dot(u.right.xyz,v),dot(u.down.xyz,v),dot(u.forward.xyz,v));
    var factor:f32;
    if sky {
        if q.z<=0.01*length(v){return;}
        factor=max(u.viewport_mode.x,u.viewport_mode.y)/(2.*tan(u.viewport_mode.w*0.5))/max(q.z,1e-20);
    }else{
        let depth=3.*u.target_scale.w+q.z;if depth<=0.01*u.target_scale.w{return;}
        factor=min(u.viewport_mode.x,u.viewport_mode.y)*1.32/max(depth,1e-20);
    }
    let uv=q.xy*factor/u.viewport_mode.xy+vec2(0.5);
    if any(uv<vec2(0.))||any(uv>=vec2(1.)){return;}
    let dimensions=grid();let pixel=vec2<u32>(floor(uv*vec2<f32>(dimensions)));
    // Integrated-map cells carry an exact integer weight and method in w.
    // Legacy per-record inputs retain their original unweighted interpretation.
    let weighted=u.appearance.w>0.5;
    let method=select(u32(clamp(input.w,0.,4.)),u32(input.w)%8u,weighted);
    let weight=select(1u,u32(input.w)/8u,weighted);
    let index=2u+(pixel.y*dimensions.x+pixel.x)*5u+method;
    atomicAdd(&bins[index],weight);
}
var<workgroup> sums:array<u32,256>;
var<workgroup> maxima:array<u32,256>;
@compute @workgroup_size(256) fn reduce(@builtin(global_invocation_id) id:vec3<u32>,@builtin(local_invocation_index) local:u32){
    let dims=grid();var count=0u;
    if id.x<dims.x*dims.y {for(var method=0u;method<5u;method++){count+=atomicLoad(&bins[2u+id.x*5u+method]);}}
    sums[local]=count;maxima[local]=count;workgroupBarrier();
    for(var stride=128u;stride>0u;stride/=2u){
        if local<stride{sums[local]+=sums[local+stride];maxima[local]=max(maxima[local],maxima[local+stride]);}
        workgroupBarrier();
    }
    if local==0u {atomicAdd(&bins[0],sums[0]);atomicMax(&bins[1],maxima[0]);}
}
