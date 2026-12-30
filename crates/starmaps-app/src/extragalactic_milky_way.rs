//! Illustrative whole-Galaxy reference, independent of the Gaia star catalogue.
//! Physical coordinates are Sun-centred ICRS/Mpc, like the external galaxy atlas.
//! See docs/galaxy_image_models.md for adopted dimensions and their sources.
use crate::extragalactic_model::Particle;
use starmaps_core::{Camera, galactic_centre_icrs, galactic_to_icrs};
pub const DIAMETER_KPC: f64 = 30.;
pub const RADIUS_MPC: f64 = DIAMETER_KPC / 2000.;
pub const POINTS: usize = 100_000;
pub const BAR_ANGLE_DEG: f64 = 27.;
pub fn centre() -> [f64; 3] {
    galactic_centre_icrs().map(|x| x / 1e6)
}
pub fn inspection_camera() -> Camera {
    let mut camera = Camera::galaxy_face_on();
    camera.turn(0.25, 0.65);
    camera
}
pub fn distance(position: [f64; 3]) -> f64 {
    position
        .iter()
        .zip(centre())
        .map(|(x, c)| (c - x).powi(2))
        .sum::<f64>()
        .sqrt()
}
pub fn direction(camera: &Camera, position: [f64; 3]) -> [f64; 3] {
    let d = distance(position);
    if d < 1e-14 {
        return [0.; 3];
    }
    camera.rotate(std::array::from_fn(|k| (centre()[k] - position[k]) / d))
}
struct Random(u32);
impl Random {
    fn unit(&mut self) -> f64 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 17;
        self.0 ^= self.0 << 5;
        (self.0 as f64 + 0.5) / 4294967296.
    }
    fn normal(&mut self) -> f64 {
        ((-2. * self.unit().ln()).sqrt() * (std::f64::consts::TAU * self.unit()).cos())
            .clamp(-3., 3.)
    }
}
/// Stable interleaved components: every LOD prefix samples the entire galaxy.
pub fn build() -> Vec<Particle> {
    let mut random = Random(0x4d574159);
    let bar = BAR_ANGLE_DEG.to_radians();
    let axis = [-bar.cos(), bar.sin()]; // near end in positive Galactic longitude
    let mut points = Vec::with_capacity(POINTS);
    while points.len() < POINTS {
        let choice = random.unit();
        let (x, y, z, component, blue) = if choice < 0.16 {
            (
                random.normal() * 0.10,
                random.normal() * 0.075,
                random.normal() * 0.05,
                1,
                false,
            )
        } else if choice < 0.29 {
            let along = random.normal() * 0.14;
            let across = random.normal() * 0.033;
            (
                axis[0] * along - axis[1] * across,
                axis[1] * along + axis[0] * across,
                random.normal() * 0.023,
                1,
                false,
            )
        } else {
            let r = -(random.unit() * random.unit()).ln() * (2.6 / 15.);
            if r > 1. {
                continue;
            }
            let arm = random.unit() < 0.45 && r > 0.20;
            let angle = if arm {
                r.ln() / 13_f64.to_radians().tan()
                    + (random.unit() * 4.).floor() * std::f64::consts::FRAC_PI_2
                    + random.normal() * 0.17
            } else {
                random.unit() * std::f64::consts::TAU
            };
            let thick = if random.unit() < 0.12 { 0.043 } else { 0.010 };
            (
                r * angle.cos(),
                r * angle.sin(),
                random.normal() * thick,
                0,
                arm && random.unit() < 0.62,
            )
        };
        if x.hypot(y) > 1. {
            continue;
        }
        let rgb = if blue {
            [174, 202, 239]
        } else if component == 1 {
            [247, 216, 173]
        } else {
            [221, 215, 202]
        };
        let light = (0.45 + random.unit() * 0.38) as f32;
        points.push(Particle {
            offset: galactic_to_icrs([x, y, z]),
            rgb,
            light,
            component,
        });
    }
    points
}
#[cfg(test)]
mod tests {
    use super::*;
    use starmaps_core::ICRS_TO_GALACTIC;
    fn galactic(v: [f64; 3]) -> [f64; 3] {
        ICRS_TO_GALACTIC.map(|axis| axis.iter().zip(v).map(|(a, b)| a * b).sum())
    }
    #[test]
    fn reference_has_physical_size_correct_plane_and_three_dimensional_depth() {
        let c = galactic(centre());
        assert!((c[0] - 0.0082).abs() < 1e-9 && c[1].abs() < 1e-9 && c[2].abs() < 1e-9);
        assert_eq!(DIAMETER_KPC, 30.);
        let points = build();
        assert_eq!(points.len(), POINTS);
        let disc: Vec<_> = points
            .iter()
            .filter(|p| p.component == 0)
            .map(|p| galactic(p.offset))
            .collect();
        let z_rms =
            (disc.iter().map(|p| p[2] * p[2]).sum::<f64>() / disc.len() as f64).sqrt() * 15.;
        assert!(z_rms > 0.20 && z_rms < 0.30); // thin+thick mix, kpc
        assert!(disc.iter().all(|p| p[0].hypot(p[1]) <= 1.000001));
        assert!(disc.iter().any(|p| p[0].hypot(p[1]) > 0.95));
        assert!(points.iter().filter(|p| p.component == 1).count() > 25_000);
        for count in [96, 384, 1536, 6144, 24576, 100000] {
            assert!(points[..count].iter().any(|p| p.component == 1));
            assert!(
                points[..count]
                    .iter()
                    .any(|p| galactic(p.offset)[0].hypot(galactic(p.offset)[1]) > 0.5)
            );
        }
        assert_eq!(points, build());
    }
    #[test]
    fn reference_direction_and_distance_point_to_gc_not_sun() {
        assert!((distance([0.; 3]) - 0.0082).abs() < 1e-12);
        assert_eq!(direction(&Camera::north_up(0., 0.), centre()), [0.; 3]);
        assert!(
            (direction(&Camera::north_up(0., 0.), [1., 0., 0.])
                .iter()
                .map(|v| v * v)
                .sum::<f64>()
                - 1.)
                .abs()
                < 1e-12
        );
    }
}
