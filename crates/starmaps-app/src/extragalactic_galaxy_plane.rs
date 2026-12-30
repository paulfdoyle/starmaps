//! Ground galaxy centres against a fixed Milky Way reference plane.
//! The projection is an annotation; it never replaces a catalogue position.
use super::*;
use starmaps_app::extragalactic_milky_way as milky_way;

pub(super) fn height_and_foot(
    world: [f64; 3],
    origin: [f64; 3],
    normal: [f64; 3],
) -> (f64, [f64; 3]) {
    let length = starmaps_core::dot(normal, normal).sqrt();
    let normal = normal.map(|v| v / length);
    let delta = std::array::from_fn(|k| world[k] - origin[k]);
    let height = starmaps_core::dot(delta, normal);
    (
        height,
        std::array::from_fn(|k| world[k] - height * normal[k]),
    )
}

impl State {
    pub(super) fn grid_origin(&self) -> [f64; 3] {
        if self.comparison.enabled && self.selected.is_none() {
            milky_way::centre()
        } else {
            self.target
        }
    }
    pub(super) fn reference_height(&self, world: [f64; 3]) -> (f64, [f64; 3]) {
        height_and_foot(
            world,
            milky_way::centre(),
            self.grid_plane.axes(&self.camera)[2],
        )
    }
    pub(super) fn height_fact(&self, ui: &mut egui::Ui) {
        let Some(record) = &self.selected_record else {
            return;
        };
        if self.focus_key == Some(0) {
            return;
        }
        let (h, _) = self.reference_height(record.xyz);
        ui.small(format!(
            "{} {} the Milky Way's {}-aligned plane ({})",
            grid::distance(h.abs()),
            if h >= 0. { "above" } else { "below" },
            self.grid_plane.label(),
            grid::light_distance(h.abs())
        ));
    }
    pub(super) fn draw_plane_guides(
        &mut self,
        painter: &egui::Painter,
        rect: egui::Rect,
        project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
        labels: &mut annotations::Layout,
    ) {
        self.plane_guides_drawn = 0;
        self.plane_height_checks.clear();
        if !self.comparison.enabled
            || !self.comparison.plane_guides
            || !self.grid
            || self.evidence_settings.universe
            || self.selected.is_some()
            || self.flight.is_some()
        {
            return;
        }
        let Some(scene) = self.scene.clone() else {
            return;
        };
        let named_ids = self
            .named
            .iter()
            .flat_map(|n| n.variants.iter().map(|v| v.id))
            .collect::<std::collections::HashSet<_>>();
        let anchor_ids = self
            .named
            .iter()
            .filter(|n| matches!(n.pgc, 2557 | 5818 | 17223 | 3085))
            .flat_map(|n| n.variants.iter().map(|v| v.id))
            .collect::<std::collections::HashSet<_>>();
        let mut records = scene
            .resolved
            .iter()
            .filter(|r| {
                r.shape.is_some()
                    && (named_ids.contains(&r.record.id)
                        || r.shape
                            .iter()
                            .chain(r.alternate_shape.iter())
                            .any(|s| self.photos.model_cached(s.render_key)))
            })
            .collect::<Vec<_>>();
        records.sort_by(|a, b| {
            let rank = |r: &&map::Resolved| {
                if anchor_ids.contains(&r.record.id) {
                    0
                } else if named_ids.contains(&r.record.id) {
                    1
                } else {
                    2
                }
            };
            rank(a)
                .cmp(&rank(b))
                .then_with(|| {
                    starmaps_core::dot(a.record.xyz, a.record.xyz)
                        .total_cmp(&starmaps_core::dot(b.record.xyz, b.record.xyz))
                })
                .then(a.record.id.cmp(&b.record.id))
        });
        let screen = |world| project(world).map(|p| rect.min + Vec2::new(p[0] as f32, p[1] as f32));
        let safe = rect.shrink(16.);
        let mut marked: Vec<egui::Pos2> = vec![];
        for r in records {
            // Guide the local volume at this framing, not distant foreground/
            // background projections that would span the entire overview.
            if starmaps_core::dot(r.record.xyz, r.record.xyz).sqrt()
                > self.view_width().clamp(1., 12.)
            {
                continue;
            }
            if self.plane_guides_drawn >= 32 {
                break;
            }
            let Some(top) = screen(r.record.xyz).filter(|p| safe.contains(*p)) else {
                continue;
            };
            if !anchor_ids.contains(&r.record.id) && marked.iter().any(|p| p.distance(top) < 28.) {
                continue;
            }
            let (h, foot) = self.reference_height(r.record.xyz);
            if h.abs() < 1e-10 || h.abs() > self.view_width() * 8. {
                continue;
            }
            let rim = std::array::from_fn(|k| r.record.xyz[k] + self.camera.rows[0][k] * r.radius);
            let pixels = screen(rim).map_or(0., |p| p.distance(top) * 2.);
            if pixels < 1.5 {
                continue;
            }
            let Some((a, b)) =
                overlays::clip_near(&self.camera, self.target, self.scale, r.record.xyz, foot)
            else {
                continue;
            };
            let (Some(a), Some(b)) = (screen(a), screen(b)) else {
                continue;
            };
            let colour = if h > 0. {
                Color32::from_rgb(74, 133, 132)
            } else {
                Color32::from_rgb(139, 115, 91)
            };
            if h > 0. {
                painter.line_segment([a, b], (0.7, colour));
            } else {
                let delta = b - a;
                let length = delta.length();
                // Bounded work even if the plane's foot projects far outside.
                let steps = (length / 7.).ceil().min(512.) as usize;
                for i in 0..steps {
                    let t = i as f32 / steps.max(1) as f32;
                    painter.line_segment(
                        [
                            a + delta * t,
                            a + delta * (t + 0.45 / steps.max(1) as f32).min(1.),
                        ],
                        (0.7, colour),
                    );
                }
            }
            if let Some(p) = screen(foot).filter(|p| safe.contains(*p)) {
                painter.circle_stroke(p, 2.4, (0.8, colour));
            }
            painter.circle_filled(top, 1.4, colour.gamma_multiply(1.3));
            marked.push(top);
            self.plane_guides_drawn += 1;
            self.plane_height_checks.push(serde_json::json!({"id":r.record.id,"height_mpc":h,
                "centre":r.record.xyz,"foot":foot,"reference_origin":milky_way::centre(),"plane":self.grid_plane.label(),"above":h>0.}));
            if !self.comparison.plane_labels || a.distance(b) < 32. {
                continue;
            }
            let text = format!(
                "{}{}",
                if h > 0. { "+" } else { "−" },
                grid::distance(h.abs())
            );
            labels.height(painter,egui::Id::new(("plane-height",r.record.id,self.grid_plane.label())),text,a,b);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn height_feet_are_on_the_plane_without_altering_galaxy_centres() {
        for normal in [
            starmaps_core::ICRS_TO_GALACTIC[2],
            map::structure_camera().rows[2],
        ] {
            for world in [[0.57, 0.11, 0.51], [0.02, -0.04, -0.03], [-1., 2., -3.]] {
                let original = world;
                let origin = milky_way::centre();
                let (h, foot) = height_and_foot(world, origin, normal);
                assert!(
                    starmaps_core::dot(std::array::from_fn(|k| foot[k] - origin[k]), normal).abs()
                        < 1e-8
                );
                assert!(
                    ((0..3)
                        .map(|k| (world[k] - foot[k]).powi(2))
                        .sum::<f64>()
                        .sqrt()
                        - h.abs())
                    .abs()
                        < 1e-10
                );
                assert_eq!(world, original);
            }
        }
    }
    #[test]
    fn plane_reference_does_not_follow_pan_or_the_selected_galaxy() {
        let mut s = State::default();
        let world = [0.57, 0.11, 0.51];
        let before = s.reference_height(world);
        s.target = [1., 2., 3.];
        assert_eq!(s.grid_origin(), milky_way::centre());
        s.selected = Some(12);
        s.target = world;
        assert_eq!(
            s.grid_origin(),
            world,
            "Inspection gets a labelled local grid"
        );
        assert_eq!(
            s.reference_height(world),
            before,
            "Information reports height to the stable MW plane"
        );
    }
}
