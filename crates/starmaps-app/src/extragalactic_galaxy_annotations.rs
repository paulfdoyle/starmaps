//! One screen-space placement pass for names, grid ticks and plane heights.
//! An annotation may move or be omitted; an astronomical position never does.
use super::*;
use std::collections::HashMap;

pub(super) const SELECTED_COLOUR: Color32 = Color32::from_rgb(240, 209, 139);
const MAX_TRACKS: usize = 512;
const TRACK_SECONDS: f64 = 30.;

#[derive(Clone)]
struct Track {
    offset: Vec2,
    target_offset: Vec2,
    slot: usize,
    opacity: f32,
    seen: f64,
}
/// Presentation-only history, independent of catalogue/cache/camera history.
#[derive(Default)]
pub(super) struct Memory {
    tracks: HashMap<egui::Id, Track>,
    time: Option<f64>,
    pub animating: bool,
}
impl Memory {
    fn begin(&mut self, now: f64) -> f32 {
        let dt = self
            .time
            .map_or(1. / 60., |last| (now - last).clamp(0., 0.05) as f32);
        if self.time.is_some_and(|last| now < last) {
            self.tracks.clear();
        }
        self.time = Some(now);
        self.tracks.retain(|_, t| now - t.seen <= TRACK_SECONDS);
        self.animating = false;
        dt
    }
    fn finish(&mut self, now: f64) {
        // Missing requests must not leave ghost labels after a layer is hidden.
        for t in self.tracks.values_mut().filter(|t| t.seen != now) {
            t.opacity = 0.;
        }
        if self.tracks.len() > MAX_TRACKS {
            let mut oldest = self
                .tracks
                .iter()
                .map(|(id, t)| (*id, t.seen))
                .collect::<Vec<_>>();
            oldest.sort_by(|a, b| a.1.total_cmp(&b.1).then(a.0.value().cmp(&b.0.value())));
            for (id, _) in oldest.into_iter().take(self.tracks.len() - MAX_TRACKS) {
                self.tracks.remove(&id);
            }
        }
    }
}

pub(super) enum Kind {
    Galaxy(Option<Named>),
    Context,
    Grid,
    Height,
    Measurement,
}
struct Request {
    id: egui::Id,
    text: String,
    galley: Arc<egui::Galley>,
    positions: Vec<egui::Pos2>,
    anchor: Option<egui::Pos2>,
    reference: egui::Pos2,
    priority: u8,
    kind: Kind,
    selected: bool,
}
pub(super) struct Placed {
    pub id: egui::Id,
    pub text: String,
    pub bounds: egui::Rect,
    pub kind: Kind,
    pub selected: bool,
    pub opacity: f32,
    pub slot: usize,
    pub relocation_pixels: f32,
}
pub(super) struct Layout {
    safe: egui::Rect,
    occupied: Vec<egui::Rect>,
    requests: Vec<Request>,
}
impl Layout {
    pub fn new(rect: egui::Rect) -> Self {
        Self {
            safe: egui::Rect::from_min_max(
                rect.min + Vec2::new(12., 48.),
                rect.max - Vec2::new(12., 28.),
            ),
            occupied: vec![],
            requests: vec![],
        }
    }
    pub fn reserve(&mut self, rect: egui::Rect) {
        self.occupied.push(rect);
    }
    pub fn name(
        &mut self,
        painter: &egui::Painter,
        text: &str,
        colour: Color32,
        anchor: egui::Pos2,
        clearance: f32,
        preferred: Vec2,
        priority: u8,
        kind: Kind,
    ) {
        let galley = painter.layout_no_wrap(text.into(), egui::FontId::proportional(12.), colour);
        let size = galley.size() + Vec2::new(8., 6.);
        let mut positions = vec![anchor + preferred - Vec2::new(4., size.y - 3.)];
        for extra in [0., 22., 48., 80.] {
            let gap = clearance + 9. + extra;
            for offset in [
                Vec2::new(gap, -size.y - 3.),
                Vec2::new(-gap - size.x, -size.y - 3.),
                Vec2::new(gap, 3.),
                Vec2::new(-gap - size.x, 3.),
                Vec2::new(-size.x * 0.5, -gap - size.y),
                Vec2::new(-size.x * 0.5, gap),
            ] {
                positions.push(anchor + offset);
            }
        }
        self.requests.push(Request {
            id: match &kind {
                Kind::Galaxy(Some(n)) => egui::Id::new(("galaxy-name", n.pgc)),
                Kind::Galaxy(None) => egui::Id::new("milky-way-name"),
                _ => egui::Id::new(("context-name", text)),
            },
            text: text.into(),
            galley,
            positions,
            anchor: Some(anchor),
            reference: anchor,
            priority,
            kind,
            selected: false,
        });
    }
    pub fn selected_name(
        &mut self,
        painter: &egui::Painter,
        text: &str,
        anchor: egui::Pos2,
        clearance: f32,
        preferred: Vec2,
        kind: Kind,
    ) {
        self.name(
            painter,
            text,
            SELECTED_COLOUR,
            anchor,
            clearance,
            preferred,
            0,
            kind,
        );
        self.requests.last_mut().unwrap().selected = true;
    }
    pub fn tick(&mut self, painter: &egui::Painter, id: egui::Id, text: String, at: egui::Pos2) {
        let galley = painter.layout_no_wrap(
            text.clone(),
            egui::FontId::proportional(11.),
            Color32::from_rgb(151, 180, 193),
        );
        self.requests.push(Request {
            id,
            text,
            galley,
            positions: vec![at + Vec2::new(5., 5.), at + Vec2::new(5., -23.)],
            anchor: None,
            reference: at,
            priority: 30,
            kind: Kind::Grid,
            selected: false,
        });
    }
    pub fn height(
        &mut self,
        painter: &egui::Painter,
        id: egui::Id,
        text: String,
        a: egui::Pos2,
        b: egui::Pos2,
    ) {
        let galley = painter.layout_no_wrap(
            text.clone(),
            egui::FontId::proportional(11.),
            Color32::from_rgb(164, 184, 184),
        );
        let size = galley.size() + Vec2::new(8., 6.);
        let mut positions = vec![];
        for t in [0.5, 0.65, 0.35, 0.8, 0.2] {
            let at = a.lerp(b, t) - Vec2::new(0., size.y * 0.5);
            positions.extend([at + Vec2::new(7., 0.), at - Vec2::new(size.x + 7., 0.)]);
        }
        self.requests.push(Request {
            id,
            text,
            galley,
            positions,
            anchor: None,
            reference: a.lerp(b, 0.5),
            priority: 40,
            kind: Kind::Height,
            selected: false,
        });
    }
    pub fn measurement(
        &mut self,
        painter: &egui::Painter,
        id: egui::Id,
        text: String,
        a: egui::Pos2,
        b: egui::Pos2,
    ) {
        let galley = painter.layout_no_wrap(
            text.clone(),
            egui::FontId::proportional(11.),
            Color32::from_rgb(155, 191, 200),
        );
        let size = galley.size() + Vec2::new(8., 6.);
        let mut positions = vec![];
        for t in [0.5, 0.35, 0.65] {
            for gap in [7., -size.y - 7., 28., -size.y - 28.] {
                positions.push(a.lerp(b, t) + Vec2::new(-size.x * 0.5, gap));
            }
        }
        self.requests.push(Request {
            id,
            text,
            galley,
            positions,
            anchor: None,
            reference: a.lerp(b, 0.5),
            priority: 36,
            kind: Kind::Measurement,
            selected: false,
        });
    }
    pub fn paint(self, painter: &egui::Painter, memory: &mut Memory) -> Vec<Placed> {
        let now = painter.ctx().input(|i| i.time);
        let animate = painter.ctx().style().animation_time > 0.;
        let placed = self.paint_at(painter, memory, now, animate);
        if memory.animating {
            painter.ctx().request_repaint();
        }
        placed
    }
    fn paint_at(
        mut self,
        painter: &egui::Painter,
        memory: &mut Memory,
        now: f64,
        animate: bool,
    ) -> Vec<Placed> {
        let dt = memory.begin(now);
        // Stable ordering makes the same scene produce the same placements.
        self.requests.sort_by_key(|r| r.priority);
        let mut accepted = vec![];
        let mut text_occupied: Vec<egui::Rect> = vec![];
        let mut heights = 0;
        for r in self.requests {
            if matches!(r.kind, Kind::Height) && heights >= 10 {
                continue;
            }
            let size = r.galley.size() + Vec2::new(8., 6.);
            let fits = |b: egui::Rect| {
                self.safe.contains_rect(b)
                    && self.occupied.iter().all(|o| !o.expand(5.).intersects(b))
            };
            // Begin a relocation before two moving labels actually touch.
            // Physical footprint reservations need no extra text margin.
            let comfortable = |b: egui::Rect| {
                fits(b) && text_occupied.iter().all(|o| !o.expand(12.).intersects(b))
            };
            let previous = memory.tracks.get(&r.id);
            // Follow camera projection and the changing footprint directly;
            // animate only the relocation *relative* to that moving galaxy.
            // This prevents a zooming disc from overtaking its own name.
            let follow = previous
                .and_then(|t| {
                    r.positions
                        .get(t.slot)
                        .map(|p| *p - r.reference - t.target_offset)
                })
                .unwrap_or(Vec2::ZERO);
            let current =
                previous.map(|t| egui::Rect::from_min_size(r.reference + t.offset + follow, size));
            // Keep the old slot whenever it fits. Opening a more attractive
            // slot does not make an already readable label jump back to it.
            let sticky = previous
                .and_then(|t| r.positions.get(t.slot).map(|p| (t.slot, *p)))
                .filter(|(_, p)| comfortable(egui::Rect::from_min_size(*p, size)));
            let find_target = |extra_margin: bool| {
                r.positions
                    .iter()
                    .enumerate()
                    .filter(|(_, p)| {
                        if extra_margin {
                            comfortable(egui::Rect::from_min_size(**p, size))
                        } else {
                            fits(egui::Rect::from_min_size(**p, size))
                        }
                    })
                    .min_by(|(ia, a), (ib, b)| {
                        let cost = |i: usize, p: egui::Pos2| {
                            current.map_or(i as f32, |c| c.min.distance(p) + i as f32 * 0.25)
                        };
                        cost(*ia, **a).total_cmp(&cost(*ib, **b))
                    })
                    .map(|(i, p)| (i, *p))
            };
            let target = sticky
                .or_else(|| find_target(true))
                .or_else(|| {
                    previous
                        .and_then(|t| r.positions.get(t.slot).map(|p| (t.slot, *p)))
                        .filter(|(_, p)| fits(egui::Rect::from_min_size(*p, size)))
                })
                .or_else(|| find_target(false));
            let Some((slot, target)) = target else {
                if let Some(t) = memory.tracks.get_mut(&r.id) {
                    t.opacity = 0.;
                    t.seen = now;
                }
                continue;
            };
            let track = memory.tracks.entry(r.id).or_insert(Track {
                offset: target - r.reference,
                target_offset: target - r.reference,
                slot,
                opacity: 0.,
                seen: now,
            });
            if current.is_some() {
                track.offset += follow;
            }
            track.target_offset = target - r.reference;
            track.seen = now;
            track.slot = slot;
            let target_bounds = egui::Rect::from_min_size(target, size);
            let old_bounds = egui::Rect::from_min_size(r.reference + track.offset, size);
            let corridor = old_bounds.union(target_bounds);
            let clear_path = fits(corridor);
            if !animate {
                track.offset = target - r.reference;
                track.opacity = 1.;
            } else if !fits(old_bounds) {
                // A moving object/viewport can swallow the previous position.
                // Relocate while invisible, then fade in instead of teleporting
                // visible text through another label or over a panel.
                track.offset = target - r.reference;
                track.opacity = 0.;
            } else if clear_path {
                let delta = target - (r.reference + track.offset);
                let step = delta * (1. - (-dt / 0.16).exp());
                track.offset += step * (420. * dt / step.length().max(0.001)).min(1.);
                if delta.length() < 0.1 {
                    track.offset = target - r.reference;
                }
                track.opacity = (track.opacity + dt / 0.14).min(1.);
            } else {
                // Never slide across another annotation. Keep reserving the
                // old position until faded, move invisibly, then fade back in.
                track.opacity = (track.opacity - dt / 0.10).max(0.);
                if track.opacity == 0. {
                    track.offset = target - r.reference;
                }
            }
            let bounds = egui::Rect::from_min_size(r.reference + track.offset, size);
            memory.animating |= track.opacity < 1. || bounds.min.distance(target) > 0.1;
            self.occupied.push(bounds);
            self.occupied.push(target_bounds);
            text_occupied.extend([bounds, target_bounds]);
            if clear_path {
                self.occupied.push(corridor);
            }
            heights += usize::from(matches!(r.kind, Kind::Height));
            if track.opacity > 0.01 {
                accepted.push((
                    r,
                    bounds,
                    track.opacity,
                    slot,
                    bounds.min.distance(old_bounds.min),
                ));
            }
        }
        memory.finish(now);
        // Leaders behind every label, including labels belonging to other objects.
        for (r, bounds, opacity, _, _) in &accepted {
            if let Some(anchor) = r.anchor {
                let end = bounds.clamp(anchor);
                if end.distance(anchor) > 20. {
                    painter.line_segment(
                        [anchor, end],
                        (
                            if r.selected { 1.1 } else { 0.6 },
                            if r.selected {
                                SELECTED_COLOUR
                            } else {
                                Color32::from_rgb(78, 93, 105)
                            }
                            .gamma_multiply(*opacity),
                        ),
                    );
                }
            }
        }
        accepted
            .into_iter()
            .map(|(r, bounds, opacity, slot, relocation_pixels)| {
                painter.rect_filled(
                    bounds,
                    3.,
                    if r.selected {
                        Color32::from_rgb(35, 31, 23).gamma_multiply(opacity)
                    } else {
                        Color32::from_black_alpha(
                            if matches!(r.kind, Kind::Grid | Kind::Height | Kind::Measurement) {
                                190
                            } else {
                                145
                            },
                        )
                        .gamma_multiply(opacity)
                    },
                );
                if r.selected {
                    painter.rect_stroke(
                        bounds,
                        3.,
                        (1., SELECTED_COLOUR.gamma_multiply(opacity * 0.8)),
                        egui::StrokeKind::Inside,
                    );
                }
                let mut text_painter = painter.clone();
                text_painter.set_opacity(opacity);
                text_painter.galley(bounds.min + Vec2::new(4., 3.), r.galley, Color32::WHITE);
                Placed {
                    id: r.id,
                    text: r.text,
                    bounds,
                    kind: r.kind,
                    selected: r.selected,
                    opacity,
                    slot,
                    relocation_pixels,
                }
            })
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn crowded_names_ticks_and_heights_share_space_at_multiple_window_sizes() {
        for size in [
            Vec2::new(640., 480.),
            Vec2::new(1280., 800.),
            Vec2::new(1600., 1000.),
        ] {
            let ctx = egui::Context::default();
            let _ = ctx.run(Default::default(), |ctx| {
                let painter = ctx.layer_painter(egui::LayerId::background());
                let mut layout = Layout::new(egui::Rect::from_min_size(egui::Pos2::ZERO, size));
                let anchor = egui::pos2(size.x * 0.55, size.y * 0.5);
                let key = egui::Rect::from_min_size(
                    egui::pos2(12., size.y - 140.),
                    Vec2::new(300., 110.),
                );
                layout.reserve(key);
                // Add low-priority heights first, as the real scene does.
                for i in 0..10 {
                    layout.height(
                        &painter,
                        egui::Id::new(("height", i)),
                        format!("−{} kpc", 200 + i),
                        anchor - Vec2::new(0., 60.),
                        anchor + Vec2::new(0., 60.),
                    );
                }
                for (i, name) in [
                    "Milky Way",
                    "Andromeda · M31",
                    "Triangulum · M33",
                    "Large Magellanic Cloud",
                    "Small Magellanic Cloud",
                ]
                .into_iter()
                .enumerate()
                {
                    layout.name(
                        &painter,
                        name,
                        Color32::WHITE,
                        anchor + Vec2::new(i as f32 * 3., i as f32 * 4.),
                        8.,
                        Vec2::new(18., -20.),
                        i as u8,
                        Kind::Galaxy(Some(Named {
                            pgc: i as u64 + 1,
                            label: name.into(),
                            aliases: vec![],
                            variants: vec![],
                        })),
                    );
                }
                layout.tick(&painter, egui::Id::new("x2"), "X +2 Mpc".into(), anchor);
                layout.measurement(
                    &painter,
                    egui::Id::new("distance"),
                    "2.53 million light-years · from Milky Way centre".into(),
                    anchor - Vec2::new(100., 0.),
                    anchor + Vec2::new(100., 0.),
                );
                let placed = layout.paint_at(&painter, &mut Memory::default(), 0., false);
                assert_eq!(
                    placed
                        .iter()
                        .filter(|p| matches!(p.kind, Kind::Galaxy(_)))
                        .count(),
                    5
                );
                for (i, a) in placed.iter().enumerate() {
                    assert!(!a.bounds.intersects(key));
                    for b in &placed[i + 1..] {
                        assert!(
                            !a.bounds.expand(4.).intersects(b.bounds),
                            "{} overlaps {}",
                            a.text,
                            b.text
                        );
                    }
                }
            });
        }
    }

    #[test]
    fn orbit_zoom_and_changed_height_text_keep_their_slots() {
        let ctx = egui::Context::default();
        let mut memory = Memory::default();
        let mut previous: Option<(egui::Pos2, usize)> = None;
        let mut height_slot = None;
        let _ = ctx.run(Default::default(), |ctx| {
            let painter = ctx.layer_painter(egui::LayerId::background());
            for frame in 0..180 {
                let anchor = egui::pos2(
                    450. + (frame as f32 * 0.02).sin() * 40.,
                    320. + frame as f32 * 0.2,
                );
                let clearance = 12. + frame as f32 * 0.25;
                let mut layout = Layout::new(egui::Rect::from_min_size(
                    egui::Pos2::ZERO,
                    Vec2::new(1100., 800.),
                ));
                layout.reserve(egui::Rect::from_center_size(
                    anchor,
                    Vec2::splat(clearance * 2.),
                ));
                if frame < 20 {
                    layout.reserve(egui::Rect::from_center_size(
                        anchor + Vec2::new(90., -30.),
                        Vec2::new(230., 110.),
                    ));
                }
                layout.selected_name(
                    &painter,
                    "Andromeda · M31",
                    anchor,
                    clearance,
                    Vec2::new(clearance + 18., -20.),
                    Kind::Galaxy(None),
                );
                layout.height(
                    &painter,
                    egui::Id::new("stable-height"),
                    format!("−{} kpc", 200 + frame),
                    egui::pos2(800., 250.),
                    egui::pos2(800., 550.),
                );
                let placed = layout.paint_at(&painter, &mut memory, frame as f64 / 60., true);
                let name = placed
                    .iter()
                    .find(|p| p.selected)
                    .expect("The selected name must remain visible through projection changes");
                if let Some((before, slot)) = previous {
                    assert_eq!(
                        name.slot, slot,
                        "Opening an earlier slot must not move an established name"
                    );
                    assert!(
                        name.bounds.min.distance(before) < 2.,
                        "Projected anchor/footprint motion should stay continuous"
                    );
                }
                previous = Some((name.bounds.min, name.slot));
                let height = placed
                    .iter()
                    .find(|p| matches!(p.kind, Kind::Height))
                    .unwrap();
                if let Some(slot) = height_slot {
                    assert_eq!(height.slot, slot);
                }
                height_slot = Some(height.slot);
                for (i, a) in placed.iter().enumerate() {
                    for b in &placed[i + 1..] {
                        assert!(!a.bounds.expand(4.).intersects(b.bounds));
                    }
                }
            }
            assert!(
                !memory.animating,
                "Animation should settle instead of repainting forever"
            );
        });
    }

    #[test]
    fn blocked_relocation_fades_without_crossing_text_and_then_settles() {
        let ctx = egui::Context::default();
        let mut memory = Memory::default();
        let key = egui::Id::new(("context-name", "Moving name"));
        memory.tracks.insert(
            key,
            Track {
                offset: Vec2::new(-100., 0.),
                target_offset: Vec2::new(100., 0.),
                slot: 0,
                opacity: 1.,
                seen: 0.,
            },
        );
        let obstacle = egui::Rect::from_min_size(egui::pos2(290., 195.), Vec2::new(60., 40.));
        let mut saw_fade = false;
        let mut previous: Option<(egui::Pos2, f32)> = None;
        let _ = ctx.run(Default::default(), |ctx| {
            let painter = ctx.layer_painter(egui::LayerId::background());
            for frame in 0..60 {
                let mut layout = Layout::new(egui::Rect::from_min_size(
                    egui::Pos2::ZERO,
                    Vec2::new(800., 600.),
                ));
                layout.reserve(obstacle);
                layout.name(
                    &painter,
                    "Moving name",
                    Color32::WHITE,
                    egui::pos2(300., 200.),
                    0.,
                    Vec2::ZERO,
                    10,
                    Kind::Context,
                );
                layout.requests[0].positions = vec![egui::pos2(400., 200.)];
                let placed = layout.paint_at(&painter, &mut memory, frame as f64 / 60., true);
                if let Some(name) = placed.first() {
                    assert!(!name.bounds.expand(4.).intersects(obstacle));
                    saw_fade |= name.opacity < 0.7;
                    if let Some((at, alpha)) = previous {
                        if alpha > 0.8 && name.opacity > 0.8 {
                            assert!(name.bounds.min.distance(at) < 7.1);
                        }
                    }
                    previous = Some((name.bounds.min, name.opacity));
                } else {
                    previous = None;
                }
            }
            assert!(saw_fade);
            let t = &memory.tracks[&key];
            assert_eq!(t.opacity, 1.);
            assert_eq!(t.offset, Vec2::new(100., 0.));
            assert!(!memory.animating);
        });
    }

    #[test]
    fn label_history_is_bounded_and_expires_without_ghosts() {
        let mut memory = Memory::default();
        for i in 0..700 {
            memory.tracks.insert(
                egui::Id::new(i),
                Track {
                    offset: Vec2::ZERO,
                    target_offset: Vec2::ZERO,
                    slot: 0,
                    opacity: 1.,
                    seen: 0.,
                },
            );
        }
        memory.finish(1.);
        assert_eq!(memory.tracks.len(), MAX_TRACKS);
        assert!(memory.tracks.values().all(|t| t.opacity == 0.));
        memory.begin(TRACK_SECONDS + 2.);
        assert!(memory.tracks.is_empty());
    }
}
