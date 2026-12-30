//! Catalogue-scale orbital diagrams. Phases and ascending nodes are illustrative.
use crate::extragalactic_nearby::NearbyStar;
use serde::{Deserialize, Serialize};
pub const AU_MPC: f64 = 149_597_870_700. / 3.0856775814913673e22;
pub const EARTH_RADIUS_MPC: f64 = 6_378_100. / 3.0856775814913673e22;
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Quantity {
    pub value: f64,
    pub error_plus: Option<f64>,
    pub error_minus: Option<f64>,
    pub reference: String,
    pub reference_url: Option<String>,
    pub source_column: String,
    pub origin: String,
}
/// JPL Table 1: a, e, I, L, longitude of perihelion, ascending node.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SolarOrbit {
    #[serde(default)]
    pub epoch_days: f64,
    pub elements: [f64; 6],
    pub rates: [f64; 6],
}
impl SolarOrbit {
    pub fn at(&self, days: f64) -> [f64; 6] {
        std::array::from_fn(|i| {
            self.elements[i] + self.rates[i] * (days - self.epoch_days) / 36525.
        })
    }
    pub fn point(&self, angle: f64, days: f64) -> [f64; 3] {
        let [a, e, inc, _, peri, node] = self.at(days);
        let (inc, w, node) = (
            inc.to_radians(),
            (peri - node).to_radians(),
            node.to_radians(),
        );
        let x = a * (angle.cos() - e);
        let y = a * (1. - e * e).sqrt() * angle.sin();
        let ecl_x = (w.cos() * node.cos() - w.sin() * node.sin() * inc.cos()) * x
            + (-w.sin() * node.cos() - w.cos() * node.sin() * inc.cos()) * y;
        let ecl_y = (w.cos() * node.sin() + w.sin() * node.cos() * inc.cos()) * x
            + (-w.sin() * node.sin() + w.cos() * node.cos() * inc.cos()) * y;
        let ecl_z = w.sin() * inc.sin() * x + w.cos() * inc.sin() * y;
        let obliquity = 23.43928_f64.to_radians();
        [
            ecl_x,
            obliquity.cos() * ecl_y - obliquity.sin() * ecl_z,
            obliquity.sin() * ecl_y + obliquity.cos() * ecl_z,
        ]
    }
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct TextureMap {
    pub path: String,
    pub credit: String,
    pub source_page: String,
    pub note: String,
    pub sha256: String,
    #[serde(default)]
    pub uv_rect: Option<[f32; 4]>,
}
/// Cubic Hermite interpolation of geometric ICRF states [day,x,y,z,vx,vy,vz].
/// Positions are AU and velocities AU/day; never extrapolates.
pub fn interpolate_states(rows: &[[f64; 7]], days: f64) -> Option<[f64; 3]> {
    if rows.len() < 2 || days < rows[0][0] || days > rows.last()?[0] {
        return None;
    }
    let hi = rows
        .partition_point(|r| r[0] <= days)
        .min(rows.len() - 1)
        .max(1);
    let (a, b) = (&rows[hi - 1], &rows[hi]);
    let dt = b[0] - a[0];
    let t = (days - a[0]) / dt;
    let t2 = t * t;
    let t3 = t2 * t;
    Some(std::array::from_fn(|i| {
        (2. * t3 - 3. * t2 + 1.) * a[i + 1]
            + (t3 - 2. * t2 + t) * dt * a[i + 4]
            + (-2. * t3 + 3. * t2) * b[i + 1]
            + (t3 - t2) * dt * b[i + 4]
    }))
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Planet {
    pub name: String,
    pub host_name: String,
    pub discovery_method: Option<String>,
    pub discovery_year: Option<i32>,
    pub controversial: bool,
    pub mass_kind: Option<String>,
    pub radius_earth: Option<Quantity>,
    pub semi_major_au: Option<Quantity>,
    pub period_days: Option<Quantity>,
    pub eccentricity: Option<Quantity>,
    pub inclination_deg: Option<Quantity>,
    pub mass_earth: Option<Quantity>,
    #[serde(default)]
    pub solar_orbit: Option<SolarOrbit>,
    #[serde(default)]
    pub display_rgb: Option<[u8; 3]>,
    #[serde(default)]
    pub moons: Vec<Planet>,
    #[serde(default)]
    pub texture: Option<TextureMap>,
    #[serde(default)]
    pub observation: Option<TextureMap>,
    #[serde(default)]
    pub body_class: Option<String>,
    #[serde(default)]
    pub surface_note: Option<String>,
    #[serde(default)]
    pub surface_model: Option<crate::extragalactic_surface::SurfaceModel>,
    #[serde(default)]
    pub shape_axes_km: Option<[f64; 3]>,
    #[serde(default)]
    pub shape_reference: Option<String>,
    #[serde(default)]
    pub pole_ra_dec: Option<[f64; 2]>,
    #[serde(default)]
    pub tidal_lock: bool,
    #[serde(default)]
    pub states: Vec<[f64; 7]>,
    #[serde(default)]
    pub orbit_center_states: Vec<[f64; 7]>,
    #[serde(default)]
    pub orbit_center_name: Option<String>,
    #[serde(default)]
    pub orbit_center_source: serde_json::Value,
    #[serde(default)]
    pub orbit_source: serde_json::Value,
    #[serde(default)]
    pub state_source: serde_json::Value,
}
impl Planet {
    pub fn moon_position_mpc(
        &self,
        star: &NearbyStar,
        planet_index: usize,
        moon_index: usize,
        days: f64,
    ) -> Option<[f64; 3]> {
        let origin = self.position_mpc(star, planet_index, days)?;
        let offset = self
            .moons
            .get(moon_index)?
            .offset_au(star, moon_index, days)?;
        Some(std::array::from_fn(|i| origin[i] + offset[i] * AU_MPC))
    }
    pub fn moon_system_scale(&self) -> Option<f64> {
        self.moons
            .iter()
            .filter_map(|m| {
                m.semi_major_au
                    .as_ref()
                    .map(|a| a.value * (1. + m.eccentricity()) * AU_MPC * 1.35)
            })
            .reduce(f64::max)
    }
    pub fn radius_mpc(&self) -> Option<f64> {
        self.radius_earth
            .as_ref()
            .map(|q| q.value * EARTH_RADIUS_MPC)
    }
    pub fn eccentricity(&self) -> f64 {
        self.eccentricity.as_ref().map(|q| q.value).unwrap_or(0.)
    }
    pub fn fit_scale(&self) -> Option<f64> {
        Some(
            self.radius_mpc()
                .map(|r| r * 3.2)
                .unwrap_or(self.semi_major_au.as_ref()?.value * AU_MPC * 0.02),
        )
    }
    pub fn orbit_point_au(&self, star: &NearbyStar, angle: f64) -> Option<[f64; 3]> {
        if let Some(orbit) = &self.solar_orbit {
            return Some(orbit.point(angle, 0.));
        }
        let a = self.semi_major_au.as_ref()?.value;
        let e = self.eccentricity();
        let (ra, dec) = (star.ra_deg?.to_radians(), star.dec_deg?.to_radians());
        let east = [-ra.sin(), ra.cos(), 0.];
        let north = [-dec.sin() * ra.cos(), -dec.sin() * ra.sin(), dec.cos()];
        let radial = [dec.cos() * ra.cos(), dec.cos() * ra.sin(), dec.sin()];
        let inc = self
            .inclination_deg
            .as_ref()
            .map(|q| q.value.to_radians())
            .unwrap_or(0.);
        let x = a * (angle.cos() - e);
        let y = a * (1. - e * e).sqrt() * angle.sin();
        Some(std::array::from_fn(|i| {
            east[i] * x + (north[i] * inc.cos() + radial[i] * inc.sin()) * y
        }))
    }
    pub fn orbit_point_at_au(&self, star: &NearbyStar, angle: f64, days: f64) -> Option<[f64; 3]> {
        let point = self.solar_orbit.as_ref().map(|o|o.point(angle,days)).or_else(||self.orbit_point_au(star,angle))?;
        let centre = interpolate_states(&self.orbit_center_states,days).unwrap_or([0.;3]);
        Some(std::array::from_fn(|i| point[i]+centre[i]))
    }
    pub fn offset_au(&self, star: &NearbyStar, index: usize, days: f64) -> Option<[f64; 3]> {
        if let Some(position) = interpolate_states(&self.states, days) {
            return Some(position);
        }
        if let Some(orbit) = &self.solar_orbit {
            let [_, e, _, longitude, peri, _] = orbit.at(days);
            let point=orbit.point(solve_kepler((longitude - peri).to_radians(),e),days);
            let centre=interpolate_states(&self.orbit_center_states,days).unwrap_or([0.;3]);
            return Some(std::array::from_fn(|i|point[i]+centre[i]));
        }
        let phase = 0.6 + index as f64 * 2.399963229728653;
        let mean = phase
            + self
                .period_days
                .as_ref()
                .map(|p| std::f64::consts::TAU * days / p.value)
                .unwrap_or(0.);
        self.orbit_point_au(star, solve_kepler(mean, self.eccentricity()))
    }
    pub fn position_mpc(&self, star: &NearbyStar, index: usize, days: f64) -> Option<[f64; 3]> {
        let origin = star.position_mpc();
        let offset = self.offset_au(star, index, days)?;
        Some(std::array::from_fn(|i| origin[i] + offset[i] * AU_MPC))
    }
}
pub fn solve_kepler(mean: f64, e: f64) -> f64 {
    let m = mean.rem_euclid(std::f64::consts::TAU);
    let (mut low, mut high) = (0., std::f64::consts::TAU);
    for _ in 0..60 {
        let middle = (low + high) * 0.5;
        if middle - e * middle.sin() < m {
            low = middle
        } else {
            high = middle
        }
    }
    (low + high) * 0.5
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn periastron_apoastron_period_and_missing_sizes_are_not_invented() {
        let root =
            std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../datasets/galaxy_atlas");
        let data = crate::extragalactic_nearby::Nearby::load(&root).unwrap();
        let mut star = data.stars[0].clone();
        star.ra_deg = Some(0.);
        star.dec_deg = Some(0.);
        let mut planet = star.planetary_system[1].clone();
        planet.eccentricity.as_mut().unwrap().value = 0.7;
        let a = planet.semi_major_au.as_ref().unwrap().value;
        let peri = planet.orbit_point_au(&star, 0.).unwrap();
        let apo = planet.orbit_point_au(&star, std::f64::consts::PI).unwrap();
        assert!((peri[1] - a * 0.3).abs() < 1e-14);
        assert!((apo[1] + a * 1.7).abs() < 1e-14);
        let p = planet.period_days.as_ref().unwrap().value;
        let first = planet.offset_au(&star, 1, 0.).unwrap();
        let last = planet.offset_au(&star, 1, p).unwrap();
        assert!((0..3).all(|i| (first[i] - last[i]).abs() < 1e-13));
        planet.radius_earth = None;
        assert!(planet.radius_mpc().is_none());
        assert!(planet.fit_scale().is_some());
        planet.semi_major_au = None;
        assert!(planet.position_mpc(&star, 0, 0.).is_none());
        assert!(planet.fit_scale().is_none());
    }
    #[test]
    fn eccentric_orbits_obey_kepler_and_true_au_units() {
        for e in [0., 0.3, 0.9, 0.999] {
            for m in [0., 0.001, 1., 3., 5., 6.2] {
                let angle = solve_kepler(m, e);
                assert!((angle - e * angle.sin() - m).abs() < 2e-14);
            }
        }
        assert!((AU_MPC * 1e6 * 206264.80624709636 - 1.).abs() < 1e-14);
        assert!((EARTH_RADIUS_MPC / AU_MPC - 6378.1 / 149597870.7).abs() < 1e-18);
    }
}
