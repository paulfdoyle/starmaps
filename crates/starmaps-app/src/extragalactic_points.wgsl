struct Uniforms {
    right: vec4<f32>, down: vec4<f32>, forward: vec4<f32>,
    target_scale: vec4<f32>, viewport_mode: vec4<f32>, appearance: vec4<f32>,
};
@group(0) @binding(0) var<uniform> u: Uniforms;
struct Output {
    @builtin(position) position: vec4<f32>,
    @location(0) local: vec2<f32>,
    @location(1) @interpolate(flat) method: f32,
    @location(2) @interpolate(flat) context_opacity: f32,
};
@vertex fn vs_main(@location(0) input: vec4<f32>, @builtin(vertex_index) vertex: u32) -> Output {
    let corners=array<vec2<f32>,6>(vec2(-1.,-1.),vec2(1.,-1.),vec2(1.,1.),vec2(-1.,-1.),vec2(1.,1.),vec2(-1.,1.));
    var v=input.xyz;
    let sky=u.viewport_mode.z>0.5;
    if !sky { v-=u.target_scale.xyz; }
    let q=vec3(dot(u.right.xyz,v),dot(u.down.xyz,v),dot(u.forward.xyz,v));
    var factor: f32;
    var visible=input.w>=0.;
    if sky {
        visible=visible && q.z>0.01*length(v);
        factor=max(u.viewport_mode.x,u.viewport_mode.y)/(2.*tan(u.viewport_mode.w*0.5))/max(q.z,1e-20);
    } else {
        let depth=3.*u.target_scale.w+q.z;
        visible=visible && depth>0.01*u.target_scale.w;
        factor=min(u.viewport_mode.x,u.viewport_mode.y)*1.32/max(depth,1e-20);
    }
    let local=select(corners[vertex],vec2(0.,0.),u.appearance.z>0.5);
    let pixel=q.xy*factor+local*u.appearance.x;
    var out:Output;
    out.position=vec4(2.*pixel.x/u.viewport_mode.x,-2.*pixel.y/u.viewport_mode.y,0.5,1.);
    if !visible { out.position=vec4(3.,3.,0.5,1.); }
    out.local=local;
    out.context_opacity=1.;
    if u.right.w>0.5 {
        // Preserve the full catalogue as restrained context. Nearby centres
        // remain clear; no coordinates, counts or source selections change.
        out.context_opacity=0.035+0.965*exp(-length(v)/max(3.*u.target_scale.w,0.1));
    }
    // Counted spatial cells use count*8 + method. Their glyph is a grouped
    // marker, never a new galaxy or a redshift colour category.
    out.method=select(input.w,input.w-8.*floor(input.w/8.),u.appearance.w>0.5);
    return out;
}
@fragment fn fs_main(input:Output)->@location(0) vec4<f32> {
    if dot(input.local,input.local)>1. { discard; }
    var rgb=vec3(0.52,0.60,0.68);
    if input.method==1. {rgb=vec3(0.30,0.58,0.95);}
    if input.method==2. {rgb=vec3(0.25,0.76,0.60);}
    if input.method==3. {rgb=vec3(0.95,0.46,0.20);}
    if input.method==4. {rgb=vec3(0.68,0.57,0.79);}
    // Integrated natural presentation uses neutral catalogue markers. Other
    // views and the scientific overlay retain their original method colours.
    if u.right.w>0.5 {rgb=vec3(0.64,0.65,0.66);}
    let alpha=u.appearance.y*input.context_opacity;
    return vec4(rgb*alpha,alpha);
}
