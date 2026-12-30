//! Physical reference plane and readable zoom-dependent distance labels.
use super::*;

const MPC_TO_LY: f64 = 3_261_563.777_167_433;

pub(super) fn distance(mpc: f64) -> String {
    let (value, unit) = if mpc.abs() < 0.001 {
        (mpc * 1e6, "pc")
    } else if mpc.abs() < 1. {
        (mpc * 1000., "kpc")
    } else if mpc.abs() < 1000. {
        (mpc, "Mpc")
    } else {
        (mpc / 1000., "Gpc")
    };
    let number = if (value - value.round()).abs() < 1e-7 {
        format!("{value:.0}")
    } else if value.abs() >= 0.1 {
        format!("{value:.1}")
    } else {
        format!("{value:.2}")
    };
    format!("{number} {unit}")
}

pub(super) fn light_distance(mpc: f64) -> String {
    let ly = mpc * MPC_TO_LY;
    if ly >= 1e9 {
        format!("{:.2} billion ly", ly / 1e9)
    } else if ly >= 1e6 {
        format!("{:.2} million ly", ly / 1e6)
    } else if ly >= 1000. {
        format!("{:.0} thousand ly", ly / 1000.)
    } else {
        format!("{ly:.0} ly")
    }
}

pub(super) struct Metrics {
    pub step_mpc: f64,
    pub bar_mpc: f64,
    pub bar_pixels: f32,
}
pub(super) fn metrics(width_mpc: f64, width_pixels: f64) -> Metrics {
    let raw = (width_mpc * 120. / width_pixels.max(1.)).max(1e-12);
    let base = 10_f64.powf(raw.log10().floor());
    let bar_mpc = [10., 5., 2., 1.]
        .into_iter()
        .map(|n| n * base)
        .find(|&n| n <= raw * (1. + 1e-12))
        .unwrap_or(base);
    Metrics {
        step_mpc: navigation::grid_step(width_mpc),
        bar_mpc,
        bar_pixels: (bar_mpc / width_mpc * width_pixels) as f32,
    }
}

impl State {
    pub(super) fn draw_grid(
        &self,
        painter: &egui::Painter,
        rect: egui::Rect,
        project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
        labels: &mut annotations::Layout,
    ) {
        if !self.grid || self.evidence_settings.universe {
            return;
        }
        let axes = self.grid_plane.axes(&self.camera);
        let m = metrics(self.view_width(), rect.width() as f64);
        let span = m.step_mpc * 10.;
        let at = |x: f64, y: f64| {
            std::array::from_fn(|k| self.grid_origin()[k] + axes[0][k] * x + axes[1][k] * y)
        };
        let screen = |world| project(world).map(|p| rect.min + Vec2::new(p[0] as f32, p[1] as f32));
        for i in -10i32..=10 {
            for swap in [false, true] {
                let z = i as f64 * m.step_mpc;
                let (a, b) = if swap {
                    (at(-span, z), at(span, z))
                } else {
                    (at(z, -span), at(z, span))
                };
                if let Some((a, b)) =
                    overlays::clip_near(&self.camera, self.target, self.scale, a, b)
                {
                    if let (Some(a), Some(b)) = (screen(a), screen(b)) {
                        painter.line_segment(
                            [a, b],
                            egui::Stroke::new(
                                if i == 0 { 1. } else { 0.5 },
                                if i == 0 {
                                    Color32::from_rgb(50, 76, 92)
                                } else {
                                    Color32::from_rgb(24, 38, 48)
                                },
                            ),
                        );
                    }
                }
            }
        }

        // The key stays readable even when the reference plane is edge-on or
        // all of its axis tick anchors are outside the viewport.
        let height_key=self.comparison.plane_guides && self.comparison.enabled && self.selected.is_none();
        let cue_key=self.comparison.enabled && self.labels;
        let cue_height=if cue_key{16.}else{0.};
        let key_width = (rect.width() - 24.).min(365.).max(1.);
        let key = egui::Rect::from_min_size(
            egui::pos2(rect.left() + 12., rect.bottom() - if height_key {142.}else{126.} - cue_height),
            Vec2::new(key_width, if height_key {104.}else{88.} + cue_height),
        );
        labels.reserve(key.expand(8.));
        let safe = egui::Rect::from_min_max(
            rect.left_top() + Vec2::new(12., 72.),
            rect.right_bottom() - Vec2::new(12., 30.),
        );
        for axis in 0..2 {
            for i in [-1i32, 1, -2, 2, -4, 4] {
                let offset = i as f64 * m.step_mpc;
                let world = if axis == 0 {
                    at(offset, 0.)
                } else {
                    at(0., offset)
                };
                let Some(anchor) = screen(world) else {
                    continue;
                };
                // Keep the focus and its galaxy label clear.
                if anchor.distance(rect.center()) < 72. {
                    continue;
                }
                let text = format!(
                    "{} {}{}",
                    if axis == 0 { "X" } else { "Y" },
                    if i > 0 { "+" } else { "−" },
                    distance(offset.abs())
                );
                if safe.contains(anchor) {
                    labels.tick(painter,egui::Id::new(("grid-tick",self.grid_plane.label(),self.selected,self.comparison.enabled,axis,offset.to_bits())),text,anchor);
                    painter.circle_filled(anchor, 1.8, Color32::from_rgb(109,151,170));
                }
            }
        }

        painter.rect_filled(key, 5., Color32::from_black_alpha(200));
        let first = painter.layout(
            format!(
                "Grid squares: {} · {}",
                distance(m.step_mpc),
                light_distance(m.step_mpc)
            ),
            egui::FontId::proportional(12.),
            Color32::from_rgb(188, 211, 221),
            (key_width - 20.).max(1.),
        );
        painter.galley(key.min + Vec2::new(10., 7.), first, Color32::WHITE);
        let edge_on = starmaps_core::dot(axes[2], self.camera.rows[2]).abs() < 0.08;
        painter.text(
            key.min + Vec2::new(10., 32.),
            egui::Align2::LEFT_TOP,
            format!(
                "{}-aligned · {}{}",
                self.grid_plane.label(),
                if self.comparison.enabled && self.selected.is_none() {"Milky Way origin"} else {"local orbit-centre origin"},
                if edge_on { " · edge-on" } else { "" }
            ),
            egui::FontId::proportional(10.),
            Color32::from_rgb(132, 158, 173),
        );
        if height_key {painter.text(key.min+Vec2::new(10.,49.),egui::Align2::LEFT_TOP,
            "Solid above · dashed below · up to 32 nearby guides",egui::FontId::proportional(10.),Color32::from_rgb(132,158,173));}
        if cue_key {
            let y=if height_key{66.}else{49.};
            let at=key.min+Vec2::new(14.,y+5.);
            let offsets=[Vec2::new(0.,-3.),Vec2::new(3.,0.),Vec2::new(0.,3.),Vec2::new(-3.,0.)];
            for i in 0..4 {painter.line_segment([at+offsets[i],at+offsets[(i+1)%4]],(0.7,Color32::from_rgb(121,167,184)));}
            painter.text(key.min+Vec2::new(23.,y),egui::Align2::LEFT_TOP,"Tiny galaxy location · zoom for detail",egui::FontId::proportional(10.),Color32::from_rgb(132,158,173));
        }
        let start = key.left_bottom() + Vec2::new(10., -18.);
        let end = start + Vec2::new(m.bar_pixels, 0.);
        let stroke = (1.2, Color32::from_rgb(174, 199, 210));
        painter.line_segment([start, end], stroke);
        for p in [start, end] {
            painter.line_segment([p - Vec2::new(0., 4.), p + Vec2::new(0., 4.)], stroke);
        }
        painter.text(
            end + Vec2::new(10., 0.),
            egui::Align2::LEFT_CENTER,
            format!("{} at focus", distance(m.bar_mpc)),
            egui::FontId::proportional(11.),
            Color32::from_rgb(188, 211, 221),
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn grid_tick_identity_follows_a_moving_local_orbit_centre() {
        let ctx=egui::Context::default();
        let mut s=State::default();s.selected=Some(7);
        let rect=egui::Rect::from_min_size(egui::Pos2::ZERO,Vec2::new(1200.,800.));
        s.plot_rect=[0.,0.,1200.,800.];
        s.scale=navigation::scale_for_width(2.2,[1200.,800.]);
        let mut baseline=None;
        let _=ctx.run(Default::default(),|ctx| {
            let painter=ctx.layer_painter(egui::LayerId::background());
            for frame in 0..10 {
                s.target=std::array::from_fn(|k|s.target[k]+s.camera.rows[0][k]*0.001);
                let pose=s.pose();
                let mut labels=annotations::Layout::new(rect);
                s.draw_grid(&painter,rect,&|p|pose.project(p,[1200.,800.]),&mut labels);
                let mut no_motion=painter.ctx().style().as_ref().clone();no_motion.animation_time=0.;painter.ctx().set_style(no_motion);
                let placed=labels.paint(&painter,&mut annotations::Memory::default());
                let keys=placed.iter().map(|p|(p.text.clone(),p.id)).collect::<Vec<_>>();
                assert!(keys.len()>=2);
                if frame==0 {baseline=Some(keys);}else{assert_eq!(baseline.as_ref().unwrap(),&keys,"Camera-target motion must not create new grid labels every frame");}
            }
        });
    }
    #[test]
    fn grid_units_remain_readable_from_parsecs_to_gigaparsecs() {
        assert_eq!(distance(0.00001), "10 pc");
        assert_eq!(distance(0.00025), "250 pc");
        assert_eq!(distance(0.002), "2 kpc");
        assert_eq!(distance(0.05), "50 kpc");
        assert_eq!(distance(2.), "2 Mpc");
        assert_eq!(distance(2000.), "2 Gpc");
    }
    #[test]
    fn zoom_refines_grid_spacing_and_scale_bar_matches_the_focus_projection() {
        for size in [[1600., 1000.], [600., 1000.], [2200., 800.]] {
            let mut last = f64::INFINITY;
            for width in [400., 12., 2.2, 0.24, 0.05, 0.0002] {
                let m = metrics(width, size[0]);
                assert!(m.step_mpc < last);
                last = m.step_mpc;
                assert!(m.bar_pixels >= 48. - 1e-4 && m.bar_pixels <= 120. + 1e-4);
                let mut s = State::default();
                s.plot_rect = [0., 0., size[0] as f32, size[1] as f32];
                s.scale = navigation::scale_for_width(width, size);
                let ends = [-0.5, 0.5].map(|sign| {
                    s.pose()
                        .project(
                            std::array::from_fn(|k| {
                                s.target[k] + s.camera.rows[0][k] * m.bar_mpc * sign
                            }),
                            size,
                        )
                        .unwrap()
                });
                let pixels = (ends[0][0] - ends[1][0]).hypot(ends[0][1] - ends[1][1]);
                assert!((pixels - m.bar_pixels as f64).abs() < 0.0001);
            }
        }
    }
}
