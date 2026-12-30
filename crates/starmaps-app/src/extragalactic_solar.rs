//! The Sun is a separate reference object, never a fabricated Gaia source.
use crate::extragalactic_nearby::NearbyStar;
use std::sync::OnceLock;
pub const INDEX: usize = usize::MAX;
pub const EPOCH: &str = "J2000.0 · 2000-01-01 12:00 TDB";
pub const MAX_DAYS: f64 = 18262.5; // Stop playback at the JPL Table 1 upper bound.
#[derive(serde::Deserialize)]
pub struct SolarData {
    pub star: NearbyStar,
    #[serde(default)]
    pub epoch: String,
    #[serde(default)]
    pub epoch_days: f64,
    #[serde(default)]
    pub valid_days: Option<[f64; 2]>,
    #[serde(default)]
    pub spacecraft: Vec<Spacecraft>,
    #[serde(default)]
    pub unavailable_spacecraft: Vec<serde_json::Value>,
    #[serde(default)]
    pub unavailable_moons: Vec<serde_json::Value>,
    #[serde(default)]
    pub rings: Option<Rings>,
    #[serde(default)]
    pub belts: Vec<Belt>,
    #[serde(default)]
    pub belt_note: String,
}
#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct Spacecraft {
    pub name: String,
    pub horizons_id: i32,
    pub states: Vec<[f64; 7]>,
    pub source: serde_json::Value,
    pub note: String,
}
impl Spacecraft {
    pub fn position_mpc(&self, days: f64) -> Option<[f64; 3]> {
        crate::extragalactic_planets::interpolate_states(&self.states, days)
            .map(|p| p.map(|v| v * crate::extragalactic_planets::AU_MPC))
    }
}
#[derive(serde::Deserialize)]
pub struct Rings {
    pub planet: String,
    pub pole_ra_dec: [f64; 2],
    pub bands_km: Vec<[f64; 3]>,
    pub source: String,
    pub note: String,
}
#[derive(serde::Deserialize)]
pub struct Belt {
    pub name: String,
    pub inner_au: f64,
    pub outer_au: f64,
    pub half_thickness_au: f64,
    pub count: usize,
    pub rgb: [u8; 3],
    pub source: String,
}
pub fn data() -> &'static SolarData {
    static DATA: OnceLock<SolarData> = OnceLock::new();
    DATA.get_or_init(|| {
        serde_json::from_str(include_str!(
            "../../../datasets/galaxy_atlas/solar-system.json"
        ))
        .expect("Bundled Solar System reference")
    })
}
pub fn sun() -> &'static NearbyStar {
    &data().star
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::extragalactic_planets::{AU_MPC, EARTH_RADIUS_MPC};
    #[test]
    fn dated_horizons_interpolation_and_satellite_positions_are_bounded() {
        use crate::extragalactic_planets::{AU_MPC, interpolate_states};
        let d = data();
        assert_eq!(d.epoch_days, 9855.5);
        assert_eq!(d.spacecraft.len(), 11);
        let star = sun();
        let mut moons = 0;
        for (i, p) in star.planetary_system.iter().enumerate() {
            for j in [0, p.states.len() / 2, p.states.len() - 1] {
                let row = p.states[j];
                let actual = p.position_mpc(star, i, row[0]).unwrap();
                assert!((0..3).all(|axis| (actual[axis] - row[axis + 1] * AU_MPC).abs() < 1e-24));
            }
            assert!(interpolate_states(&p.states, d.epoch_days - 0.01).is_none());
            for (j, m) in p.moons.iter().enumerate() {
                moons += 1;
                let at = p.moon_position_mpc(star, i, j, d.epoch_days).unwrap();
                let origin = p.position_mpc(star, i, d.epoch_days).unwrap();
                let row = m.states[0];
                assert!(
                    (0..3).all(
                        |axis| (at[axis] - origin[axis] - row[axis + 1] * AU_MPC).abs() < 1e-25
                    )
                );
            }
        }
        assert_eq!(moons, 35);
        let v = d.spacecraft.iter().find(|c| c.name == "Voyager 1").unwrap();
        let r = v
            .position_mpc(d.epoch_days)
            .unwrap()
            .iter()
            .map(|n| n * n)
            .sum::<f64>()
            .sqrt()
            / AU_MPC;
        assert!(r > 170. && r < 180.);
        assert!(v.position_mpc(d.epoch_days - 1.).is_none());
        // Independent cubic with exact position/velocity endpoints, rather than a lerp.
        let rows = [[0., 0., 0., 0., 0., 0., 0.], [2., 8., 0., 0., 12., 0., 0.]];
        assert!((interpolate_states(&rows, 1.).unwrap()[0] - 1.).abs() < 1e-14);
    }
    #[test]
    fn pluto_small_moon_guides_meet_the_dated_positions_about_the_shared_barycentre() {
        use crate::extragalactic_planets::{interpolate_states,solve_kepler};
        let parent=sun().planetary_system.iter().find(|p|p.name=="Pluto").unwrap();
        for moon in parent.moons.iter().filter(|m|!m.orbit_center_states.is_empty()) {
            assert_eq!(moon.orbit_center_name.as_deref(),Some("Pluto–Charon barycentre"));
            let [_,e,_,longitude,peri,_]=moon.solar_orbit.as_ref().unwrap().at(data().epoch_days);
            let anomaly=solve_kepler((longitude-peri).to_radians(),e);
            let guide=moon.orbit_point_at_au(sun(),anomaly,data().epoch_days).unwrap();
            let actual=interpolate_states(&moon.states,data().epoch_days).unwrap();
            // Instantaneous barycentric elements and the translated guide meet
            // the independent Pluto-relative state, to within 150 m.
            assert!((0..3).all(|axis|(guide[axis]-actual[axis]).abs()<1e-9),"{}",moon.name);
            assert!(moon.period_days.as_ref().unwrap().value>19. && moon.period_days.as_ref().unwrap().value<40.);
        }
        assert_eq!(parent.moons.iter().filter(|m|!m.orbit_center_states.is_empty()).count(),4);
    }
    #[test]
    fn solar_system_has_physical_sizes_and_jpl_j2000_positions() {
        let star = sun();
        assert_eq!(star.source_id, "Sun");
        assert_eq!(star.position_mpc(), [0.; 3]);
        assert_eq!(star.planetary_system.len(), 13);
        let earth = &star.planetary_system[2];
        assert!(
            (earth.radius_mpc().unwrap() / EARTH_RADIUS_MPC - 6371.0084 / 6378.1).abs() < 1e-14
        );
        // Independent published J2000 Earth-Moon barycentre, AU, equatorial axes.
        let actual = earth.offset_au(star, 2, 0.).unwrap();
        for (v, want) in actual.into_iter().zip([-0.177171, 0.887402, 0.384735]) {
            assert!((v - want).abs() < 0.00001, "{actual:?}");
        }
        for (i, p) in star.planetary_system.iter().enumerate() {
            let a = p.semi_major_au.as_ref().unwrap().value;
            let e = p.eccentricity();
            for days in [0., 1000., MAX_DAYS] {
                let offset = p.offset_au(star, i, days).unwrap();
                let r = offset.iter().map(|v| v * v).sum::<f64>().sqrt();
                assert!(r > a * (1. - e) - 0.02 && r < a * (1. + e) + 0.02);
                let world = p.position_mpc(star, i, days).unwrap();
                assert!((0..3).all(|axis| (world[axis] - offset[axis] * AU_MPC).abs() < 1e-24));
            }
        }
    }
}
