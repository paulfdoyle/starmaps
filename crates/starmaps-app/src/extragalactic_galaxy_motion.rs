//! Additive scientific glyphs. Never change catalogue centres, photo RGB or time.
use super::*;
use serde::Deserialize;
use std::collections::{HashMap, HashSet};

const BLUE: Color32 = Color32::from_rgb(112, 179, 246);
const RED: Color32 = Color32::from_rgb(242, 151, 113);
const UNKNOWN: Color32 = Color32::from_rgb(184, 184, 184);
const FLOW: Color32 = Color32::from_rgb(132, 205, 184);
const MAX_RADIAL: usize = 256;
const MAX_FLOWS: usize = 192;

#[derive(Deserialize)]
pub(super) struct Radial {
    pgc: u64,
    v: f64,
    error: Option<f64>,
}
#[derive(Deserialize)]
pub(super) struct Flow {
    xyz: [f64; 3],
    velocity: [f64; 3],
    rms: f64,
}
#[derive(Deserialize)]
pub(super) struct Data {
    format: String,
    spacing_mpc: f64,
    radial: Vec<Radial>,
    flows: Vec<Flow>,
}
impl Data {
    fn load() -> anyhow::Result<Self> {
        use anyhow::ensure;
        use std::io::Read;
        let root = starmaps_app::repository().join("datasets/galaxy-velocities");
        let bytes = std::fs::read(root.join("overlay.json.gz"))?;
        let manifest: serde_json::Value =
            serde_json::from_slice(&std::fs::read(root.join("manifest.json"))?)?;
        use sha2::{Digest, Sha256};
        ensure!(
            format!("{:x}", Sha256::digest(&bytes))
                == manifest["product"]["sha256"].as_str().unwrap_or(""),
            "Velocity cache checksum mismatch"
        );
        let mut json = Vec::new();
        flate2::read::GzDecoder::new(bytes.as_slice())
            .take(32 * 1024 * 1024)
            .read_to_end(&mut json)?;
        let data: Self = serde_json::from_slice(&json)?;
        ensure!(
            data.format == "starmaps.galaxy-velocities.v1",
            "Unknown velocity cache format"
        );
        ensure!(
            data.radial.len() <= 210_000 && data.flows.len() <= 15_000,
            "Velocity budget exceeded"
        );
        ensure!(
            data.spacing_mpc.is_finite() && data.spacing_mpc > 0.,
            "Invalid field spacing"
        );
        ensure!(
            data.radial.windows(2).all(|p| p[0].pgc < p[1].pgc),
            "Unsorted or duplicate velocity IDs"
        );
        ensure!(
            data.radial
                .iter()
                .all(|r| r.v.is_finite() && r.error.is_none_or(|e| e.is_finite() && e >= 0.)),
            "Invalid radial velocity"
        );
        ensure!(
            data.flows
                .iter()
                .all(|f| f.xyz.iter().chain(&f.velocity).all(|v| v.is_finite())
                    && f.rms.is_finite()
                    && f.rms >= 0.),
            "Invalid flow field"
        );
        Ok(data)
    }
    fn radial(&self, pgc: u64) -> Option<&Radial> {
        self.radial
            .binary_search_by_key(&pgc, |r| r.pgc)
            .ok()
            .map(|i| &self.radial[i])
    }
}
pub(super) struct Motion {
    pub radial: bool,
    pub flows: bool,
    pub panel: bool,
    data: Option<Arc<Data>>,
    pending: Option<mpsc::Receiver<anyhow::Result<Data>>>,
    pub error: String,
    radial_drawn: usize,
    flows_drawn: usize,
    hovered: Option<String>,
}
impl Default for Motion {
    fn default() -> Self {
        Self {
            radial: true,
            flows: true,
            panel: true,
            data: None,
            pending: None,
            error: String::new(),
            radial_drawn: 0,
            flows_drawn: 0,
            hovered: None,
        }
    }
}
impl Motion {
    pub(super) fn loading(&self) -> bool {
        self.pending.is_some()
    }
    pub(super) fn cached_bytes(&self) -> usize {
        self.data.as_ref().map_or(0, |d| {
            d.radial.capacity() * std::mem::size_of::<Radial>()
                + d.flows.capacity() * std::mem::size_of::<Flow>()
        })
    }
    pub(super) fn release_cache(&mut self) {
        self.data = None;
        self.pending = None;
        self.radial_drawn = 0;
        self.flows_drawn = 0;
    }
}
impl Radial {
    fn colour(&self) -> Color32 {
        match self.error {
            Some(e) if self.v < -e => BLUE,
            Some(e) if self.v > e => RED,
            _ => UNKNOWN,
        }
    }
    fn description(&self, label: &str) -> String {
        let error = self.error.map_or_else(
            || "quoted uncertainty unavailable".into(),
            |e| format!("quoted ±{e:.1} km/s"),
        );
        let meaning = match self.error {
            Some(e) if self.v.abs() <= e => "quoted interval overlaps zero",
            None if self.v == 0. => "catalogue value zero; motion unresolved",
            None => "catalogue sign; significance unknown",
            _ if self.v < 0. => "approaching the Sun",
            _ => "receding from the Sun",
        };
        format!(
            "{label} · PGC {}\n{:+.1} km/s · {error}\n{meaning}\nHECATE V / E_V · heliocentric, line of sight only",
            self.pgc, self.v
        )
    }
}
impl State {
    pub(super) fn focus_motion_region(&mut self, index: usize) {
        self.evidence_settings.scientific = true;
        self.motion.flows = true;
        self.motion.panel = true;
        self.place_region(map::REGIONS[index]);
        // The usual thin structure slice can lie between coarse grid planes.
        // These explicit motion destinations show all depths, stated on screen.
        self.depth = false;
        if index == 1 {
            if let Some(flight) = &mut self.flight {
                flight.to.scale = 22.;
            }
        }
        self.changed();
    }
    pub(super) fn poll_motion(&mut self, ctx: &egui::Context) {
        if self.evidence_settings.scientific
            && (self.motion.radial || self.motion.flows)
            && self.motion.data.is_none()
            && self.motion.pending.is_none()
            && self.motion.error.is_empty()
        {
            let (tx, rx) = mpsc::channel();
            self.motion.pending = Some(rx);
            let ctx = ctx.clone();
            std::thread::spawn(move || {
                let _ = tx.send(Data::load());
                ctx.request_repaint();
            });
        }
        if let Some(result) = self.motion.pending.as_ref().and_then(|r| r.try_recv().ok()) {
            self.motion.pending = None;
            match result {
                Ok(data) => self.motion.data = Some(Arc::new(data)),
                Err(e) => self.motion.error = e.to_string(),
            }
        }
    }
    pub(super) fn motion_audit(&self) -> serde_json::Value {
        serde_json::json!({"scientific_only":true,"radial_enabled":self.motion.radial,"flows_enabled":self.motion.flows,
            "radial_glyphs":self.motion.radial_drawn,"flow_vectors":self.motion.flows_drawn,
            "radial_records":self.motion.data.as_ref().map_or(0,|d|d.radial.len()),
            "flow_nodes":self.motion.data.as_ref().map_or(0,|d|d.flows.len()),
            "loading":self.motion.pending.is_some(),"resident_bytes":self.motion.cached_bytes(),"error":self.motion.error,
            "radial_frame":"heliocentric line of sight","flow_frame":"CMB peculiar, expansion removed",
            "flow_uncertainty":"published scalar HMC standard deviation; no directional covariance",
            "max_radial":MAX_RADIAL,"max_flow_vectors":MAX_FLOWS,"catalogue_mutations":0})
    }
    pub(super) fn motion_controls(&mut self, ui: &mut egui::Ui) {
        ui.small("Visible with Accuracy & estimates. Original galaxy colours stay unchanged.");
        ui.checkbox(
            &mut self.motion.radial,
            "Approaching / receding · measured radial velocities",
        );
        ui.checkbox(
            &mut self.motion.flows,
            "Cosmicflows-4 · reconstructed peculiar flows",
        );
        ui.checkbox(&mut self.motion.panel, "Motion legend & uncertainties");
        if ui.button("Show scientific motion overlay").clicked() {
            self.evidence_settings.scientific = true;
            self.motion.panel = true;
            self.changed();
        }
        for (index, label) in [
            (1, "Virgo flows · wider context"),
            (4, "Great Attractor flows"),
        ] {
            if ui.button(label).clicked() {
                self.focus_motion_region(index);
                ui.close();
            }
        }
        if !self.motion.error.is_empty() {
            ui.colored_label(Color32::YELLOW, &self.motion.error);
            if ui.button("Retry velocity cache").clicked() {
                self.motion.error.clear();
            }
        }
        ui.small("CF4gp is a coarse reconstruction: ≈21 Mpc cells, not resolved cluster-core orbits. Hover a ring or arrow for values.");
    }
    // Collect only exact PGC links to current adopted positions. No independent
    // HECATE-distance placement or duplicate galaxy is introduced by this layer.
    fn motion_hosts(&self) -> Vec<(u64, [f64; 3], String)> {
        let mut hosts = HashMap::new();
        if let Some(s) = &self.scene {
            for r in &s.resolved {
                if let Some(shape) = r.shape.as_ref().or(r.alternate_shape.as_ref()) {
                    hosts
                        .entry(shape.pgc)
                        .or_insert((r.record.xyz, format!("PGC {}", shape.pgc)));
                }
            }
        }
        for n in self.named.iter() {
            if let Some(v) = n
                .variants
                .iter()
                .find(|v| v.masks & (1 << (self.mask & 7)) != 0)
            {
                hosts.insert(n.pgc, (v.xyz, n.label.clone()));
            }
        }
        let mut hosts: Vec<_> = hosts
            .into_iter()
            .map(|(pgc, (xyz, label))| (pgc, xyz, label))
            .collect();
        hosts.sort_by(|a, b| {
            let priority = |p: &(u64, [f64; 3], String)| {
                if self.focus_key == Some(p.0) {
                    -1.
                } else {
                    distance2(p.1, self.target)
                }
            };
            priority(a).total_cmp(&priority(b)).then(a.0.cmp(&b.0))
        });
        hosts
    }
    pub(super) fn draw_motion(
        &mut self,
        painter: &egui::Painter,
        rect: egui::Rect,
        project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
    ) {
        self.motion.radial_drawn = 0;
        self.motion.flows_drawn = 0;
        self.motion.hovered = None;
        if !self.evidence_settings.scientific || self.evidence_settings.universe {
            return;
        }
        let Some(data) = self.motion.data.clone() else {
            return;
        };
        let slice = self.active_slice();
        let visible = |xyz: [f64; 3]| -> Option<egui::Pos2> {
            if slice.as_ref().is_some_and(|s| !s.contains(xyz)) {
                return None;
            }
            project(xyz)
                .map(|p| rect.min + Vec2::new(p[0] as f32, p[1] as f32))
                .filter(|p| rect.contains(*p))
        };
        let hover = painter
            .ctx()
            .pointer_hover_pos()
            .filter(|p| rect.contains(*p));
        let mut nearest_hover = 12.;
        if self.motion.radial {
            let mut occupied = HashSet::new();
            for (pgc, xyz, label) in self.motion_hosts() {
                let Some(v) = data.radial(pgc) else {
                    continue;
                };
                let Some(at) = visible(xyz) else {
                    continue;
                };
                if !occupied.insert(((at.x / 16.) as i32, (at.y / 16.) as i32)) {
                    continue;
                }
                painter.circle_stroke(at, 5., (1.3, v.colour()));
                if v.colour() == UNKNOWN {
                    painter.text(
                        at + Vec2::new(6., -6.),
                        egui::Align2::LEFT_BOTTOM,
                        if v.error.is_none() { "?" } else { "±" },
                        egui::FontId::proportional(10.),
                        UNKNOWN,
                    );
                }
                self.motion.radial_drawn += 1;
                if let Some(distance) = hover.map(|p| p.distance(at)).filter(|d| *d < nearest_hover)
                {
                    nearest_hover = distance;
                    self.motion.hovered = Some(v.description(&label));
                }
                if self.motion.radial_drawn >= MAX_RADIAL {
                    break;
                }
            }
        }
        if self.motion.flows && self.view_width() >= data.spacing_mpc {
            // Bound the *overlay* to the local focus context. Galaxy data stays
            // unchanged; distant grid planes otherwise project into a dense fog.
            let context_radius = self.view_width() * 0.6;
            let mut nodes: Vec<_> = data
                .flows
                .iter()
                .filter(|f| distance2(f.xyz, self.target) <= context_radius.powi(2))
                .filter_map(|f| visible(f.xyz).map(|at| (f, at)))
                .collect();
            nodes.sort_by(|a, b| {
                distance2(a.0.xyz, self.target).total_cmp(&distance2(b.0.xyz, self.target))
            });
            let mut occupied = HashSet::new();
            // A velocity glyph scale, deliberately not a physical displacement
            // or elapsed time. The same factor is used for the legend reference.
            let factor = self.view_width() * 0.06 / 1000.;
            for (f, at) in nodes {
                if !occupied.insert(((at.x / 32.) as i32, (at.y / 32.) as i32)) {
                    continue;
                }
                let end_world = std::array::from_fn(|k| f.xyz[k] + f.velocity[k] * factor);
                let Some(end) =
                    project(end_world).map(|p| rect.min + Vec2::new(p[0] as f32, p[1] as f32))
                else {
                    continue;
                };
                if at.distance(end) < 1. {
                    continue;
                }
                painter.circle_filled(at, 1.8, FLOW);
                painter.arrow(at, end - at, (1.1, FLOW));
                self.motion.flows_drawn += 1;
                if let Some(distance) = hover
                    .map(|p| distance_to_segment(p, at, end))
                    .filter(|d| *d < nearest_hover)
                {
                    nearest_hover = distance;
                    self.motion.hovered = Some(format!(
                        "CF4gp reconstructed grid sample\nSpeed {:.0} km/s · scalar model σ {:.0} km/s\nICRS vector [{:.0}, {:.0}, {:.0}] km/s\nCMB peculiar field · expansion removed\nσ is not a speed error or direction cone; no full covariance",
                        length(f.velocity),
                        f.rms,
                        f.velocity[0],
                        f.velocity[1],
                        f.velocity[2]
                    ));
                }
                if self.motion.flows_drawn >= MAX_FLOWS {
                    break;
                }
            }
        }
    }
    pub(super) fn show_motion_legend(&mut self, ctx: &egui::Context) {
        if !self.evidence_settings.scientific
            || !self.motion.panel
            || self.evidence_settings.universe
        {
            return;
        }
        let mut open = true;
        let origin = egui::pos2(
            (self.plot_rect[0] + self.plot_rect[2] - 366.).max(self.plot_rect[0] + 20.),
            self.plot_rect[1] + 24.,
        );
        egui::Window::new("Galaxy motion · scientific").id(egui::Id::new("galaxy-motion-legend"))
            .open(&mut open).default_pos(origin).default_width(345.).resizable(false)
            .frame(egui::Frame::window(&ctx.style()).fill(Color32::from_rgba_unmultiplied(15,22,29,220)))
            .show(ctx, |ui| {
                ui.checkbox(&mut self.motion.radial, "Measured radial motion · HECATE");
                if self.motion.radial {
                    ui.horizontal_wrapped(|ui| { ui.colored_label(BLUE,"○ approaching"); ui.colored_label(RED,"○ receding"); });
                    ui.small("Relative to the Sun · km/s · line of sight only");
                    ui.colored_label(UNKNOWN,"○ ± interval overlaps zero · ○ ? error unknown");
                    ui.small("Colour uses the quoted error interval; it is not a guarantee of statistical significance.");
                }
                ui.separator(); ui.checkbox(&mut self.motion.flows, "Reconstructed 3D flows · CF4gp");
                if self.motion.flows {
                    ui.colored_label(FLOW, "Mint arrows · CMB peculiar velocity · expansion removed");
                    ui.small("Coarse ≈21 Mpc cells · not individual galaxy motions or Virgo-core infall. Native nodes shown within 250 Mpc.");
                    ui.small("Arrow scale: 1000 km/s = 6% of view width in map coordinates. Glyph lengths are not travel distances.");
                    ui.small("Hover: published scalar HMC σ, not a directional confidence cone or total systematic uncertainty.");
                    ui.small("CF4 scale h = 0.745. Native catalogue distances and reconstructed coordinates are approximate contextual alignments.");
                    ui.horizontal(|ui| {
                        if ui.small_button("Virgo flows").clicked() { self.focus_motion_region(1); }
                        if ui.small_button("Great Attractor flows").clicked() { self.focus_motion_region(4); }
                    });
                    if self.depth {
                        ui.small("Depth slice active: coarse field nodes outside it are hidden. A thin slab can miss every grid plane.");
                        if ui.small_button("Show flow context · all depths").clicked() { self.depth=false;self.changed(); }
                    } else { ui.small("Galaxy map: all depths visible."); }
                    ui.small(format!("Flow samples: within {:.1} Mpc of focus; native grid only, capped at 192 arrows.",self.view_width()*0.6));
                    if self.view_width() < 21. { ui.small("Zoom out or choose a flow destination: current view is smaller than one grid cell."); }
                }
                if self.motion.pending.is_some() {ui.small("Loading compressed velocity cache…");}
                if !self.motion.error.is_empty() {ui.colored_label(Color32::YELLOW, &self.motion.error);if ui.small_button("Retry").clicked(){self.motion.error.clear();}}
                ui.small(format!("{} measured rings · {} reconstructed arrows · hover for values",self.motion.radial_drawn,self.motion.flows_drawn));
                if let Some(text) = &self.motion.hovered {ui.separator();ui.label(text);}
                if let (Some(data),Some(pgc))=(&self.motion.data,self.focus_key) {
                    if let Some(v)=data.radial(pgc) {ui.separator();ui.label(v.description(&self.focus_label));}
                }
                ui.collapsing("Sources & limitations", |ui| {
                    ui.hyperlink_to("HECATE: V and E_V definitions", "https://hecate.ia.forth.gr/catalog.php");
                    ui.hyperlink_to("Courtois et al. 2023 · CF4 reconstruction", "https://doi.org/10.1051/0004-6361/202245331");
                    ui.small("CF4 FITS: pinned researcher mirror; publisher host unavailable during download. Provenance and checksums are retained locally.");
                    ui.small("Radial recession can coexist with peculiar infall. These frames cannot be compared by sign alone. No orbits or future convergence are predicted.");
                });
            });
        self.motion.panel = open;
    }
}
fn length(v: [f64; 3]) -> f64 {
    v.iter().map(|x| x * x).sum::<f64>().sqrt()
}
fn distance2(a: [f64; 3], b: [f64; 3]) -> f64 {
    (0..3).map(|k| (a[k] - b[k]).powi(2)).sum()
}
fn distance_to_segment(p: egui::Pos2, a: egui::Pos2, b: egui::Pos2) -> f32 {
    let d = b - a;
    let t = ((p - a).dot(d) / d.length_sq().max(1e-6)).clamp(0., 1.);
    p.distance(a + d * t)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn uncertainty_does_not_invent_a_significance_or_sideways_velocity() {
        let mut r = Radial {
            pgc: 2557,
            v: -300.,
            error: Some(4.),
        };
        assert_eq!(r.colour(), BLUE);
        r.v = 2.;
        assert_eq!(r.colour(), UNKNOWN);
        assert!(r.description("Test").contains("overlaps zero"));
        r.v = 300.;
        assert_eq!(r.colour(), RED);
        r.error = None;
        assert_eq!(r.colour(), UNKNOWN);
        assert!(r.description("Test").contains("unknown"));
    }
    #[test]
    fn prepared_velocities_keep_measured_errors_and_real_field_values() {
        let d = Data::load().unwrap();
        assert!(d.radial.len() > 190_000);
        assert!(d.flows.len() > 5_000);
        let m31 = d.radial(2557).unwrap();
        assert!(m31.v < -200.);
        assert_eq!(m31.colour(), BLUE);
        assert!(d.radial(17223).unwrap().v > 200.);
        assert!((d.spacing_mpc - 20.9731543624).abs() < 1e-7);
        assert!(d.flows.iter().all(|f| length(f.xyz) <= 250. + 1e-9));
        assert!(d.flows.iter().any(|f| f.rms > 0.));
    }
    #[test]
    fn scientific_motion_never_changes_catalogue_or_camera() {
        let mut s = State::default();
        s.motion.data = Some(Arc::new(Data::load().unwrap()));
        let before = (s.target, s.camera.rows, s.mask, s.scale, s.selected);
        let ctx = egui::Context::default();
        let _ = ctx.run(Default::default(), |ctx| {
            let p = ctx.layer_painter(egui::LayerId::background());
            s.draw_motion(
                &p,
                egui::Rect::from_min_size(egui::Pos2::ZERO, Vec2::splat(500.)),
                &|_| Some([250., 250.]),
            );
        });
        assert_eq!(s.motion.flows_drawn, 0);
        assert_eq!(s.motion.radial_drawn, 0);
        assert_eq!(
            before,
            (s.target, s.camera.rows, s.mask, s.scale, s.selected)
        );
    }
}
