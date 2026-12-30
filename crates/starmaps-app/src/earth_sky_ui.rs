//! Observer controls, local horizon/ground, and the Solar System sky layer.
use eframe::egui::{self, Color32, Pos2, Rect, Stroke, Vec2};
use starmaps_app::earth_sky::{self, Observer, Snapshot};
use starmaps_app::sky_time::{self, Clock};
use starmaps_core::Camera;
use std::{
    process::Command,
    sync::{Arc, mpsc},
    time::Instant,
};

#[derive(Clone, Debug, PartialEq, serde::Serialize)]
pub struct TrackingTarget {
    pub name: String,
    pub kind: String,
    pub id: String,
    pub ra_deg: f64,
    pub dec_deg: f64,
}
impl TrackingTarget {
    fn direction(&self) -> [f64; 3] {
        starmaps_core::icrs_direction(Some(self.ra_deg), Some(self.dec_deg)).unwrap()
    }
}

pub struct State {
    pub observer: Observer,
    pub frame: Option<Arc<Snapshot>>,
    pending: Option<mpsc::Receiver<Result<Snapshot, String>>>,
    pub live: bool,
    clock: Clock,
    refresh_queued: bool,
    pub utc_input: String,
    pub azimuth: f64,
    pub altitude: f64,
    pub tracking: Option<TrackingTarget>,
    pub solar_system: bool,
    pub ground: bool,
    pub error: String,
    pub notice: String,
    last_request: Instant,
    pub body_checks: Vec<serde_json::Value>,
    pub ground_line: Option<f64>,
    selected_body: Option<String>,
}
impl State {
    pub fn new(latitude: f64, longitude: f64, utc: String) -> Self {
        let live = utc == "now";
        let parsed = if live {
            Ok(chrono::Utc::now().timestamp_millis() as f64 / 1000.)
        } else {
            sky_time::parse_utc(&utc)
        };
        let mut clock = Clock::new(parsed.clone().unwrap_or(0.));
        if live {
            clock.set_rate(1.);
            clock.set_playing(true);
        }
        let utc_input = if live {
            sky_time::format_utc(clock.seconds())
        } else {
            utc.clone()
        };
        Self {
            observer: Observer {
                name: if (latitude - 53.3498).abs() < 0.001 && (longitude + 6.2603).abs() < 0.001 {
                    "Dublin, Ireland · city centre".into()
                } else {
                    "Custom observer".into()
                },
                latitude_deg: latitude,
                longitude_deg: longitude,
                height_m: 0.,
            },
            frame: None,
            pending: None,
            live: utc == "now",
            clock,
            refresh_queued: false,
            utc_input,
            azimuth: 180.,
            altitude: 20.,
            tracking: None,
            solar_system: true,
            ground: true,
            error: parsed.err().unwrap_or_default(),
            notice: String::new(),
            last_request: Instant::now() - std::time::Duration::from_secs(120),
            body_checks: Vec::new(),
            ground_line: None,
            selected_body: None,
        }
    }
    fn request(&mut self) {
        if self.pending.is_some() {
            self.refresh_queued = true;
            return;
        }
        self.last_request = Instant::now();
        let observer = self.observer.clone();
        let utc = self.utc_label();
        let (send, recv) = mpsc::channel();
        self.pending = Some(recv);
        std::thread::spawn(move || {
            let result = (|| -> anyhow::Result<Snapshot> {
                let root = starmaps_app::repository();
                let python = root.join(".venv/bin/python");
                let output = Command::new(python)
                    .arg(root.join("scripts/earth_sky_ephemeris.py"))
                    .args([
                        "--latitude",
                        &observer.latitude_deg.to_string(),
                        "--longitude",
                        &observer.longitude_deg.to_string(),
                        "--height",
                        &observer.height_m.to_string(),
                        "--name",
                        &observer.name,
                        "--utc",
                        &utc,
                    ])
                    .output()?;
                anyhow::ensure!(
                    output.status.success(),
                    "{}",
                    String::from_utf8_lossy(&output.stderr)
                        .lines()
                        .filter(|s| !s.trim().is_empty())
                        .last()
                        .unwrap_or("Could not calculate the selected observer/time")
                );
                let frame: Snapshot = serde_json::from_slice(&output.stdout)?;
                frame.validate()?;
                Ok(frame)
            })()
            .map_err(|e| format!("{e:#}"));
            let _ = send.send(result);
        });
    }
    pub fn tick(&mut self) {
        let seconds = self.clock.seconds();
        if !(sky_time::MIN_TIME..=sky_time::MAX_TIME).contains(&seconds) {
            self.clock.set_playing(false);
            self.clock
                .seek(seconds.clamp(sky_time::MIN_TIME, sky_time::MAX_TIME));
            self.live = false;
            self.notice = "Playback reached the supported date limit (1900–2100).".into();
        }
        if let Some(result) = self.pending.as_ref().and_then(|r| r.try_recv().ok()) {
            self.pending = None;
            if self.refresh_queued {
                self.refresh_queued = false;
                self.request();
                return;
            }
            match result {
                Ok(frame) => {
                    self.error.clear();
                    let root = starmaps_app::repository().join("datasets/earth-sky");
                    let _ = std::fs::create_dir_all(&root);
                    if let Ok(bytes) = serde_json::to_vec_pretty(&frame) {
                        let _ = std::fs::write(root.join("current.json"), bytes);
                    }
                    self.frame = Some(Arc::new(frame));
                }
                Err(e) => {
                    self.clock.set_playing(false);
                    self.live = false;
                    self.error = e;
                }
            }
        }
        if self.pending.is_none()
            && self.error.is_empty()
            && (self.frame.is_none()
                || (self.last_request.elapsed().as_secs_f64() >= 0.5
                    && self
                        .frame
                        .as_ref()
                        .is_some_and(|f| (self.clock.seconds() - f.unix_seconds).abs() >= 60.)))
        {
            self.request();
        }
    }
    pub fn ready(&self) -> bool {
        self.frame.is_some()
    }
    pub fn elapsed(&self) -> f64 {
        self.frame
            .as_ref()
            .map(|f| self.clock.seconds() - f.unix_seconds)
            .unwrap_or(0.)
    }
    pub fn utc_label(&self) -> String {
        sky_time::format_utc(self.clock.seconds())
    }
    pub fn set_playback(&mut self, rate: f64) {
        self.live = false;
        if rate != 0. {
            self.clock.set_rate(rate);
        }
        self.clock.set_playing(rate != 0.);
    }
    fn seek(&mut self, seconds: f64) {
        self.live = false;
        self.clock.set_playing(false);
        self.clock
            .seek(seconds.clamp(sky_time::MIN_TIME, sky_time::MAX_TIME));
        self.utc_input = self.utc_label();
        self.error.clear();
        self.notice.clear();
        // A large jump must not display planets calculated for the old date.
        self.frame = None;
        self.request();
    }
    fn now(&mut self) {
        self.seek(chrono::Utc::now().timestamp_millis() as f64 / 1000.);
        self.clock.set_rate(1.);
        self.clock.set_playing(true);
        self.live = true;
    }
    pub fn start_tracking(&mut self, target: TrackingTarget) {
        self.tracking = Some(target);
        self.notice.clear();
        self.update_tracking();
    }
    pub fn stop_tracking(&mut self) {
        self.tracking = None;
    }
    pub fn update_tracking(&mut self) {
        if let (Some(target), Some(frame)) = (&self.tracking, &self.frame) {
            let [az, alt] =
                earth_sky::azimuth_altitude(frame.horizontal(target.direction(), self.elapsed()));
            self.azimuth = az;
            self.altitude = alt;
        }
    }
    fn tracking_controls(&mut self, ui: &mut egui::Ui, candidate: Option<TrackingTarget>) {
        ui.separator();
        ui.strong("Sky tracking");
        if let Some(target) = self.tracking.clone() {
            ui.label(format!("Tracking {}", target.name));
            if ui.button("Stop tracking").clicked() {
                self.stop_tracking();
            }
            if self.ground && self.altitude < 0. {
                ui.small("Target is below the horizon; Earth ground hides it. Advance time or turn ground off.");
            }
        }
        if let Some(target) = candidate {
            if self.tracking.as_ref() != Some(&target)
                && ui.button(format!("Track {}", target.name)).clicked()
            {
                self.start_tracking(target);
            }
        } else if self.tracking.is_none() {
            ui.small("Select a star or centre a constellation to choose a target.");
        }
        ui.small("Drag, arrow keys or compass controls stop tracking. Zoom keeps tracking.");
    }
    pub fn camera(&self) -> Camera {
        earth_sky::horizon_camera(self.azimuth, self.altitude)
    }
    pub fn fitted_pattern_fov(
        &self,
        pattern: &starmaps_app::sky_layers::Pattern,
        size: [f64; 2],
    ) -> Option<f64> {
        let frame = self.frame.as_ref()?;
        let camera = self.camera();
        let extent = size[0].max(size[1]);
        let elapsed = self.elapsed();
        let slope = pattern
            .vertices
            .iter()
            .filter_map(|v| {
                let enu = frame.horizontal(v.direction(), elapsed);
                if self.ground && enu[2] < 0. {
                    return None;
                }
                let [x, y, z] = camera.rotate(enu);
                (z > 0.01)
                    .then_some((x.abs() * extent / size[0] / z).max(y.abs() * extent / size[1] / z))
            })
            .fold(0_f64, f64::max);
        Some((2. * (slope * 1.15).atan()).to_degrees().clamp(20., 160.))
    }
    pub fn turn(&mut self, right_deg: f64, up_deg: f64) {
        self.stop_tracking();
        self.azimuth = (self.azimuth + right_deg).rem_euclid(360.);
        self.altitude = (self.altitude + up_deg).clamp(-85., 89.);
    }
    pub fn focus_icrs(&mut self, ra: f64, dec: f64) {
        self.stop_tracking();
        if let Some(frame) = &self.frame {
            let direction = starmaps_core::icrs_direction(Some(ra), Some(dec)).unwrap();
            let [az, alt] =
                earth_sky::azimuth_altitude(frame.horizontal(direction, self.elapsed()));
            self.azimuth = az;
            self.altitude = alt.max(10.);
            self.notice = if alt < 0. {
                format!(
                    "That direction is {:.1}° below this observer’s geometric horizon at this time. Change UTC to see it rise.",
                    -alt
                )
            } else {
                String::new()
            };
        }
    }
    pub fn controls(&mut self, ui: &mut egui::Ui, candidate: Option<TrackingTarget>) {
        egui::CollapsingHeader::new("Earth observer · location & time")
            .default_open(true)
            .show(ui, |ui| {
                ui.label(&self.observer.name);
                ui.horizontal(|ui| {
                    ui.add(
                        egui::DragValue::new(&mut self.observer.latitude_deg)
                            .speed(0.01)
                            .range(-90. ..=90.)
                            .prefix("Lat ")
                            .suffix("°"),
                    );
                    ui.add(
                        egui::DragValue::new(&mut self.observer.longitude_deg)
                            .speed(0.01)
                            .range(-180. ..=180.)
                            .prefix("Lon ")
                            .suffix("°"),
                    );
                });
                ui.add(
                    egui::DragValue::new(&mut self.observer.height_m)
                        .range(-500. ..=10000.)
                        .prefix("Height ")
                        .suffix(" m"),
                );
                if ui.button("Apply observer location").clicked() {
                    self.observer.name = if (self.observer.latitude_deg - 53.3498).abs() < 0.001
                        && (self.observer.longitude_deg + 6.2603).abs() < 0.001
                    {
                        "Dublin, Ireland · city centre".into()
                    } else {
                        format!(
                            "Observer {:.4}°, {:.4}°",
                            self.observer.latitude_deg, self.observer.longitude_deg
                        )
                    };
                    self.error.clear();
                    self.frame = None;
                    self.request();
                }
                ui.separator();
                ui.strong("Sky time");
                ui.horizontal(|ui| {
                    if ui
                        .button(if self.clock.playing {
                            "⏸ Pause"
                        } else {
                            "▶ Play"
                        })
                        .clicked()
                    {
                        self.live = false;
                        self.clock.set_playing(!self.clock.playing);
                        self.utc_input = self.utc_label();
                    }
                    let mut rate = self.clock.rate;
                    egui::ComboBox::from_id_salt("earth-time-rate")
                        .selected_text(format!("{rate:+.0}×"))
                        .show_ui(ui, |ui| {
                            for rate_option in [-600., -300., -60., -1., 1., 60., 300., 600.] {
                                ui.selectable_value(
                                    &mut rate,
                                    rate_option,
                                    format!("{rate_option:+.0}×"),
                                );
                            }
                        });
                    if rate != self.clock.rate {
                        self.live = false;
                        self.clock.set_rate(rate);
                    }
                    if ui.button("Now").clicked() {
                        self.now();
                    }
                });
                ui.small("60× = 1 minute/second · negative speeds rewind");
                ui.horizontal_wrapped(|ui| {
                    for (label, step) in [
                        ("−1 day", -86400.),
                        ("−1 h", -3600.),
                        ("−1 min", -60.),
                        ("+1 min", 60.),
                        ("+1 h", 3600.),
                        ("+1 day", 86400.),
                    ] {
                        if ui.small_button(label).clicked() {
                            self.seek(self.clock.seconds() + step);
                        }
                    }
                });
                ui.label("UTC date and time");
                ui.text_edit_singleline(&mut self.utc_input)
                    .on_hover_text("YYYY-MM-DDTHH:MM:SSZ; applying a time pauses playback");
                ui.horizontal(|ui| {
                    if ui.button("Apply UTC").clicked() {
                        match sky_time::parse_utc(&self.utc_input) {
                            Ok(seconds) => self.seek(seconds),
                            Err(error) => {
                                self.clock.set_playing(false);
                                self.live = false;
                                self.error = error;
                            }
                        }
                    }
                    if ui.button("Today 21:00 local").clicked() {
                        if let Some(local) = chrono::Local::now()
                            .date_naive()
                            .and_hms_opt(21, 0, 0)
                            .and_then(|n| n.and_local_timezone(chrono::Local).single())
                        {
                            self.seek(local.timestamp() as f64);
                        }
                    }
                });
                ui.label(self.utc_label());
                if let Some(time) =
                    chrono::DateTime::from_timestamp(self.clock.seconds().floor() as i64, 0)
                {
                    ui.small(format!(
                        "Local: {}",
                        time.with_timezone(&chrono::Local)
                            .format("%d %b %Y %H:%M:%S %Z")
                    ));
                }
                ui.small(if self.live {
                    "Live · current time".into()
                } else if self.clock.playing {
                    format!(
                        "Playing at {:+.0}× · {}",
                        self.clock.rate,
                        if self.tracking.is_some() {
                            "following target"
                        } else {
                            "fixed ground viewpoint"
                        }
                    )
                } else {
                    "Paused · fixed time".into()
                });
                self.tracking_controls(ui, candidate);
                if self.frame.as_ref().is_some_and(|f| {
                    f.bodies.iter().any(|b| {
                        b.id == "sun"
                            && f.cirs_to_horizontal(b.cirs_direction, self.elapsed())[2] > 0.
                    })
                }) {
                    ui.small("Daylight · stars remain shown for orientation");
                }
                if self.pending.is_some() {
                    ui.horizontal(|ui| {
                        ui.spinner();
                        ui.small("Calculating Earth sky…");
                    });
                }
                if !self.error.is_empty() {
                    ui.colored_label(Color32::LIGHT_RED, &self.error);
                }
                if !self.notice.is_empty() {
                    ui.colored_label(Color32::LIGHT_YELLOW, &self.notice);
                }
                ui.horizontal(|ui| {
                    for (name, az) in [("N", 0.), ("E", 90.), ("S", 180.), ("W", 270.)] {
                        if ui.small_button(name).clicked() {
                            self.stop_tracking();
                            self.azimuth = az;
                            self.altitude = 20.;
                            self.notice.clear();
                        }
                    }
                });
                if ui
                    .add(egui::Slider::new(&mut self.altitude, -90. ..=90.).text("Look altitude °"))
                    .changed()
                {
                    self.stop_tracking();
                }
                ui.checkbox(&mut self.ground, "Earth ground & horizon");
                ui.checkbox(&mut self.solar_system, "Sun, Moon & Solar System planets");
                if self.solar_system {
                    if let Some(frame) = self.frame.clone() {
                        ui.horizontal_wrapped(|ui| {
                            for body in &frame.bodies {
                                let [az, alt] = earth_sky::azimuth_altitude(
                                    frame.cirs_to_horizontal(body.cirs_direction, self.elapsed()),
                                );
                                if ui
                                    .add_enabled(
                                        alt >= 0. || !self.ground,
                                        egui::Button::new(&body.name),
                                    )
                                    .on_hover_text(format!(
                                        "Azimuth {az:.1}° · altitude {alt:+.1}°"
                                    ))
                                    .on_disabled_hover_text(format!(
                                        "Below the horizon ({alt:.1}°). Change time to see it rise."
                                    ))
                                    .clicked()
                                {
                                    self.stop_tracking();
                                    self.azimuth = az;
                                    self.altitude = alt.max(5.);
                                    self.notice.clear();
                                }
                            }
                        });
                    }
                }
                ui.small("Geometric horizon · native star colours · built-in ephemeris");
            });
    }
    pub fn paint(
        &mut self,
        painter: &egui::Painter,
        rect: Rect,
        fov: f64,
        click: Option<Pos2>,
    ) -> bool {
        self.body_checks.clear();
        let size = [rect.width() as f64, rect.height() as f64];
        let camera = self.camera();
        let elapsed = self.elapsed();
        let point = |xy: [f64; 2]| rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
        let horizon = rect.top() + earth_sky::horizon_y(self.altitude, size, fov) as f32;
        self.ground_line = Some(horizon as f64);
        if self.ground && horizon < rect.bottom() {
            let top = horizon.max(rect.top());
            let ground = Rect::from_min_max(Pos2::new(rect.left(), top), rect.max);
            painter.rect_filled(ground, 0., Color32::from_rgb(18, 34, 29));
            painter.line_segment(
                [Pos2::new(rect.left(), top), Pos2::new(rect.right(), top)],
                Stroke::new(1.2, Color32::from_rgb(85, 132, 100)),
            );
            painter.text(
                Pos2::new(rect.left() + 12., (top + 14.).min(rect.bottom() - 25.)),
                egui::Align2::LEFT_TOP,
                "EARTH · local ground",
                egui::FontId::proportional(12.),
                Color32::from_rgb(126, 161, 136),
            );
        }
        for (name, az) in [
            ("N", 0.),
            ("NE", 45.),
            ("E", 90.),
            ("SE", 135.),
            ("S", 180.),
            ("SW", 225.),
            ("W", 270.),
            ("NW", 315.),
        ] {
            if let Some(xy) = camera.sky(earth_sky::horizontal_direction(az, 0.), size, fov) {
                let p = point(xy);
                if rect.contains(p) {
                    painter.text(
                        p - Vec2::new(0., 8.),
                        egui::Align2::CENTER_BOTTOM,
                        name,
                        egui::FontId::proportional(13.),
                        Color32::from_rgb(145, 185, 158),
                    );
                }
            }
        }
        if self.solar_system {
            if let Some(frame) = &self.frame {
                for body in &frame.bodies {
                    let enu = frame.cirs_to_horizontal(body.cirs_direction, elapsed);
                    if self.ground && enu[2] < 0. {
                        continue;
                    }
                    if let Some(xy) = camera.sky(enu, size, fov) {
                        let p = point(xy);
                        if rect.shrink(5.).contains(p) {
                            let c = Color32::from_rgb(body.rgb[0], body.rgb[1], body.rgb[2]);
                            let r = if body.id == "sun" || body.id == "moon" {
                                6.
                            } else {
                                3.5
                            };
                            painter.circle_filled(p, r, c);
                            painter.circle_stroke(p, r + 2., Stroke::new(0.7, c));
                            painter.text(
                                p + Vec2::new(r + 5., -4.),
                                egui::Align2::LEFT_BOTTOM,
                                &body.name,
                                egui::FontId::proportional(12.),
                                c,
                            );
                            self.body_checks.push(serde_json::json!({"id":body.id,"name":body.name,"altaz_deg":earth_sky::azimuth_altitude(enu),"logical_xy":[p.x,p.y]}));
                        }
                    }
                }
            }
        }
        // A fixed observer badge remains when looking so high that the physical
        // horizon lies outside the field; the ground is never moved artificially.
        let badge = Rect::from_min_max(Pos2::new(rect.left(), rect.bottom() - 27.), rect.max);
        painter.rect_filled(badge, 0., Color32::from_rgb(14, 29, 27));
        let label = self
            .frame
            .as_ref()
            .map(|f| {
                format!(
                    "EARTH  ·  {}  ·  {}  ·  facing {:.0}° / altitude {:+.0}°{}",
                    f.observer.name,
                    self.utc_label(),
                    self.azimuth,
                    self.altitude,
                    self.tracking
                        .as_ref()
                        .map(|t| format!(" · tracking {}", t.name))
                        .unwrap_or_default()
                )
            })
            .unwrap_or("EARTH · setting observer…".into());
        painter.text(
            badge.left_center() + Vec2::new(10., 0.),
            egui::Align2::LEFT_CENTER,
            label,
            egui::FontId::proportional(11.),
            Color32::from_rgb(148, 185, 164),
        );
        if let Some(click) = click {
            let hit = self
                .body_checks
                .iter()
                .filter_map(|b| {
                    let a = b["logical_xy"].as_array()?;
                    let p = Pos2::new(a[0].as_f64()? as f32, a[1].as_f64()? as f32);
                    let distance = p.distance_sq(click);
                    (distance < 144.).then(|| (distance, b["id"].as_str().unwrap().to_owned()))
                })
                .min_by(|a, b| a.0.total_cmp(&b.0));
            self.selected_body = hit.map(|(_, id)| id);
            return self.selected_body.is_some();
        }
        false
    }
    pub fn inspector(&mut self, ctx: &egui::Context) {
        let Some(frame) = self.frame.clone() else {
            return;
        };
        let Some(body) = self
            .selected_body
            .as_ref()
            .and_then(|id| frame.bodies.iter().find(|b| b.id == *id))
        else {
            return;
        };
        let [az, alt] = earth_sky::azimuth_altitude(
            frame.cirs_to_horizontal(body.cirs_direction, self.elapsed()),
        );
        let mut open = true;
        egui::Window::new("Solar System object")
            .id(egui::Id::new("earth-planet-inspector"))
            .open(&mut open)
            .show(ctx, |ui| {
                ui.heading(&body.name);
                ui.label(&frame.observer.name);
                ui.label(self.utc_label());
                ui.label(format!("Azimuth {az:.2}° · altitude {alt:+.2}°"));
                ui.label(format!("Distance {:.6} AU", body.distance_au));
                if alt < 0. {
                    ui.label("Currently below the geometric horizon");
                }
                ui.small("Topocentric position · built-in Astropy/ERFA ephemeris");
                ui.small(
                    "Position markers are enlarged for visibility; disk sizes are illustrative.",
                );
            });
        if !open {
            self.selected_body = None;
        }
    }
    pub fn audit(&self) -> serde_json::Value {
        serde_json::json!({"observer":self.frame.as_ref().map(|f|&f.observer),"utc":self.utc_label(),"unix_seconds":self.clock.seconds(),"snapshot_utc":self.frame.as_ref().map(|f|&f.utc),"playing":self.clock.playing,"time_rate":self.clock.rate,"snapshot_age_seconds":self.elapsed(),"tracking":self.tracking,"tracking_below_horizon":self.tracking.is_some()&&self.altitude<0.,"live":self.live,"ready":self.ready(),"error":self.error,"azimuth_deg":self.azimuth,"altitude_deg":self.altitude,"ground":self.ground,"horizon_y":self.ground_line,"solar_system":self.solar_system,"bodies":self.frame.as_ref().map(|f|&f.bodies),"body_checks":self.body_checks,"frame_policy":self.frame.as_ref().map(|f|&f.frame_policy)})
    }
}

#[cfg(test)]
mod time_tests {
    use super::*;

    #[test]
    fn ephemeris_refresh_keeps_the_simulated_instant() {
        let mut state = State::new(51.4779, 0., "2026-12-26T21:00:00Z".into());
        let frame: Snapshot = serde_json::from_str(include_str!(
            "../../../datasets/earth-sky/verification/greenwich-reference.json"
        ))
        .unwrap();
        // A worker response can arrive after the clock has moved beyond its epoch.
        state.clock.seek(frame.unix_seconds + 20.);
        let expected = state.utc_label();
        let (send, receive) = mpsc::channel();
        state.pending = Some(receive);
        send.send(Ok(frame)).unwrap();
        state.tick();
        assert_eq!(state.utc_label(), expected);
        assert!((state.elapsed() - 20.).abs() < 1e-6);
        assert!(!state.clock.playing);
        assert!(state.ready());
    }

    #[test]
    fn ephemeris_failure_pauses_playback_and_date_limit_stops_rewind() {
        let mut state = State::new(53.3498, -6.2603, "2026-12-26T21:00:00Z".into());
        state.set_playback(600.);
        let (send, receive) = mpsc::channel();
        state.pending = Some(receive);
        send.send(Err("Ephemeris unavailable".into())).unwrap();
        state.tick();
        assert!(!state.clock.playing);
        assert_eq!(state.error, "Ephemeris unavailable");
        state.clock.seek(sky_time::MIN_TIME - 1.);
        state.set_playback(-600.);
        state.tick();
        assert!(!state.clock.playing);
        assert_eq!(state.clock.seconds(), sky_time::MIN_TIME);
        assert!(state.notice.contains("date limit"));
    }
}

#[cfg(test)]
mod tracking_tests {
    use super::*;

    fn state() -> State {
        let mut state = State::new(51.4779, 0., "2026-12-26T21:00:00Z".into());
        let frame: Snapshot = serde_json::from_str(include_str!(
            "../../../datasets/earth-sky/verification/greenwich-reference.json"
        ))
        .unwrap();
        state.frame = Some(Arc::new(frame));
        state
    }
    fn target() -> TrackingTarget {
        TrackingTarget {
            name: "Test star".into(),
            kind: "star".into(),
            id: "test".into(),
            ra_deg: 90.,
            dec_deg: 10.,
        }
    }
    #[test]
    fn tracking_centres_the_same_direction_after_forward_and_reverse_time_changes() {
        let mut state = state();
        let epoch = state.frame.as_ref().unwrap().unix_seconds;
        let target = target();
        state.start_tracking(target.clone());
        let initial_az = state.azimuth;
        for elapsed in [3600., -3600., 0.] {
            state.clock.seek(epoch + elapsed);
            state.update_tracking();
            let enu = state
                .frame
                .as_ref()
                .unwrap()
                .horizontal(target.direction(), state.elapsed());
            let [x, y, z] = state.camera().rotate(enu);
            assert!(x.abs() < 1e-12 && y.abs() < 1e-12 && (z - 1.).abs() < 1e-12);
            if elapsed != 0. {
                assert!((state.azimuth - initial_az).abs() > 1.);
            }
        }
        state.turn(1., 0.);
        assert!(state.tracking.is_none());
        let manual_az = state.azimuth;
        state.clock.seek(epoch + 7200.);
        state.update_tracking();
        assert_eq!(state.azimuth, manual_az);
    }
    #[test]
    fn below_horizon_tracking_respects_ground_and_manual_focus_releases_it() {
        let mut state = state();
        let frame = state.frame.clone().unwrap();
        let ra = (0..360)
            .map(|v| v as f64)
            .find(|ra| {
                frame.horizontal(
                    starmaps_core::icrs_direction(Some(*ra), Some(0.)).unwrap(),
                    0.,
                )[2] < -0.5
            })
            .unwrap();
        let mut target = target();
        target.ra_deg = ra;
        target.dec_deg = 0.;
        target.kind = "constellation".into();
        state.start_tracking(target.clone());
        assert!(state.altitude < -30. && state.ground);
        assert!(
            frame
                .project(target.direction(), 0., &state.camera(), [800., 600.], 60.)
                .is_none()
        );
        state.focus_icrs(90., 10.);
        assert!(state.tracking.is_none());
    }
}
