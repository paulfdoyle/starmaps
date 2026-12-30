//! Optional low-opacity context, painted before the unchanged star glyphs.
use eframe::egui::{self, Color32, Rect, TextureHandle};
use starmaps_app::{
    Catalogue, density_display,
    galaxy_density::MapView,
    galaxy_overlay::{self, Overlay},
};
use std::sync::{Arc, mpsc};
type Key = (String, MapView);
#[derive(Default)]
pub struct State {
    pending: Option<mpsc::Receiver<(Key, Overlay)>>,
    current: Option<(Key, Overlay)>,
    texture: Option<TextureHandle>,
    style: Option<(bool, f64)>,
    display_weights: Vec<f64>,
    cap: f64,
    pub ready: bool,
}
impl State {
    pub fn paint(
        &mut self,
        ctx: &egui::Context,
        painter: &egui::Painter,
        rect: Rect,
        catalogue: Arc<Catalogue>,
        view: MapView,
        spread: bool,
        opacity: f64,
    ) {
        let key = (
            catalogue
                .galaxy
                .as_ref()
                .unwrap()
                .summary
                .input_sha256
                .clone(),
            view.clone(),
        );
        if let Some((completed, map)) = self.pending.as_ref().and_then(|r| r.try_recv().ok()) {
            self.pending = None;
            if completed == key {
                self.current = Some((completed, map));
                self.style = None;
            }
        }
        self.ready = self.current.as_ref().is_some_and(|(k, _)| *k == key);
        if !self.ready {
            if self.pending.is_none() {
                let (send, recv) = mpsc::channel();
                std::thread::spawn(move || {
                    let map = galaxy_overlay::build(catalogue.galaxy.as_ref().unwrap(), view);
                    let _ = send.send((key, map));
                });
                self.pending = Some(recv);
            }
            return; // Stars remain visible while the optional layer updates.
        }
        let map = &self.current.as_ref().unwrap().1;
        if self.style != Some((spread, opacity)) {
            (self.display_weights, self.cap) = galaxy_overlay::display(map, spread);
            let pixels = self
                .display_weights
                .iter()
                .map(|value| {
                    if *value <= 0. || self.cap <= 0. {
                        return Color32::TRANSPARENT;
                    }
                    let [r, g, b] = density_display::density_colour(*value, self.cap);
                    let strength = ((density_display::ASINH_STRETCH * value / self.cap).asinh()
                        / density_display::ASINH_STRETCH.asinh())
                    .clamp(0., 1.);
                    let alpha =
                        (255. * opacity.min(galaxy_overlay::MAX_OPACITY) * strength).round() as u8;
                    Color32::from_rgba_unmultiplied(r, g, b, alpha)
                })
                .collect();
            let image = egui::ColorImage::new([map.width, map.height], pixels);
            if let Some(t) = &mut self.texture {
                t.set(image, egui::TextureOptions::LINEAR);
            } else {
                self.texture = Some(ctx.load_texture(
                    "Subtle weighted context",
                    image,
                    egui::TextureOptions::LINEAR,
                ));
            }
            self.style = Some((spread, opacity));
        }
        painter.image(
            self.texture.as_ref().unwrap().id(),
            rect,
            Rect::from_min_max(egui::Pos2::ZERO, egui::Pos2::new(1., 1.)),
            Color32::WHITE,
        );
    }
    pub fn audit(&self, opacity: f64) -> serde_json::Value {
        serde_json::json!({"enabled":true,"ready":self.ready,"opacity":opacity,"max_opacity":galaxy_overlay::MAX_OPACITY,
            "projection":"star_camera_perspective","units":"relative_projected_N_over_k","stars_drawn_above":true,
            "coverage_overlay":false,"spread_intervals":self.style.map(|s|s.0),"map":if self.ready {self.current.as_ref().map(|(_,m)|m)} else {None},
            "display_weights":if self.ready {Some(&self.display_weights)}else{None},"display_cap":self.cap})
    }
}
