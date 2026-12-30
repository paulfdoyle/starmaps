struct Uniforms {
    right:vec4<f32>, down:vec4<f32>, forward:vec4<f32>,
    anchor:vec4<f32>, projection:vec4<f32>, viewport:vec4<f32>, options:vec4<f32>,
};
@group(0) @binding(0) var<uniform> u:Uniforms;
struct Output { @builtin(position) position:vec4<f32>, @location(0) colour:vec4<f32> };
fn rotate(p:vec3<f32>)->vec3<f32>{return vec3(dot(p,u.right.xyz),dot(p,u.down.xyz),dot(p,u.forward.xyz));}
@vertex fn vs_main(@location(0) centre:vec4<f32>,@location(1) a:vec4<f32>,@location(2) b:vec4<f32>,@location(3) c:vec4<f32>,@location(4) colour:vec4<f32>,@builtin(vertex_index) vertex:u32,@builtin(instance_index) index:u32)->Output {
    let indices=array<u32,24>(0,2,4, 2,1,4, 1,3,4, 3,0,4, 2,0,5, 1,2,5, 3,1,5, 0,3,5);

    let q=rotate(centre.xyz-u.anchor.xyz);
    let denominator=1.+q.z*u.projection.w;
    let near=denominator-2.*centre.w*abs(u.projection.w);
    let diameter=4.*centre.w*abs(u.projection.z)/max(near,1e-20);
    // Match the CPU/photo policy, including radius-2 conservative bounds.
    let boost=select(max(1.,u.viewport.z/max(diameter,1e-20)),
        1.+u.options.z*exp(-diameter/max(u.options.w,1e-20)),u.options.y>0.);
    let displayed=diameter*boost;
    // Subpixel thickness padding stays in the fixed world axes. Even a
    // source's thin side remains rasterizable; this is never a billboard.
    let photographic_plane=all(c.xyz==vec3(0.));
    let padding=select(0.,0.8*abs(denominator)/max(abs(u.projection.z)*boost,1e-20),u.viewport.z>0. && !photographic_plane);
    let ax=a.xyz+vec3(padding,0.,0.);
    let by=b.xyz+vec3(0.,padding,0.);
    let cz=c.xyz+vec3(0.,0.,padding);
    let vertices=array<vec3<f32>,6>(ax,-ax,by,-by,cz,-cz);
    let offset=vertices[indices[vertex]]*boost;
    let p=q+rotate(offset);
    var pixel=(u.projection.xy+p.xy*u.projection.z)/(1.+p.z*u.projection.w);
    if photographic_plane {
        let centre_pixel=(u.projection.xy+q.xy*u.projection.z)/denominator;
        let qa=q+rotate(ax*boost);
        let qb=q+rotate(by*boost);
        let da=(u.projection.xy+qa.xy*u.projection.z)/(1.+qa.z*u.projection.w)-centre_pixel;
        let db=(u.projection.xy+qb.xy*u.projection.z)/(1.+qb.z*u.projection.w)-centre_pixel;
        let major=select(da,db,dot(db,db)>dot(da,da));
        let span=max(length(major),1e-20);
        let width=2.*abs(da.x*db.y-da.y*db.x)/span;
        // A screen-space sampling kernel keeps a flat source rasterizable
        // edge-on. World geometry/depth and catalogue size remain unchanged.
        let end=indices[vertex];
        if width<1.25 && end>=4u {
            let normal=vec2(-major.y,major.x)/span;
            pixel+=normal*select(1.,-1.,end==5u)*(1.-smoothstep(0.,1.25,width));
        }
    }
    var out:Output;
    out.position=vec4(2.*pixel.x/u.viewport.x,-2.*pixel.y/u.viewport.y,0.5,1.);
    if near<=0. || displayed>=u.viewport.w || displayed<2. || f32(index)==u.options.x {out.position=vec4(3.,3.,0.5,1.);}
    // Observed footprints have no invented third axis or volume shading.
    let face=vertex/3u;
    let shade=select(0.62+0.38*f32(face%4u)/3.,1.,photographic_plane);
    out.colour=vec4(colour.rgb*shade,1.);return out;
}
@fragment fn fs_main(input:Output)->@location(0) vec4<f32>{return input.colour;}
