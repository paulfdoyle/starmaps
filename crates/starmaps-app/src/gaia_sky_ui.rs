//! Low-resolution radiance image behind the unchanged selectable star mesh.
use eframe::egui::{self, Color32, Pos2, Rect};
use starmaps_app::{
    earth_sky::{Snapshot, normalized},
    gaia_light::{self, SkyMap},
};
use starmaps_core::{Camera, ICRS_TO_GALACTIC, dot};

pub struct State {
    pub enabled: bool,
    pub exposure: f64,
    data: Option<SkyMap>,
    error: String,
    tried: bool,
    texture: Option<egui::TextureHandle>,
    key: Vec<u64>,
    pub checks: Vec<serde_json::Value>,
    pub render_ms: f64,
}
impl State {
    pub fn cached_bytes(&self)->usize {self.data.as_ref().map_or(0,|d|d.rgb.capacity()*12)+self.texture.as_ref().map_or(0,|t|{let [w,h]=t.size();w*h*4})}
    pub fn release_cache(&mut self){self.data=None;self.texture=None;self.key.clear();self.tried=false;self.error.clear();}
    pub fn new(enabled: bool, exposure: f64) -> Self {
        Self {
            enabled,
            exposure,
            data: None,
            error: String::new(),
            tried: false,
            texture: None,
            key: Vec::new(),
            checks: Vec::new(),
            render_ms: 0.,
        }
    }
    fn load(&mut self) {
        self.tried = true;
        match SkyMap::load(&gaia_light::default_cache()) {
            Ok(data) => {
                self.data = Some(data);
                self.error.clear();
                self.key.clear();
            }
            Err(e) => self.error = format!("{e:#}"),
        }
    }
    pub fn controls(&mut self, ui: &mut egui::Ui) {
        ui.checkbox(&mut self.enabled, "Gaia faint-star Milky Way");
        if self.enabled {
            ui.add(
                egui::Slider::new(&mut self.exposure, 0.05..=4.)
                    .logarithmic(true)
                    .text("Sky exposure"),
            );
            ui.small("Observed Gaia G>6.5 light · bright stars remain selectable");
            ui.small(
                "Illustrative colour/exposure · daylight and light pollution are not simulated",
            );
            if !self.error.is_empty() {
                ui.colored_label(
                    Color32::LIGHT_RED,
                    format!("Milky Way layer unavailable: {}", self.error),
                );
                if ui.button("Retry sky map").clicked() {
                    self.load();
                }
            }
        }
    }
    pub fn ready(&self) -> bool {
        !self.enabled || self.data.is_some()
    }
    pub fn audit(&self) -> serde_json::Value {
        serde_json::json!({"enabled":self.enabled,"ready":self.data.is_some(),"error":self.error,"exposure":self.exposure,
            "native_source_rows":self.data.as_ref().map(|d|d.manifest.native_source_rows),
            "faint_source_rows":self.data.as_ref().map(|d|&d.manifest.counts["sky_faint_rows"]),
            "bright_cut_gaia_g":6.5,"brightness_units":"observed G relative flux / steradian",
            "independent_of_3d_distance":true,"selectable_star_scene_unchanged":true,
            "projection_checks":self.checks,"last_background_render_ms":self.render_ms})
    }
    pub fn paint(
        &mut self,
        ctx: &egui::Context,
        painter: &egui::Painter,
        rect: Rect,
        camera: &Camera,
        fov: f64,
        frame: Option<&Snapshot>,
        elapsed: f64,
        ground: bool,
    ) {
        if !self.enabled {
            return;
        }
        if !self.tried {
            self.load();
        }
        let Some(data) = &self.data else {
            return;
        };
        let scale = 512. / rect.width().max(rect.height()) as f64;
        let w = (rect.width() as f64 * scale).round().max(8.) as usize;
        let h = (rect.height() as f64 * scale).round().max(8.) as usize;
        let mut key = vec![
            w as u64,
            h as u64,
            fov.to_bits(),
            self.exposure.to_bits(),
            ground as u64,
            (elapsed * 4.).floor() as i64 as u64,
        ];
        key.extend(camera.rows.iter().flatten().map(|v| v.to_bits()));
        if let Some(frame) = frame {
            key.push(frame.unix_seconds.to_bits());
            key.push(frame.observer.latitude_deg.to_bits());
            key.push(frame.observer.longitude_deg.to_bits());
        }
        if key != self.key {
            let start = std::time::Instant::now();
            self.checks.clear();
            let focal = w.max(h) as f64 / (2. * (fov.to_radians() / 2.).tan());
            let mut pixels = Vec::with_capacity(w * h);
            for y in 0..h {
                for x in 0..w {
                    let ray = normalized([
                        (x as f64 + 0.5 - w as f64 / 2.) / focal,
                        (y as f64 + 0.5 - h as f64 / 2.) / focal,
                        1.,
                    ]);
                    let world: [f64; 3] =
                        std::array::from_fn(|i| (0..3).map(|j| camera.rows[j][i] * ray[j]).sum());
                    if frame.is_some() && ground && world[2] < 0. {
                        pixels.push(Color32::from_rgb(6, 10, 14));
                        continue;
                    }
                    let icrs = if let Some(frame) = frame {
                        frame.horizontal_to_icrs(world, elapsed)
                    } else {
                        world
                    };
                    let gal = ICRS_TO_GALACTIC.map(|row| dot(row, icrs));
                    let radiance = data.sample(gal);
                    let rgb: [u8; 3] = std::array::from_fn(|c| {
                        let linear = 1.
                            - (-radiance[c] / data.manifest.sky.radiance_scale * self.exposure)
                                .exp();
                        let base = [6., 10., 14.][c] / 255.;
                        (255. * (base + 0.62 * linear.max(0.).powf(1. / 2.2)).min(1.)) as u8
                    });
                    if self.checks.len() < 12
                        && x % ((w / 4).max(1)) == 0
                        && y % ((h / 3).max(1)) == 0
                    {
                        self.checks.push(serde_json::json!({"texture_pixel":[x,y],"logical_xy":[rect.min.x+(x as f32+0.5)*rect.width()/w as f32,rect.min.y+(y as f32+0.5)*rect.height()/h as f32],"icrs":icrs,"galactic":gal,"radiance":radiance,"rgb":rgb}));
                    }
                    pixels.push(Color32::from_rgb(rgb[0], rgb[1], rgb[2]));
                }
            }
            let image = egui::ColorImage::new([w, h], pixels);
            if let Some(texture) = &mut self.texture {
                texture.set(image, egui::TextureOptions::LINEAR);
            } else {
                self.texture = Some(ctx.load_texture(
                    "Gaia faint-star radiance",
                    image,
                    egui::TextureOptions::LINEAR,
                ));
            }
            self.key = key;
            self.render_ms = start.elapsed().as_secs_f64() * 1000.;
        }
        if let Some(texture) = &self.texture {
            painter.image(
                texture.id(),
                rect,
                Rect::from_min_max(Pos2::ZERO, Pos2::new(1., 1.)),
                Color32::WHITE,
            );
        }
    }
}
