//! Instanced octahedra: six world-space vertices, eight faces, no photographs.
use eframe::{egui, egui_wgpu, wgpu};
use std::{
    sync::{Arc, Mutex, mpsc},
    time::Instant,
};

#[derive(Default)]
pub(crate) struct Timings {
    pub sequence: u64,
    pub pipeline_ms: f64,
    pub upload_ms: f64,
    pub prepare_ms: f64,
}

use wgpu::util::DeviceExt;

pub(crate) struct Draw {
    pub bytes: Arc<Vec<u8>>,
    pub token: u64,
    pub uniforms: Vec<f32>,
    pub format: wgpu::TextureFormat,
    pub ctx: egui::Context,
}
struct Resources {
    pipeline: wgpu::RenderPipeline,
    uniform: wgpu::Buffer,
    group: wgpu::BindGroup,
    instances: wgpu::Buffer,
    token: u64,
    count: u32,
    uploads: usize,
}
struct Pending {
    receive: Mutex<mpsc::Receiver<Resources>>,
}
impl Pending {
    fn start(device: wgpu::Device, format: wgpu::TextureFormat, ctx: egui::Context) -> Self {
        let (send, receive) = mpsc::channel();
        std::thread::spawn(move || {
            let prepared = Resources::new(&device, format);
            if send.send(prepared).is_ok() {
                ctx.request_repaint();
            }
        });
        Self {
            receive: Mutex::new(receive),
        }
    }
    fn take_ready(&self) -> Option<Resources> {
        self.receive.lock().unwrap().try_recv().ok()
    }
}
pub(crate) fn release_cache(resources: &mut egui_wgpu::CallbackResources) {
    // Dropping the receiver cancels publication without joining shader work.
    resources.remove::<Pending>();
    resources.remove::<Resources>();
}
impl Resources {
    fn new(device: &wgpu::Device, format: wgpu::TextureFormat) -> Self {
        let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("Tiny galaxy volumes"),
            source: wgpu::ShaderSource::Wgsl(include_str!("galaxy_images_lod.wgsl").into()),
        });
        let layout = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: None,
            entries: &[wgpu::BindGroupLayoutEntry {
                binding: 0,
                visibility: wgpu::ShaderStages::VERTEX,
                ty: wgpu::BindingType::Buffer {
                    ty: wgpu::BufferBindingType::Uniform,
                    has_dynamic_offset: false,
                    min_binding_size: None,
                },
                count: None,
            }],
        });
        let uniform = device.create_buffer(&wgpu::BufferDescriptor {
            label: None,
            size: 112,
            usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });
        let group = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: None,
            layout: &layout,
            entries: &[wgpu::BindGroupEntry {
                binding: 0,
                resource: uniform.as_entire_binding(),
            }],
        });
        let pipeline_layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: None,
            bind_group_layouts: &[&layout],
            push_constant_ranges: &[],
        });
        let pipeline=device.create_render_pipeline(&wgpu::RenderPipelineDescriptor{label:Some("Eight-face galaxy volumes"),layout:Some(&pipeline_layout),vertex:wgpu::VertexState{module:&shader,entry_point:Some("vs_main"),compilation_options:Default::default(),buffers:&[wgpu::VertexBufferLayout{array_stride:80,step_mode:wgpu::VertexStepMode::Instance,attributes:&wgpu::vertex_attr_array![0=>Float32x4,1=>Float32x4,2=>Float32x4,3=>Float32x4,4=>Float32x4]}]},fragment:Some(wgpu::FragmentState{module:&shader,entry_point:Some("fs_main"),compilation_options:Default::default(),targets:&[Some(wgpu::ColorTargetState{format,blend:Some(wgpu::BlendState::PREMULTIPLIED_ALPHA_BLENDING),write_mask:wgpu::ColorWrites::ALL})]}),primitive:wgpu::PrimitiveState{cull_mode:None,..Default::default()},depth_stencil:None,multisample:Default::default(),multiview:None,cache:None});
        Self {
            pipeline,
            uniform,
            group,
            instances: device.create_buffer(&wgpu::BufferDescriptor {
                label: None,
                size: 80,
                usage: wgpu::BufferUsages::VERTEX,
                mapped_at_creation: false,
            }),
            token: 0,
            count: 0,
            uploads: 0,
        }
    }
}
impl egui_wgpu::CallbackTrait for Draw {
    fn prepare(
        &self,
        device: &wgpu::Device,
        queue: &wgpu::Queue,
        _: &egui_wgpu::ScreenDescriptor,
        _: &mut wgpu::CommandEncoder,
        resources: &mut egui_wgpu::CallbackResources,
    ) -> Vec<wgpu::CommandBuffer> {
        let started = Instant::now();
        let mut pipeline_ms = 0.;
        let mut upload_ms = 0.;
        if resources.get::<Resources>().is_none() {
            let pipeline = Instant::now();
            if resources.get::<Pending>().is_none() {
                resources.insert(Pending::start(
                    device.clone(),
                    self.format,
                    self.ctx.clone(),
                ));
            }
            if let Some(ready) = resources.get::<Pending>().unwrap().take_ready() {
                resources.remove::<Pending>();
                resources.insert(ready);
            }
            pipeline_ms = pipeline.elapsed().as_secs_f64() * 1000.;
        }
        if resources.get::<Timings>().is_none() {
            resources.insert(Timings::default());
        }
        let Some(r) = resources.get_mut::<Resources>() else {
            let stats = resources.get_mut::<Timings>().unwrap();
            stats.sequence = stats.sequence.wrapping_add(1);
            stats.pipeline_ms = pipeline_ms;
            stats.upload_ms = 0.;
            stats.prepare_ms = started.elapsed().as_secs_f64() * 1000.;
            return vec![];
        };
        if r.token != self.token {
            let upload = Instant::now();
            r.instances = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
                label: Some("Cached galaxy octahedra"),
                contents: &self.bytes,
                usage: wgpu::BufferUsages::VERTEX,
            });
            r.uploads += 1;
            r.token = self.token;
            r.count = (self.bytes.len() / 80) as u32;
            upload_ms = upload.elapsed().as_secs_f64() * 1000.;
        }
        queue.write_buffer(
            &r.uniform,
            0,
            &self
                .uniforms
                .iter()
                .flat_map(|v| v.to_ne_bytes())
                .collect::<Vec<_>>(),
        );
        let stats = resources.get_mut::<Timings>().unwrap();
        stats.sequence = stats.sequence.wrapping_add(1);
        stats.pipeline_ms = pipeline_ms;
        stats.upload_ms = upload_ms;
        stats.prepare_ms = started.elapsed().as_secs_f64() * 1000.;
        vec![]
    }
    fn paint(
        &self,
        _: egui::PaintCallbackInfo,
        pass: &mut wgpu::RenderPass<'static>,
        resources: &egui_wgpu::CallbackResources,
    ) {
        let Some(r) = resources.get::<Resources>() else {
            return;
        };
        pass.set_pipeline(&r.pipeline);
        pass.set_bind_group(0, &r.group, &[]);
        pass.set_vertex_buffer(0, r.instances.slice(..));
        pass.draw(0..24, 0..r.count);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use egui_wgpu::CallbackTrait;
    use std::{
        future::Future,
        task::{Context, Poll, Wake, Waker},
        time::Instant,
    };
    fn block_on<T: Future>(f: T) -> T::Output {
        struct Thread(std::thread::Thread);
        impl Wake for Thread {
            fn wake(self: Arc<Self>) {
                self.0.unpark();
            }
        }
        let w = Waker::from(Arc::new(Thread(std::thread::current())));
        let mut cx = Context::from_waker(&w);
        let mut f = std::pin::pin!(f);
        loop {
            match f.as_mut().poll(&mut cx) {
                Poll::Ready(v) => return v,
                Poll::Pending => std::thread::park(),
            }
        }
    }
    fn data(n: usize) -> Arc<Vec<u8>> {
        let mut bytes = Vec::with_capacity(n * 80);
        for i in 0..n {
            let (x, y, z, r) = if n == 1 {
                (0., 0., 0., 1.)
            } else {
                (
                    ((i % 550) as f32 / 549. - 0.5) * 200.,
                    ((i / 550) as f32 / 364. - 0.5) * 120.,
                    (i % 31) as f32 * 0.1,
                    0.002,
                )
            };
            bytes.extend(
                [
                    x,
                    y,
                    z,
                    r,
                    r,
                    0.,
                    0.,
                    0.,
                    0.,
                    r * 0.5,
                    0.,
                    0.,
                    0.,
                    0.,
                    r * 0.15,
                    0.,
                    0.8,
                    0.55,
                    0.25,
                    1.,
                ]
                .into_iter()
                .flat_map(f32::to_ne_bytes),
            );
        }
        Arc::new(bytes)
    }
    fn uniforms(camera: starmaps_core::Camera, factor: f64, selected: Option<usize>) -> Vec<f32> {
        super::super::Projection {
            anchor: [0.; 3],
            xy: [0.; 2],
            factor,
            depth: 0.,
            camera,
            size: [640., 480.],
        }
        .uniforms(true, selected, false)
    }
    #[test]
    #[ignore = "Native GPU readback, moving-camera buffer reuse and 200,000-volume render benchmark"]
    fn gpu_lod_geometry_visibility_and_200000_instances() {
        let instance = wgpu::Instance::new(&wgpu::InstanceDescriptor {
            backends: wgpu::Backends::PRIMARY,
            ..Default::default()
        });
        let adapter =
            block_on(instance.request_adapter(&wgpu::RequestAdapterOptions::default())).unwrap();
        let (device, queue) =
            block_on(adapter.request_device(&wgpu::DeviceDescriptor::default())).unwrap();
        let texture = device.create_texture(&wgpu::TextureDescriptor {
            label: None,
            size: wgpu::Extent3d {
                width: 640,
                height: 480,
                depth_or_array_layers: 1,
            },
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: wgpu::TextureFormat::Rgba8UnormSrgb,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_SRC,
            view_formats: &[],
        });
        let view = texture.create_view(&Default::default());
        let mut resources = egui_wgpu::CallbackResources::default();
        let camera = starmaps_core::Camera {
            rows: [[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]],
        };
        let draw =
            |draw: &Draw, resources: &mut egui_wgpu::CallbackResources, read: bool| -> usize {
                let mut encoder = device.create_command_encoder(&Default::default());
                let waiting = Instant::now();
                loop {
                    draw.prepare(
                        &device,
                        &queue,
                        &egui_wgpu::ScreenDescriptor {
                            size_in_pixels: [640, 480],
                            pixels_per_point: 1.,
                        },
                        &mut encoder,
                        resources,
                    );
                    if resources.get::<Resources>().is_some() {
                        break;
                    }
                    assert!(
                        waiting.elapsed().as_secs() < 30,
                        "Background pipeline must publish"
                    );
                    std::thread::sleep(std::time::Duration::from_millis(1));
                }
                {
                    let mut pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                        label: None,
                        color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                            view: &view,
                            depth_slice: None,
                            resolve_target: None,
                            ops: wgpu::Operations {
                                load: wgpu::LoadOp::Clear(wgpu::Color::BLACK),
                                store: wgpu::StoreOp::Store,
                            },
                        })],
                        ..Default::default()
                    });
                    let r = resources.get::<Resources>().unwrap();
                    pass.set_pipeline(&r.pipeline);
                    pass.set_bind_group(0, &r.group, &[]);
                    pass.set_vertex_buffer(0, r.instances.slice(..));
                    pass.draw(0..24, 0..r.count);
                }
                let readback = read.then(|| {
                    device.create_buffer(&wgpu::BufferDescriptor {
                        label: None,
                        size: 640 * 480 * 4,
                        usage: wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::MAP_READ,
                        mapped_at_creation: false,
                    })
                });
                if let Some(buffer) = &readback {
                    encoder.copy_texture_to_buffer(
                        wgpu::TexelCopyTextureInfo {
                            texture: &texture,
                            mip_level: 0,
                            origin: Default::default(),
                            aspect: wgpu::TextureAspect::All,
                        },
                        wgpu::TexelCopyBufferInfo {
                            buffer,
                            layout: wgpu::TexelCopyBufferLayout {
                                offset: 0,
                                bytes_per_row: Some(640 * 4),
                                rows_per_image: Some(480),
                            },
                        },
                        wgpu::Extent3d {
                            width: 640,
                            height: 480,
                            depth_or_array_layers: 1,
                        },
                    );
                }
                queue.submit([encoder.finish()]);
                device.poll(wgpu::PollType::wait_indefinitely()).unwrap();
                if let Some(buffer) = readback {
                    let (send, recv) = std::sync::mpsc::channel();
                    buffer.slice(..).map_async(wgpu::MapMode::Read, move |r| {
                        let _ = send.send(r);
                    });
                    device.poll(wgpu::PollType::wait_indefinitely()).unwrap();
                    recv.recv().unwrap().unwrap();
                    let mapped = buffer.slice(..).get_mapped_range();
                    if draw.bytes.len() == 200_000 * 80 {
                        let path = starmaps_app::repository()
                            .join("datasets/galaxy-images/volume-review/lod-stress-gpu.png");
                        image::save_buffer(path, &mapped, 640, 480, image::ColorType::Rgba8)
                            .unwrap();
                    }
                    let lit = mapped
                        .chunks_exact(4)
                        .filter(|p| p[..3].iter().any(|v| *v > 0))
                        .count();
                    drop(mapped);
                    buffer.unmap();
                    lit
                } else {
                    0
                }
            };
        let mut shape = Draw {
            bytes: data(1),
            token: 1,
            uniforms: uniforms(camera.clone(), 3., None),
            format: wgpu::TextureFormat::Rgba8UnormSrgb,
            ctx: egui::Context::default(),
        };
        // A deliberately blocked worker must neither block prepare nor require
        // a join when the view is evicted. Then exercise real async compilation
        // and read back its rendered volume below.
        let (blocked, receive) = mpsc::channel();
        resources.insert(Pending {
            receive: Mutex::new(receive),
        });
        let mut encoder = device.create_command_encoder(&Default::default());
        shape.prepare(
            &device,
            &queue,
            &egui_wgpu::ScreenDescriptor {
                size_in_pixels: [640, 480],
                pixels_per_point: 1.,
            },
            &mut encoder,
            &mut resources,
        );
        assert!(resources.get::<Resources>().is_none());
        assert!(resources.get::<Pending>().is_some());
        release_cache(&mut resources);
        assert!(resources.get::<Pending>().is_none());
        drop(blocked);
        let face = draw(&shape, &mut resources, true);
        assert!(face > 4, "GPU must render an actual volume");
        let mut side = camera.clone();
        side.turn(std::f64::consts::FRAC_PI_2, 0.);
        shape.uniforms = uniforms(side, 3., None);
        let edge = draw(&shape, &mut resources, true);
        assert!(
            edge > 0 && edge < face,
            "Orbit changes the footprint of fixed 3D geometry"
        );
        shape.uniforms = uniforms(camera.clone(), 3., Some(0));
        assert_eq!(
            draw(&shape, &mut resources, true),
            0,
            "Selected object must be rendered by the dense path only"
        );
        shape.uniforms = uniforms(camera.clone(), 4., None);
        assert_eq!(
            draw(&shape, &mut resources, true),
            0,
            "Resolved object must hand off to the dense path"
        );
        assert_eq!(
            resources.get::<Resources>().unwrap().uploads,
            1,
            "Orbit/selection/zoom update uniforms, not geometry"
        );
        // Catalogue mode must not retain the old six-pixel floor: a distant
        // unresolved object disappears at subpixel scale instead of inflating.
        shape.uniforms=uniforms(camera.clone(),0.01,None);
        shape.uniforms[22]=0.;shape.uniforms[25]=1.;
        assert_eq!(draw(&shape,&mut resources,true),0,
            "Recognition allowance must not turn remote galaxies into fixed-size glyphs");
        shape.uniforms=uniforms(camera.clone(),0.25,None);
        shape.uniforms[22]=0.;shape.uniforms[25]=1.;
        assert!(draw(&shape,&mut resources,true)>0,
            "An approaching small galaxy must become a resolved shape");
        let mut large = Draw {
            bytes: data(200_000),
            token: 2,
            uniforms: uniforms(camera.clone(), 3., None),
            format: shape.format,
            ctx: shape.ctx.clone(),
        };
        assert!(draw(&large, &mut resources, true) > 10_000);
        assert_eq!(resources.get::<Resources>().unwrap().count, 200_000);
        let mut timings = vec![];
        for i in 0..12 {
            let mut moved = camera.clone();
            moved.turn(i as f64 * 0.01, 0.);
            large.uniforms = uniforms(moved, 3., None);
            let started = Instant::now();
            draw(&large, &mut resources, false);
            timings.push(started.elapsed().as_secs_f64() * 1000.);
        }
        timings.sort_by(f64::total_cmp);
        assert_eq!(resources.get::<Resources>().unwrap().uploads, 2);
        let result = serde_json::json!({"adapter":adapter.get_info().name,"objects":200000,"triangles_per_object":8,"instance_bytes":large.bytes.len(),"moving_camera_submit_wait_median_ms":timings[timings.len()/2],"geometry_uploads_across_all_views":2,"face_lit_pixels":face,"edge_lit_pixels":edge,"samples_ms":timings});
        let root = starmaps_app::repository().join("datasets/galaxy-images/volume-review");
        std::fs::create_dir_all(&root).unwrap();
        std::fs::write(
            root.join("performance-lod-gpu.json"),
            serde_json::to_vec_pretty(&result).unwrap(),
        )
        .unwrap();
        // A photograph has no measured third axis. At exactly 90 degrees it
        // still needs a finite screen sampling kernel, not invented world depth.
        let mut plane=data(1).as_ref().clone();plane[48..60].fill(0);
        let mut side=camera.clone();side.turn(std::f64::consts::FRAC_PI_2,0.);
        let plane=Draw {bytes:Arc::new(plane),token:3,uniforms:uniforms(side,3.,None),
            format:shape.format,ctx:shape.ctx.clone()};
        assert!(draw(&plane,&mut resources,true)>0,"An edge-on source photo must still rasterize visible light");
        println!("{result}");
    }
}
