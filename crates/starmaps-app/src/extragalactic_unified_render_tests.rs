//! Offscreen Metal verification: no native app/window is created or controlled.
use super::*;
#[path = "extragalactic_coverage_render_tests.rs"]
mod coverage;
#[path = "extragalactic_rotation_render_tests.rs"]
mod rotation;
#[path = "extragalactic_comparison_render_tests.rs"]
mod comparison_render;
#[path = "extragalactic_experience_previews.rs"]
mod experience_previews;
fn block_on<T: std::future::Future>(future: T) -> T::Output {
    use std::task::{Context, Poll, Wake, Waker};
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
            Poll::Ready(v) => return v,
            Poll::Pending => std::thread::park(),
        }
    }
}
fn snapshot(
    device: &wgpu::Device,
    queue: &wgpu::Queue,
    texture: &wgpu::Texture,
    path: &std::path::Path,
) {
    let buffer = device.create_buffer(&wgpu::BufferDescriptor {
        label: None,
        size: 1600 * 1000 * 4,
        usage: wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::MAP_READ,
        mapped_at_creation: false,
    });
    let mut encoder = device.create_command_encoder(&Default::default());
    encoder.copy_texture_to_buffer(
        wgpu::TexelCopyTextureInfo {
            texture,
            mip_level: 0,
            origin: Default::default(),
            aspect: wgpu::TextureAspect::All,
        },
        wgpu::TexelCopyBufferInfo {
            buffer: &buffer,
            layout: wgpu::TexelCopyBufferLayout {
                offset: 0,
                bytes_per_row: Some(1600 * 4),
                rows_per_image: Some(1000),
            },
        },
        wgpu::Extent3d {
            width: 1600,
            height: 1000,
            depth_or_array_layers: 1,
        },
    );
    queue.submit([encoder.finish()]);
    let (tx, rx) = mpsc::channel();
    buffer.slice(..).map_async(wgpu::MapMode::Read, move |r| {
        let _ = tx.send(r);
    });
    device.poll(wgpu::PollType::wait_indefinitely()).unwrap();
    rx.recv().unwrap().unwrap();
    let bytes = buffer.slice(..).get_mapped_range();
    image::save_buffer(path, &bytes, 1600, 1000, image::ColorType::Rgba8).unwrap();
    drop(bytes);
    buffer.unmap();
}

/// Reproducible region previews from the real map UI, without a native window.
#[test]
#[ignore = "Renders the Local Group and Great Attractor from the prepared catalogue cache offscreen"]
fn integrated_named_region_previews() {
    render_named_region_previews(false, false, false, false);
}

#[test]
#[ignore = "Offscreen Great Attractor dataset comparison at the previously captured camera and scale"]
fn integrated_great_attractor_dataset_comparison() {
    render_named_region_previews(true, false, false, false);
}

#[test]
#[ignore = "Offscreen Great Attractor dataset comparison with a common GPU count-to-brightness scale"]
fn integrated_great_attractor_fixed_brightness_comparison() {
    render_named_region_previews(true, true, false, false);
}

#[test]
#[ignore = "Offscreen Great Attractor comparison with fixed camera, brightness and one shared colour"]
fn integrated_great_attractor_monochrome_comparison() {
    render_named_region_previews(true, true, true, false);
}

#[test]
#[ignore = "Offscreen readable Great Attractor comparison; shared bright colour and 3px markers"]
fn integrated_great_attractor_readable_comparison() {
    render_named_region_previews(true, true, true, true);
}

fn monochrome_density_pipeline(device: &wgpu::Device) -> wgpu::ComputePipeline {
    let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
        label: Some("Render-only monochrome comparison"),
        source: wgpu::ShaderSource::Wgsl(
            r#"
        @group(0) @binding(0) var<storage,read_write> bins:array<u32>;
        @compute @workgroup_size(256) fn monochrome(@builtin(global_invocation_id) id:vec3<u32>){
            let start=2u+id.x*5u;
            if start+4u>=arrayLength(&bins){return;}
            var total=0u;
            for(var method=0u;method<5u;method++){total+=bins[start+method];}
            bins[start]=total;
            for(var method=1u;method<5u;method++){bins[start+method]=0u;}
        }
    "#
            .into(),
        ),
    });
    device.create_compute_pipeline(&wgpu::ComputePipelineDescriptor {
        label: Some("Common comparison colour"),
        layout: None,
        module: &shader,
        entry_point: Some("monochrome"),
        compilation_options: Default::default(),
        cache: None,
    })
}

fn density_header(device: &wgpu::Device, queue: &wgpu::Queue, bins: &wgpu::Buffer) -> [u32; 2] {
    let readback = device.create_buffer(&wgpu::BufferDescriptor {
        label: Some("Density reference readback"),
        size: 8,
        usage: wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::MAP_READ,
        mapped_at_creation: false,
    });
    let mut encoder = device.create_command_encoder(&Default::default());
    encoder.copy_buffer_to_buffer(bins, 0, &readback, 0, 8);
    queue.submit([encoder.finish()]);
    let (tx, rx) = mpsc::channel();
    readback.slice(..).map_async(wgpu::MapMode::Read, move |r| {
        let _ = tx.send(r);
    });
    device.poll(wgpu::PollType::wait_indefinitely()).unwrap();
    rx.recv().unwrap().unwrap();
    let bytes = readback.slice(..).get_mapped_range();
    let result = [
        u32::from_ne_bytes(bytes[0..4].try_into().unwrap()),
        u32::from_ne_bytes(bytes[4..8].try_into().unwrap()),
    ];
    drop(bytes);
    readback.unmap();
    result
}

fn render_named_region_previews(
    separate_datasets: bool,
    shared_brightness: bool,
    monochrome: bool,
    readable: bool,
) {
    use wgpu::util::DeviceExt;
    let output =
        starmaps_app::repository().join("datasets/performance/unified-galaxies/region-previews");
    std::fs::create_dir_all(&output).unwrap();
    let reference: Option<serde_json::Value> = separate_datasets.then(|| {
        serde_json::from_slice(&std::fs::read(output.join("great-attractor.json")).unwrap())
            .unwrap()
    });
    let instance = wgpu::Instance::new(&wgpu::InstanceDescriptor {
        backends: wgpu::Backends::METAL,
        ..Default::default()
    });
    let adapter =
        block_on(instance.request_adapter(&wgpu::RequestAdapterOptions::default())).unwrap();
    let (device, queue) =
        block_on(adapter.request_device(&wgpu::DeviceDescriptor::default())).unwrap();
    let mono_pipeline = monochrome.then(|| monochrome_density_pipeline(&device));
    let format = wgpu::TextureFormat::Rgba8Unorm;
    let mut renderer = egui_wgpu::Renderer::new(&device, format, Default::default());
    let texture = device.create_texture(&wgpu::TextureDescriptor {
        label: Some("Galaxy region preview offscreen"),
        size: wgpu::Extent3d {
            width: 1600,
            height: 1000,
            depth_or_array_layers: 1,
        },
        mip_level_count: 1,
        sample_count: 1,
        dimension: wgpu::TextureDimension::D2,
        format,
        usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_SRC,
        view_formats: &[],
    });
    let view = texture.create_view(&Default::default());
    let screen = egui_wgpu::ScreenDescriptor {
        size_in_pixels: [1600, 1000],
        pixels_per_point: 1.,
    };
    let ctx = egui::Context::default();
    let mut state = State::default();
    state.initial_home = false;
    state.depth = false;
    state.scale=200.;state.camera=map::structure_camera();state.nearby_quality=false;
    state.worker = Some(Worker::start_in(ctx.clone(), map::default_cache(), false));
    let mut cases: Vec<_> = if separate_datasets {
        vec![
            (4, "great-attractor-hecate", 1),
            (4, "great-attractor-ned", 2),
            (4, "great-attractor-glade", 4),
            (4, "great-attractor-sga", 8),
        ]
    } else {
        vec![(0, "local-group", 15), (4, "great-attractor", 15)]
    };
    if shared_brightness {
        cases.retain(|c| c.2 != 8);
    }
    let mut native_headers = std::collections::BTreeMap::new();
    let mut common_peak = 0u32;
    // Measure real GPU pixel peaks first, then render all datasets against the
    // largest measured peak. Camera, points, colours and opacity stay fixed.
    for pass in 0..if shared_brightness { 2 } else { 1 } {
        let fixed_peak = if shared_brightness && pass == 1 {
            assert!(common_peak > 0);
            Some(
                device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
                    label: Some("Shared galaxy brightness reference"),
                    contents: &common_peak.to_ne_bytes(),
                    usage: wgpu::BufferUsages::COPY_SRC,
                }),
            )
        } else {
            None
        };
        for &(region_index, filename, mask) in &cases {
            let region = map::REGIONS[region_index];
            state.target = region.target();
            state.scale = region.scale;
            state.camera = map::structure_camera();
            if let Some(r) = &reference {
                state.camera = Camera {
                    rows: serde_json::from_value(r["map"]["camera_rows"].clone()).unwrap(),
                };
                state.target = serde_json::from_value(r["map"]["target_mpc"].clone()).unwrap();
                state.scale = r["map"]["view_scale_mpc"].as_f64().unwrap();
            }
            state.mask = mask;
            state.nearest = false;
            state.local_volume = true;
            state.selected = None;
            state.detail = None;
            state.changed();
            let mut stable = 0;
            let mut captured = false;
            for frame in 0..400 {
                let out = ctx.run(
                    egui::RawInput {
                        screen_rect: Some(egui::Rect::from_min_size(
                            egui::Pos2::ZERO,
                            Vec2::new(1600., 1000.),
                        )),
                        ..Default::default()
                    },
                    |ctx| {
                        state.show(ctx, format);
                    },
                );
                let primitives = ctx.tessellate(out.shapes, out.pixels_per_point);
                for (id, delta) in &out.textures_delta.set {
                    renderer.update_texture(&device, &queue, *id, delta);
                }
                let mut encoder = device.create_command_encoder(&Default::default());
                let buffers =
                    renderer.update_buffers(&device, &queue, &mut encoder, &primitives, &screen);
                if let Some(peak) = &fixed_peak {
                    if let Some(bins) = crate::extragalactic_gpu::density_bins_for_comparison(
                        &renderer.callback_resources,
                    ) {
                        // Copy only the display normaliser after the compute pass;
                        // galaxy counts and method bins remain unchanged.
                        encoder.copy_buffer_to_buffer(peak, 0, &bins, 4, 4);
                    }
                }
                if let Some(pipeline) = &mono_pipeline {
                    if let Some(bins) = crate::extragalactic_gpu::density_bins_for_comparison(
                        &renderer.callback_resources,
                    ) {
                        let cells = (bins.size() - 8) / 20;
                        if cells > 0 {
                            let group = device.create_bind_group(&wgpu::BindGroupDescriptor {
                                label: Some("Comparison display bins"),
                                layout: &pipeline.get_bind_group_layout(0),
                                entries: &[wgpu::BindGroupEntry {
                                    binding: 0,
                                    resource: bins.as_entire_binding(),
                                }],
                            });
                            let mut pass = encoder.begin_compute_pass(&Default::default());
                            pass.set_pipeline(pipeline);
                            pass.set_bind_group(0, &group, &[]);
                            pass.dispatch_workgroups((cells as u32).div_ceil(256), 1, 1);
                        }
                    }
                }
                if readable {
                    crate::extragalactic_gpu::readable_density_for_comparison(
                        &mut renderer.callback_resources,
                        &device,
                        format,
                    );
                }
                {
                    let pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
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
                    renderer.render(&mut pass.forget_lifetime(), &primitives, &screen);
                }
                queue.submit(buffers.into_iter().chain([encoder.finish()]));
                device.poll(wgpu::PollType::wait_indefinitely()).unwrap();
                for id in &out.textures_delta.free {
                    renderer.free_texture(id);
                }
                if frame > 25 && state.ready() {
                    stable += 1;
                } else {
                    stable = 0;
                }
                if stable >= 20 {
                    assert_eq!(state.mask, mask);
                    assert_eq!(state.scene.as_ref().unwrap().mask, mask);
                    if mask & 7 != 0 {
                        assert!(state.scene.as_ref().unwrap().represented > 0);
                    } else {
                        assert_eq!(state.scene.as_ref().unwrap().represented, 0);
                    }
                    let audit = state.audit();
                    if let Some(r) = &reference {
                        for field in [
                            "camera_rows",
                            "target_mpc",
                            "view_scale_mpc",
                            "plot_rect",
                            "generation",
                            "local_volume",
                        ] {
                            assert_eq!(audit[field], r["map"][field], "Comparison changed {field}");
                        }
                    }
                    let bins = crate::extragalactic_gpu::density_bins_for_comparison(
                        &renderer.callback_resources,
                    )
                    .expect("Density pipeline did not settle");
                    let header = density_header(&device, &queue, &bins);
                    assert_eq!(
                        header[0] as u64,
                        state.scene.as_ref().unwrap().represented,
                        "GPU count changed"
                    );
                    if shared_brightness && pass == 0 {
                        common_peak = common_peak.max(header[1]);
                        native_headers.insert(mask, header);
                        println!(
                            "Measured {}: {} galaxies, peak {} per pixel",
                            map::SOURCE_LABELS[mask.trailing_zeros() as usize],
                            header[0],
                            header[1]
                        );
                        captured = true;
                        break;
                    }
                    if shared_brightness {
                        assert_eq!(header[1], common_peak, "Brightness reference was not fixed");
                        assert_eq!(
                            header[0], native_headers[&mask][0],
                            "Brightness locking changed the population"
                        );
                        let old: serde_json::Value = serde_json::from_slice(
                            &std::fs::read(output.join(format!("{filename}.json"))).unwrap(),
                        )
                        .unwrap();
                        assert_eq!(
                            audit["scene"]["represented_entries"],
                            old["map"]["scene"]["represented_entries"]
                        );
                        if monochrome {
                            let previous: serde_json::Value = serde_json::from_slice(
                                &std::fs::read(
                                    output.join(format!("{filename}-fixed-brightness.json")),
                                )
                                .unwrap(),
                            )
                            .unwrap();
                            assert_eq!(
                                common_peak as u64,
                                previous["brightness"]["reference_galaxies_per_pixel"]
                                    .as_u64()
                                    .unwrap(),
                                "Changed the previous brightness reference"
                            );
                            assert_eq!(
                                audit["scene"]["represented_entries"],
                                previous["map"]["scene"]["represented_entries"]
                            );
                        }
                    }
                    let filename = if readable {
                        format!("{filename}-readable-comparison")
                    } else if monochrome {
                        format!("{filename}-fixed-brightness-monochrome")
                    } else if shared_brightness {
                        format!("{filename}-fixed-brightness")
                    } else {
                        filename.to_string()
                    };
                    snapshot(
                        &device,
                        &queue,
                        &texture,
                        &output.join(format!("{filename}.png")),
                    );
                    let report = serde_json::json!({"region":region.label,
                    "scope":"Actual integrated map UI and catalogue cache, offscreen Metal; no native app/window",
                    "comparison":separate_datasets,
                    "dataset":if separate_datasets {map::SOURCE_LABELS[mask.trailing_zeros()as usize]}else{"All four datasets"},
                    "brightness":if shared_brightness{serde_json::json!({"mode":"fixed_shared_peak","reference_galaxies_per_pixel":common_peak,"native_dataset_peak":native_headers[&mask][1],"gpu_header":header,"opacity":if readable{1.0}else{0.8},"marker_pixels":if readable{3}else{1},"transfer":"sqrt(log(1+count)/log(1+shared_peak))","colours":if monochrome{serde_json::json!({"mode":"single_colour","rgb":if readable{vec![0.90,0.95,1.0]}else{vec![0.52,0.60,0.68]},"method_bins":"Summed per pixel for display only; catalogue data unchanged"})}else{serde_json::json!("Unchanged distance-method palette")}})}else{serde_json::json!({"mode":"automatic_per_view"})},
                    "gpu":adapter.get_info().name,"map":audit});
                    std::fs::write(
                        output.join(format!("{filename}.json")),
                        serde_json::to_vec_pretty(&report).unwrap(),
                    )
                    .unwrap();
                    println!("Saved {}", output.join(format!("{filename}.png")).display());
                    captured = true;
                    break;
                }
                std::thread::sleep(Duration::from_millis(12));
            }
            assert!(captured, "Region did not settle: {}", state.audit());
        }
    }
}

#[test]
#[ignore = "Offscreen Metal actual-data/photograph test; prepare the unified index and reconnect downloaded observations"]
fn integrated_actual_offscreen_orbit_zoom_and_detail() {
    let output = std::env::var_os("STARMAPS_CACHE_TEST_OUTPUT").map(std::path::PathBuf::from)
        .unwrap_or_else(||starmaps_app::repository().join("datasets/performance/unified-galaxies"));
    std::fs::create_dir_all(&output).unwrap();
    let instance = wgpu::Instance::new(&wgpu::InstanceDescriptor {
        backends: wgpu::Backends::METAL,
        ..Default::default()
    });
    let adapter =
        block_on(instance.request_adapter(&wgpu::RequestAdapterOptions::default())).unwrap();
    let (device, queue) =
        block_on(adapter.request_device(&wgpu::DeviceDescriptor::default())).unwrap();
    let format = wgpu::TextureFormat::Rgba8Unorm;
    let mut renderer = egui_wgpu::Renderer::new(&device, format, Default::default());
    let texture = device.create_texture(&wgpu::TextureDescriptor {
        label: Some("Integrated map offscreen test"),
        size: wgpu::Extent3d {
            width: 1600,
            height: 1000,
            depth_or_array_layers: 1,
        },
        mip_level_count: 1,
        sample_count: 1,
        dimension: wgpu::TextureDimension::D2,
        format,
        usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_SRC,
        view_formats: &[],
    });
    let target_view = texture.create_view(&Default::default());
    let ctx = egui::Context::default();
    let mut state = State::default();
    state.initial_home = false;
    state.depth = false;
    state.scale=200.;state.camera=map::structure_camera();state.nearby_quality=false;
    // Explicit local-volume exploration: a tiny target galaxy must not be
    // omitted from a 40k sample of unrelated line-of-sight background sources.
    // The full downloaded index remains the source of every placement.
    let global_overview=std::env::var_os("STARMAPS_CACHE_TEST_GLOBAL_OVERVIEW").is_some();
    state.local_volume=!global_overview;
    if global_overview {state.scale=5000.;}
    let catalogue = Store::open(&map::default_cache()).unwrap();
    let sga_key = (1u64 << 62) + 45609;
    let shape_bytes = std::fs::read(catalogue.root.join("shapes.bin")).unwrap();
    let sga_id = shape_bytes
        .chunks_exact(64)
        .find(|b| u64::from_le_bytes(b[8..16].try_into().unwrap()) == sga_key)
        .map(|b| u64::from_le_bytes(b[0..8].try_into().unwrap()))
        .expect("Missing explicit SGA/PGC link");
    drop(shape_bytes);
    drop(catalogue);
    state.worker = Some(Worker::start_in(ctx.clone(), map::default_cache(), false));
    let screen = egui_wgpu::ScreenDescriptor {
        size_in_pixels: [1600, 1000],
        pixels_per_point: 1.,
    };
    let mut focused = false;
    let mut samples = vec![];
    let mut cold = vec![];
    let mut detail_frames = 0;
    let mut sga_frames = 0;
    let mut max_loaded = 0;
    let mut max_image_bytes = 0;
    let mut max_points = 0;
    let mut max_prepared = 0;
    let mut wide_snapshot = false;
    let run_started=Instant::now();
    let mut first_map_ms=None;
    let mut first_m31_ms=None;
    let mut first_sga_ms=None;
    let mut selected_started=Instant::now();
    let mut loading_samples=vec![];
    let frame_count=if global_overview {720}else{360};
    let mut focus_frame=65;
    for frame in 0..frame_count {
        if frame >= 65 && !focused && wide_snapshot {
            if let Some(v) = state
                .named
                .iter()
                .find(|n| n.pgc == 2557)
                .and_then(|n| n.variants.iter().find(|v| v.masks & (1 << 7) != 0))
                .cloned()
            {
                focus_frame=frame;
                state.local_volume=std::env::var_os("STARMAPS_CACHE_TEST_KEEP_BACKGROUND").is_none();
                state.target = v.xyz;
                state.scale = 0.1;
                state.camera = Camera::north_up(10.6847, 41.2688);
                state.select(v.id);
                focused = true;
                selected_started=Instant::now();
            }
        }
        if focused {
            let phase = ((frame - focus_frame) % 100) as f64 / 99.;
            state.scale = if frame < focus_frame+195 {
                0.12 * (0.05_f64).powf(phase)
            } else {
                0.03 * (0.1_f64).powf(phase)
            };
            state.camera.turn(0.006, 0.001);
        } else {
            state.camera.turn(0.003, 0.001);
        }
        if focused && frame == focus_frame+125 {
            state.worker = Some(Worker::start_in(ctx.clone(), map::default_cache(), false));
            state.inflight = false;
        }
        if focused && frame == focus_frame+195 {
            selected_started=Instant::now();
            state.target = starmaps_core::icrs_direction(Some(130.792784), Some(-4.327583))
                .unwrap()
                .map(|v| v * 85.7895);
            state.camera = Camera::north_up(130.792784, -4.327583);
            state.select(sga_id);
        }
        state.changed();
        let started = Instant::now();
        let out = ctx.run(
            egui::RawInput {
                screen_rect: Some(egui::Rect::from_min_size(
                    egui::Pos2::ZERO,
                    Vec2::new(1600., 1000.),
                )),
                ..Default::default()
            },
            |ctx| {
                state.show(ctx, format);
            },
        );
        let primitives = ctx.tessellate(out.shapes, out.pixels_per_point);
        for (id, delta) in &out.textures_delta.set {
            renderer.update_texture(&device, &queue, *id, delta);
        }
        let mut encoder = device.create_command_encoder(&Default::default());
        let buffers = renderer.update_buffers(&device, &queue, &mut encoder, &primitives, &screen);
        {
            let pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: None,
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view: &target_view,
                    depth_slice: None,
                    resolve_target: None,
                    ops: wgpu::Operations {
                        load: wgpu::LoadOp::Clear(wgpu::Color::BLACK),
                        store: wgpu::StoreOp::Store,
                    },
                })],
                ..Default::default()
            });
            renderer.render(&mut pass.forget_lifetime(), &primitives, &screen);
        }
        queue.submit(buffers.into_iter().chain([encoder.finish()]));
        device.poll(wgpu::PollType::wait_indefinitely()).unwrap();
        for id in &out.textures_delta.free {
            renderer.free_texture(id);
        }
        let elapsed = started.elapsed().as_secs_f64() * 1000.;
        if first_map_ms.is_none() && state.scene.as_ref().is_some_and(|s|s.represented>0) {
            first_map_ms=Some(run_started.elapsed().as_secs_f64()*1000.);
        }
        if state.detail_pending||!state.photos.foreground_ready() {
            loading_samples.push(elapsed);
        }
        if frame < 20 {
            cold.push(elapsed);
        } else {
            samples.push(elapsed);
        }
        let audit = state.photos.audit();
        max_prepared=max_prepared.max(audit["resident_model_points_max"].as_u64().unwrap_or(0));
        let loaded = audit["resident_images"].as_u64().unwrap_or(0);
        max_loaded = max_loaded.max(loaded);
        max_image_bytes=max_image_bytes.max(audit["resident_image_bytes_estimate"].as_u64().unwrap_or(0));
        max_points = max_points.max(audit["drawn_points"].as_u64().unwrap_or(0));
        if frame >= 60 && !wide_snapshot && state.scene.is_some() {
            assert_eq!(loaded, 0, "Overview decoded photographs");
            snapshot(
                &device,
                &queue,
                &texture,
                &output.join("actual-overview.png"),
            );
            wide_snapshot = true;
        }
        if audit["drawn_points"].as_u64().unwrap_or(0) > 0 {
            if frame<focus_frame+195 && first_m31_ms.is_none(){first_m31_ms=Some(selected_started.elapsed().as_secs_f64()*1000.);}
            detail_frames += 1;
            if detail_frames == 20 {
                snapshot(&device, &queue, &texture, &output.join("actual-detail.png"));
            }
        }
        if audit["checks"].as_array().is_some_and(|c| {
            c.iter()
                .any(|c| c["render_key"].as_u64() == Some(sga_key) && c["provider"] == "sga")
        }) {
            if first_sga_ms.is_none(){first_sga_ms=Some(selected_started.elapsed().as_secs_f64()*1000.);}
            sga_frames += 1;
            if sga_frames == 20 {
                snapshot(
                    &device,
                    &queue,
                    &texture,
                    &output.join("actual-sga-detail.png"),
                );
            }
        }
        std::thread::sleep(Duration::from_millis(12));
    }
    std::fs::write(output.join("cache-debug.json"),serde_json::to_vec_pretty(&serde_json::json!({"max_prepared":max_prepared,"max_drawn":max_points,"sga_frames":sga_frames,"detail_frames":detail_frames,"map":state.audit()})).unwrap()).unwrap();
    assert!(wide_snapshot && focused);
    assert!(
        detail_frames > 20,
        "Downloaded 3D detail never appeared: {}",
        state.photos.audit()
    );
    assert!(
        max_prepared>=24_576 && max_points>500 && max_points<=48_000,
        "Selected atlas detail was not resolved: {max_points} drawn points; {}",state.photos.audit()
    );
    assert!(
        sga_frames > 10,
        "Linked downloaded SGA volume did not appear"
    );
    let limits=state.photos.audit();
    assert!(max_loaded<=limits["image_resident_budget"].as_u64().unwrap());
    assert!(max_image_bytes<=limits["image_cache_budget_bytes"].as_u64().unwrap());
    assert!(state.error.is_empty(),"{}",state.error);
    assert_eq!(
        state.photos.audit()["overview"]["requested_population_images"],
        0
    );
    samples.sort_by(f64::total_cmp);
    let n = samples.len();
    loading_samples.sort_by(f64::total_cmp);
    let report = serde_json::json!({"scope":"Actual combined catalogue, headless egui + Metal rendering/fence while orbiting and zooming into M31, reloading the index worker and preparing downloaded 3D light samples; no window or native presentation/vsync",
        "first_useful_map_ms":first_map_ms,"first_m31_detail_ms":first_m31_ms,"first_sga_detail_ms":first_sga_ms,
        "during_detail_io_frames":loading_samples.len(),"during_detail_io_p95_ms":loading_samples.get(loading_samples.len()*95/100),
        "during_detail_io_max_ms":loading_samples.last(),"warm_p99_ms":samples[n*99/100],
        "global_overview":global_overview,"local_detail_exploration":state.local_volume,"gpu":adapter.get_info().name,"frames":frame_count,"initial_frames_ms":cold,"warm_median_ms":samples[n/2],"warm_p95_ms":samples[n*95/100],"warm_max_ms":samples[n-1],
        "detail_frames":detail_frames,"sga_detail_frames":sga_frames,"max_resident_images":max_loaded,"max_resident_image_bytes":max_image_bytes,"max_drawn_points":max_points,"max_prepared_points":max_prepared,"map":state.audit()});
    std::fs::write(
        output.join("actual-offscreen-report.json"),
        serde_json::to_vec_pretty(&report).unwrap(),
    )
    .unwrap();
    println!(
        "Actual offscreen Metal: median {:.3}ms, p95 {:.3}ms, max {:.3}ms; initial max {:.3}ms; {} detail frames, {} points",
        samples[n / 2],
        samples[n * 95 / 100],
        samples[n - 1],
        report["initial_frames_ms"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| v.as_f64().unwrap())
            .fold(0., f64::max),
        detail_frames,
        max_points
    );
    assert!(
        samples[n * 95 / 100] < 16.7,
        "Warm offscreen rendering exceeded a 60Hz frame budget"
    );
    let initial_max = report["initial_frames_ms"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_f64().unwrap())
        .fold(0., f64::max);
    assert!(
        initial_max < 35.,
        "Cold map rendering reintroduced a 35 ms startup frame"
    );
}

#[test]
#[ignore = "Actual catalogue + Metal Home/navigation/slice walkthrough; uses local verified galaxy guides, no window"]
fn integrated_home_navigation_and_slices_offscreen() {
    let output=std::env::var_os("STARMAPS_GALAXY_HOME_EVIDENCE").map(std::path::PathBuf::from)
        .unwrap_or_else(|| starmaps_app::repository().join("datasets/performance/galaxy-home-ui"));
    std::fs::create_dir_all(&output).unwrap();
    let instance=wgpu::Instance::new(&wgpu::InstanceDescriptor{backends:wgpu::Backends::METAL,..Default::default()});
    let adapter=block_on(instance.request_adapter(&wgpu::RequestAdapterOptions::default())).unwrap();
    let(device,queue)=block_on(adapter.request_device(&wgpu::DeviceDescriptor::default())).unwrap();
    let format=wgpu::TextureFormat::Rgba8Unorm;let mut renderer=egui_wgpu::Renderer::new(&device,format,Default::default());
    let texture=device.create_texture(&wgpu::TextureDescriptor{label:Some("Galaxy Home walkthrough"),size:wgpu::Extent3d{width:1600,height:1000,depth_or_array_layers:1},mip_level_count:1,sample_count:1,dimension:wgpu::TextureDimension::D2,format,usage:wgpu::TextureUsages::RENDER_ATTACHMENT|wgpu::TextureUsages::COPY_SRC,view_formats:&[]});
    let target_view=texture.create_view(&Default::default());let ctx=egui::Context::default();
    let screen=egui_wgpu::ScreenDescriptor{size_in_pixels:[1600,1000],pixels_per_point:1.};
    let mut draw=|state:&mut State|{
        let started=Instant::now();let out=ctx.run(egui::RawInput{screen_rect:Some(egui::Rect::from_min_size(egui::Pos2::ZERO,Vec2::new(1600.,1000.))),..Default::default()},|ctx|{state.show(ctx,format);});
        let primitives=ctx.tessellate(out.shapes,out.pixels_per_point);
        for(id,delta)in &out.textures_delta.set{renderer.update_texture(&device,&queue,*id,delta);}
        let mut encoder=device.create_command_encoder(&Default::default());let buffers=renderer.update_buffers(&device,&queue,&mut encoder,&primitives,&screen);
        {let pass=encoder.begin_render_pass(&wgpu::RenderPassDescriptor{label:None,color_attachments:&[Some(wgpu::RenderPassColorAttachment{view:&target_view,depth_slice:None,resolve_target:None,ops:wgpu::Operations{load:wgpu::LoadOp::Clear(wgpu::Color::BLACK),store:wgpu::StoreOp::Store}})],..Default::default()});renderer.render(&mut pass.forget_lifetime(),&primitives,&screen);}
        queue.submit(buffers.into_iter().chain([encoder.finish()]));device.poll(wgpu::PollType::wait_indefinitely()).unwrap();for id in &out.textures_delta.free{renderer.free_texture(id);}
        started.elapsed().as_secs_f64()*1000.
    };
    let mut state=State::default();state.comparison.enabled=false;state.grid=true;state.guide.enabled=true;state.guide.regions=true;state.camera=presentation::home_camera();state.focus_label="Milky Way neighbourhood".into();state.worker=Some(Worker::start_in(ctx.clone(),map::default_cache(),false));
    let mut frames=vec![];let mut reports=vec![];
    for stage in 0..24{
        if stage==1{let m31=state.named.iter().find(|n|n.pgc==2557).unwrap().clone();state.focus_named(m31);}
        if stage==2{state.back();}
        if stage==3{state.evidence_settings.scientific=true;state.landmark(3);}
        if stage==4{state.landmark(6);}
        if stage==7{state.landmark(0);state.evidence_settings.scientific=true;}
        if stage==8{state.evidence_settings.scientific=false;state.landmark(4);}
        if stage==9{state.place_region(map::REGIONS[7]);}
        if stage==10{state.landmark(5);}
        if stage==11{state.landmark(1);}
        if stage==12{state.evidence_settings.readable_images=false;state.changed();}
        if stage==13 || stage==15 {state.evidence_settings.readable_images=true;state.landmark(0);}
        if stage==16 {state.place_region(map::REGIONS[4]);}
        if stage==17 {state.guide.enabled=false;}
        if stage==18 {state.guide.enabled=true;state.focus_motion_region(4);}
        if stage==19 {state.focus_motion_region(1);}
        if stage==20 {state.camera.turn(0.7,0.3);state.changed();}
        if stage==21 {state.guide.enabled=false;state.landmark(1);state.evidence_settings.scientific=true;}
        if stage==22 {state.guide.regions=false;}
        if stage==23 {state.evidence_settings.scientific=false;state.changed();}

        if stage==14 {state.camera=Camera::galaxy_face_on();state.camera.turn(0.,std::f64::consts::FRAC_PI_2);state.changed();}

        if stage==6{let m31=state.named.iter().find(|n|n.pgc==2557).unwrap().clone();state.focus_named(m31);}
        if stage==5{let lmc=state.named.iter().find(|n|n.pgc==17223).unwrap().clone();state.focus_named(lmc);}
        let deadline=Instant::now()+Duration::from_secs(30);let mut settled=0;let mut rotated=false;
        loop{
            frames.push(draw(&mut state));
            let models=match stage{0|2|7=>state.photos.ready_for(17223)&&state.photos.ready_for(3085),1|6=>state.photos.ready_for(2557),5=>state.photos.ready_for(17223),11|12=>[2557,17223,3085].iter().all(|id|state.photos.ready_for(*id)),_=>true};
            // This walkthrough verifies the named foreground objects below.
            // Distant background photographs stream independently of navigation.
            let images_ready=state.photos.foreground_ready();
            if state.ready()&&state.flight.is_none()&&models&&images_ready{settled+=1;}else{settled=0;}
            if settled>=5{
                if stage==13&&!rotated {state.camera=Camera::galaxy_face_on();state.changed();rotated=true;settled=0;}
                else if stage==15&&!rotated {state.scale*=0.35;state.camera.turn(1.,0.2);state.changed();rotated=true;settled=0;}
                else if stage==6&&!rotated{state.camera.turn(0.9,0.3);state.changed();rotated=true;settled=0;}
                else{break;}
            }
            assert!(Instant::now()<deadline,"Walkthrough stage {stage} timed out: {}",state.audit());std::thread::sleep(Duration::from_millis(12));
        }
        let file=["home.png","andromeda.png","back-home.png","structure-slice.png","observable-universe.png","lmc-tracers.png","andromeda-rotated.png","home-scientific.png","large-scale-natural.png","coma-natural.png","full-catalogue-natural.png","local-group-natural.png","local-group-physical-size.png","milky-way-face-on.png","milky-way-edge-on.png","milky-way-close.png","great-attractor-guide.png","great-attractor-guide-off.png","great-attractor-velocities.png","virgo-velocities.png","virgo-velocities-rotated.png","local-group-radial-velocities.png","local-group-bubbles-off.png","local-group-motion-off.png"][stage];snapshot(&device,&queue,&texture,&output.join(file));
        reports.push(state.audit());
        if stage==0||stage==2{
            assert!(state.home_drawn>0);assert_eq!(state.audit()["milky_way_representation"]["point_glyphs"],0);assert_eq!(state.tracers_drawn,0);assert_eq!(state.natural_clouds_drawn,0);assert!(state.labelled_objects.iter().any(|n|n=="Large Magellanic Cloud"));assert!(state.labelled_objects.iter().any(|n|n=="Small Magellanic Cloud"));
            assert!((state.view_width()-presentation::HOME_WIDTH_MPC).abs()<1e-10);assert!(!state.local_volume);
        }
        if matches!(stage,0|2|7) {
            let photos=state.photos.audit();let checks=photos["checks"].as_array().unwrap();
            let lmc=checks.iter().find(|c|c["pgc"]==17223).expect("LMC photo model must render at Home");
            let smc=checks.iter().find(|c|c["pgc"]==3085).expect("SMC photo model must render at Home");
            assert!(photos["drawn_points"].as_u64().unwrap()>100);
            assert!(lmc["model_radius"].as_f64().unwrap()>smc["model_radius"].as_f64().unwrap()*1.3,"Native LMC footprint must remain physically larger, not follow tracer scatter");
            assert!(state.grid);assert_eq!(state.audit()["navigation"]["grid_visible"],true);
            assert!(!state.evidence_settings.photo_tracers);
        }
        if stage==1 {assert_eq!(state.photos.audit()["generated_depth"], true);}
        else if stage==0 {assert_eq!(state.photos.audit()["generated_depth"], false);}
        if stage==1{
            assert_eq!(state.history.len(),1);assert_eq!(state.focus_key,Some(2557));
            assert!(state.photos.audit()["original_thumbnail_images"].as_u64().unwrap() >= 1,
                "Selected source photograph must remain resident beside the map");
        }
        if stage==4{assert!(state.evidence_settings.universe);assert_eq!(state.target,[0.;3]);assert_eq!(state.tracers_drawn,0);}
        if stage==5{assert!(!state.evidence_settings.universe);assert!(state.tracers_drawn>100);assert!(state.photos.audit()["drawn_points"].as_u64().unwrap()>100);}
        if stage==7{
            assert!(state.tracers_drawn>100);assert_eq!(state.natural_clouds_drawn,0);
            let home=&reports[0];let now=state.audit();
            assert_eq!(home["plot_rect"],now["plot_rect"],"Overlay must not resize the canvas");
            assert_eq!(home["target_mpc"],now["target_mpc"]);
            assert_eq!(home["scene"]["eligible_linked_entries"],now["scene"]["eligible_linked_entries"]);
            assert!((state.view_width()-presentation::HOME_WIDTH_MPC).abs()<1e-10);
        }
        if stage==11 {
            assert!(state.image_boost(16.)>3.);
            let checks=state.photos.audit();let checks=checks["checks"].as_array().unwrap();
            assert!(checks.iter().any(|c|c["pgc"]==2557&&c["display_size_boost"].as_f64().unwrap()<=8.&&c["model_points"].as_u64().unwrap()>=96),"Local Group must show a recognisable, dense M31, not a few dots");
            for key in [17223,3085] {
                assert!(checks.iter().any(|c|c["pgc"]==key&&c["model_points"].as_u64().unwrap()>=96),"A dense M31 must not starve the Cloud models to single points");
            }
        }
        if stage==12 {
            assert_eq!(state.image_boost(16.),1.);
            let now=state.audit();let previous=&reports[11];assert_eq!(now["target_mpc"],previous["target_mpc"]);assert_eq!(now["camera_rows"],previous["camera_rows"]);assert_eq!(now["plot_rect"],previous["plot_rect"]);assert_eq!(now["scene"]["represented_entries"],previous["scene"]["represented_entries"]);
        }
        if (13..=15).contains(&stage) {assert_eq!(state.home_drawn,1);assert_eq!(state.audit()["milky_way_representation"]["point_glyphs"],0);}
        if stage==16 {assert_eq!(state.audit()["structure_guide"]["topic"],"Attractors and cosmic flows");assert_eq!(state.audit()["structure_guide"]["measured_velocity_arrows"],0);}
        if stage==17 {let now=state.audit();let before=&reports[16];for key in ["camera_rows","plot_rect","target_mpc","view_scale_mpc","source_mask","scene"] {assert_eq!(now[key],before[key],"Guide must not alter {key}");}}

        if stage==18 || stage==19 || stage==20 {
            let motion=state.motion_audit();assert!(motion["flow_vectors"].as_u64().unwrap()>5,"Real field vectors must render: {motion}");
            assert!(motion["flow_vectors"].as_u64().unwrap()<=192);assert!(motion["radial_glyphs"].as_u64().unwrap()>0);
            assert_eq!(motion["radial_records"],204733);assert_eq!(motion["flow_nodes"],7123);
        }
        if stage==21 {assert!(state.motion_audit()["radial_glyphs"].as_u64().unwrap()>0);assert!(state.guide_audit()["region_guides_drawn"].as_u64().unwrap()>0,"Bubbles stay visible without the lesson window");}
        if stage==22 {assert_eq!(state.guide_audit()["region_guides_drawn"],0);let now=state.audit();for key in ["camera_rows","target_mpc","view_scale_mpc","source_mask","scene"]{assert_eq!(now[key],reports[21][key],"Bubble toggle must not alter {key}");}}
        if stage==23 {assert_eq!(state.motion_audit()["flow_vectors"],0);assert_eq!(state.motion_audit()["radial_glyphs"],0);}
        if (8..=12).contains(&stage) {
            let scene=state.scene.as_ref().unwrap();assert!(scene.sampled_positions);assert!(scene.items.iter().all(|i|i.record.is_some()));assert!(scene.items.len()<=map::MAX_PRIMITIVES);
            let weights:u64=scene.items.iter().map(|i|i.count as u64).sum();assert_eq!(weights,scene.represented);
            if stage==9{assert_eq!(state.focus_label,"Coma region");}
        }
        if stage==3{let slice=state.active_slice().unwrap();let scene=state.scene.as_ref().unwrap();assert_eq!(scene.slice,Some(slice.clone()));assert!(scene.items.iter().all(|i|slice.contains(i.xyz)));assert!(scene.bytes.len()/16<=map::MAX_PRIMITIVES+512);}
    }
    let mut warm=frames.iter().skip(20).copied().collect::<Vec<_>>();warm.sort_by(f64::total_cmp);let n=warm.len();
    let report=serde_json::json!({"scope":"Actual catalogue + offscreen egui/Metal including rendering/fence; no native presentation/vsync. Home guides, exact Back, M31 focus and counted structure slice. Foreground images are awaited; distant background photographs may still stream.","gpu":adapter.get_info().name,"frames":frames.len(),"warm_median_ms":warm[n/2],"warm_p95_ms":warm[n*95/100],"max_ms":frames.iter().copied().fold(0.,f64::max),"stages":reports});
    std::fs::write(output.join("walkthrough.json"),serde_json::to_vec_pretty(&report).unwrap()).unwrap();println!("Home walkthrough: {} frames, median {:.2} ms, p95 {:.2} ms",frames.len(),warm[n/2],warm[n*95/100]);
}
