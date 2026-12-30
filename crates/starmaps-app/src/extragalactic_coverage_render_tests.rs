//! Standalone comparison canvas: retains the previous preview's exact viewport
//! even when the live app UI changes. Uses its real GPU accumulation pipeline.
//! No native window, application bundle, map cache or catalogue is modified.
use super::*;

#[test]
#[ignore = "Offscreen shared-distance coverage blink; first run build_galaxy_coverage_comparison.py"]
fn integrated_great_attractor_common_distance_comparison() {
    use wgpu::util::DeviceExt;
    let output = starmaps_app::repository()
        .join("datasets/performance/unified-galaxies/region-previews");
    let input: serde_json::Value = serde_json::from_slice(
        &std::fs::read(output.join("great-attractor-common-distance-input.json")).unwrap(),
    ).unwrap();
    let geometry = &input["map"];
    let camera: [[f64; 3]; 3] = serde_json::from_value(geometry["camera_rows"].clone()).unwrap();
    let target: [f64; 3] = serde_json::from_value(geometry["target_mpc"].clone()).unwrap();
    let rect_values: [f32; 4] = serde_json::from_value(geometry["plot_rect"].clone()).unwrap();
    let rect = egui::Rect::from_min_size(
        egui::pos2(rect_values[0], rect_values[1]), Vec2::new(rect_values[2], rect_values[3]));
    let scale = geometry["view_scale_mpc"].as_f64().unwrap() as f32;
    let reference = input["brightness"]["reference_galaxies_per_pixel"].as_u64().unwrap() as u32;
    assert_eq!(reference, 3, "Keep the previous brighter comparison's scale");
    assert_eq!(input["brightness"]["marker_pixels"], 3);
    assert_eq!(input["brightness"]["opacity"], 1.0);
    assert_eq!(input["brightness"]["colours"]["rgb"], serde_json::json!([0.90, 0.95, 1.0]));
    let instance = wgpu::Instance::new(&wgpu::InstanceDescriptor {
        backends: wgpu::Backends::METAL, ..Default::default()
    });
    let adapter = block_on(instance.request_adapter(&wgpu::RequestAdapterOptions::default())).unwrap();
    let (device, queue) = block_on(adapter.request_device(&wgpu::DeviceDescriptor::default())).unwrap();
    let format = wgpu::TextureFormat::Rgba8Unorm;
    let mut renderer = egui_wgpu::Renderer::new(&device, format, Default::default());
    let mono_pipeline = monochrome_density_pipeline(&device);
    let fixed_peak = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
        label: Some("Unchanged comparison brightness reference"),
        contents: &reference.to_ne_bytes(), usage: wgpu::BufferUsages::COPY_SRC,
    });
    let texture = device.create_texture(&wgpu::TextureDescriptor {
        label: Some("Common-distance coverage comparison"),
        size: wgpu::Extent3d { width: 1600, height: 1000, depth_or_array_layers: 1 },
        mip_level_count: 1, sample_count: 1, dimension: wgpu::TextureDimension::D2, format,
        usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_SRC,
        view_formats: &[],
    });
    let view = texture.create_view(&Default::default());
    let screen = egui_wgpu::ScreenDescriptor { size_in_pixels: [1600, 1000], pixels_per_point: 1. };
    let ctx = egui::Context::default();
    for source in input["sources"].as_array().unwrap() {
        let label = source["label"].as_str().unwrap();
        let mask = source["mask"].as_u64().unwrap();
        let expected = source["entries"].as_u64().unwrap();
        let bytes = Arc::new(std::fs::read(output.join(source["points"].as_str().unwrap())).unwrap());
        assert_eq!(bytes.len() as u64, expected * 16);
        assert_eq!(std::fs::metadata(output.join(source["ids"].as_str().unwrap())).unwrap().len(), expected * 8);
        let mut uniforms = vec![];
        for row in camera { uniforms.extend(row.map(|v| v as f32)); uniforms.push(0.); }
        uniforms.extend(target.map(|v| v as f32)); uniforms.push(scale);
        uniforms.extend([rect.width(), rect.height(), 0., 60_f32.to_radians(), 0.65, 0.8, 0., 1.]);
        let mut native_header = [0; 2];
        let mut final_header = [0; 2];
        for frame in 0..5 {
            let out = ctx.run(egui::RawInput {
                screen_rect: Some(egui::Rect::from_min_size(egui::Pos2::ZERO, Vec2::new(1600., 1000.))),
                ..Default::default()
            }, |ctx| {
                let painter = ctx.layer_painter(egui::LayerId::background());
                painter.rect_filled(egui::Rect::from_min_size(egui::Pos2::ZERO, Vec2::new(1600., 1000.)), 0., Color32::from_rgb(6, 10, 16));
                painter.rect_filled(egui::Rect::from_min_size(egui::Pos2::ZERO, Vec2::new(260., 1000.)), 0., Color32::from_rgb(28, 28, 28));
                painter.text(egui::pos2(270., 8.), egui::Align2::LEFT_TOP,
                    "Great Attractor · shared distances · catalogue coverage", egui::FontId::proportional(20.), Color32::from_rgb(220, 232, 241));
                painter.add(egui_wgpu::Callback::new_paint_callback(rect, crate::extragalactic_gpu::Points {
                    token: (1 << 61) + mask, bytes: bytes.clone(), uniforms: uniforms.clone(), format,
                    fast_points: false, density: true, prepare_async: None,
                }));
                painter.text(egui::pos2(270., 975.), egui::Align2::LEFT_TOP,
                    format!("{label}: {expected} entries · fixed 32 Mpc radius · bright 3 px markers · same camera, colour and count scale"),
                    egui::FontId::proportional(13.), Color32::from_rgb(203, 215, 228));
                egui::Area::new(egui::Id::new("coverage-sidebar")).fixed_pos(egui::pos2(8., 8.)).show(ctx, |ui| {
                    ui.set_width(244.);
                    ui.heading("Integrated galaxy map");
                    ui.label("Great Attractor comparison");
                    ui.add_space(12.);
                    for (bit, name) in [(1, "HECATE"), (2, "NED-LVS"), (4, "GLADE+")] {
                        let mut checked = mask == bit;
                        ui.checkbox(&mut checked, name);
                    }
                    ui.separator();
                    ui.heading(label);
                    ui.label(format!("{expected} entries in view"));
                    ui.label(format!("{} explicitly linked", source["linked_entries"]));
                    ui.label(format!("{} currently unmatched", source["unmatched_entries"]));
                    ui.add_space(12.);
                    ui.strong("One position per linked galaxy");
                    ui.label("Choose the distance once from the combined data, then blink catalogue membership.");
                    ui.label("Matched galaxies stay in the same place.");
                    ui.add_space(12.);
                    ui.label("Unmatched entries retain their available distance. Some may be unrecognised duplicates.");
                    ui.separator();
                    ui.label("Fixed camera and centre");
                    ui.label("Fixed 32 Mpc view radius");
                    ui.label("Fixed colour and brightness");
                    ui.small("Marker size is for visibility; it is not the physical size of a galaxy.");
                    ui.add_space(12.);
                    ui.small("Standalone offscreen comparison. Native measurements and the installed app are unchanged.");
                });
            });
            let primitives = ctx.tessellate(out.shapes, out.pixels_per_point);
            for (id, delta) in &out.textures_delta.set { renderer.update_texture(&device, &queue, *id, delta); }
            let mut encoder = device.create_command_encoder(&Default::default());
            let buffers = renderer.update_buffers(&device, &queue, &mut encoder, &primitives, &screen);
            let bins = crate::extragalactic_gpu::density_bins_for_comparison(&renderer.callback_resources).unwrap();
            if frame > 0 { encoder.copy_buffer_to_buffer(&fixed_peak, 0, &bins, 4, 4); }
            let group = device.create_bind_group(&wgpu::BindGroupDescriptor {
                label: Some("Common-colour coverage bins"), layout: &mono_pipeline.get_bind_group_layout(0),
                entries: &[wgpu::BindGroupEntry { binding: 0, resource: bins.as_entire_binding() }],
            });
            {
                let mut pass = encoder.begin_compute_pass(&Default::default());
                pass.set_pipeline(&mono_pipeline); pass.set_bind_group(0, &group, &[]);
                pass.dispatch_workgroups((((bins.size() - 8) / 20) as u32).div_ceil(256), 1, 1);
            }
            crate::extragalactic_gpu::readable_density_for_comparison(&mut renderer.callback_resources, &device, format);
            {
                let pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                    label: None,
                    color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                        view: &view, depth_slice: None, resolve_target: None,
                        ops: wgpu::Operations { load: wgpu::LoadOp::Clear(wgpu::Color::BLACK), store: wgpu::StoreOp::Store },
                    })], ..Default::default()
                });
                renderer.render(&mut pass.forget_lifetime(), &primitives, &screen);
            }
            queue.submit(buffers.into_iter().chain([encoder.finish()]));
            device.poll(wgpu::PollType::wait_indefinitely()).unwrap();
            for id in &out.textures_delta.free { renderer.free_texture(id); }
            let header = density_header(&device, &queue, &bins);
            assert_eq!(header[0] as u64, expected, "GPU changed {label} coverage count");
            if frame == 0 { native_header = header; }
            else { assert_eq!(header[1], reference, "Brightness scale changed"); }
            final_header = header;
        }
        let filename = format!("great-attractor-{}-common-distance-readable", source["key"].as_str().unwrap());
        snapshot(&device, &queue, &texture, &output.join(format!("{filename}.png")));
        let mut audit = geometry.clone();
        audit["source_mask"] = serde_json::json!(mask);
        audit["scene"] = serde_json::json!({"represented_entries":expected,"draw_instances":expected,
            "eligible_linked_entries":source["global_reference_membership"],"resolved_shapes":0,
            "coarse_positions_approximate":false});
        let mut brightness = input["brightness"].clone();
        brightness["native_dataset_peak"] = serde_json::json!(native_header[1]);
        brightness["gpu_header"] = serde_json::json!(final_header);
        brightness["saturates_above_reference"] = serde_json::json!(true);
        let report = serde_json::json!({"region":"Norma / Great Attractor region","dataset":label,
            "scope":"Standalone fixed-viewport offscreen Metal comparison using the real map density pipeline; no native app/window",
            "gpu":adapter.get_info().name,"map":audit,"brightness":brightness,
            "distance_policy":input["distance_policy"],"membership":source});
        std::fs::write(output.join(format!("{filename}.json")), serde_json::to_vec_pretty(&report).unwrap()).unwrap();
        println!("Saved {label}: {expected} entries, native pixel peak {}", native_header[1]);
    }
}
