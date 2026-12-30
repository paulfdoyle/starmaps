//! Earth-observer sky geometry. Astropy/ERFA supplies the astrometric snapshot.
//! The vector aberration/solar-deflection formulation follows ERFA (SOFA-derived);
//! see docs/earth_sky.md and docs/third_party/ERFA-LICENSE.txt.
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use starmaps_core::{Camera, dot};

const SOLAR_SCHWARZSCHILD_AU: f64 = 1.97412574336e-8;
pub const EARTH_ROTATION_RADIANS_PER_SECOND: f64 = 7.29211514670698e-5;

#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Observer {
    pub name: String,
    pub latitude_deg: f64,
    pub longitude_deg: f64,
    pub height_m: f64,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Body {
    pub id: String,
    pub name: String,
    pub rgb: [u8; 3],
    pub cirs_direction: [f64; 3],
    pub altitude_deg: f64,
    pub azimuth_deg: f64,
    pub distance_au: f64,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Snapshot {
    pub format: String,
    pub utc: String,
    pub unix_seconds: f64,
    pub observer: Observer,
    pub cirs_to_enu: [[f64; 3]; 3],
    pub bpn: [[f64; 3]; 3],
    pub velocity_c: [f64; 3],
    pub lorentz_bm1: f64,
    pub sun_to_observer: [f64; 3],
    pub sun_distance_au: f64,
    pub bodies: Vec<Body>,
    pub ephemeris: String,
    pub frame_policy: String,
}
pub fn normalized(v: [f64; 3]) -> [f64; 3] {
    let n = dot(v, v).sqrt();
    v.map(|x| x / n)
}
pub fn rotate(matrix: [[f64; 3]; 3], v: [f64; 3]) -> [f64; 3] {
    matrix.map(|row| dot(row, v))
}
impl Snapshot {
    pub fn validate(&self) -> Result<()> {
        ensure!(
            self.format == "starmaps.earth-sky.v1",
            "Unknown observer snapshot format"
        );
        ensure!(
            self.bodies.len() == 9,
            "Expected Sun, Moon and seven other planets"
        );
        ensure!(
            (-90. ..=90.).contains(&self.observer.latitude_deg)
                && (-180. ..=180.).contains(&self.observer.longitude_deg),
            "Invalid observer location"
        );
        for row in self.cirs_to_enu {
            ensure!((dot(row, row) - 1.).abs() < 1e-10, "Invalid horizon basis");
        }
        ensure!(
            self.sun_distance_au.is_finite() && self.sun_distance_au > 0.,
            "Invalid observer ephemeris"
        );
        Ok(())
    }
    /// Distant native-epoch ICRS direction -> apparent CIRS. No stellar PM or
    /// distance is invented. Solar deflection and observer aberration are kept.
    pub fn icrs_to_cirs(&self, direction: [f64; 3]) -> [f64; 3] {
        let p = normalized(direction);
        let cosine = dot(p, self.sun_to_observer);
        let limiter = 1e-6 / (self.sun_distance_au * self.sun_distance_au).max(1.);
        let deflection = SOLAR_SCHWARZSCHILD_AU / self.sun_distance_au / (1. + cosine).max(limiter);
        let natural =
            std::array::from_fn(|i| p[i] + deflection * (self.sun_to_observer[i] - cosine * p[i]));
        let pv = dot(natural, self.velocity_c);
        let velocity_weight = 1. + pv / (1. + self.lorentz_bm1);
        let potential = SOLAR_SCHWARZSCHILD_AU / self.sun_distance_au;
        let apparent = normalized(std::array::from_fn(|i| {
            natural[i] * self.lorentz_bm1
                + velocity_weight * self.velocity_c[i]
                + potential * (self.velocity_c[i] - pv * natural[i])
        }));
        rotate(self.bpn, apparent)
    }
    pub fn cirs_to_horizontal(&self, v: [f64; 3], elapsed_seconds: f64) -> [f64; 3] {
        let (s, c) = (elapsed_seconds * EARTH_ROTATION_RADIANS_PER_SECOND).sin_cos();
        rotate(
            self.cirs_to_enu,
            [c * v[0] + s * v[1], -s * v[0] + c * v[1], v[2]],
        )
    }
    pub fn horizontal(&self, direction: [f64; 3], elapsed_seconds: f64) -> [f64; 3] {
        self.cirs_to_horizontal(self.icrs_to_cirs(direction), elapsed_seconds)
    }
    /// Inverse distant-source mapping for sampling an angular background.
    pub fn horizontal_to_icrs(&self, enu: [f64; 3], elapsed_seconds: f64) -> [f64; 3] {
        let transpose = |m: [[f64;3];3], v: [f64;3]| -> [f64;3] {
            std::array::from_fn(|i| (0..3).map(|j|m[j][i]*v[j]).sum())
        };
        let q=transpose(self.cirs_to_enu,enu);
        let (s,c)=(elapsed_seconds*EARTH_ROTATION_RADIANS_PER_SECOND).sin_cos();
        let target=[c*q[0]-s*q[1],s*q[0]+c*q[1],q[2]];
        let mut p=normalized(transpose(self.bpn,target));
        for _ in 0..3 {
            let actual=self.icrs_to_cirs(p);
            let delta=transpose(self.bpn,std::array::from_fn(|i|target[i]-actual[i]));
            p=normalized(std::array::from_fn(|i|p[i]+delta[i]));
        }
        p
    }
    pub fn project(
        &self,
        direction: [f64; 3],
        elapsed_seconds: f64,
        camera: &Camera,
        size: [f64; 2],
        fov: f64,
    ) -> Option<[f64; 2]> {
        let enu = self.horizontal(direction, elapsed_seconds);
        if enu[2] < 0. {
            None
        } else {
            camera.sky(enu, size, fov)
        }
    }
}
pub fn horizontal_direction(azimuth_deg: f64, altitude_deg: f64) -> [f64; 3] {
    let (a, h) = (azimuth_deg.to_radians(), altitude_deg.to_radians());
    [h.cos() * a.sin(), h.cos() * a.cos(), h.sin()]
}
pub fn azimuth_altitude(enu: [f64; 3]) -> [f64; 2] {
    let v = normalized(enu);
    [
        v[0].atan2(v[1]).to_degrees().rem_euclid(360.),
        v[2].clamp(-1., 1.).asin().to_degrees(),
    ]
}
/// Local level camera: ENU -> right, down, forward. North=0°, east=90°.
pub fn horizon_camera(azimuth_deg: f64, altitude_deg: f64) -> Camera {
    let (a, h) = (azimuth_deg.to_radians(), altitude_deg.to_radians());
    Camera {
        rows: [
            [a.cos(), -a.sin(), 0.],
            [h.sin() * a.sin(), h.sin() * a.cos(), -h.cos()],
            [h.cos() * a.sin(), h.cos() * a.cos(), h.sin()],
        ],
    }
}
pub fn horizon_y(altitude_deg: f64, size: [f64; 2], fov: f64) -> f64 {
    size[1] / 2.
        + size[0].max(size[1]) / (2. * (fov.to_radians() / 2.).tan())
            * altitude_deg.to_radians().tan()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn observed_stars_match_independent_astropy_altaz_reference() {
        let value: serde_json::Value = serde_json::from_str(include_str!(
            "../../../datasets/earth-sky/verification/greenwich-reference.json"
        ))
        .unwrap();
        let frame: Snapshot = serde_json::from_value(value.clone()).unwrap();
        frame.validate().unwrap();
        for r in value["reference_stars"].as_array().unwrap() {
            let d =
                starmaps_core::icrs_direction(r["ra_deg"].as_f64(), r["dec_deg"].as_f64()).unwrap();
            let actual = frame.horizontal(d, 0.);
            let error = (0..3)
                .map(|i| (actual[i] - r["enu"][i].as_f64().unwrap()).powi(2))
                .sum::<f64>()
                .sqrt()
                * 206264.806;
            assert!(error < 0.0001, "{r} error={error} arcsec");
            let later = frame.horizontal(d, 60.);
            let drift = (0..3)
                .map(|i| (later[i] - r["enu_after_60s"][i].as_f64().unwrap()).powi(2))
                .sum::<f64>()
                .sqrt()
                * 206264.806;
            assert!(
                drift < 0.02,
                "Continuous Earth rotation {r}: {drift} arcsec"
            );
        }
        assert!(
            frame
                .bodies
                .iter()
                .all(|b| b.id != "earth" && b.distance_au > 0.)
        );
    }
    #[test]
    fn cardinal_camera_and_ground_are_consistent() {
        for az in [0., 90., 180., 270.] {
            let camera = horizon_camera(az, 20.);
            let xy = camera
                .sky(horizontal_direction(az, 0.), [1000., 700.], 90.)
                .unwrap();
            assert!((xy[0] - 500.).abs() < 1e-9);
            assert!((xy[1] - horizon_y(20., [1000., 700.], 90.)).abs() < 1e-9);
        }
        assert!(horizon_y(20., [1000., 700.], 90.) > 350.);
    }
    #[test]
    fn background_inverse_tracks_observer_and_earth_rotation() {
        let frame:Snapshot=serde_json::from_str(include_str!("../../../datasets/earth-sky/verification/greenwich-reference.json")).unwrap();
        for ra in [0.,84.,180.,359.] {
            for dec in [-89.,-30.,0.,60.,89.] {
                let source=starmaps_core::icrs_direction(Some(ra),Some(dec)).unwrap();
                for elapsed in [-3600.,0.,60.,3600.] {
                    let restored=frame.horizontal_to_icrs(frame.horizontal(source,elapsed),elapsed);
                    assert!((0..3).map(|i|(source[i]-restored[i]).abs()).fold(0.,f64::max)<1e-10);
                }
            }
        }
    }
}
