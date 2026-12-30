//! Actual comparison scene through the production UI and Metal renderer.
use super::*;
#[path = "extragalactic_label_motion_render_tests.rs"]
mod label_motion;

#[test]
#[ignore = "Renders real MW/M31/Cloud comparison, guides, approaches and returns; no native window"]
fn four_galaxy_comparison_offscreen() {
    render_overview(false);
}

#[test]
#[ignore = "Full nearby catalogue, plane heights and production Metal detail/return checks; no native window"]
fn nearby_catalogue_overview_offscreen() {
    render_overview(true);
}

#[test]
#[ignore = "Actual nearby catalogue and 144-frame temporal label/selection walkthrough; no native window"]
fn galaxy_label_motion_offscreen() {
    render_case(true,true);
}

fn render_overview(full_catalogue: bool) {
    render_case(full_catalogue,false);
}
fn render_case(full_catalogue:bool,motion_only:bool) {
    let output = starmaps_app::repository().join(if full_catalogue {
        "datasets/performance/galaxy-overview"
    } else {
        "datasets/performance/galaxy-comparison"
    });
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
        label: Some("Four galaxy comparison"),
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
    let screen = egui_wgpu::ScreenDescriptor {
        size_in_pixels: [1600, 1000],
        pixels_per_point: 1.,
    };
    let mut draw = |state: &mut State| {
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
    };
    let mut s = State::default();
    s.comparison.catalogue = full_catalogue;
    s.worker = Some(Worker::start_in(ctx.clone(), map::default_cache(), false));
    let mut reports: Vec<serde_json::Value> = vec![];
    let mut baseline = None;
    let mut centres = None;
    let mut stages = vec![
        "comparison.png",
        "comparison-distances.png",
        "andromeda.png",
        "andromeda-rotated.png",
        "back-comparison.png",
        "milky-way-clouds.png",
        "large-cloud.png",
        "large-cloud-rotated.png",
        "small-cloud.png",
        "milky-way.png",
    ];
    if full_catalogue {
        stages.extend([
            "nearby-galaxies.png",
            "triangulum.png",
            "back-nearby.png",
            "nearby-rotated.png",
        ]);
    }
    for (stage, file) in stages.into_iter().enumerate().filter(|(stage,_)|!motion_only || *stage==10) {
        match stage {
            1 => {
                baseline = Some(s.pose());
                centres = Some(s.named.clone());
                s.comparison.distances = true;
                s.comparison.sizes = true;
            }
            2 => {
                s.focus_named(s.place_galaxy(2557).unwrap());
            }
            3 => {
                s.camera.turn(1.1, 0.5);
                s.changed();
            }
            4 => s.back(),
            5 => s.landmark(0),
            6 => {
                s.focus_named(s.place_galaxy(17223).unwrap());
            }
            7 => {
                s.camera.turn(1.3, 0.4);
                s.changed();
            }
            8 => {
                s.back();
                if let Some(f) = &s.flight {
                    s.camera = f.to.camera.clone();
                    s.target = f.to.target;
                    s.scale = f.to.scale;
                }
                s.flight = None;
                s.focus_named(s.place_galaxy(3085).unwrap());
            }
            9 => {
                let mw = starmaps_app::extragalactic_milky_way::centre();
                let radius = starmaps_app::extragalactic_milky_way::RADIUS_MPC;
                s.focus(
                    Record {
                        xyz: mw,
                        radius,
                        id: u64::MAX,
                        locator: 0,
                        masks: 0,
                        source: 0,
                        method: 0,
                        nearest: false,
                        members: 0,
                    },
                    "Milky Way".into(),
                    Some(0),
                    radius,
                );
            }
            10 => {
                s.landmark(2);
            }
            11 => {
                s.focus_named(s.place_galaxy(5818).unwrap());
            }
            12 => s.back(),
            13 => {
                s.camera.turn(0.7, 0.2);
                s.changed();
            }
            _ => {}
        }
        let deadline = Instant::now() + Duration::from_secs(60);
        let mut settled = 0;
        loop {
            draw(&mut s);
            let models = if stage <= 1 || stage == 4 {
                [2557, 17223, 3085].iter().all(|id| s.photos.ready_for(*id))
            } else {
                s.focus_key
                    .is_none_or(|key| key == 0 || s.photos.ready_for(key))
            };
            if s.ready() && s.flight.is_none() && models && !s.annotation_memory.animating {
                settled += 1;
            } else {
                settled = 0;
            }
            if settled >= 5 {
                break;
            }
            assert!(
                Instant::now() < deadline,
                "Comparison stage {stage}: {}",
                s.audit()
            );
            std::thread::sleep(Duration::from_millis(12));
        }
        assert_eq!(s.quiet_comparison(), !full_catalogue);
        assert!(
            s.grid,
            "Reference grid must survive every approach, rotation and return"
        );
        assert!(!s.depth);
        assert_eq!(s.image_boost(16.), 1.);
        let audit = s.audit();
        assert!(audit["navigation"]["grid_step_mpc"].as_f64().unwrap() > 0.);
        assert!(
            !audit["navigation"]["grid_spacing_label"]
                .as_str()
                .unwrap()
                .starts_with("0 ")
        );
        if stage == 2 {
            assert!(
                audit["navigation"]["grid_step_mpc"].as_f64().unwrap()
                    < reports[0]["navigation"]["grid_step_mpc"].as_f64().unwrap(),
                "Approach must refine physical spacing"
            );
        }
        // Production placement audit includes names, axis ticks and heights,
        // even in the crowded MW/Clouds cluster and after rotating/returning.
        for (i,a) in s.annotation_checks.iter().enumerate() {
            let bounds=|v:&serde_json::Value|egui::Rect::from_min_max(
                egui::pos2(v["bounds"][0].as_f64().unwrap() as f32,v["bounds"][1].as_f64().unwrap() as f32),
                egui::pos2(v["bounds"][2].as_f64().unwrap() as f32,v["bounds"][3].as_f64().unwrap() as f32));
            for b in &s.annotation_checks[i+1..] {
                assert!(!bounds(a).expand(4.).intersects(bounds(b)),"Stage {stage}: {} overlaps {}",a["text"],b["text"]);
            }
        }
        if matches!(stage,0|1|4|10|12|13) {
            for name in ["Milky Way","Andromeda · M31","Triangulum · M33","Large Magellanic Cloud","Small Magellanic Cloud"] {
                // A named anchor may be off-screen after the orbit; if it is
                // visible, the main Local Group / nearby frames keep its label.
                if matches!(stage,0|1|4|10|12) {
                    assert!(s.labelled_objects.iter().any(|n|n==name),"Stage {stage} missing readable anchor {name}: {:?}",s.labelled_objects);
                }
            }
        }
        let checks = audit["photos"]["checks"].as_array().unwrap();
        if full_catalogue && matches!(stage, 0 | 1 | 4 | 10 | 12 | 13) {
            assert!(s.scene.as_ref().unwrap().resolved.len() > 4);
            assert!(
                s.plane_guides_drawn > 0,
                "Nearby galaxies need grounding guides"
            );
            assert!(s.plane_guides_drawn <= 32);
            if stage==0 {
                let m31=s.place_galaxy(2557).unwrap();
                let id=m31.variants.iter().find(|v|v.masks&(1<<(s.mask&7))!=0).unwrap().id;
                assert!(s.plane_height_checks.iter().any(|c|c["id"]==id),"M31 grounding must not be crowded out by tiny centres near Home");
            }
            for check in &s.plane_height_checks {
                let a =
                    |key: &str| std::array::from_fn::<_, 3, _>(|k| check[key][k].as_f64().unwrap());
                let centre = a("centre");
                let foot = a("foot");
                let origin = a("reference_origin");
                let normal = s.grid_plane.axes(&s.camera)[2];
                assert!(
                    starmaps_core::dot(std::array::from_fn(|k| foot[k] - origin[k]), normal).abs()
                        < 1e-8
                );
                assert!(
                    ((0..3)
                        .map(|k| (centre[k] - foot[k]).powi(2))
                        .sum::<f64>()
                        .sqrt()
                        - check["height_mpc"].as_f64().unwrap().abs())
                    .abs()
                        < 1e-8
                );
            }
        }
        if full_catalogue && matches!(stage, 2 | 6 | 8 | 11) {
            let selected = s.photos.audit()["checks"]
                .as_array()
                .unwrap()
                .iter()
                .find(|c| c["pgc"] == s.focus_key.unwrap() || c["reviewed_pgc_link"] == s.focus_key.unwrap())
                .cloned();
            assert!(
                selected
                    .as_ref()
                    .is_some_and(|c| c["model_points"].as_u64().unwrap() >= 24_576),
                "Background galaxies must not starve selected detail: {selected:?}"
            );
        }
        assert!(checks.iter().all(|c| c["display_size_boost"] == 1.));
        assert_eq!(
            audit["photos"]["photo_surfaces_in_3d"]
                .as_u64()
                .unwrap_or(0),
            0
        );
        if stage == 0 {
            assert_eq!(s.target, starmaps_app::extragalactic_milky_way::centre());
            assert!((s.view_width() - comparison::WIDTH_MPC).abs() < 1e-10);
            assert!(s.home_light_points > 100);
            for key in [2557, 17223, 3085] {
                assert!(
                    checks.iter().any(|c| c["pgc"] == key),
                    "Missing {key}: {checks:?}"
                );
            }
        }
        if stage == 1 {
            assert_eq!(s.pose().target, baseline.as_ref().unwrap().target);
            assert_eq!(s.pose().camera.rows, baseline.as_ref().unwrap().camera.rows);
            assert_eq!(s.mask, 15);
        }
        if stage == 4 {
            let b = baseline.as_ref().unwrap();
            assert_eq!(s.target, b.target);
            assert_eq!(s.camera.rows, b.camera.rows);
            assert_eq!(s.scale, b.scale);
        }
        if let Some(named) = &centres {
            for key in [2557, 17223, 3085] {
                let before = named.iter().find(|n| n.pgc == key).unwrap();
                let now = s.place_galaxy(key).unwrap();
                assert_eq!(before.variants[0].xyz, now.variants[0].xyz);
            }
        }
        if matches!(stage, 2 | 6 | 8) {
            assert!(s.selected_record.is_some());
            assert!(s.inspector_open);
            assert!(s.detail.is_some(), "Selected native details must resolve");
            assert!(
                audit["photos"]["original_thumbnail_images"]
                    .as_u64()
                    .unwrap()
                    > 0
            );
        }
        snapshot(&device, &queue, &texture, &output.join(file));
        reports.push(audit);
    }
    if full_catalogue {label_motion::walkthrough(&mut s,&mut draw,&device,&queue,&texture,&output);}
    std::fs::write(
        output.join(if motion_only{"label-motion-initial.json"}else{"verification.json"}),
        serde_json::to_vec_pretty(&reports).unwrap(),
    )
    .unwrap();
}
