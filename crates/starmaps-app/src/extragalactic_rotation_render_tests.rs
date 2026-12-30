//! Read back the production photo/light renderer through a complete orbit.
use super::*;

#[test]
#[ignore = "Offscreen Metal full-turn readback of the locally prepared M81 photograph"]
fn real_portrait_survives_edge_on_rotation_and_zoom_offscreen() {
    let root=starmaps_app::repository().join("datasets/galaxy_atlas");
    let (galaxy,_)=starmaps_app::extragalactic::load_single_guide(&root,28630).unwrap();
    let candidate=crate::galaxy_images_ui::Candidate {pgc:galaxy.pgc,native_pgc:Some(galaxy.pgc),
        ra:galaxy.ra_deg,dec:galaxy.dec_deg,distance:Some(galaxy.distance_mpc),units:"Mpc",
        semi_major_arcmin:galaxy.semi_major_arcmin};
    let centre=galaxy.position();
    let radius=galaxy.distance_mpc*(galaxy.semi_major_arcmin/60.).to_radians().tan();
    let instance=wgpu::Instance::new(&wgpu::InstanceDescriptor {backends:wgpu::Backends::METAL,..Default::default()});
    let adapter=block_on(instance.request_adapter(&wgpu::RequestAdapterOptions::default())).unwrap();
    let (device,queue)=block_on(adapter.request_device(&wgpu::DeviceDescriptor::default())).unwrap();
    let format=wgpu::TextureFormat::Rgba8Unorm;
    let mut renderer=egui_wgpu::Renderer::new(&device,format,Default::default());
    let texture=device.create_texture(&wgpu::TextureDescriptor {label:Some("Galaxy orbit readback"),
        size:wgpu::Extent3d {width:1600,height:1000,depth_or_array_layers:1},mip_level_count:1,sample_count:1,
        dimension:wgpu::TextureDimension::D2,format,
        usage:wgpu::TextureUsages::RENDER_ATTACHMENT|wgpu::TextureUsages::COPY_SRC,view_formats:&[]});
    let view=texture.create_view(&Default::default());
    let readback=device.create_buffer(&wgpu::BufferDescriptor {label:None,size:1600*1000*4,
        usage:wgpu::BufferUsages::COPY_DST|wgpu::BufferUsages::MAP_READ,mapped_at_creation:false});
    let ctx=egui::Context::default();let mut photos=crate::galaxy_images_ui::State::default();
    photos.use_prepared_atlas(std::iter::once(candidate.pgc));
    let screen=egui_wgpu::ScreenDescriptor {size_in_pixels:[1600,1000],pixels_per_point:1.};
    let output=starmaps_app::repository().join("datasets/performance/galaxy-rotation");std::fs::create_dir_all(&output).unwrap();
    let mut samples=vec![];let mut index=0;
    let deadline=Instant::now()+Duration::from_secs(30);
    while index<=72 {
        let angle=index as f64*std::f64::consts::TAU/72.;
        let mut camera=Camera::north_up(candidate.ra,candidate.dec);camera.turn(angle,0.);
        let pose=starmaps_app::extragalactic_camera::Pose {camera:camera.clone(),target:centre,
            scale:radius*(3.+(angle*2.).sin()),perspective:0.};
        let out=ctx.run(egui::RawInput {screen_rect:Some(egui::Rect::from_min_size(egui::Pos2::ZERO,Vec2::new(1600.,1000.))),..Default::default()},|ctx| {
            photos.draw_integrated(&ctx.layer_painter(egui::LayerId::background()),
                egui::Rect::from_min_size(egui::Pos2::ZERO,Vec2::new(1600.,1000.)),&camera,
                std::slice::from_ref(&candidate),std::collections::HashMap::from([(candidate.pgc,centre)]),
                &|p|pose.project(p,[1600.,1000.]),Some(candidate.pgc),true);
        });
        let primitives=ctx.tessellate(out.shapes,out.pixels_per_point);
        for (id,delta) in &out.textures_delta.set {renderer.update_texture(&device,&queue,*id,delta);}
        let mut encoder=device.create_command_encoder(&Default::default());
        let buffers=renderer.update_buffers(&device,&queue,&mut encoder,&primitives,&screen);
        {let pass=encoder.begin_render_pass(&wgpu::RenderPassDescriptor {label:None,
            color_attachments:&[Some(wgpu::RenderPassColorAttachment {view:&view,depth_slice:None,resolve_target:None,
                ops:wgpu::Operations {load:wgpu::LoadOp::Clear(wgpu::Color::BLACK),store:wgpu::StoreOp::Store}})],..Default::default()});
            renderer.render(&mut pass.forget_lifetime(),&primitives,&screen);}
        encoder.copy_texture_to_buffer(wgpu::TexelCopyTextureInfo {texture:&texture,mip_level:0,origin:Default::default(),aspect:wgpu::TextureAspect::All},
            wgpu::TexelCopyBufferInfo {buffer:&readback,layout:wgpu::TexelCopyBufferLayout {offset:0,bytes_per_row:Some(1600*4),rows_per_image:None}},
            wgpu::Extent3d {width:1600,height:1000,depth_or_array_layers:1});
        queue.submit(buffers.into_iter().chain([encoder.finish()]));
        let (send,receive)=std::sync::mpsc::channel();readback.slice(..).map_async(wgpu::MapMode::Read,move |r|{let _=send.send(r);});
        device.poll(wgpu::PollType::wait_indefinitely()).unwrap();receive.recv().unwrap().unwrap();
        let data=readback.slice(..).get_mapped_range();
        if photos.model_cached(candidate.pgc)&&photos.visual_ready() {
            let lit=(100..900).flat_map(|y|(400..1200).map(move |x|(y*1600+x)*4))
                .filter(|&p|data[p..p+3].iter().any(|v|*v>12)).count();
            assert!(lit>12,"M81 disappeared at {index} / 72, audit {}",photos.audit());
            samples.push(serde_json::json!({"degrees":index*5,"lit_galaxy_pixels":lit,"photos":photos.audit()}));
            if index%18==0 {image::save_buffer(output.join(format!("m81-{}deg.png",index*5)),&data,1600,1000,image::ColorType::Rgba8).unwrap();}
            index+=1;
        }else{assert!(Instant::now()<deadline,"M81 photograph did not load: {}",photos.audit());}
        drop(data);readback.unmap();for id in &out.textures_delta.free {renderer.free_texture(id);}
    }
    std::fs::write(output.join("m81-render-orbit.json"),serde_json::to_vec_pretty(&samples).unwrap()).unwrap();
    println!("Actual M81 photograph: 73 full-turn/zoom GPU readbacks retained visible galaxy light");
}
