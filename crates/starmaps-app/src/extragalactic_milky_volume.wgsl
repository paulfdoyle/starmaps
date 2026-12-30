struct Uniforms {
    eye:vec4<f32>, right:vec4<f32>, down:vec4<f32>, forward:vec4<f32>,
    viewport:vec4<f32>, bounds:vec4<f32>, slice:vec4<f32>, options:vec4<f32>,
};
@group(0) @binding(0) var<uniform> u:Uniforms;
@group(0) @binding(1) var light:texture_3d<f32>;
@group(0) @binding(2) var linear_sampler:sampler;
struct Output {@builtin(position) position:vec4<f32>,@location(0) pixel:vec2<f32>};
@vertex fn vs_main(@builtin(vertex_index) i:u32)->Output {
    let corners=array<vec2<f32>,6>(vec2(0.,0.),vec2(1.,0.),vec2(1.,1.),vec2(0.,0.),vec2(1.,1.),vec2(0.,1.));
    let ndc=mix(u.bounds.xy,u.bounds.zw,corners[i]);
    var out:Output;out.position=vec4(ndc,0.5,1.);
    out.pixel=vec2(ndc.x*u.viewport.x*0.5,-ndc.y*u.viewport.y*0.5);
    return out;
}
@fragment fn fs_main(input:Output)->@location(0) vec4<f32> {
    let half_box=vec3(1.05,1.05,0.25);
    let screen=input.pixel/(min(u.viewport.x,u.viewport.y)*1.32);
    let ray=normalize(u.forward.xyz+u.right.xyz*screen.x+u.down.xyz*screen.y);
    let inv=vec3(1.)/select(ray,vec3(1e-7),abs(ray)<vec3(1e-7));
    let t0=(-half_box-u.eye.xyz)*inv;let t1=(half_box-u.eye.xyz)*inv;
    let lo=min(t0,t1);let hi=max(t0,t1);
    let start=max(max(lo.x,max(lo.y,lo.z)),0.);
    let end=min(hi.x,min(hi.y,hi.z));
    if end<=start {discard;}
    let step=(end-start)/112.;var rgb=vec3(0.);var opacity=0.;
    for(var i=0u;i<112u;i++) {
        let p=u.eye.xyz+ray*(start+(f32(i)+0.5)*step);
        if abs(dot(p,u.slice.xyz)+u.slice.w)>u.options.x {continue;}
        let voxel=textureSampleLevel(light,linear_sampler,(p/half_box+vec3(1.))*0.5,0.);
        let a=1.-exp(-voxel.a*step*32.);
        rgb+=(1.-opacity)*voxel.rgb*a;opacity+=(1.-opacity)*a;
        if opacity>0.995 {break;}
    }
    // Emissive model light with a bounded shoulder; not photometric calibration.
    return vec4(rgb,opacity)*u.viewport.z;
}
