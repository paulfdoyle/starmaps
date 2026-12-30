//! Bounded measured terrain and deterministic driving state, in local metres.
use serde::Deserialize;
use std::path::Path;

#[derive(Clone, Deserialize)]
pub struct Asset {
    pub path: String,
    pub sha256: String,
    #[serde(default)]
    pub source_url: Option<String>,
    #[serde(default)]
    pub kind: String,
}
#[derive(Clone, Deserialize)]
pub struct RoutePoint {
    pub east_m: f64,
    pub north_m: f64,
    pub sol: u32,
}
#[derive(Clone, Deserialize)]
pub struct Route {
    pub points: Vec<RoutePoint>,
    pub source_url: String,
    pub note: String,
}
#[derive(Clone, Deserialize)]
pub struct RockCourse {
    pub start_east_north_m: [f64; 2],
    pub heading_rad: f64,
    pub camera_yaw_rad: f64,
}
#[derive(Clone, Deserialize)]
pub struct Manifest {
    pub format: String,
    pub title: String,
    #[serde(default)]
    pub rock_drive_demo: Option<RockCourse>,
    pub extent_m: [f64; 2],
    pub grid_shape: [usize; 2],
    pub sample_spacing_m: f64,
    pub origin_lon_lat_deg: [f64; 2],
    pub source_sphere_radius_m: f64,
    pub height: Asset,
    #[serde(default)]
    pub coverage: Option<Asset>,
    #[serde(default)]
    pub mesh: Option<Asset>,
    #[serde(default)]
    pub render_mesh: Option<Asset>,
    #[serde(default)]
    pub surface: Option<Asset>,
    #[serde(default)]
    pub sky: Option<Asset>,
    #[serde(default)]
    pub natural_reference: Option<Asset>,
    pub texture: Asset,
    pub route: Route,
    pub source_url: String,
    pub source_item: String,
    pub credit: String,
    pub limits: Vec<String>,
}
pub struct Terrain {
    pub manifest: Manifest,
    pub heights: Vec<f32>,
    pub coverage: Option<Vec<u8>>,
    pub surface: Option<crate::mars_surface::Surface>,
    pub cumulative: Vec<f64>,
    pub zero_m: f64,
    pub ruts: std::sync::RwLock<crate::mars_regolith::Regolith>,
}
#[derive(Clone, Copy, Debug, Default)]
pub struct Pose {
    pub east: f64,
    pub north: f64,
    pub heading: f64,
    pub sol: u32,
}
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Mode {
    Route,
    Free,
}
pub struct Drive {
    pub pose: Pose,
    pub distance_m: f64,
    pub speed_m_s: f64,
    pub playing: bool,
    pub mode: Mode,
    pub blocked: bool,
    pub steering: f64,
    pub wheel_travel: [f64; 6],
    pub contact: Option<crate::mars_mobility::ContactPose>,
    pub soil: Option<crate::mars_soil::Soil>,
    pub slip: f64,
    pub slope_rad: f64,
    pub ground_speed_m_s: f64,
    pub wheel_speed_m_s: f64,
    pub drift_m: [f64; 2],
}
impl Default for Drive {
    fn default() -> Self {
        Self {
            pose: Pose::default(),
            distance_m: 0.,
            speed_m_s: 2.,
            playing: false,
            mode: Mode::Route,
            blocked: false,
            steering: 0.,
            wheel_travel: [0.; 6],
            contact: None,
            soil: None,
            slip: 0.,
            slope_rad: 0.,
            ground_speed_m_s: 0.,
            wheel_speed_m_s: 0.,
            drift_m: [0.; 2],
        }
    }
}
impl Terrain {
    pub fn load(root: &Path) -> anyhow::Result<Self> {
        let manifest: Manifest =
            serde_json::from_slice(&std::fs::read(root.join("manifest.json"))?)?;
        anyhow::ensure!(
            manifest.format == "starmaps.mars-driving.v1",
            "Unknown terrain format"
        );
        let [rows, cols] = manifest.grid_shape;
        anyhow::ensure!(
            (2..=1025).contains(&rows) && (2..=1025).contains(&cols),
            "Terrain grid exceeds limit"
        );
        anyhow::ensure!(
            manifest.height.path == "height.f32" && manifest.texture.path == "ortho.jpg",
            "Invalid terrain asset path"
        );
        let bytes = std::fs::read(root.join(&manifest.height.path))?;
        anyhow::ensure!(
            bytes.len() == rows * cols * 4
                && crate::extragalactic::hash(&bytes) == manifest.height.sha256,
            "Invalid terrain height asset"
        );
        let heights: Vec<_> = bytes
            .chunks_exact(4)
            .map(|p| f32::from_le_bytes(p.try_into().unwrap()))
            .collect();
        anyhow::ensure!(
            heights
                .iter()
                .all(|h| h.is_finite() && (-10000. ..=20000.).contains(h)),
            "Invalid terrain sample"
        );
        let coverage = if let Some(asset) = &manifest.coverage {
            anyhow::ensure!(asset.path == "coverage.u8", "Invalid coverage path");
            let bytes = std::fs::read(root.join(&asset.path))?;
            anyhow::ensure!(
                bytes.len() == rows * cols
                    && bytes.iter().all(|v| *v <= 1)
                    && crate::extragalactic::hash(&bytes) == asset.sha256,
                "Invalid coverage mask"
            );
            Some(bytes)
        } else {
            None
        };
        let surface = if let Some(asset) = &manifest.mesh {
            anyhow::ensure!(asset.path == "terrain.mesh", "Invalid stereo mesh path");
            let bytes = std::fs::read(root.join(&asset.path))?;
            anyhow::ensure!(
                crate::extragalactic::hash(&bytes) == asset.sha256,
                "Contact mesh hash mismatch"
            );
            Some(crate::mars_surface::Surface::from_mesh(&bytes)?)
        } else {
            None
        };
        let mut cumulative = vec![0.];
        for pair in manifest.route.points.windows(2) {
            let distance =
                (pair[1].east_m - pair[0].east_m).hypot(pair[1].north_m - pair[0].north_m);
            anyhow::ensure!(
                distance <= 50. && distance > 0.,
                "Route contains gap or duplicate"
            );
            cumulative.push(cumulative.last().unwrap() + distance);
        }
        anyhow::ensure!(manifest.route.points.len() > 1, "Empty drive route");
        let zero_m = heights[rows / 2 * cols + cols / 2] as f64;
        let result = Self {
            manifest,
            heights,
            coverage,
            surface,
            cumulative,
            zero_m,
            ruts: Default::default(),
        };
        anyhow::ensure!(
            result
                .manifest
                .route
                .points
                .iter()
                .all(|p| result.height(p.east_m, p.north_m).is_some()),
            "Route outside measured patch"
        );
        Ok(result)
    }
    pub fn length(&self) -> f64 {
        *self.cumulative.last().unwrap()
    }
    pub fn height(&self, east: f64, north: f64) -> Option<f64> {
        self.base_height(east, north)
            .map(|h| h + self.ruts.read().unwrap().sample(east, north))
    }
    pub fn reset_soil(&self) {
        self.ruts.write().unwrap().clear();
    }
    pub fn rut_depth(&self) -> f64 {
        self.ruts.read().unwrap().max_depth()
    }
    pub fn rut_upload(&self) -> Option<crate::mars_regolith::Upload> {
        self.ruts.write().unwrap().take_upload()
    }
    pub fn base_height(&self, east: f64, north: f64) -> Option<f64> {
        if let Some(surface) = &self.surface {
            return surface.height(east, north);
        }
        let [rows, cols] = self.manifest.grid_shape;
        let step = self.manifest.sample_spacing_m;
        let x = (east + self.manifest.extent_m[0] * 0.5) / step - 0.5;
        let y = (self.manifest.extent_m[1] * 0.5 - north) / step - 0.5;
        if !x.is_finite()
            || !y.is_finite()
            || x < -1e-9
            || y < -1e-9
            || x > cols as f64 - 1. + 1e-9
            || y > rows as f64 - 1. + 1e-9
        {
            return None;
        }
        let x = x.clamp(0., cols as f64 - 1.);
        let y = y.clamp(0., rows as f64 - 1.);
        let a = x.floor().min(cols as f64 - 2.) as usize;
        let b = y.floor().min(rows as f64 - 2.) as usize;
        let u = x - a as f64;
        let v = y - b as f64;
        if let Some(mask) = &self.coverage {
            if [
                b * cols + a,
                b * cols + a + 1,
                (b + 1) * cols + a,
                (b + 1) * cols + a + 1,
            ]
            .iter()
            .any(|i| mask[*i] == 0)
            {
                return None;
            }
        }
        let sample = |i, j| self.heights[j * cols + i] as f64;
        Some(
            (sample(a, b) * (1. - u) + sample(a + 1, b) * u) * (1. - v)
                + (sample(a, b + 1) * (1. - u) + sample(a + 1, b + 1) * u) * v,
        )
    }
    pub fn at(&self, distance: f64) -> Pose {
        let d = distance.clamp(0., self.length());
        let i = self
            .cumulative
            .partition_point(|s| *s <= d)
            .saturating_sub(1)
            .min(self.cumulative.len() - 2);
        let a = &self.manifest.route.points[i];
        let b = &self.manifest.route.points[i + 1];
        let t = (d - self.cumulative[i]) / (self.cumulative[i + 1] - self.cumulative[i]);
        Pose {
            east: a.east_m + (b.east_m - a.east_m) * t,
            north: a.north_m + (b.north_m - a.north_m) * t,
            heading: (b.east_m - a.east_m).atan2(b.north_m - a.north_m),
            sol: if t < 1. { a.sol } else { b.sol },
        }
    }
    pub fn gradient(&self, p: Pose) -> [f64; 2] {
        let d = self.manifest.sample_spacing_m.max(0.1);
        let Some(h) = self.height(p.east, p.north) else {
            return [0.; 2];
        };
        [
            (self.height(p.east + d, p.north).unwrap_or(h)
                - self.height(p.east - d, p.north).unwrap_or(h))
                / (2. * d),
            (self.height(p.east, p.north + d).unwrap_or(h)
                - self.height(p.east, p.north - d).unwrap_or(h))
                / (2. * d),
        ]
    }
}
impl Drive {
    fn settle_soil(
        &mut self,
        t: &Terrain,
        dt: f64,
        previous: Option<&crate::mars_mobility::ContactPose>,
        wheel_delta: [f64; 6],
    ) {
        let Some(soil) = self.soil else {
            return;
        };
        let Some(c) = self.contact.clone() else {
            return;
        };
        let edit = t.ruts.write().unwrap().compact(
            |e, n| t.base_height(e, n),
            previous,
            &c,
            wheel_delta,
            soil,
            self.slip,
            dt * (self.speed_m_s / 0.042),
        );
        if !edit.changed() {
            return;
        }
        let next = crate::mars_mobility::ContactPose::solve_with_seed(
            t,
            self.pose,
            self.steering,
            self.wheel_travel,
            Some(&c),
        );
        if let Some(next) = next {
            self.contact = Some(next);
        } else {
            t.ruts.write().unwrap().rollback(edit);
        }
    }
    pub fn reset(&mut self, t: &Terrain) {
        self.distance_m = 0.;
        self.pose = t.at(0.);
        self.playing = false;
        self.blocked = false;
        self.steering = 0.;
        self.wheel_travel = [0.; 6];
        self.slip = 0.;
        self.ground_speed_m_s = 0.;
        self.wheel_speed_m_s = 0.;
        self.drift_m = [0.; 2];
        self.contact =
            crate::mars_mobility::ContactPose::solve(t, self.pose, 0., self.wheel_travel);
    }
    pub fn tick(&mut self, t: &Terrain, seconds: f64, throttle: f64, steer: f64) {
        let dt = seconds.clamp(0., 0.1);
        let steps = if self.mode == Mode::Free && throttle.abs() > 1e-10 {
            (self.speed_m_s * dt / 0.008).ceil().max(1.) as usize
        } else {
            1
        };
        let before = self.distance_m;
        let wheels = self.wheel_travel;
        let mut drift = [0.; 2];
        for _ in 0..steps {
            self.tick_step(t, dt / steps as f64, throttle, steer);
            for i in 0..2 {
                drift[i] += self.drift_m[i];
            }
            if self.blocked {
                break;
            }
        }
        if self.mode == Mode::Free {
            self.ground_speed_m_s = (self.distance_m - before) / dt.max(1e-9);
            self.wheel_speed_m_s = (0..6)
                .map(|i| (self.wheel_travel[i] - wheels[i]).abs())
                .sum::<f64>()
                / (6. * dt.max(1e-9));
            self.drift_m = drift;
        }
    }
    fn tick_step(&mut self, t: &Terrain, seconds: f64, throttle: f64, steer: f64) {
        let dt = seconds.clamp(0., 0.1);
        let previous_contact = self.contact.clone();
        let previous_travel = self.wheel_travel;
        self.blocked = false;
        if self.mode == Mode::Route {
            if self.playing {
                let before = self.distance_m;
                self.distance_m = (self.distance_m + self.speed_m_s * dt).min(t.length());
                self.pose = t.at(self.distance_m);
                for distance in &mut self.wheel_travel {
                    *distance += self.distance_m - before;
                }
                if self.distance_m >= t.length() {
                    self.playing = false;
                }
            }
            self.contact = crate::mars_mobility::ContactPose::solve_with_seed(
                t,
                self.pose,
                self.steering,
                self.wheel_travel,
                self.contact.as_ref(),
            )
            .or_else(|| {
                crate::mars_mobility::ContactPose::solve(
                    t,
                    self.pose,
                    self.steering,
                    self.wheel_travel,
                )
            });
            return;
        }
        let previous_steering = self.steering;
        let target = steer.clamp(-1., 1.) * 0.4;
        self.steering += (target - self.steering).clamp(-dt, dt);
        let travel = throttle.clamp(-1., 1.) * self.speed_m_s * dt;
        let gradient = self
            .contact
            .as_ref()
            .map(|c| {
                let up = c.axes[1];
                [-up[0] / up[2].max(0.1), -up[1] / up[2].max(0.1)]
            })
            .unwrap_or_else(|| t.gradient(self.pose));
        let traction = self
            .soil
            .map(|s| crate::mars_soil::traction(s, gradient, self.pose.heading, throttle))
            .unwrap_or_default();
        self.slip = traction.slip;
        self.slope_rad = traction.slope_rad;
        self.ground_speed_m_s = 0.;
        self.wheel_speed_m_s = 0.;
        self.drift_m = [0.; 2];
        if travel.abs() < 1e-12
            && (self.steering - previous_steering).abs() < 1e-10
            && self.contact.is_some()
        {
            self.settle_soil(t, dt, None, [0.; 6]);
            return;
        }
        let k = crate::mars_mobility::curvature(self.steering);
        let ground = travel * (1. - traction.slip);
        let drift = traction.drift.map(|v| v * travel.abs());
        let heading = self.pose.heading + ground * k;
        let mid = self.pose.heading + ground * k * 0.5;
        let east = self.pose.east + ground * mid.sin() + drift[0];
        let north = self.pose.north + ground * mid.cos() + drift[1];
        let candidate = Pose {
            east,
            north,
            heading,
            ..self.pose
        };
        let margin = if t.coverage.is_some() { 2. } else { 4. };
        let next_travel = std::array::from_fn(|i| {
            let c = crate::mars_mobility::CENTRES[i];
            self.wheel_travel[i] + travel * (1. + k * c[0]).hypot(k * c[2])
        });
        let next_contact = crate::mars_mobility::ContactPose::solve_with_seed(
            t,
            candidate,
            self.steering,
            next_travel,
            self.contact.as_ref(),
        )
        .or_else(|| {
            crate::mars_mobility::ContactPose::solve(t, candidate, self.steering, next_travel)
        });
        let contact_ok = if t.coverage.is_some() {
            next_contact.is_some()
        } else {
            t.height(east, north).is_some()
        };
        if east.abs() > t.manifest.extent_m[0] * 0.5 - margin
            || north.abs() > t.manifest.extent_m[1] * 0.5 - margin
            || !contact_ok
        {
            self.blocked = travel.abs() > 0.;
            self.steering = previous_steering;
        } else {
            let moved = (east - self.pose.east).hypot(north - self.pose.north);
            self.pose = candidate;
            self.distance_m += moved;
            self.ground_speed_m_s = moved / dt.max(1e-9);
            self.drift_m = drift;
            self.wheel_speed_m_s = (0..6)
                .map(|i| (next_travel[i] - self.wheel_travel[i]).abs())
                .sum::<f64>()
                / (6. * dt.max(1e-9));
            self.wheel_travel = next_travel;
            self.contact = next_contact;
        }
        self.settle_soil(
            t,
            dt,
            previous_contact.as_ref(),
            std::array::from_fn(|i| self.wheel_travel[i] - previous_travel[i]),
        );
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn terrain() -> Terrain {
        Terrain::load(&crate::repository().join("datasets/mars_demo")).unwrap()
    }
    #[test]
    fn measured_grid_uses_cell_centres_and_never_extends_unknown_ground() {
        let t = terrain();
        let step = t.manifest.sample_spacing_m;
        assert_eq!(
            t.height(-384. + step * 0.5, 384. - step * 0.5),
            Some(t.heights[0] as f64)
        );
        assert!(t.height(-384., 0.).is_none());
        assert!(t.height(0., 384.).is_none());
        assert!(t.height(f64::NAN, 0.).is_none());
        let p = t.at(0.);
        assert!(t.height(p.east, p.north).unwrap() < -2500.);
        assert!(
            t.heights.iter().copied().reduce(f32::max).unwrap()
                - t.heights.iter().copied().reduce(f32::min).unwrap()
                > 10.
        );
    }
    #[test]
    fn route_playback_free_drive_and_boundaries_are_deterministic() {
        let t = terrain();
        let mut d = Drive::default();
        d.reset(&t);
        d.playing = true;
        for _ in 0..100 {
            d.tick(&t, 0.1, 0., 0.);
        }
        assert!((d.distance_m - 20.).abs() < 1e-8);
        let p = t.at(20.);
        assert!((d.pose.east - p.east).abs() < 1e-8);
        d.mode = Mode::Free;
        let before = d.pose;
        d.tick(&t, 0.1, 1., 1.);
        assert!((d.pose.east - before.east).hypot(d.pose.north - before.north) > 0.1);
        d.pose.east = 380.;
        d.pose.heading = std::f64::consts::FRAC_PI_2;
        d.tick(&t, 0.1, 1., 0.);
        assert!(d.blocked);
        assert_eq!(d.pose.east, 380.);
    }
}
