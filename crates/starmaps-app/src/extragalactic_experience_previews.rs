//! Review-only native egui/Metal layouts, excluded from production builds.
//! Reads existing observations/index and creates PNGs without creating a window.
use super::*;
use egui::{Align2, FontId, Pos2, Rect, RichText, Stroke};
use std::collections::{BTreeMap, HashMap};
use wgpu::util::DeviceExt;

const INK: Color32 = Color32::from_rgb(233, 239, 246);
const MUTED: Color32 = Color32::from_rgb(161, 179, 196);
const ACCENT: Color32 = Color32::from_rgb(126, 213, 230);
const SURFACE: Color32 = Color32::from_rgb(17, 26, 38);
const LINE: Color32 = Color32::from_rgb(43, 58, 73);
const BACKGROUND: Color32 = Color32::from_rgb(6, 11, 18);

#[derive(Clone, Copy, PartialEq)]
enum Page {
    Home,
    Andromeda,
    Attractor,
    Data,
}

impl Page {
    fn file(self) -> &'static str {
        match self {
            Self::Home => "01-home",
            Self::Andromeda => "02-andromeda",
            Self::Attractor => "03-great-attractor",
            Self::Data => "04-data",
        }
    }
    fn wide(self) -> bool {
        matches!(self, Self::Attractor | Self::Data)
    }
}

fn text(p: &egui::Painter, at: [f32; 2], value: impl ToString, size: f32, colour: Color32) {
    p.text(
        egui::pos2(at[0], at[1]),
        Align2::LEFT_TOP,
        value.to_string(),
        FontId::proportional(size),
        colour,
    );
}

fn area(ctx: &egui::Context, id: &str, at: [f32; 2], width: f32, f: impl FnOnce(&mut egui::Ui)) {
    egui::Area::new(egui::Id::new(id))
        .fixed_pos(egui::pos2(at[0], at[1]))
        .show(ctx, |ui| {
            ui.set_width(width);
            f(ui);
        });
}

fn button(ui: &mut egui::Ui, label: &str, selected: bool) {
    let b = egui::Button::new(RichText::new(label).size(17.).color(if selected {
        ACCENT
    } else {
        INK
    }))
    .fill(if selected {
        Color32::from_rgb(25, 55, 66)
    } else {
        SURFACE
    })
    .stroke(Stroke::new(
        1.,
        if selected {
            Color32::from_rgb(64, 112, 124)
        } else {
            LINE
        },
    ))
    .min_size(Vec2::new(80., 38.));
    let _ = ui.add(b);
}

fn shell(ctx: &egui::Context, page: Page, width_mpc: f64) {
    let p = ctx.layer_painter(egui::LayerId::background());
    p.rect_filled(
        Rect::from_min_size(Pos2::ZERO, Vec2::new(1600., 1000.)),
        0.,
        BACKGROUND,
    );
    p.rect_filled(
        Rect::from_min_size(Pos2::ZERO, Vec2::new(1600., 120.)),
        0.,
        Color32::from_rgb(13, 21, 31),
    );
    p.line_segment([egui::pos2(0., 120.), egui::pos2(1600., 120.)], (1., LINE));
    text(&p, [30., 21.], "Starmaps", 24., INK);
    text(&p, [170., 26.], "/  Galaxies", 17., MUTED);
    area(ctx, "views", [1468., 17.], 110., |ui| {
        button(ui, "Views", false)
    });
    area(ctx, "navigation", [28., 70.], 900., |ui| {
        ui.horizontal(|ui| {
            ui.spacing_mut().item_spacing.x = 9.;
            let _ = ui.add_enabled(
                page != Page::Home,
                egui::Button::new(
                    RichText::new(if page == Page::Andromeda {
                        "‹  Local Group"
                    } else {
                        "‹  Back"
                    })
                    .size(17.),
                )
                .min_size(Vec2::new(102., 38.)),
            );
            button(ui, "Home", page == Page::Home);
            button(ui, "Find…", false);
            button(ui, "Places", false);
            button(ui, "Layers", page == Page::Data);
            if page == Page::Andromeda {
                button(ui, "Information", true);
            }
        });
    });
    let focus = match page {
        Page::Home => "Orbiting: Milky Way",
        Page::Andromeda => "Orbiting: Andromeda",
        _ => "Orbiting: Great Attractor region",
    };
    text(&p, [1126., 72.], focus, 15., INK);
    let width = if width_mpc < 1. {
        format!(
            "View width: {:.0} thousand light-years",
            width_mpc * 3261.563_777
        )
    } else {
        format!(
            "View width: {:.0} million light-years",
            width_mpc * 3.261_563_777
        )
    };
    text(&p, [1126., 94.], width, 13., MUTED);
    let (title, subtitle) = match page {
        Page::Home => (
            "Our galactic neighbourhood",
            "The Milky Way and its two brightest companion galaxies.",
        ),
        Page::Andromeda => (
            "Andromeda",
            "A neighbouring spiral galaxy, seen in more detail.",
        ),
        _ => (
            "The Great Attractor",
            "Explore a region of concentrated galaxies in our cosmic neighbourhood.",
        ),
    };
    text(&p, [36., 150.], title, 30., INK);
    text(&p, [37., 193.], subtitle, 16., MUTED);
    p.line_segment([egui::pos2(28., 948.), egui::pos2(1572., 948.)], (1., LINE));
    text(
        &p,
        [34., 969.],
        "Drag to orbit   ·   Scroll to zoom   ·   Home brings you back",
        14.,
        MUTED,
    );
    let caption = if page.wide() {
        "Catalogue locations · markers show position, not galaxy size"
    } else {
        "Estimated 3D appearance · source photographs in Information"
    };
    p.text(
        egui::pos2(1567., 970.),
        Align2::RIGHT_TOP,
        caption,
        FontId::proportional(13.),
        MUTED,
    );
}

fn callout(p: &egui::Painter, at: Pos2, label: &str, offset: Vec2) {
    let end = at + offset;
    p.circle_stroke(at, 5., (1., ACCENT));
    p.line_segment([at + offset.normalized() * 9., end], (0.8, LINE));
    p.text(
        end + Vec2::new(if offset.x < 0. { -8. } else { 8. }, -8.),
        if offset.x < 0. {
            Align2::RIGHT_TOP
        } else {
            Align2::LEFT_TOP
        },
        label,
        FontId::proportional(17.),
        INK,
    );
}

fn info_panel(
    ctx: &egui::Context,
    photo: &egui::TextureHandle,
    galaxy: &starmaps_app::extragalactic::Galaxy,
) {
    let p = ctx.layer_painter(egui::LayerId::background());
    p.rect_filled(
        Rect::from_min_size(egui::pos2(1210., 140.), Vec2::new(362., 785.)),
        12.,
        SURFACE,
    );
    area(ctx, "andromeda-information", [1232., 160.], 312., |ui| {
        ui.horizontal(|ui| {
            ui.label(RichText::new("Andromeda").size(23.).strong());
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                let _ = ui.button("×");
            });
        });
        ui.label(
            RichText::new("Our nearest large galactic neighbour")
                .size(15.)
                .color(MUTED),
        );
        ui.add_space(19.);
        ui.label("A vast spiral of stars, dust and gas. Zoom out to see how much space separates it from our Milky Way.");
        ui.add_space(17.);
        for (name, value) in [
            (
                "How far away?",
                format!(
                    "{:.2} million light-years",
                    galaxy.distance_mpc * 3.261_563_777
                ),
            ),
            ("What kind?", format!("{} galaxy", galaxy.morphology)),
            (
                "Visible disc width",
                format!(
                    "About {:.0},000 light-years",
                    galaxy.physical_diameter_kpc * 3.261_563_777
                ),
            ),
        ] {
            ui.label(RichText::new(name).size(14.).color(MUTED));
            ui.label(RichText::new(value).size(18.).color(INK));
            ui.add_space(10.);
        }
        ui.add_space(4.);
        ui.label(RichText::new("Source photograph").size(14.).color(MUTED));
        ui.add(egui::Image::new((photo.id(), Vec2::splat(238.))));
        ui.label(RichText::new(&galaxy.credit).size(11.).color(MUTED));
        ui.add_space(12.);
        button(ui, "Learn about this", false);
        ui.add_space(7.);
        let _ = ui.link("Data and sources");
    });
}

fn data_panel(ctx: &egui::Context, input: &serde_json::Value, combined: usize) {
    let p = ctx.layer_painter(egui::LayerId::background());
    p.rect_filled(
        Rect::from_min_size(egui::pos2(1200., 140.), Vec2::new(372., 785.)),
        12.,
        SURFACE,
    );
    area(ctx, "catalogue-data", [1224., 159.], 322., |ui| {
        ui.horizontal(|ui| {
            ui.label(RichText::new("Data").size(24.).strong());
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                let _ = ui.button("×");
            });
        });
        ui.label(
            RichText::new("Great Attractor region")
                .size(15.)
                .color(MUTED),
        );
        ui.add_space(16.);
        ui.label(RichText::new("Catalogue layers").size(20.));
        ui.add_space(7.);
        ui.label("Include these catalogues:");
        ui.add_space(13.);
        for source in input["sources"].as_array().unwrap() {
            let mut selected = true;
            ui.checkbox(
                &mut selected,
                RichText::new(source["label"].as_str().unwrap()).size(18.),
            );
            ui.label(
                RichText::new(format!(
                    "     {} entries in this region",
                    grouped(source["entries"].as_u64().unwrap() as usize)
                ))
                .size(13.)
                .color(MUTED),
            );
            ui.add_space(6.);
        }
        ui.add_space(6.);
        ui.separator();
        ui.add_space(13.);
        ui.label(RichText::new("Compare coverage").size(20.));
        ui.add_space(8.);
        ui.label("Matched galaxies keep one position while you compare catalogues.");
        ui.add_space(12.);
        button(ui, "Step through catalogues", false);
        ui.add_space(14.);
        ui.label(
            RichText::new("Camera, scale, colour and brightness stay fixed.")
                .size(14.)
                .color(ACCENT),
        );
        ui.add_space(12.);
        ui.separator();
        ui.add_space(12.);
        ui.label(RichText::new(format!("{} linked entries", grouped(combined))).size(19.));
        ui.label(
            RichText::new(
                "Overlapping catalogues are linked where known. Some duplicates may remain.",
            )
            .size(14.)
            .color(MUTED),
        );
        ui.add_space(12.);
        let _ = ui.collapsing("Measurements, sources and coverage", |ui| {
            ui.label("Review the source measurements and identity links.");
        });
    });
}

fn grouped(value: usize) -> String {
    let s = value.to_string();
    s.chars()
        .enumerate()
        .fold(String::new(), |mut out, (i, c)| {
            if i > 0 && (s.len() - i).is_multiple_of(3) {
                out.push(',');
            }
            out.push(c);
            out
        })
}

fn candidates(state: &State, page: Page) -> Vec<(crate::galaxy_images_ui::Candidate, [f64; 3])> {
    state
        .scene
        .as_ref()
        .unwrap()
        .resolved
        .iter()
        .filter_map(|r| {
            let shape = r.shape.iter().chain(r.alternate_shape.iter()).find(|s| {
                state.photos.available(s.render_key)
                    && if page == Page::Home {
                        [17223, 3085].contains(&s.pgc)
                    } else {
                        s.pgc == 2557
                    }
            })?;
            Some((
                crate::galaxy_images_ui::Candidate {
                    pgc: shape.render_key,
                    native_pgc: Some(shape.pgc),
                    ra: shape.ra,
                    dec: shape.dec,
                    distance: Some(starmaps_core::dot(r.record.xyz, r.record.xyz).sqrt()),
                    units: "Mpc",
                    semi_major_arcmin: shape.major,
                },
                r.record.xyz,
            ))
        })
        .collect()
}

fn draw_near_scene(ctx: &egui::Context, state: &mut State, page: Page, rect: Rect) {
    let p = ctx
        .layer_painter(egui::LayerId::background())
        .with_clip_rect(rect);
    let camera = state.camera.clone();
    let target = state.target;
    let scale = state.scale;
    let size = [rect.width() as f64, rect.height() as f64];
    let project = |v| {
        starmaps_app::extragalactic_catalogue::project(&camera, v, target, size, scale, false, 60.)
    };
    state.plot_rect = [rect.min.x, rect.min.y, rect.width(), rect.height()];
    state.draw_natural_milky_way(&p, rect, &project);
    let linked = candidates(state, page);
    let centres: HashMap<_, _> = linked.iter().map(|(c, xyz)| (c.pgc, *xyz)).collect();
    let objects = linked.into_iter().map(|(c, _)| c).collect::<Vec<_>>();
    state.photos.comparison_points = true;
    let selected = if page == Page::Andromeda {
        objects.first().map(|c| c.pgc)
    } else {
        None
    };
    state.photos.draw_integrated(
        &p, rect, &camera, &objects, centres, &project, selected, false,
    );
    if page == Page::Home {
        if let Some(q) = project(starmaps_app::extragalactic_milky_way::centre()) {
            callout(
                &p,
                rect.min + Vec2::new(q[0] as f32, q[1] as f32),
                "Milky Way",
                Vec2::new(-115., -92.),
            );
        }
        for (key, name, offset) in [
            (17223, "Large Magellanic Cloud", Vec2::new(65., 30.)),
            (3085, "Small Magellanic Cloud", Vec2::new(75., -30.)),
        ] {
            if let Some(n) = state.named.iter().find(|n| n.pgc == key) {
                if let Some(q) = n
                    .variants
                    .iter()
                    .find(|v| v.masks & (1 << 7) != 0)
                    .and_then(|v| project(v.xyz))
                {
                    callout(
                        &p,
                        rect.min + Vec2::new(q[0] as f32, q[1] as f32),
                        name,
                        offset,
                    );
                }
            }
        }
        area(ctx, "home-next", [36., 837.], 360., |ui| {
            ui.label(RichText::new("Go a little further").size(14.).color(MUTED));
            button(ui, "Explore the Local Group", false);
        });
    } else {
        text(
            &p,
            [38., 899.],
            "Scroll out to return to the Local Group",
            15.,
            MUTED,
        );
    }
}

fn draw_wide_scene(
    ctx: &egui::Context,
    rect: Rect,
    bytes: Arc<Vec<u8>>,
    input: &serde_json::Value,
    format: wgpu::TextureFormat,
) {
    let camera: [[f64; 3]; 3] =
        serde_json::from_value(input["map"]["camera_rows"].clone()).unwrap();
    let target: [f64; 3] = serde_json::from_value(input["map"]["target_mpc"].clone()).unwrap();
    let scale = input["map"]["view_scale_mpc"].as_f64().unwrap();
    let mut uniforms = vec![];
    for row in camera {
        uniforms.extend(row.map(|v| v as f32));
        uniforms.push(0.);
    }
    uniforms.extend(target.map(|v| v as f32));
    uniforms.push(scale as f32);
    uniforms.extend([
        rect.width(),
        rect.height(),
        0.,
        60_f32.to_radians(),
        0.65,
        1.,
        0.,
        1.,
    ]);
    let p = ctx
        .layer_painter(egui::LayerId::background())
        .with_clip_rect(rect);
    p.add(egui_wgpu::Callback::new_paint_callback(
        rect,
        crate::extragalactic_gpu::Points {
            token: 1 << 58,
            bytes,
            uniforms,
            format,
            fast_points: false,
            density: true,
            prepare_async: None,
        },
    ));
    text(
        &p,
        [39., 860.],
        "Selected region · 104 million light-year radius",
        18.,
        INK,
    );
    text(
        &p,
        [39., 890.],
        "Gaps can reflect survey coverage. They do not always mean empty space.",
        14.,
        MUTED,
    );
    area(ctx, "wide-next", [39., 784.], 360., |ui| {
        button(ui, "Learn about this region", false)
    });
}

fn render_frame(
    ctx: &egui::Context,
    renderer: &mut egui_wgpu::Renderer,
    device: &wgpu::Device,
    queue: &wgpu::Queue,
    texture: &wgpu::Texture,
    page: Page,
    state: &mut State,
    rect: Rect,
    wide_bytes: Arc<Vec<u8>>,
    input: &serde_json::Value,
    photo: &egui::TextureHandle,
    galaxy: &starmaps_app::extragalactic::Galaxy,
    combined: usize,
    peak: &wgpu::Buffer,
    mono: &wgpu::ComputePipeline,
) {
    let format = wgpu::TextureFormat::Rgba8Unorm;
    let width = if page.wide() {
        input["map"]["view_scale_mpc"].as_f64().unwrap() * rect.width() as f64
            / (rect.width().min(rect.height()) as f64 * 0.44)
    } else {
        state.scale * rect.width() as f64 / (rect.width().min(rect.height()) as f64 * 0.44)
    };
    let out = ctx.run(
        egui::RawInput {
            screen_rect: Some(Rect::from_min_size(Pos2::ZERO, Vec2::new(1600., 1000.))),
            ..Default::default()
        },
        |ctx| {
            ctx.data_mut(|d| d.insert_temp(egui::Id::new("mw-volume-format"), format));
            shell(ctx, page, width);
            if page.wide() {
                draw_wide_scene(ctx, rect, wide_bytes.clone(), input, format);
            } else {
                draw_near_scene(ctx, state, page, rect);
            }
            if page == Page::Andromeda {
                info_panel(ctx, photo, galaxy);
            }
            if page == Page::Data {
                data_panel(ctx, input, combined);
            }
        },
    );
    let primitives = ctx.tessellate(out.shapes, out.pixels_per_point);
    for (id, delta) in &out.textures_delta.set {
        renderer.update_texture(device, queue, *id, delta);
    }
    let mut encoder = device.create_command_encoder(&Default::default());
    let screen = egui_wgpu::ScreenDescriptor {
        size_in_pixels: [1600, 1000],
        pixels_per_point: 1.,
    };
    let buffers = renderer.update_buffers(device, queue, &mut encoder, &primitives, &screen);
    if page.wide() {
        let bins =
            crate::extragalactic_gpu::density_bins_for_comparison(&renderer.callback_resources)
                .unwrap();
        encoder.copy_buffer_to_buffer(peak, 0, &bins, 4, 4);
        let group = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("Review shared display colour"),
            layout: &mono.get_bind_group_layout(0),
            entries: &[wgpu::BindGroupEntry {
                binding: 0,
                resource: bins.as_entire_binding(),
            }],
        });
        {
            let mut pass = encoder.begin_compute_pass(&Default::default());
            pass.set_pipeline(mono);
            pass.set_bind_group(0, &group, &[]);
            pass.dispatch_workgroups((((bins.size() - 8) / 20) as u32).div_ceil(256), 1, 1);
        }
        crate::extragalactic_gpu::readable_density_for_comparison(
            &mut renderer.callback_resources,
            device,
            format,
        );
    }
    let target = texture.create_view(&Default::default());
    {
        let pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
            label: Some("Native UI review, no surface/window"),
            color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                view: &target,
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
}

#[test]
#[ignore = "Generates review-only native Rust/Metal PNGs using local galaxy observations. No window/app control."]
fn native_experience_review_previews() {
    let root = starmaps_app::repository();
    let output = root.join("datasets/ui-previews/galaxy-experience-2026-12-29");
    std::fs::create_dir_all(&output).unwrap();
    let source = root.join("datasets/performance/unified-galaxies/region-previews");
    let input: serde_json::Value = serde_json::from_slice(
        &std::fs::read(source.join("great-attractor-common-distance-input.json")).unwrap(),
    )
    .unwrap();
    let mut linked: BTreeMap<u64, [u8; 16]> = BTreeMap::new();
    for entry in input["sources"].as_array().unwrap() {
        let bytes = std::fs::read(source.join(entry["points"].as_str().unwrap())).unwrap();
        let ids = std::fs::read(source.join(entry["ids"].as_str().unwrap())).unwrap();
        assert_eq!(bytes.len() / 16, ids.len() / 8);
        for (point, id) in bytes.chunks_exact(16).zip(ids.chunks_exact(8)) {
            let id = u64::from_le_bytes(id.try_into().unwrap());
            if let Some(previous) = linked.insert(id, point.try_into().unwrap()) {
                assert_eq!(previous[..12], point[..12], "Matched position changed");
            }
        }
    }
    let combined = linked.len();
    let wide_bytes = Arc::new(
        linked
            .values()
            .flat_map(|b| b.iter().copied())
            .collect::<Vec<_>>(),
    );
    let mut store = Store::open(&map::default_cache()).unwrap();
    let generation = store.manifest.generation.clone();
    let (galaxy, guide) =
        starmaps_app::extragalactic::load_single_guide(&root.join("datasets/galaxy_atlas"), 2557)
            .unwrap();
    let instance = wgpu::Instance::new(&wgpu::InstanceDescriptor {
        backends: wgpu::Backends::METAL,
        ..Default::default()
    });
    let adapter =
        block_on(instance.request_adapter(&wgpu::RequestAdapterOptions::default())).unwrap();
    let (device, queue) =
        block_on(adapter.request_device(&wgpu::DeviceDescriptor::default())).unwrap();
    let mut renderer =
        egui_wgpu::Renderer::new(&device, wgpu::TextureFormat::Rgba8Unorm, Default::default());
    let texture = device.create_texture(&wgpu::TextureDescriptor {
        label: Some("Native experience review PNGs"),
        size: wgpu::Extent3d {
            width: 1600,
            height: 1000,
            depth_or_array_layers: 1,
        },
        mip_level_count: 1,
        sample_count: 1,
        dimension: wgpu::TextureDimension::D2,
        format: wgpu::TextureFormat::Rgba8Unorm,
        usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_SRC,
        view_formats: &[],
    });
    let ctx = egui::Context::default();
    ctx.set_visuals(egui::Visuals::dark());
    ctx.style_mut(|s| {
        s.visuals.override_text_color = Some(INK);
        s.spacing.item_spacing = Vec2::new(9., 7.);
        s.spacing.button_padding = Vec2::new(14., 7.);
        s.spacing.interact_size.y = 34.;
        s.text_styles
            .insert(egui::TextStyle::Body, FontId::proportional(17.));
        s.visuals.widgets.inactive.bg_fill = SURFACE;
        s.visuals.widgets.inactive.bg_stroke = Stroke::new(1., LINE);
        s.visuals.selection.bg_fill = Color32::from_rgb(35, 91, 104);
        s.visuals.selection.stroke = Stroke::new(1., ACCENT);
        s.animation_time = 0.;
    });
    let photo = ctx.load_texture(
        "M31 verified source preview",
        egui::ColorImage::from_rgba_unmultiplied(
            [starmaps_app::extragalactic::THUMB_SIZE as usize; 2],
            &guide.preview_rgba,
        ),
        Default::default(),
    );
    let peak = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
        label: Some("Review brightness scale"),
        contents: &3_u32.to_ne_bytes(),
        usage: wgpu::BufferUsages::COPY_SRC,
    });
    let mono = monochrome_density_pipeline(&device);
    let mut state = State::default();
    state.named = Arc::new(store.named.clone());
    state
        .photos
        .use_prepared_atlas(state.named.iter().map(|n| n.pgc));
    state.manifest = Some(Arc::new(store.manifest.clone()));
    state.initial_home = false;
    state.comparison.enabled = false;
    state.comparison.plane_guides = false;
    state.evidence_settings.readable_images = false;
    state.grid = false;
    let points = starmaps_app::extragalactic_milky_way::build();
    state.home_volume = Some(Arc::new(milky_volume::build(&points)));
    state.home_points = Arc::new(points);
    let mut reports = vec![];
    for page in [Page::Home, Page::Andromeda, Page::Attractor, Page::Data] {
        let rect = Rect::from_min_max(
            egui::pos2(24., 228.),
            egui::pos2(
                if page == Page::Andromeda {
                    1186.
                } else {
                    1576.
                },
                932.,
            ),
        );
        if !page.wide() {
            state.camera = if page == Page::Home {
                presentation::home_camera()
            } else {
                let mut c = Camera::north_up(galaxy.ra_deg, galaxy.dec_deg);
                c.turn(0.26, 0.13);
                c
            };
            state.target = if page == Page::Home {
                starmaps_app::extragalactic_milky_way::centre()
            } else {
                galaxy.position()
            };
            state.scale = navigation::scale_for_width(
                if page == Page::Home { 0.19 } else { 0.085 },
                [rect.width() as f64, rect.height() as f64],
            );
            state.scene = Some(Arc::new(
                store
                    .query(&View {
                        camera: state.camera.clone(),
                        target: state.target,
                        scale: state.scale,
                        size: [rect.width() as f64, rect.height() as f64],
                        mask: 15,
                        nearest: false,
                        local_volume: false,
                        slice: None,
                        nearby_quality: false,
                    })
                    .unwrap(),
            ));
        }
        let deadline = Instant::now() + Duration::from_secs(90);
        let mut settled = 0;
        loop {
            render_frame(
                &ctx,
                &mut renderer,
                &device,
                &queue,
                &texture,
                page,
                &mut state,
                rect,
                wide_bytes.clone(),
                &input,
                &photo,
                &galaxy,
                combined,
                &peak,
                &mono,
            );
            let models = if page.wide() {
                true
            } else {
                let objects = candidates(&state, page);
                let expected = if page == Page::Home { 2 } else { 1 };
                objects.len() >= expected
                    && objects.iter().all(|(c, _)| state.photos.ready_for(c.pgc))
            };
            if models {
                settled += 1;
            } else {
                settled = 0;
            }
            if settled >= 6 {
                break;
            }
            assert!(
                Instant::now() < deadline,
                "Preview assets did not settle: {}",
                state.photos.audit()
            );
            std::thread::sleep(Duration::from_millis(20));
        }
        snapshot(
            &device,
            &queue,
            &texture,
            &output.join(format!("{}.png", page.file())),
        );
        let photo_audit = state.photos.audit();
        if !page.wide() {
            assert_eq!(photo_audit["photo_surfaces_in_3d"], 0);
            if page == Page::Andromeda {
                assert!(photo_audit["drawn_points"].as_u64().unwrap() > 10_000);
            }
        }
        reports.push(serde_json::json!({"preview":page.file(),"canvas":[rect.min.x,rect.min.y,rect.width(),rect.height()],
            "camera_rows":if page.wide(){input["map"]["camera_rows"].clone()}else{serde_json::json!(state.camera.rows)},
            "target_mpc":if page.wide(){input["map"]["target_mpc"].clone()}else{serde_json::json!(state.target)},
            "view_scale_mpc":if page.wide(){input["map"]["view_scale_mpc"].clone()}else{serde_json::json!(state.scale)},
            "photos":if page.wide(){serde_json::Value::Null}else{photo_audit}}));
        println!(
            "Created {}",
            output.join(format!("{}.png", page.file())).display()
        );
    }
    let a = image::open(output.join("03-great-attractor.png"))
        .unwrap()
        .to_rgba8();
    let b = image::open(output.join("04-data.png")).unwrap().to_rgba8();
    let mut compared = 0;
    for y in 238..930 {
        for x in 25..1190 {
            assert_eq!(
                a.get_pixel(x, y),
                b.get_pixel(x, y),
                "Data drawer changed map at {x},{y}"
            );
            compared += 1;
        }
    }
    for field in ["camera_rows", "target_mpc", "view_scale_mpc", "canvas"] {
        assert_eq!(reports[2][field], reports[3][field]);
    }
    std::fs::write(output.join("verification.json"), serde_json::to_vec_pretty(&serde_json::json!({
        "scope":"Review-only native Rust egui/Metal layouts with existing production galaxy rendering; no native window or installed-app control. Proposed controls are not integrated production workflows.",
        "gpu":adapter.get_info().name,"catalogue_generation":generation,"wide_reference":input["map"],
        "combined_linked_entries":combined,"common_colour":true,"brightness_reference_count":3,
        "unchanged_wide_map_pixels_checked":compared,"previews":reports
    })).unwrap()).unwrap();
}
