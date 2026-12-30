//! Quiet density presentation with a separate, registered coverage overview.
use eframe::egui::{self, Color32, Pos2, Rect, TextureHandle, Vec2};
use serde::Serialize;
use starmaps_app::{
    Catalogue,
    density_display::{self, Raster},
    galaxy_density::{DensityMap, MapView},
};
use std::sync::{Arc, mpsc};

type Key = (String, MapView);
#[derive(Clone, Copy, PartialEq, Serialize)]
pub enum Layer {
    Density,
    Uncertainty,
    Coverage,
}
#[derive(Clone, Copy, PartialEq, Serialize)]
pub struct Style {
    pub layer: Layer,
    pub spread: bool,
    pub smooth: bool,
    pub exposure: f64,
}
#[derive(Default)]
pub struct State {
    pending: Option<mpsc::Receiver<(Key, DensityMap)>>,
    current: Option<(Key, DensityMap)>,
    texture: Option<TextureHandle>,
    coverage_texture: Option<TextureHandle>,
    visual: Option<Raster>,
    style: Option<Style>,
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
        style: Style,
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
                    let map = starmaps_app::galaxy_density::build(
                        catalogue.galaxy.as_ref().unwrap(),
                        view,
                    );
                    let _ = send.send((key, map));
                });
                self.pending = Some(recv);
            }
            painter.text(
                rect.center(),
                egui::Align2::CENTER_CENTER,
                "Updating map…",
                egui::FontId::proportional(14.),
                Color32::from_gray(110),
            );
            return;
        }
        let map = &self.current.as_ref().unwrap().1;
        if self.style != Some(style) {
            let visual = Raster::new(map, style.spread, style.smooth, style.exposure);
            let (w, h) = (map.width * 4, map.height * 4);
            let mut pixels = Vec::with_capacity(w * h);
            for y in 0..h {
                for x in 0..w {
                    let rgb = if style.layer == Layer::Coverage {
                        density_display::coverage_colour(
                            map.coverage_fraction[(y / 4) * map.width + x / 4],
                        )
                    } else {
                        let (xx, yy) = ((x as f64 + 0.5) / 4. - 0.5, (y as f64 + 0.5) / 4. - 0.5);
                        let a = visual.sample(&visual.median, map.width, map.height, xx, yy)
                            / map.pixel_area_kpc2;
                        let b = visual.sample(&visual.spread, map.width, map.height, xx, yy)
                            / map.pixel_area_kpc2;
                        if style.layer == Layer::Uncertainty {
                            let change = if a + b > 0. {
                                (a - b).abs() / (a + b)
                            } else {
                                0.
                            };
                            density_display::sensitivity_colour(change, (a + b) / 2., visual.cap)
                        } else {
                            density_display::density_colour(
                                if style.spread { b } else { a },
                                visual.cap,
                            )
                        }
                    };
                    pixels.push(Color32::from_rgb(rgb[0], rgb[1], rgb[2]));
                }
            }
            let image = egui::ColorImage::new([w, h], pixels);
            if let Some(t) = &mut self.texture {
                t.set(image, egui::TextureOptions::NEAREST);
            } else {
                self.texture =
                    Some(ctx.load_texture("Galaxy map", image, egui::TextureOptions::NEAREST));
            }
            let coverage = map
                .coverage_fraction
                .iter()
                .map(|f| {
                    let [r, g, b] = density_display::coverage_colour(*f);
                    Color32::from_rgb(r, g, b)
                })
                .collect();
            let image = egui::ColorImage::new([map.width, map.height], coverage);
            if let Some(t) = &mut self.coverage_texture {
                t.set(image, egui::TextureOptions::NEAREST);
            } else {
                self.coverage_texture = Some(ctx.load_texture(
                    "Verified coverage",
                    image,
                    egui::TextureOptions::NEAREST,
                ));
            }
            self.visual = Some(visual);
            self.style = Some(style);
        }
        let visual = self.visual.as_ref().unwrap();
        let uv = Rect::from_min_max(Pos2::ZERO, Pos2::new(1., 1.));
        painter.image(
            self.texture.as_ref().unwrap().id(),
            rect,
            uv,
            Color32::WHITE,
        );
        let legend = Rect::from_min_size(
            Pos2::new(rect.left() + 18., rect.bottom() - 87.),
            Vec2::new(260., 69.),
        );
        painter.rect_filled(legend, 5., Color32::from_rgba_unmultiplied(6, 10, 14, 235));
        let label = match style.layer {
            Layer::Density => "Estimated sources / kpc²",
            Layer::Uncertainty => "Effect of distance uncertainty",
            Layer::Coverage => "Verified column coverage",
        };
        painter.text(
            legend.min + Vec2::new(10., 7.),
            egui::Align2::LEFT_TOP,
            label,
            egui::FontId::proportional(12.),
            Color32::from_gray(193),
        );
        for i in 0..120 {
            let t = i as f64 / 119.;
            let rgb = match style.layer {
                Layer::Coverage => density_display::coverage_colour(t),
                Layer::Uncertainty => {
                    density_display::sensitivity_colour(t, visual.cap, visual.cap)
                }
                Layer::Density => density_display::density_colour(
                    (t * density_display::ASINH_STRETCH.asinh()).sinh()
                        / density_display::ASINH_STRETCH
                        * visual.cap,
                    visual.cap,
                ),
            };
            painter.rect_filled(
                Rect::from_min_size(
                    legend.min + Vec2::new(10. + i as f32 * 2., 27.),
                    Vec2::new(2., 5.),
                ),
                0.,
                Color32::from_rgb(rgb[0], rgb[1], rgb[2]),
            );
        }
        let high = match style.layer {
            Layer::Density => format!("≥ {:.2e}", visual.cap),
            _ => "100%".into(),
        };
        painter.text(
            legend.min + Vec2::new(10., 37.),
            egui::Align2::LEFT_TOP,
            "0",
            egui::FontId::proportional(10.),
            Color32::GRAY,
        );
        painter.text(
            legend.min + Vec2::new(250., 37.),
            egui::Align2::RIGHT_TOP,
            high,
            egui::FontId::proportional(10.),
            Color32::GRAY,
        );
        let note = if style.layer == Layer::Coverage {
            "Geometric estimate · not survey completeness"
        } else if style.layer == Layer::Uncertainty {
            "Relative map change · not a confidence bound"
        } else if style.smooth {
            "Soft display · original bins available on hover"
        } else {
            "Original density bins"
        };
        painter.text(
            legend.min + Vec2::new(10., 53.),
            egui::Align2::LEFT_TOP,
            note,
            egui::FontId::proportional(10.),
            Color32::from_gray(115),
        );
        if style.layer != Layer::Coverage && rect.width() > 620. {
            let thumb_height = 142. * map.height as f32 / map.width as f32;
            let inset = Rect::from_min_size(
                Pos2::new(rect.right() - 178., rect.bottom() - thumb_height - 69.),
                Vec2::new(160., thumb_height + 51.),
            );
            painter.rect_filled(inset, 5., Color32::from_rgba_unmultiplied(6, 10, 14, 235));
            painter.text(
                inset.min + Vec2::new(9., 7.),
                egui::Align2::LEFT_TOP,
                "VERIFIED COVERAGE",
                egui::FontId::proportional(10.),
                Color32::from_gray(145),
            );
            let thumb = Rect::from_min_size(
                inset.min + Vec2::new(9., 26.),
                Vec2::new(142., thumb_height),
            );
            painter.image(
                self.coverage_texture.as_ref().unwrap().id(),
                thumb,
                uv,
                Color32::WHITE,
            );
            painter.circle_stroke(
                thumb.center(),
                2.,
                egui::Stroke::new(0.7, Color32::from_gray(180)),
            );
            painter.text(
                inset.min + Vec2::new(9., thumb_height + 34.),
                egui::Align2::LEFT_TOP,
                "Dark = missing · light = verified",
                egui::FontId::proportional(9.),
                Color32::from_gray(110),
            );
        }
        if rect.width() > 850. {
            let desired = map.view.scale_pc * 0.3;
            let length = 10_f64.powf(desired.log10().floor());
            let length = if desired / length >= 5. {
                5. * length
            } else if desired / length >= 2. {
                2. * length
            } else {
                length
            };
            let pixels = (length * map.view.factor()) as f32;
            let p = Pos2::new(rect.center().x - pixels / 2., rect.bottom() - 31.);
            painter.line_segment(
                [p, p + Vec2::new(pixels, 0.)],
                egui::Stroke::new(1., Color32::from_gray(140)),
            );
            painter.text(
                p + Vec2::new(pixels / 2., -7.),
                egui::Align2::CENTER_BOTTOM,
                format!("{:.1} kpc", length / 1000.),
                egui::FontId::proportional(10.),
                Color32::from_gray(145),
            );
        }
    }
    pub fn hover(&self, position: Pos2, rect: Rect, spread: bool) -> Option<String> {
        if !self.ready {
            return None;
        }
        let map = &self.current.as_ref()?.1;
        let x = ((position.x - rect.min.x) / rect.width() * map.width as f32).floor() as usize;
        let y = ((position.y - rect.min.y) / rect.height() * map.height as f32).floor() as usize;
        if x >= map.width || y >= map.height {
            return None;
        }
        let i = y * map.width + x;
        let support = if map.coverage_fraction[i] < 0. {
            "Outside selected distance range".into()
        } else {
            format!(
                "Approx. verified column: {:.1}% (geometric, not source completeness)",
                100. * map.coverage_fraction[i]
            )
        };
        let visual = self.visual.as_ref()?;
        let displayed = (if spread {
            visual.spread[i]
        } else {
            visual.median[i]
        }) / map.pixel_area_kpc2;
        let a = visual.median[i];
        let b = visual.spread[i];
        let displayed_change = if a + b > 0. {
            (a - b).abs() / (a + b)
        } else {
            0.
        };
        Some(format!(
            "Displayed bin: {displayed:.4e} sources / kpc²\nOriginal median bin: {:.4e}\nOriginal interval-spread bin: {:.4e}\nDisplayed distance effect: {:.1}%\nOriginal bin effect: {:.1}% (not confidence bounds)\n{support}",
            map.density(i, false),
            map.density(i, true),
            100. * displayed_change,
            100. * map.sensitivity(i)
        ))
    }
    pub fn audit(&self, spread: bool, sensitivity: bool) -> serde_json::Value {
        if !self.ready {
            return serde_json::Value::Null;
        }
        let visual = self.visual.as_ref().unwrap();
        serde_json::json!({"spread_intervals":spread,"sensitivity_view":sensitivity,"map":self.current.as_ref().map(|(_,m)|m),
            "presentation":{"version":2,"style":self.style,"display_cap":visual.cap,"median_weight":visual.median,"spread_weight":visual.spread,"support":visual.support,"sigma_cells":density_display::SIGMA_CELLS,"supersampling":4,"raw_map_unchanged":true,"coverage_inset":true,"hatching":false}})
    }
}
