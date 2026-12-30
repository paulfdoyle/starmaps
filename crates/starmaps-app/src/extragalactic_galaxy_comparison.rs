//! A quiet, physical-scale first scene. Catalogue coordinates are never changed.
use super::*;
use starmaps_app::extragalactic_milky_way as milky_way;

pub(super) const WIDTH_MPC: f64 = 2.2;
pub(super) const ANCHORS: [u64; 3] = [2557, 17223, 3085];

#[derive(Clone, Debug)]
pub(super) struct Comparison {
    pub enabled: bool,
    pub catalogue: bool,
    pub distances: bool,
    pub sizes: bool,
    pub plane_guides: bool,
    pub plane_labels: bool,
}
impl Default for Comparison {
    fn default() -> Self {
        Self {
            enabled: true,
            catalogue: true,
            distances: false,
            sizes: false,
            plane_guides: true,
            plane_labels: true,
        }
    }
}
pub(super) fn light_distance(mpc: f64) -> String {
    let mly = mpc * 3.261_563_777;
    if mly < 1. {
        format!("{:.0} thousand light-years", mly * 1000.)
    } else {
        format!("{mly:.2} million light-years")
    }
}
/// Put M31 laterally from the Milky Way, rather than looking down their
/// separation vector. This is a camera composition, not a coordinate transform.
pub(super) fn camera() -> Camera {
    let a = 10.6847_f64.to_radians();
    let d = 41.2688_f64.to_radians();
    let line = [d.cos() * a.cos(), d.cos() * a.sin(), d.sin()];
    let east = [-a.sin(), a.cos(), 0.];
    let north = [-d.sin() * a.cos(), -d.sin() * a.sin(), d.cos()];
    let cross = |a: [f64; 3], b: [f64; 3]| {
        [
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        ]
    };
    let unit = |v: [f64; 3]| {
        let norm = starmaps_core::dot(v, v).sqrt();
        v.map(|x| x / norm)
    };
    let disc = starmaps_app::extragalactic_structure::disc(2557).unwrap();
    let deproject = |v: [f64; 3]| {
        let depth = disc.mean_depth(v, a.to_degrees(), d.to_degrees());
        std::array::from_fn(|k| v[k] + line[k] * depth)
    };
    let normal = unit(cross(deproject(east), deproject(north)));
    let galactic_north = starmaps_core::galactic_to_icrs([0., 0., 1.]);
    let sign = if starmaps_core::dot(normal, galactic_north) < 0. {
        -1.
    } else {
        1.
    };
    // Share an oblique view of the two supported disc planes, while retaining
    // lateral separation. Rotation changes the camera only.
    let forward = unit(std::array::from_fn(|k| {
        normal[k] + galactic_north[k] * sign * 0.8
    }));
    let along = starmaps_core::dot(line, forward);
    let right = unit(std::array::from_fn(|k| line[k] - forward[k] * along));
    let down = cross(forward, right);
    Camera {
        rows: [right, down, forward],
    }
}

impl State {
    pub(super) fn quiet_comparison(&self) -> bool {
        self.comparison.enabled && !self.comparison.catalogue && !self.evidence_settings.universe
    }
    pub(super) fn comparison_allows(&self, key: Option<u64>) -> bool {
        !self.quiet_comparison()
            || key.is_some_and(|k| ANCHORS.contains(&k) || Some(k) == self.focus_key)
    }
    pub(super) fn compare_galaxies(&mut self) {
        self.landmark(1);
        self.comparison.enabled = true;
        self.comparison.catalogue = true;
        self.guide.enabled = false;
        self.focus_label = "Local Group neighbourhood".into();
        self.framing_width = Some(WIDTH_MPC);
        self.animate(starmaps_app::extragalactic_camera::Pose {
            camera: camera(),
            target: milky_way::centre(),
            scale: navigation::scale_for_width(WIDTH_MPC, self.viewport_size()),
            perspective: 1.,
        });
    }
    pub(super) fn back_label(&self) -> String {
        self.history
            .last()
            .map_or_else(|| "Back".into(), |b| format!("Back to {}", b.label))
    }
    pub(super) fn show_galaxy_search(&mut self, ctx: &egui::Context) {
        if !self.search_open {
            return;
        }
        let mut open = true;
        let mut chosen = None;
        egui::Window::new("Find a galaxy")
            .open(&mut open)
            .collapsible(false)
            .resizable(true)
            .default_width(430.)
            .show(ctx, |ui| {
                let field = ui.add(
                    egui::TextEdit::singleline(&mut self.query)
                        .desired_width(f32::INFINITY)
                        .hint_text("Andromeda, M31, LMC, PGC…"),
                );
                if self.search_focus {
                    field.request_focus();
                    self.search_focus = false;
                }
                let query = self.query.trim().to_ascii_lowercase();
                let matches = self
                    .named
                    .iter()
                    .filter(|n| {
                        query.is_empty()
                            || n.label.to_ascii_lowercase().contains(&query)
                            || n.pgc.to_string() == query
                            || n.aliases
                                .iter()
                                .any(|a| a.to_ascii_lowercase().contains(&query))
                    })
                    .collect::<Vec<_>>();
                ui.small(format!("{} named galaxies", matches.len()));
                egui::ScrollArea::vertical()
                    .max_height(330.)
                    .show(ui, |ui| {
                        for n in matches.iter().take(80) {
                            let variant = n
                                .variants
                                .iter()
                                .find(|v| v.masks & (1 << (self.mask & 7)) != 0);
                            let distance = variant
                                .map(|v| light_distance(starmaps_core::dot(v.xyz, v.xyz).sqrt()));
                            if ui
                                .add_enabled(
                                    variant.is_some(),
                                    egui::Button::new(format!(
                                        "{}\n{}",
                                        n.label,
                                        distance.unwrap_or("No 3D distance in enabled data".into())
                                    ))
                                    .min_size(Vec2::new(ui.available_width(), 42.)),
                                )
                                .clicked()
                            {
                                chosen = Some((*n).clone());
                            }
                        }
                        if matches.is_empty() {
                            ui.label(
                                "No matching name or alias. Try a catalogue ID or another name.",
                            );
                        }
                        if matches.len() > 80 {
                            ui.small("Showing the first 80. Type more to narrow the results.");
                        }
                    });
                if ctx.input(|i| i.key_pressed(egui::Key::Enter)) {
                    chosen = matches
                        .iter()
                        .find(|n| {
                            n.variants
                                .iter()
                                .any(|v| v.masks & (1 << (self.mask & 7)) != 0)
                        })
                        .map(|n| (*n).clone());
                }
            });
        self.search_open = open && !ctx.input(|i| i.key_pressed(egui::Key::Escape));
        if let Some(n) = chosen {
            self.focus_named(n);
            self.search_open = false;
        }
    }
    pub(super) fn comparison_facts(&self, ui: &mut egui::Ui) {
        if self.focus_key == Some(0) {
            ui.label("Barred spiral · estimated structure");
            ui.label(format!(
                "Adopted luminous disc: {:.0} thousand light-years across",
                milky_way::DIAMETER_KPC * 3.261_563_777
            ));
            ui.small("The Sun is marked inside the disc. This is an illustrative whole-galaxy model, separate from Gaia measurements.");
        } else if let Some(r) = &self.selected_record {
            ui.label(format!(
                "{} from the Sun",
                light_distance(starmaps_core::dot(r.xyz, r.xyz).sqrt())
            ));
            let morphology = match self.focus_key {
                Some(2557) => "Spiral galaxy",
                Some(17223 | 3085) => "Magellanic irregular galaxy",
                _ => "Catalogue galaxy",
            };
            ui.label(morphology);
            if r.radius > 0. {
                ui.small(format!(
                    "Adopted catalogue diameter: {}",
                    light_distance(r.radius * 2.)
                ));
            }
            if matches!(self.focus_key, Some(17223 | 3085)) {
                ui.small("Photo-coloured light estimate. Its internal thickness is illustrative, not measured star depths.");
            }
        }
        self.height_fact(ui);
        ui.add_space(8.);
    }
    pub(super) fn draw_comparison_guides(
        &self,
        painter: &egui::Painter,
        rect: egui::Rect,
        project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
        labels: &mut annotations::Layout,
    ) {
        if !self.comparison.enabled || self.evidence_settings.universe {
            return;
        }
        let home = milky_way::centre();
        for key in ANCHORS {
            let Some(n) = self.place_galaxy(key) else {
                continue;
            };
            let Some(v) = n
                .variants
                .iter()
                .find(|v| v.masks & (1 << (self.mask & 7)) != 0)
            else {
                continue;
            };
            if self.comparison.distances {
                if let Some((a, b)) =
                    super::overlays::clip_near(&self.camera, self.target, self.scale, home, v.xyz)
                {
                    if let (Some(a), Some(b)) = (project(a), project(b)) {
                        let a = rect.min + Vec2::new(a[0] as f32, a[1] as f32);
                        let b = rect.min + Vec2::new(b[0] as f32, b[1] as f32);
                        painter.line_segment([a, b], (0.7, Color32::from_rgb(63, 104, 121)));
                        if a.distance(b) > 100. {
                            let text = format!(
                                "{} · from Milky Way centre",
                                light_distance(milky_way::distance(v.xyz))
                            );
                            labels.measurement(painter,egui::Id::new(("galaxy-distance",key)),text,a,b);
                        }
                    }
                }
            }
        }
        if self.comparison.sizes {
            let mut objects = vec![(home, milky_way::RADIUS_MPC, "Milky Way".to_owned())];
            let mut shown = std::collections::HashSet::new();
            if let Some(scene) = &self.scene {
                for r in &scene.resolved {
                    let key = r.shape.as_ref().map(|s| s.pgc);
                    if key.is_some_and(|k| ANCHORS.contains(&k) && shown.insert(k)) {
                        objects.push((
                            r.record.xyz,
                            r.radius,
                            self.named
                                .iter()
                                .find(|n| Some(n.pgc) == key)
                                .map_or("Galaxy".into(), |n| n.label.clone()),
                        ));
                    }
                }
            }
            for (centre, radius, name) in objects {
                let ends = [-1., 1.].map(|sign| {
                    project(std::array::from_fn(|k| {
                        centre[k] + self.camera.rows[0][k] * radius * sign
                    }))
                });
                if let [Some(a), Some(b)] = ends {
                    let a = rect.min + Vec2::new(a[0] as f32, a[1] as f32);
                    let b = rect.min + Vec2::new(b[0] as f32, b[1] as f32);
                    if a.distance(b) < 18. {
                        continue;
                    }
                    let offset = Vec2::new(0., a.distance(b) * 0.45 + 24.);
                    painter.line_segment(
                        [a + offset, b + offset],
                        (1., Color32::from_rgb(134, 157, 166)),
                    );
                    for p in [a, b] {
                        painter.line_segment(
                            [
                                p + offset - Vec2::new(0., 3.),
                                p + offset + Vec2::new(0., 3.),
                            ],
                            (1., Color32::GRAY),
                        );
                    }
                    labels.measurement(painter,egui::Id::new(("galaxy-diameter",&name)),format!("{name} · {} across",light_distance(radius*2.)),a+offset,b+offset);
                }
            }
        }
        if self.focus_key == Some(0) || self.view_width() < 0.12 {
            if let Some(p) = project([0.; 3]) {
                let at = rect.min + Vec2::new(p[0] as f32, p[1] as f32);
                if rect.contains(at) {
                    painter.circle_stroke(at, 4., (1., Color32::from_rgb(255, 214, 124)));
                    labels.name(painter,"Sun",Color32::from_rgb(255,214,124),at,5.,Vec2::new(8.,18.),0,annotations::Kind::Context);
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn comparison_camera_has_orthonormal_axes_and_m31_is_lateral() {
        let c = camera();
        for i in 0..3 {
            for j in 0..3 {
                assert!(
                    (starmaps_core::dot(c.rows[i], c.rows[j]) - if i == j { 1. } else { 0. }).abs()
                        < 1e-10
                );
            }
        }
        let m31 = starmaps_core::icrs_direction(Some(10.6847), Some(41.2688)).unwrap();
        assert!(c.rotate(m31)[0] > 0.9);
    }
    #[test]
    fn comparison_is_a_presentation_selection_not_coordinate_or_source_mutation() {
        let mut s = State::default();
        s.initial_home = false;
        let mask = s.mask;
        s.compare_galaxies();
        assert_eq!(s.mask, mask);
        assert_eq!(s.target, milky_way::centre());
        assert!(!s.quiet_comparison());
        s.comparison.catalogue = false;
        assert!(s.quiet_comparison());
        assert!(s.comparison_allows(Some(2557)));
        assert!(!s.comparison_allows(Some(999)));
        assert_eq!(s.image_boost(16.), 1.);
        s.comparison.catalogue = true;
        assert!(!s.quiet_comparison());
    }
}
