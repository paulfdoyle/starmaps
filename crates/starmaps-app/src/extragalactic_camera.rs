//! Smooth visual camera poses for the external-galaxy viewer only.
use starmaps_core::Camera;

pub const FLIGHT_SECONDS: f64 = 2.5;
pub const RETURN_SECONDS: f64 = 4.5;
#[derive(Clone, Debug)]
pub struct Pose {
    pub camera: Camera,
    pub target: [f64; 3],
    pub scale: f64,
    /// 1 = overview perspective; 0 = orthographic inspection.
    pub perspective: f64,
}
impl Pose {
    pub fn between(&self, end: &Self, anchor: [f64; 3], time: f64) -> Self {
        if time <= 0. {
            return self.clone();
        }
        if time >= 1. {
            return end.clone();
        }
        let t = time * time * time * (10. + time * (-15. + 6. * time));
        let scale = (self.scale.ln() * (1. - t) + end.scale.ln() * t).exp();
        let target = std::array::from_fn(|k| {
            anchor[k]
                + scale
                    * ((self.target[k] - anchor[k]) / self.scale * (1. - t)
                        + (end.target[k] - anchor[k]) / end.scale * t)
        });
        Self {
            camera: Camera {
                rows: matrix(slerp(
                    quaternion(self.camera.rows),
                    quaternion(end.camera.rows),
                    t,
                )),
            },
            target,
            scale,
            perspective: self.perspective * (1. - t) + end.perspective * t,
        }
    }
    pub fn project(&self, world: [f64; 3], size: [f64; 2]) -> Option<[f64; 2]> {
        let [x, y, z] = self
            .camera
            .rotate(std::array::from_fn(|k| world[k] - self.target[k]));
        let depth = 3. * self.scale + self.perspective * z;
        if !depth.is_finite() || depth <= 0.01 * self.scale {
            return None;
        }
        let factor = size[0].min(size[1]) * 1.32 / depth;
        Some([size[0] / 2. + x * factor, size[1] / 2. + y * factor])
    }
}
fn quaternion(m: [[f64; 3]; 3]) -> [f64; 4] {
    let trace = m[0][0] + m[1][1] + m[2][2];
    if trace > 0. {
        let s = (trace + 1.).sqrt() * 2.;
        return [
            (m[2][1] - m[1][2]) / s,
            (m[0][2] - m[2][0]) / s,
            (m[1][0] - m[0][1]) / s,
            s * 0.25,
        ];
    }
    let i = if m[0][0] > m[1][1] && m[0][0] > m[2][2] {
        0
    } else if m[1][1] > m[2][2] {
        1
    } else {
        2
    };
    let j = (i + 1) % 3;
    let k = (i + 2) % 3;
    let s = (1. + m[i][i] - m[j][j] - m[k][k]).max(0.).sqrt() * 2.;
    let mut q = [0.; 4];
    q[i] = s * 0.25;
    q[j] = (m[i][j] + m[j][i]) / s;
    q[k] = (m[i][k] + m[k][i]) / s;
    q[3] = (m[k][j] - m[j][k]) / s;
    q
}
fn slerp(a: [f64; 4], mut b: [f64; 4], t: f64) -> [f64; 4] {
    let mut dot = (0..4).map(|i| a[i] * b[i]).sum::<f64>();
    if dot < 0. {
        b = b.map(|v| -v);
        dot = -dot;
    }
    let (u, v) = if dot > 0.9995 {
        (1. - t, t)
    } else {
        let theta = dot.clamp(-1., 1.).acos();
        (
            ((1. - t) * theta).sin() / theta.sin(),
            (t * theta).sin() / theta.sin(),
        )
    };
    let q = std::array::from_fn::<_, 4, _>(|i| a[i] * u + b[i] * v);
    let length = q.iter().map(|v| v * v).sum::<f64>().sqrt();
    q.map(|v| v / length)
}
fn matrix([x, y, z, w]: [f64; 4]) -> [[f64; 3]; 3] {
    [
        [
            1. - 2. * (y * y + z * z),
            2. * (x * y - z * w),
            2. * (x * z + y * w),
        ],
        [
            2. * (x * y + z * w),
            1. - 2. * (x * x + z * z),
            2. * (y * z - x * w),
        ],
        [
            2. * (x * z - y * w),
            2. * (y * z + x * w),
            1. - 2. * (x * x + y * y),
        ],
    ]
}
/// Unit direction from a selected galaxy to the observer origin, in view axes.
/// The Sun/Earth is the catalogue origin; this is not a Galactic-centre distance.
pub fn home_direction(camera: &Camera, galaxy: [f64; 3]) -> [f64; 3] {
    let distance = galaxy.iter().map(|v| v * v).sum::<f64>().sqrt();
    if distance <= f64::EPSILON {
        return [0.; 3];
    }
    camera.rotate(galaxy.map(|v| -v / distance))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn endpoints() -> (Pose, Pose, [f64; 3]) {
        let anchor = [50., -14., 21.];
        (
            Pose {
                camera: Camera::north_up(170., 35.),
                target: [1., 2., 3.],
                scale: 76.,
                perspective: 1.,
            },
            Pose {
                camera: Camera::north_up(20., -48.),
                target: anchor,
                scale: 0.03,
                perspective: 0.,
            },
            anchor,
        )
    }
    #[test]
    fn flight_has_exact_endpoints_reverses_and_preserves_a_valid_camera() {
        let (a, b, anchor) = endpoints();
        assert_eq!(a.between(&b, anchor, 0.).target, a.target);
        assert_eq!(a.between(&b, anchor, 1.).camera.rows, b.camera.rows);
        assert_eq!(b.between(&a, anchor, 1.).camera.rows, a.camera.rows);
        assert_eq!(b.between(&a, anchor, 1.).scale, a.scale);
        for n in 0..=100 {
            let t = n as f64 / 100.;
            let p = a.between(&b, anchor, t);
            let reverse = b.between(&a, anchor, 1. - t);
            assert!(p.scale.is_finite() && p.scale > 0.);
            assert!((p.scale - reverse.scale).abs() < 1e-10);
            for i in 0..3 {
                for j in 0..3 {
                    let dot = (0..3)
                        .map(|k| p.camera.rows[i][k] * p.camera.rows[j][k])
                        .sum::<f64>();
                    assert!((dot - if i == j { 1. } else { 0. }).abs() < 1e-12);
                }
            }
            let xy = p.project(anchor, [900., 700.]).unwrap();
            assert!(xy.iter().all(|v| v.is_finite()));
            // Target normalization keeps the destination in the frame while scale spans 3 orders of magnitude.
            assert!((xy[0] - 450.).hypot(xy[1] - 350.) < 700.);
        }
        let midway = a.between(&b, anchor, 0.4);
        let reversed = midway.between(&a, anchor, 0.);
        assert_eq!(midway.camera.rows, reversed.camera.rows);
        assert_eq!(midway.target, reversed.target);
    }
    #[test]
    fn projection_matches_both_existing_modes_and_half_turn_rotations_are_finite() {
        let (a, b, anchor) = endpoints();
        let size = [900., 700.];
        let actual = a.project(anchor, size).unwrap();
        let expected =
            crate::extragalactic::project(&a.camera, anchor, a.target, size, a.scale).unwrap();
        assert!(actual
            .iter()
            .zip(expected)
            .all(|(a, b)| (a - b).abs() < 1e-10));
        let world = std::array::from_fn(|k| anchor[k] + [0.01, 0.02, -0.01][k]);
        let q = b
            .camera
            .rotate(std::array::from_fn(|k| world[k] - b.target[k]));
        let expected = [
            450. + q[0] * 700. * 0.44 / b.scale,
            350. + q[1] * 700. * 0.44 / b.scale,
        ];
        assert!(b
            .project(world, size)
            .unwrap()
            .iter()
            .zip(expected)
            .all(|(a, b)| (a - b).abs() < 1e-10));
        for angle in [0., 179.99999, 180., 180.00001] {
            let p = Pose {
                camera: Camera::north_up(angle, 0.),
                ..a.clone()
            };
            assert!(p
                .between(&a, anchor, 0.5)
                .camera
                .rows
                .iter()
                .flatten()
                .all(|v| v.is_finite()));
        }
    }
    #[test]
    fn home_direction_tracks_view_rotation_and_near_far_sides() {
        let c = Camera::north_up(0., 0.);
        assert_eq!(home_direction(&c, [1., 0., 0.]), [0., 0., -1.]);
        assert_eq!(home_direction(&c, [-1., 0., 0.]), [0., 0., 1.]);
        assert_eq!(home_direction(&c, [0.; 3]), [0.; 3]);
        let mut rotated = c;
        rotated.turn(0.7, -0.4);
        let d = home_direction(&rotated, [0.5, -0.2, 0.3]);
        assert!((d.iter().map(|v| v * v).sum::<f64>() - 1.).abs() < 1e-12);
    }
}
