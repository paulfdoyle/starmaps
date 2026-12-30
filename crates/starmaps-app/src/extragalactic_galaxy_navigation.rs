//! Camera-only navigation and bounded history; source coordinates never change.
use super::*;
use starmaps_app::{extragalactic_camera::Pose, extragalactic_milky_way as milky_way};

#[derive(Clone, Copy, Debug, PartialEq)]
pub(super) enum Plane {
    View,
    Galactic,
    Supergalactic,
}
impl Plane {
    pub fn label(self) -> &'static str {
        match self {
            Self::View => "View",
            Self::Galactic => "Galactic",
            Self::Supergalactic => "Supergalactic",
        }
    }
    pub fn axes(self, camera: &Camera) -> [[f64; 3]; 3] {
        match self {
            Self::View => camera.rows,
            Self::Galactic => starmaps_core::ICRS_TO_GALACTIC,
            Self::Supergalactic => {
                let c = map::structure_camera();
                [c.rows[0], c.rows[1], c.rows[2]]
            }
        }
    }
}
#[derive(Clone, Copy, Debug, PartialEq)]
pub(super) enum Display {
    Galaxies,
    Structure,
    Both,
}
impl Display {
    pub fn label(self) -> &'static str {
        match self {
            Self::Galaxies => "Galaxies",
            Self::Structure => "Structure",
            Self::Both => "Both",
        }
    }
}
#[derive(Clone)]
pub(super) struct Bookmark {
    pose: Pose,
    evidence_settings: structure_evidence::Settings,
    pub(super) label: String,
    selected: Option<u64>,
    selected_record: Option<Record>,
    inspector_open: bool,
    comparison: comparison::Comparison,
    focus_key: Option<u64>,
    mask: u8,
    nearest: bool,
    local_volume: bool,
    depth: bool,
    depth_auto: bool,
    thickness: f64,
    offset: f64,
    slice_plane: Plane,
    grid_plane: Plane,
    labels: bool,
    legend: bool,
    display: Display,
    nearby_quality: bool,
    return_scale: Option<f64>,
}
pub(super) struct Transition {
    from: Pose,
    pub(super) to: Pose,
    started: Instant,
    duration: f64,
}
pub(super) const LANDMARKS: [(&str, f64); 7] = [
    ("Home", presentation::HOME_WIDTH_MPC),
    ("Local Group", 3.),
    ("Nearby groups", 12.),
    ("Local structure", 80.),
    ("Large scale", 400.),
    ("Full catalogue", 0.),
    ("Observable universe", 0.),
];
pub(super) const GALAXY_PLACES: [(u64, &str); 4] = [
    (17223, "Large Magellanic Cloud"),
    (3085, "Small Magellanic Cloud"),
    (2557, "Andromeda · M31"),
    (5818, "Triangulum · M33"),
];
pub(super) fn distance_label(mpc: f64) -> String {
    if mpc.abs() < 1. {
        format!("{:.1} kpc", mpc * 1000.)
    } else if mpc.abs() < 1000. {
        format!("{mpc:.1} Mpc")
    } else {
        format!("{:.2} Gpc", mpc / 1000.)
    }
}
pub(super) fn width(scale: f64, size: [f64; 2]) -> f64 {
    scale * size[0] / size[0].min(size[1]).max(1.) / 0.44
}
pub(super) fn scale_for_width(width: f64, size: [f64; 2]) -> f64 {
    width * 0.44 * size[0].min(size[1]).max(1.) / size[0].max(1.)
}
pub(super) fn grid_step(span: f64) -> f64 {
    let raw = (span / 8.).max(1e-10);
    let base = 10_f64.powf(raw.log10().floor());
    [1., 2., 5., 10.]
        .into_iter()
        .map(|m| m * base)
        .find(|v| *v >= raw)
        .unwrap()
}
impl State {
    pub(super) fn place_galaxy(&self, pgc: u64) -> Option<Named> {
        self.named.iter().find(|n| n.pgc == pgc && n.variants.iter()
            .any(|v|v.masks & (1 << (self.mask & 7)) != 0)).cloned()
    }
    pub(super) fn place_region(&mut self, r: map::Region) {
        self.landmark(3);
        self.focus_label = r.label.into();
        self.thickness = r.scale * 0.4;
        self.framing_width = None;
        self.animate(Pose {camera:map::structure_camera(),target:r.target(),scale:r.scale,perspective:1.});
    }
    pub(super) fn pose(&self) -> Pose {
        Pose {
            camera: self.camera.clone(),
            target: self.target,
            scale: self.scale,
            perspective: 1.,
        }
    }
    pub(super) fn viewport_size(&self) -> [f64; 2] {
        if self.plot_rect[2] > 0. && self.plot_rect[3] > 0. {
            [self.plot_rect[2] as f64, self.plot_rect[3] as f64]
        } else {
            [1400., 900.]
        }
    }
    pub(super) fn view_width(&self) -> f64 {
        width(self.scale, self.viewport_size())
    }
    fn bookmark(&self) -> Bookmark {
        Bookmark {
            pose: self.pose(),
            evidence_settings: self.evidence_settings.clone(),
            label: self.focus_label.clone(),
            selected: self.selected,
            selected_record: self.selected_record.clone(),
            inspector_open: self.inspector_open,
            comparison: self.comparison.clone(),
            focus_key: self.focus_key,
            mask: self.mask,
            nearest: self.nearest,
            local_volume: self.local_volume,
            depth: self.depth,
            depth_auto: self.depth_auto,
            thickness: self.thickness,
            offset: self.slice_offset,
            slice_plane: self.slice_plane,
            grid_plane: self.grid_plane,
            labels:self.labels,legend:self.legend,
            display: self.display,
            nearby_quality: self.nearby_quality,
            return_scale: self.return_scale,
        }
    }
    fn remember(&mut self) {
        if self.history.len() >= 32 {
            self.history.remove(0);
        }
        self.history.push(self.bookmark());
    }
    pub(super) fn animate(&mut self, to: Pose) {
        let duration=2.8 + ((self.scale / to.scale).ln().abs() * 0.12).min(1.2);
        self.flight = Some(Transition {
            from: self.pose(),
            to,
            started: Instant::now(),
            duration,
        });
        self.changed();
    }
    pub(super) fn tick_flight(&mut self) {
        if let Some(f) = &self.flight {
            let t = (f.started.elapsed().as_secs_f64() / f.duration).min(1.);
            let p = f.from.between(&f.to, f.to.target, t);
            self.camera = p.camera;
            self.target = p.target;
            self.scale = p.scale;
            if t >= 1. {
                self.flight = None;
            }
            self.changed();
        }
    }
    #[cfg(test)]
    pub(super) fn sample_flight_for_render_test(&mut self, fraction:f64) {
        if let Some(f)=&mut self.flight {
            f.started=Instant::now()-Duration::from_secs_f64(f.duration*fraction.clamp(0.,1.));
        }
    }
    pub(super) fn back(&mut self) {
        self.framing_width = None;
        if let Some(b) = self.history.pop() {
            self.evidence_settings = b.evidence_settings;
            let height_preferences=(self.comparison.plane_guides,self.comparison.plane_labels);
            self.comparison=b.comparison;
            (self.comparison.plane_guides,self.comparison.plane_labels)=height_preferences;
            self.inspector_open=b.inspector_open;
            self.selected_record=b.selected_record;
            self.focus_label = b.label;
            self.focus_key = b.focus_key;
            self.mask = b.mask;
            self.nearest = b.nearest;
            self.local_volume = b.local_volume;
            self.depth = b.depth;
            self.depth_auto = b.depth_auto;
            self.thickness = b.thickness;
            self.slice_offset = b.offset;
            self.slice_plane = b.slice_plane;
            self.grid_plane = b.grid_plane;
            // Grid visibility is a session preference, not camera history.
            self.labels=b.labels;self.legend=b.legend;
            self.display = b.display;
            self.nearby_quality = b.nearby_quality;
            self.return_scale = b.return_scale;
            self.selected = None;
            if let Some(id) = b.selected {
                self.select(id);
            } else {
                self.detail = None;
                self.detail_pending = false;
                self.detail_epoch = self.detail_epoch.wrapping_add(1);
            }
            self.animate(b.pose);
        }
    }
    pub(super) fn landmark(&mut self, index: usize) {
        self.initial_home=false;
        self.remember();
        self.comparison.enabled=index<3;
        self.inspector_open=false;
        self.selected_record=None;
        self.evidence_settings.universe = index == 6;
        self.selected = None;
        self.focus_key = None;
        self.detail = None;
        self.detail_pending = false;
        self.detail_epoch = self.detail_epoch.wrapping_add(1);
        self.nearest = false;
        self.local_volume = false;
        self.return_scale = None;
        self.depth = index >= 3;
        self.depth_auto = index < 3;
        self.slice_offset = 0.;
        self.slice_plane = if index < 3 {
            Plane::View
        } else {
            Plane::Supergalactic
        };
        self.grid_plane = if index < 3 {
            Plane::Galactic
        } else {
            Plane::Supergalactic
        };
        self.display = if index < 3 {
            Display::Both
        } else {
            Display::Structure
        };
        let size = self.viewport_size();
        let requested = if index == 6 {
            2. * starmaps_app::extragalactic_structure::OBSERVABLE_RADIUS_MPC * 1.2
                * size[0] / size[0].min(size[1])
        } else if index == 5 {
            self.manifest.as_ref().map_or(1000., |m| {
                m.max_distances[(self.mask & 7) as usize] * 2.8 * size[0] / size[0].min(size[1])
            })
        } else {
            LANDMARKS[index].1
        };
        self.framing_width = Some(requested);
        self.thickness = if index >= 5 {
            requested * 2.
        } else {
            requested * 0.2
        };
        self.focus_label = if index == 0 {
            "Milky Way neighbourhood".into()
        } else {
            LANDMARKS[index].0.into()
        };
        self.animate(Pose {
            camera: if index == 0 {
                presentation::home_camera()
            } else if index == 1 {
                milky_way::inspection_camera()
            } else {
                map::structure_camera()
            },
            target: if index == 6 {[0.;3]}else{milky_way::centre()},
            scale: scale_for_width(requested, self.viewport_size()).max(0.00005),
            perspective: 1.,
        });
    }
    pub(super) fn focus(&mut self, record: Record, label: String, key: Option<u64>, radius: f64) {
        self.framing_width = None;
        self.remember();
        self.evidence_settings.universe=false;
        let parent = self.scale;
        let travel = (0..3)
            .map(|k| (record.xyz[k] - self.target[k]).powi(2))
            .sum::<f64>()
            .sqrt();
        self.select(record.id);
        self.selected_record=Some(record.clone());
        self.inspector_open=true;
        self.focus_key = key;
        self.focus_label = label;
        self.nearest = false;
        self.local_volume = false;
        self.depth = false;
        self.depth_auto = true;
        self.slice_offset = 0.;
        self.slice_plane = Plane::View;
        self.display = Display::Both;
        self.return_scale = Some(parent.max(travel * 0.65));
        // Start a photo inspection from its observed direction. An arbitrary
        // inherited angle can make an honest image plane appear needle-like.
        let distance = record.xyz.iter().map(|v| v * v).sum::<f64>().sqrt();
        let camera = if key.is_some_and(|id| id != 0 && self.photos.available(id)) && distance > 0. {
            Camera::north_up(record.xyz[1].atan2(record.xyz[0]).to_degrees(),
                (record.xyz[2] / distance).clamp(-1., 1.).asin().to_degrees())
        } else { self.camera.clone() };
        self.animate(Pose {
            camera,
            target: record.xyz,
            scale: (radius * 2.8).clamp(0.00005, 1.),
            perspective: 1.,
        });
    }
    pub(super) fn focus_named(&mut self, n: Named) {
        if let Some(v) = n
            .variants
            .iter()
            .find(|v| v.masks & (1 << (self.mask & 7)) != 0)
        {
            let cached = self
                .scene
                .as_ref()
                .and_then(|s| {
                    s.items
                        .iter()
                        .filter_map(|i| i.record.as_ref())
                        .find(|r| r.id == v.id)
                })
                .cloned();
            let radius = self
                .scene
                .as_ref()
                .and_then(|s| s.resolved.iter().find(|r| r.record.id == v.id))
                .map(|r| r.radius)
                .unwrap_or(match n.pgc {
                    17223 => 0.0047,
                    3085 => 0.0027,
                    _ => 0.012,
                });
            let record = cached.unwrap_or(Record {
                xyz: v.xyz,
                radius,
                id: v.id,
                locator: v.locator,
                masks: v.masks,
                source: v.source,
                method: 0,
                nearest: true,
                members: 1,
            });
            self.focus(record, n.label, Some(n.pgc), radius);
        } else {
            self.error="No 3D distance in the enabled datasets. The original catalogue/sky view remains available under Data.".into();
        }
    }
    pub(super) fn zoom(&mut self, wheel: f64) {
        self.tick_flight();
        self.flight=None;
        self.scale = (self.scale * (-wheel * 0.002).exp()).clamp(0.00005, 1e7);
        if wheel < 0.
            && self.return_scale.is_some_and(|s| self.scale >= s)
            && !self.history.is_empty()
        {
            self.back();
        } else {
            self.changed();
        }
    }
    pub(super) fn remember_region(&mut self, target: [f64; 3], radius: f64) {
        self.framing_width = None;
        self.remember();
        self.evidence_settings.universe=false;
        self.focus_label = "Galaxy concentration".into();
        self.focus_key = None;
        self.selected = None;
        self.return_scale = Some(self.scale);
        self.animate(Pose {
            target,
            scale: (radius * 1.5)
                .clamp(self.scale * 0.05, self.scale * 0.7)
                .max(0.00005),
            ..self.pose()
        });
    }
    pub(super) fn active_slice(&self) -> Option<map::Slice> {
        self.depth.then(|| {
            let normal = self.slice_plane.axes(&self.camera)[2];
            map::Slice {
                origin: std::array::from_fn(|k| self.target[k] + normal[k] * self.slice_offset),
                normal,
                half_width: if self.depth_auto {
                    self.view_width() * 0.5
                } else {
                    self.thickness * 0.5
                },
            }
        })
    }
    pub(super) fn data_label(&self) -> String {
        if self.mask == 15 {
            "All datasets".into()
        } else {
            map::SOURCE_LABELS
                .iter()
                .enumerate()
                .filter(|(i, _)| self.mask & (1 << i) != 0)
                .map(|(_, s)| *s)
                .collect::<Vec<_>>()
                .join(" + ")
        }
    }
    pub(super) fn set_sources(&mut self, mask: u8) {
        if self.mask == mask {
            return;
        }
        let next = self
            .selected
            .and_then(|id| {
                self.named
                    .iter()
                    .find(|n| n.variants.iter().any(|v| v.id == id))
            })
            .and_then(|n| n.variants.iter().find(|v| v.masks & (1 << (mask & 7)) != 0))
            .map(|v| v.id);
        self.mask = mask;
        self.selected = next;
        self.selected_record=None;
        self.detail = None;
        self.detail_pending = false;
        self.detail_epoch = self.detail_epoch.wrapping_add(1);
        self.changed();
    }
    pub(super) fn remap_history(&mut self,named:&[Named]){
        for b in &mut self.history{
            b.selected=if b.focus_key==Some(0){Some(u64::MAX)}else{
                b.focus_key.and_then(|pgc|named.iter().find(|n|n.pgc==pgc))
                    .and_then(|n|n.variants.iter().find(|v|v.masks&(1<<(b.mask&7))!=0)).map(|v|v.id)
            };
        }
    }
    pub(super) fn nearest_view(&mut self){
        self.remember();self.comparison.enabled=false;self.selected_record=None;self.inspector_open=false;self.selected=None;self.focus_key=None;self.detail=None;self.detail_pending=false;self.detail_epoch=self.detail_epoch.wrapping_add(1);
        self.evidence_settings.universe=false;self.nearest=true;self.fit_nearest=true;self.depth=false;self.return_scale=None;self.focus_label="Closest 1,000 galaxies".into();self.changed();
    }
    pub(super) fn navigation_audit(&self) -> serde_json::Value {
        serde_json::json!({"focus":self.focus_label,"history_depth":self.history.len(),"home_width_mpc":presentation::HOME_WIDTH_MPC,"width_at_focus_mpc":self.view_width(),"transition_active":self.flight.is_some(),"grid":self.grid,"grid_step_mpc":grid::metrics(self.view_width(),self.viewport_size()[0]).step_mpc,"grid_spacing_label":grid::distance(grid::metrics(self.view_width(),self.viewport_size()[0]).step_mpc),"grid_visible":self.grid&&!self.evidence_settings.universe,"image_scale_policy":"readable-portraits-native-centres-v2","maximum_recognition_boost":if self.evidence_settings.readable_images && !self.comparison.enabled{8.}else{1.},"maximum_extra_diameter_pixels":if self.evidence_settings.readable_images && !self.comparison.enabled{280./std::f64::consts::E}else{0.},"readable_images":self.evidence_settings.readable_images,"grid_plane":self.grid_plane.label(),"slice":self.active_slice().map(|s|serde_json::json!({"origin_mpc":s.origin,"normal":s.normal,"thickness_mpc":s.half_width*2.,"plane":self.slice_plane.label(),"auto":self.depth_auto})),"display":self.display.label(),"nearby_quality":self.nearby_quality,"colour_by":"distance_method_not_redshift","clip_shape":"rectangle","milky_way_volume_draw_calls":self.home_drawn,"milky_way_guide_points":0,"labelled_objects":self.labelled_objects})
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn finish(s: &mut State) {
        if let Some(f) = &mut s.flight {
            f.started = Instant::now() - Duration::from_secs_f64(f.duration+1.);
        }
        s.tick_flight();
    }
    #[test]
    fn universe_is_observer_centred_and_back_restores_evidence_and_camera() {
        let mut s=State::default();s.initial_home=false;s.plot_rect=[0.,0.,1400.,900.];
        s.evidence_settings.mask=5;s.evidence_settings.illustration=false;
        let pose=s.pose();s.landmark(6);finish(&mut s);
        assert!(s.evidence_settings.universe);assert_eq!(s.target,[0.;3]);
        assert!(s.view_width()>2.*starmaps_app::extragalactic_structure::OBSERVABLE_RADIUS_MPC);
        s.evidence_settings.mask=15;s.back();finish(&mut s);
        assert!(!s.evidence_settings.universe);assert_eq!(s.evidence_settings.mask,5);
        assert!(!s.evidence_settings.illustration);assert_eq!(s.target,pose.target);
        assert_eq!(s.camera.rows,pose.camera.rows);
    }
    fn fixture() -> State {
        let mut s = State::default();
        s.initial_home = false;
        s.plot_rect = [0., 0., 1400., 900.];
        s.scale = scale_for_width(presentation::HOME_WIDTH_MPC, s.viewport_size());
        s
    }
    #[test]
    fn places_respect_enabled_distances_and_region_back_restores_the_parent() {
        let mut s=fixture();
        s.mask=1;
        let xyz=[0.57,0.11,0.51];
        s.named=Arc::new(vec![Named{label:"M31".into(),pgc:2557,aliases:vec![],variants:vec![map::NamedVariant{id:99,xyz,masks:2,locator:0,source:1}]}]);
        let home=s.pose();
        s.focus_named(s.place_galaxy(2557).unwrap());finish(&mut s);
        assert_eq!(s.target,xyz);assert_eq!(s.focus_key,Some(2557));
        s.back();finish(&mut s);assert_eq!(s.target,home.target);
        s.mask=4;assert!(s.place_galaxy(2557).is_none(),"Do not invent a position for an excluded source");
        s.mask=1;s.place_region(map::REGIONS[7]);finish(&mut s);
        assert_eq!(s.target,map::REGIONS[7].target());assert_eq!(s.focus_label,"Coma region");
        assert_eq!(s.framing_width,None);
        s.back();finish(&mut s);assert_eq!(s.target,home.target);assert_eq!(s.scale,home.scale);
    }
    #[test]
    fn readable_images_do_not_move_centres_and_physical_inspection_stays_unscaled() {
        let mut s=fixture();s.comparison.enabled=false;let target=s.target;let rows=s.camera.rows;
        s.scale=scale_for_width(3.,s.viewport_size());
        let boost=s.image_boost(16.);assert!((5. ..8.).contains(&boost));
        s.evidence_settings.readable_images=false;assert_eq!(s.image_boost(16.),1.);
        s.evidence_settings.readable_images=true;s.selected=Some(1);assert_eq!(s.image_boost(16.),boost);
        s.scale=scale_for_width(0.2,s.viewport_size());assert!(s.image_boost(800.)<1.000001);
        assert_eq!(s.target,target);assert_eq!(s.camera.rows,rows);
        s.selected=None;s.scale=scale_for_width(400.,s.viewport_size());assert!(s.image_boost(0.01)<8.);
    }
    fn galaxy(id: u64, xyz: [f64; 3]) -> Record {
        Record {
            xyz,
            radius: 0.01,
            id,
            locator: 0,
            masks: 254,
            source: 1,
            method: 1,
            nearest: true,
            members: 1,
        }
    }
    #[test]
    fn nested_focus_back_and_home_restore_exact_camera_and_data_selection() {
        let mut s = fixture();
        s.mask = 3;
        s.camera.turn(0.2, 0.1);
        let home = s.pose();
        let a = [0.57, 0.11, 0.51];
        s.focus(galaxy(5, a), "Andromeda".into(), Some(2557), 0.02);
        finish(&mut s);
        assert_eq!(s.target, a);
        s.camera.turn(0.4, -0.15);
        let parent = s.pose();
        s.depth_auto = false;
        s.thickness = 0.1;
        let b = [0.571, 0.1105, 0.5101];
        s.focus(galaxy(6, b), "Satellite".into(), Some(1), 0.001);
        finish(&mut s);
        s.mask = 15;
        s.back();
        finish(&mut s);
        assert_eq!(s.target, parent.target);
        assert_eq!(s.camera.rows, parent.camera.rows);
        assert_eq!(s.scale, parent.scale);
        assert_eq!(s.mask, 3);
        assert_eq!(s.thickness, 0.1);
        assert!(!s.depth_auto);
        assert_eq!(s.selected, Some(5));
        s.back();
        finish(&mut s);
        assert_eq!(s.target, home.target);
        assert_eq!(s.camera.rows, home.camera.rows);
        assert_eq!(s.scale, home.scale);
        assert!(s.history.is_empty());
        s.landmark(0);
        finish(&mut s);
        assert!((s.view_width() - presentation::HOME_WIDTH_MPC).abs() < 1e-12);
        assert!(!s.local_volume);
    }
    #[test]
    fn back_history_resolves_source_identity_after_a_catalogue_generation_changes(){
        let mut s=fixture();let a=[0.57,0.11,0.51];
        s.focus(galaxy(5,a),"Andromeda".into(),Some(2557),0.02);finish(&mut s);
        s.focus(galaxy(6,[0.571,0.1105,0.5101]),"Satellite".into(),None,0.001);finish(&mut s);
        s.remap_history(&[Named{label:"M31".into(),pgc:2557,aliases:vec![],variants:vec![map::NamedVariant{id:99,xyz:a,masks:254,locator:0,source:1}]}]);
        s.back();finish(&mut s);assert_eq!(s.target,a);assert_eq!(s.selected,Some(99));assert_ne!(s.selected,Some(5));
    }
    #[test]
    fn zoom_returns_from_a_focus_but_does_not_reverse_scale_landmarks() {
        let mut s = fixture();
        let home = s.target;
        s.focus(galaxy(1, [0.05, 0., 0.]), "Cloud".into(), Some(2), 0.002);
        finish(&mut s);
        s.zoom(-5000.);
        assert!(s.flight.is_some());
        finish(&mut s);
        assert_eq!(s.target, home);
        s.landmark(2);
        finish(&mut s);
        let scale = s.scale;
        s.zoom(-20.);
        assert!(s.flight.is_none());
        assert!(s.scale > scale);
    }
    #[test]
    fn interrupting_an_approach_keeps_the_parent_and_selected_record() {
        let mut s=fixture();
        let parent=s.pose();
        s.focus(galaxy(5,[0.57,0.11,0.51]),"Andromeda".into(),Some(2557),0.02);
        assert!(s.flight.as_ref().unwrap().duration>=2.8);
        s.flight.as_mut().unwrap().started=Instant::now()-Duration::from_secs(1);
        s.tick_flight();
        let during=s.target;
        s.zoom(30.);
        assert!(s.flight.is_none());
        assert!((0..3).all(|k|(s.target[k]-during[k]).abs()<0.01));
        assert_eq!(s.selected_record.as_ref().unwrap().id,5);
        assert_eq!(s.history.len(),1);
        s.inspector_open=false;
        assert_eq!(s.selected,Some(5));
        s.back();finish(&mut s);
        assert_eq!(s.target,parent.target);assert_eq!(s.scale,parent.scale);assert_eq!(s.camera.rows,parent.camera.rows);
        assert!(!s.inspector_open);
    }
    #[test]
    fn grid_defaults_on_and_latest_choice_survives_nested_back_and_wheel_return() {
        let mut s=fixture();
        assert!(s.grid,"A new galaxy view must start with its spatial reference");
        let overview=s.pose();
        s.grid=false;
        s.focus(galaxy(5,[0.57,0.11,0.51]),"Andromeda".into(),Some(2557),0.02);finish(&mut s);
        s.grid=true;
        s.focus(galaxy(6,[0.571,0.1105,0.5101]),"Satellite".into(),None,0.001);finish(&mut s);
        s.comparison.plane_guides=false;s.comparison.plane_labels=false;
        s.back();finish(&mut s);assert!(s.grid);
        assert!(!s.comparison.plane_guides && !s.comparison.plane_labels);
        s.back();finish(&mut s);
        assert!(!s.comparison.plane_guides && !s.comparison.plane_labels);
        assert!(s.grid,"An older grid-off bookmark must not undo the current preference");
        assert_eq!(s.target,overview.target);assert_eq!(s.camera.rows,overview.camera.rows);assert_eq!(s.scale,overview.scale);
        s.focus(galaxy(5,[0.57,0.11,0.51]),"Andromeda".into(),Some(2557),0.02);finish(&mut s);
        s.grid=false;
        s.zoom(-5000.);finish(&mut s);
        assert!(!s.grid,"Explicitly hiding the grid must also survive wheel-out");
        assert_eq!(s.target,overview.target);
        s.landmark(0);finish(&mut s);assert!(!s.grid);
        s.compare_galaxies();finish(&mut s);assert!(!s.grid);
    }
    #[test]
    fn normal_galaxy_navigation_never_slices_objects_away_on_rotation() {
        let mut s=fixture();
        assert!(s.active_slice().is_none());
        for place in 0..3 {
            s.landmark(place);finish(&mut s);
            for _ in 0..72 {
                s.camera.turn(std::f64::consts::TAU/72.,0.01);
                assert!(s.active_slice().is_none(),"Normal overview must not rotate a hidden depth filter");
            }
        }
        s.focus(galaxy(5,[0.57,0.11,0.51]),"Andromeda".into(),Some(2557),0.02);finish(&mut s);
        assert!(s.active_slice().is_none());
        s.back();finish(&mut s);assert!(s.active_slice().is_none());
        s.landmark(3);finish(&mut s);
        assert!(s.active_slice().is_some(),"Explicit structure slices remain available");
    }
    #[test]
    fn scale_readout_and_slices_are_physical_and_preserve_positions() {
        for size in [[1400., 900.], [800., 1200.], [2560., 900.]] {
            for w in [0.3, 3., 80., 400.] {
                assert!((width(scale_for_width(w, size), size) - w).abs() < 1e-10);
            }
        }
        let mut s = fixture();
        let position = s.target;
        let rows = s.camera.rows;
        s.depth = true;
        s.depth_auto = false;
        s.thickness = 20.;
        s.slice_offset = 3.;
        s.slice_plane = Plane::Supergalactic;
        let slice = s.active_slice().unwrap();
        assert_eq!(slice.half_width, 10.);
        let normal = map::structure_camera().rows[2];
        for k in 0..3 {
            assert!((slice.origin[k] - position[k] - 3. * normal[k]).abs() < 1e-12);
        }
        assert_eq!(s.target, position);
        assert_eq!(s.camera.rows, rows);
        assert_eq!(s.data_label(), "All datasets");
        for mask in [1, 2, 4] {
            s.detail = Some(serde_json::json!({"source":"previous"}));
            let epoch = s.detail_epoch;
            s.set_sources(mask);
            assert!(!s.data_label().contains("All"));
            assert_eq!(s.target, position);
            assert_eq!(s.camera.rows, rows);
            assert!(s.detail.is_none());
            assert!(s.detail_epoch > epoch);
        }
        s.set_sources(15);
        assert_eq!(s.data_label(), "All datasets");
        for p in [Plane::View, Plane::Galactic, Plane::Supergalactic] {
            let a = p.axes(&s.camera);
            for i in 0..3 {
                for j in 0..3 {
                    let d = (0..3).map(|k| a[i][k] * a[j][k]).sum::<f64>();
                    assert!((d - if i == j { 1. } else { 0. }).abs() < 1e-8);
                }
            }
        }
    }
}
