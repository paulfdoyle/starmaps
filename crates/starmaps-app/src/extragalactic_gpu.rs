//! One instanced glyph per eligible native record. No image models or thinning.
use eframe::{egui, egui_wgpu, wgpu};
use std::sync::Arc;
use wgpu::util::DeviceExt;

pub struct Points {
    pub token: u64,
    pub bytes: Arc<Vec<u8>>,
    pub uniforms: Vec<f32>,
    pub format: wgpu::TextureFormat,
    pub fast_points: bool,
    pub density: bool,
    /// Integrated-map pipelines compile on a device worker, never in a frame.
    pub prepare_async: Option<egui::Context>,
}
struct Preparing(std::sync::Mutex<std::sync::mpsc::Receiver<Resources>>);
struct Resources {
    #[cfg(test)]
    readable_comparison: bool,
    pipeline: wgpu::RenderPipeline,
    point_pipeline: wgpu::RenderPipeline,
    uniform: wgpu::Buffer,
    group: wgpu::BindGroup,
    buffers: Vec<(wgpu::Buffer, u32)>,
    token: u64,
    density: crate::extragalactic_density_gpu::Density,
}
pub fn release_cache(resources:&mut egui_wgpu::CallbackResources){resources.remove::<Resources>();resources.remove::<Preparing>();}
/// Offscreen comparison tools can inspect counts and set a shared display
/// reference after accumulation. This hook is absent from application builds.
#[cfg(test)]
pub(crate) fn density_bins_for_comparison(resources:&egui_wgpu::CallbackResources)->Option<wgpu::Buffer>{
    resources.get::<Resources>().map(|r|r.density.bins.clone())
}
#[cfg(test)]
pub(crate) fn readable_density_for_comparison(resources:&mut egui_wgpu::CallbackResources,device:&wgpu::Device,format:wgpu::TextureFormat){
    if let Some(r)=resources.get_mut::<Resources>(){if !r.readable_comparison{
        r.density.use_readable_comparison(device,format);r.readable_comparison=true;
    }}
}
impl Resources {
    fn new(device: &wgpu::Device, format: wgpu::TextureFormat) -> Self {
        let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("Verified galaxy centres"),
            source: wgpu::ShaderSource::Wgsl(include_str!("extragalactic_points.wgsl").into()),
        });
        let layout = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("Galaxy camera"),
            entries: &[wgpu::BindGroupLayoutEntry {
                binding: 0,
                visibility: wgpu::ShaderStages::VERTEX_FRAGMENT,
                ty: wgpu::BindingType::Buffer {
                    ty: wgpu::BufferBindingType::Uniform,
                    has_dynamic_offset: false,
                    min_binding_size: None,
                },
                count: None,
            }],
        });
        let uniform = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("Galaxy camera uniform"),
            size: 96,
            usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });
        let group = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("Galaxy camera binding"),
            layout: &layout,
            entries: &[wgpu::BindGroupEntry {
                binding: 0,
                resource: uniform.as_entire_binding(),
            }],
        });
        let pipeline_layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("Galaxy centres layout"),
            bind_group_layouts: &[&layout],
            push_constant_ranges: &[],
        });
        let pipeline_for = |topology| {
            device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
                label: Some("All verified galaxy centres"),
                layout: Some(&pipeline_layout),
                vertex: wgpu::VertexState {
                    module: &shader,
                    entry_point: Some("vs_main"),
                    compilation_options: Default::default(),
                    buffers: &[wgpu::VertexBufferLayout {
                        array_stride: 16,
                        step_mode: wgpu::VertexStepMode::Instance,
                        attributes: &wgpu::vertex_attr_array![0=>Float32x4],
                    }],
                },
                fragment: Some(wgpu::FragmentState {
                    module: &shader,
                    entry_point: Some("fs_main"),
                    compilation_options: Default::default(),
                    targets: &[Some(wgpu::ColorTargetState {
                        format,
                        blend: Some(wgpu::BlendState::PREMULTIPLIED_ALPHA_BLENDING),
                        write_mask: wgpu::ColorWrites::ALL,
                    })],
                }),
                primitive: wgpu::PrimitiveState {
                    topology,
                    ..Default::default()
                },
                depth_stencil: None,
                multisample: wgpu::MultisampleState::default(),
                multiview: None,
                cache: None,
            })
        };
        let pipeline = pipeline_for(wgpu::PrimitiveTopology::TriangleList);
        let point_pipeline = pipeline_for(wgpu::PrimitiveTopology::PointList);
        Self {
            #[cfg(test)]
            readable_comparison: false,
            pipeline,
            point_pipeline,
            uniform,
            group,
            buffers: Vec::new(),
            token: u64::MAX,
            density: crate::extragalactic_density_gpu::Density::new(device, format),
        }
    }
}
impl egui_wgpu::CallbackTrait for Points {
    fn prepare(
        &self,
        device: &wgpu::Device,
        queue: &wgpu::Queue,
        _: &egui_wgpu::ScreenDescriptor,
        encoder: &mut wgpu::CommandEncoder,
        resources: &mut egui_wgpu::CallbackResources,
    ) -> Vec<wgpu::CommandBuffer> {
        if resources.get::<Resources>().is_none() {
            let finished=resources.get::<Preparing>().and_then(|p|p.0.lock().ok()?.try_recv().ok());
            if let Some(ready)=finished {resources.insert(ready);resources.remove::<Preparing>();}
            else if let Some(ctx)=&self.prepare_async {
                if resources.get::<Preparing>().is_none(){
                    let(tx,rx)=std::sync::mpsc::channel();let device=device.clone();let format=self.format;let ctx=ctx.clone();
                    resources.insert(Preparing(std::sync::Mutex::new(rx)));
                    std::thread::spawn(move||{let ready=Resources::new(&device,format);let _=tx.send(ready);ctx.request_repaint();});
                }
                return Vec::new();
            }else{resources.insert(Resources::new(device, self.format));}
        }
        let r = resources.get_mut::<Resources>().unwrap();
        if r.token != self.token {
            r.buffers = self
                .bytes
                .chunks(128 * 1024 * 1024)
                .filter(|b| !b.is_empty())
                .map(|bytes| {
                    let buffer = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
                        label: Some("Native galaxy instances"),
                        contents: bytes,
                        usage: wgpu::BufferUsages::VERTEX | wgpu::BufferUsages::STORAGE,
                    });
                    (buffer, (bytes.len() / 16) as u32)
                })
                .collect();
            r.token = self.token;
        }
        let bytes: Vec<u8> = self.uniforms.iter().flat_map(|v| v.to_ne_bytes()).collect();
        queue.write_buffer(&r.uniform, 0, &bytes);
        if self.density {
            r.density.prepare(
                device,
                encoder,
                &r.uniform,
                &self.uniforms,
                &r.buffers,
                self.token,
            );
        }
        Vec::new()
    }
    fn paint(
        &self,
        _: egui::PaintCallbackInfo,
        pass: &mut wgpu::RenderPass<'static>,
        resources: &egui_wgpu::CallbackResources,
    ) {
        let Some(r) = resources.get::<Resources>() else{return;};
        if self.density {
            r.density.paint(pass);
            return;
        }
        pass.set_pipeline(if self.fast_points {
            &r.point_pipeline
        } else {
            &r.pipeline
        });
        pass.set_bind_group(0, &r.group, &[]);
        for (buffer, count) in &r.buffers {
            pass.set_vertex_buffer(0, buffer.slice(..));
            pass.draw(0..if self.fast_points { 1 } else { 6 }, 0..*count);
        }
    }
}

#[cfg(test)]
mod benchmark {
    use super::*;
    use std::{
        future::Future,
        sync::Arc,
        task::{Context, Poll, Wake, Waker},
        time::Instant,
    };
    fn block_on<T: Future>(future: T) -> T::Output {
        struct Thread(std::thread::Thread);
        impl Wake for Thread {
            fn wake(self: Arc<Self>) {
                self.0.unpark();
            }
        }
        let waker = Waker::from(Arc::new(Thread(std::thread::current())));
        let mut context = Context::from_waker(&waker);
        let mut future = std::pin::pin!(future);
        loop {
            match future.as_mut().poll(&mut context) {
                Poll::Ready(value) => return value,
                Poll::Pending => std::thread::park(),
            }
        }
    }
    #[test]
    #[ignore = "Native Metal compute/read-back correctness test"]
    fn density_counts_match_reference_pixels_and_cache() {
        let instance = wgpu::Instance::new(&wgpu::InstanceDescriptor {
            backends: wgpu::Backends::METAL,
            ..Default::default()
        });
        let adapter =
            block_on(instance.request_adapter(&wgpu::RequestAdapterOptions::default())).unwrap();
        let (device, queue) =
            block_on(adapter.request_device(&wgpu::DeviceDescriptor::default())).unwrap();
        let mut resources = egui_wgpu::CallbackResources::default();
        use egui_wgpu::CallbackTrait;
        for (weighted,sky) in [(false,false),(false,true),(true,false),(true,true)] {
            let mut input: Vec<[f32; 4]> = if sky {
                vec![
                    [0., 0., 1., 0.],
                    [0., 0., 1., 4.],
                    [0.1, 0., 1., 1.],
                    [0., 0.1, 1., 2.],
                    [0., 0., -1., 3.],
                    [10000., 0., 1., 3.],
                    [0., 0., 1., -1.],
                ]
            } else {
                vec![
                    [0., 0., 0., 0.],
                    [0., 0., 0., 4.],
                    [10., 0., 0., 1.],
                    [0., 10., 0., 2.],
                    [0., 0., -400., 3.],
                    [10000., 0., 0., 3.],
                    [0., 0., 0., -1.],
                ]
            };
            let weights=[3.,2.,7.,5.,11.,13.,1.];
            if weighted {for (i,p) in input.iter_mut().enumerate(){if p[3]>=0.{p[3]=weights[i]*8.+p[3];}}}
            let camera = starmaps_core::Camera {
                rows: [[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]],
            };
            let mut uniforms = Vec::new();
            for row in camera.rows {
                uniforms.extend(row.map(|v| v as f32));
                uniforms.push(0.);
            }
            uniforms.extend([
                0.,
                0.,
                0.,
                100.,
                80.,
                60.,
                if sky { 1. } else { 0. },
                60_f32.to_radians(),
                0.65,
                0.5,
                0.,
                0.,
            ]);
            uniforms[23]=if weighted {1.}else{0.};
            let bytes = Arc::new(
                input
                    .iter()
                    .flatten()
                    .flat_map(|v| v.to_ne_bytes())
                    .collect(),
            );
            let token = if sky { 2 } else { 1 } + if weighted {10}else{0};
            let callback = Points {
                token,
                bytes,
                uniforms: uniforms.clone(),
                format: wgpu::TextureFormat::Bgra8UnormSrgb,
                fast_points: false,
                density: true,
                prepare_async: None,
            };
            let mut encoder = device.create_command_encoder(&Default::default());
            callback.prepare(
                &device,
                &queue,
                &egui_wgpu::ScreenDescriptor {
                    size_in_pixels: [160, 120],
                    pixels_per_point: 2.,
                },
                &mut encoder,
                &mut resources,
            );
            let r = resources.get_mut::<Resources>().unwrap();
            assert!(
                !r.density.prepare(
                    &device,
                    &mut encoder,
                    &r.uniform,
                    &uniforms,
                    &r.buffers,
                    token
                ),
                "An unchanged camera must reuse the computed bins"
            );
            let size = 8 + 80 * 60 * 20;
            let readback = device.create_buffer(&wgpu::BufferDescriptor {
                label: None,
                size,
                usage: wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::MAP_READ,
                mapped_at_creation: false,
            });
            encoder.copy_buffer_to_buffer(&r.density.bins, 0, &readback, 0, size);
            queue.submit([encoder.finish()]);
            let (send, receive) = std::sync::mpsc::channel();
            readback.slice(..).map_async(wgpu::MapMode::Read, move |r| {
                let _ = send.send(r);
            });
            device.poll(wgpu::PollType::wait_indefinitely()).unwrap();
            receive.recv().unwrap().unwrap();
            let mapped = readback.slice(..).get_mapped_range();
            let counts: Vec<u32> = mapped
                .chunks_exact(4)
                .map(|b| u32::from_ne_bytes(b.try_into().unwrap()))
                .collect();
            let mut expected = vec![0u32; 80 * 60 * 5];
            for point in input.iter().filter(|p| p[3] >= 0.) {
                if let Some([x, y]) = starmaps_app::extragalactic_catalogue::project(
                    &camera,
                    [point[0] as f64, point[1] as f64, point[2] as f64],
                    [0.; 3],
                    [80., 60.],
                    100.,
                    sky,
                    60.,
                ) {
                    if x >= 0. && y >= 0. && x < 80. && y < 60. {
                        let method=if weighted {(point[3]as u32%8)as usize}else{point[3]as usize};
                        let weight=if weighted {point[3]as u32/8}else{1};
                        expected[(y.floor() as usize * 80 + x.floor() as usize) * 5+method] += weight;
                    }
                }
            }
            assert_eq!(counts[0], if weighted {17}else{4});
            assert_eq!(counts[1], expected.chunks_exact(5).map(|p|p.iter().sum::<u32>()).max().unwrap());
            assert_eq!(&counts[2..], &expected);
            drop(mapped);
            readback.unmap();
            assert!(resources.get::<Resources>().is_some());
            release_cache(&mut resources);
            assert!(resources.get::<Resources>().is_none());
        }
    }
    #[test]
    #[ignore = "Full GLADE native GPU benchmark; prepare datasets/performance/glade/gpu-input.bin first"]
    fn full_glade_gpu_benchmark() {
        let root = starmaps_app::repository().join("datasets/performance/glade");
        let meta: serde_json::Value =
            serde_json::from_slice(&std::fs::read(root.join("gpu-input.json")).unwrap()).unwrap();
        let bytes = Arc::new(std::fs::read(root.join("gpu-input.bin")).unwrap());
        let instance = wgpu::Instance::new(&wgpu::InstanceDescriptor {
            backends: wgpu::Backends::METAL,
            ..Default::default()
        });
        let adapter =
            block_on(instance.request_adapter(&wgpu::RequestAdapterOptions::default())).unwrap();
        let (device, queue) =
            block_on(adapter.request_device(&wgpu::DeviceDescriptor::default())).unwrap();
        let texture = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("GLADE benchmark"),
            size: wgpu::Extent3d {
                width: 2880,
                height: 1800,
                depth_or_array_layers: 1,
            },
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: wgpu::TextureFormat::Bgra8UnormSrgb,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT,
            view_formats: &[],
        });
        let view = texture.create_view(&Default::default());
        let camera = starmaps_core::Camera::north_up(170., 35.);
        let mut uniforms = Vec::new();
        for row in camera.rows {
            uniforms.extend(row.map(|v| v as f32));
            uniforms.push(0.);
        }
        uniforms.extend([
            0.,
            0.,
            0.,
            (meta["max_distance_mpc"].as_f64().unwrap() * 1.12) as f32,
        ]);
        uniforms.extend([1440., 900., 0., 60_f32.to_radians(), 0.65, 0.5, 0., 0.]);
        let mut resources = egui_wgpu::CallbackResources::default();
        use egui_wgpu::CallbackTrait;
        let mut results = serde_json::Map::new();
        let modes = if std::env::var_os("STARMAPS_BENCH_FULL_QUADS").is_some() {
            vec![(false, true), (true, false), (false, false)]
        } else {
            vec![(false, true), (true, false)]
        };
        for (fast, density) in modes {
            uniforms[22] = if fast { 1. } else { 0. };
            let callback = Points {
                token: 1,
                bytes: bytes.clone(),
                uniforms: uniforms.clone(),
                format: wgpu::TextureFormat::Bgra8UnormSrgb,
                fast_points: fast,
                density,
                prepare_async: None,
            };
            let mut encoder = device.create_command_encoder(&Default::default());
            callback.prepare(
                &device,
                &queue,
                &egui_wgpu::ScreenDescriptor {
                    size_in_pixels: [2880, 1800],
                    pixels_per_point: 2.,
                },
                &mut encoder,
                &mut resources,
            );
            queue.submit([encoder.finish()]);
            device.poll(wgpu::PollType::wait_indefinitely()).unwrap();
            if density {
                let readback = device.create_buffer(&wgpu::BufferDescriptor {
                    label: Some("Verify all galaxy contributions"),
                    size: 8,
                    usage: wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::MAP_READ,
                    mapped_at_creation: false,
                });
                let mut copy = device.create_command_encoder(&Default::default());
                copy.copy_buffer_to_buffer(
                    &resources.get::<Resources>().unwrap().density.bins,
                    0,
                    &readback,
                    0,
                    8,
                );
                queue.submit([copy.finish()]);
                let (send, receive) = std::sync::mpsc::channel();
                readback
                    .slice(..)
                    .map_async(wgpu::MapMode::Read, move |result| {
                        let _ = send.send(result);
                    });
                device.poll(wgpu::PollType::wait_indefinitely()).unwrap();
                receive.recv().unwrap().unwrap();
                let mapped = readback.slice(..).get_mapped_range();
                let total = u32::from_ne_bytes(mapped[0..4].try_into().unwrap());
                let peak = u32::from_ne_bytes(mapped[4..8].try_into().unwrap());
                assert_eq!(
                    total as usize,
                    bytes.len() / 16,
                    "Every eligible galaxy must be counted exactly once in this fitted view"
                );
                assert!(peak > 1);
                results.insert(
                    "density_verified_counts".into(),
                    serde_json::json!({"total":total,"largest_pixel_count":peak}),
                );
                drop(mapped);
                readback.unmap();
            }
            let mut samples = Vec::new();
            for i in 0..8 {
                let started = Instant::now();
                let mut encoder = device.create_command_encoder(&Default::default());
                // Recompute density for moving views, not only its cached image.
                let mut moved = uniforms.clone();
                moved[12] = i as f32 * 10.;
                let uniform_bytes: Vec<u8> = moved.iter().flat_map(|v| v.to_ne_bytes()).collect();
                let r = resources.get_mut::<Resources>().unwrap();
                queue.write_buffer(&r.uniform, 0, &uniform_bytes);
                if density {
                    r.density
                        .prepare(&device, &mut encoder, &r.uniform, &moved, &r.buffers, 1);
                }
                {
                    let mut pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                        label: Some("All native GLADE centres"),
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
                    if density {
                        r.density.paint(&mut pass);
                    } else {
                        pass.set_pipeline(if fast { &r.point_pipeline } else { &r.pipeline });
                        pass.set_bind_group(0, &r.group, &[]);
                        for (buffer, count) in &r.buffers {
                            pass.set_vertex_buffer(0, buffer.slice(..));
                            pass.draw(0..if fast { 1 } else { 6 }, 0..*count);
                        }
                    }
                }
                queue.submit([encoder.finish()]);
                device.poll(wgpu::PollType::wait_indefinitely()).unwrap();
                if i >= 2 {
                    samples.push(started.elapsed().as_secs_f64() * 1000.);
                }
            }
            samples.sort_by(f64::total_cmp);
            let median = samples[samples.len() / 2];
            results.insert(if density {"density_overview"}else if fast {"fast_points"}else{"circular_markers"}.into(),serde_json::json!({"median_ms":median,"samples_ms":samples,"vertices_per_record":if density {0}else if fast {1}else{6}}));
        }
        let old = results["fast_points"]["median_ms"].as_f64().unwrap();
        let new = results["density_overview"]["median_ms"].as_f64().unwrap();
        let report = serde_json::json!({"gpu":adapter.get_info().name,"input":meta,"gpu_draws":results,"speedup":old/new,"scope":"GPU draw plus submission/fence wall time; identical full catalogue positions, viewport and camera; excludes loading, UI, and display-vsync"});
        println!("{}", serde_json::to_string_pretty(&report).unwrap());
        std::fs::write(
            root.join("gpu-benchmark.json"),
            serde_json::to_vec_pretty(&report).unwrap(),
        )
        .unwrap();
    }
}
