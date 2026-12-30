//! Quasi-static six-wheel rocker-bogie visualization in metres.
//! Link lengths/pivots are estimated from NASA's visualization asset, not CAD.
use crate::mars_drive::{Pose, Terrain};
pub const RADIUS: f64 = 0.2625;
pub const CENTRES: [[f64; 3]; 6] = [
    [-1.062486, 0.263458, 1.094986],
    [-1.184485, 0.263853, -0.090003],
    [-1.062486, 0.263458, -1.164980],
    [1.062486, 0.263458, 1.094986],
    [1.184485, 0.263853, -0.090003],
    [1.062486, 0.264248, -1.164986],
];
#[derive(Clone, Debug)]
pub struct ContactPose {
    pub origin: [f64; 3],
    pub axes: [[f64; 3]; 3], // original source +X,+Y,+Z in ENU
    pub centres: [[f64; 3]; 6],
    pub contact: [[f64; 3]; 6],
    pub rocker: [f64; 2],
    pub bogie: [f64; 2],
    pub steering: [f64; 6],
    pub max_residual_m: f64,
    pub bones: [[f32; 16]; 11],
}
fn add(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    std::array::from_fn(|i| a[i] + b[i])
}
fn sub(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    std::array::from_fn(|i| a[i] - b[i])
}
fn scale(a: [f64; 3], s: f64) -> [f64; 3] {
    a.map(|x| x * s)
}
fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    (0..3).map(|i| a[i] * b[i]).sum()
}
fn rotate(y: f64, z: f64, angle: f64) -> [f64; 2] {
    let (s, c) = angle.sin_cos();
    [c * y + s * z, -s * y + c * z]
}
fn local(axes: [[f64; 3]; 3], v: [f64; 3]) -> [f64; 3] {
    axes.map(|a| dot(a, v))
}
fn mat(rx: f64, ry: f64, pivot: [f64; 3], target: [f64; 3]) -> [f32; 16] {
    let (s, c) = rx.sin_cos();
    let (t, d) = ry.sin_cos();
    let a = [[d, 0., -t], [t * s, c, d * s], [t * c, -s, d * c]]; // columns Ry * Rx
    let trans = sub(
        target,
        add(
            add(scale(a[0], pivot[0]), scale(a[1], pivot[1])),
            scale(a[2], pivot[2]),
        ),
    );
    [
        a[0][0] as f32,
        a[0][1] as f32,
        a[0][2] as f32,
        0.,
        a[1][0] as f32,
        a[1][1] as f32,
        a[1][2] as f32,
        0.,
        a[2][0] as f32,
        a[2][1] as f32,
        a[2][2] as f32,
        0.,
        trans[0] as f32,
        trans[1] as f32,
        trans[2] as f32,
        1.,
    ]
}
/// A circular tyre's lower envelope along its rolling direction. All supporting
/// samples must be measured; the maximum prevents cutting through small rocks.
const HALF_TREAD: f64 = 0.1678;
fn support_axle(t: &Terrain, e: f64, n: f64, axle: [f64; 3]) -> Option<(f64, [f64; 3])> {
    let raw = sub([0., 0., 1.], scale(axle, axle[2]));
    let up = scale(raw, 1. / dot(raw, raw).sqrt());
    let forward = [
        axle[1] * up[2] - axle[2] * up[1],
        axle[2] * up[0] - axle[0] * up[2],
        axle[0] * up[1] - axle[1] * up[0],
    ];
    let mut best = f64::NEG_INFINITY;
    let mut at = [0.; 3];
    let mut known = 0;
    for i in -16..=16 {
        let along = i as f64 * RADIUS / 16.;
        let radial = (RADIUS * RADIUS - along * along).max(0.).sqrt();
        for width in [
            -HALF_TREAD,
            -HALF_TREAD * 0.5,
            0.,
            HALF_TREAD * 0.5,
            HALF_TREAD,
        ] {
            let offset = add(
                add(scale(forward, along), scale(axle, width)),
                scale(up, -radial),
            );
            let x = e + offset[0];
            let y = n + offset[1];
            let Some(z) = t.height(x, y) else {
                continue;
            };
            known += 1;
            let centre_height = z - offset[2];
            if centre_height > best {
                best = centre_height;
                at = [x, y, z];
            }
        }
    }
    // A tyre can bridge a small unobserved hole, but needs a majority of its
    // footprint observed. Its chosen support is always an actual mesh point.
    (known >= 83).then_some((best, at))
}

fn solve3(mut a: [[f64; 3]; 3], mut b: [f64; 3]) -> Option<[f64; 3]> {
    for i in 0..3 {
        let k = (i..3).max_by(|&x, &y| a[x][i].abs().total_cmp(&a[y][i].abs()))?;
        a.swap(i, k);
        b.swap(i, k);
        let d = a[i][i];
        if d.abs() < 1e-10 {
            return None;
        }
        for j in i..3 {
            a[i][j] /= d;
        }
        b[i] /= d;
        for k in 0..3 {
            if k == i {
                continue;
            }
            let f = a[k][i];
            for j in i..3 {
                a[k][j] -= f * a[i][j];
            }
            b[k] -= f * b[i];
        }
    }
    Some(b)
}
pub const ROCK_DRIVE_LENGTH: f64 = 5.5;
pub fn rock_pose(t: &Terrain, distance: f64) -> Pose {
    let (start, h) = t
        .manifest
        .rock_drive_demo
        .as_ref()
        .map(|c| (c.start_east_north_m, c.heading_rad))
        .unwrap_or(([5.312486, -13.45], 0.));
    Pose {
        east: start[0] + h.sin() * distance,
        north: start[1] + h.cos() * distance,
        heading: h,
        sol: 11,
    }
}

pub fn curvature(steer: f64) -> f64 {
    steer.tan() / 2.26
}
pub fn ackermann(k: f64) -> [f64; 6] {
    std::array::from_fn(|i| {
        if i % 3 == 1 {
            0.
        } else {
            (k * CENTRES[i][2]).atan2(1. + k * CENTRES[i][0])
        }
    })
}
impl ContactPose {
    pub fn solve(t: &Terrain, p: Pose, steer: f64, travel: [f64; 6]) -> Option<Self> {
        Self::solve_with_seed(t, p, steer, travel, None)
    }
    pub fn solve_with_seed(
        t: &Terrain,
        p: Pose,
        steer: f64,
        travel: [f64; 6],
        seed: Option<&Self>,
    ) -> Option<Self> {
        let mut result = seed.cloned();
        let mut axles = result.as_ref().map(|pose| {
            std::array::from_fn(|i| {
                add(
                    scale(pose.axes[0], pose.steering[i].cos()),
                    scale(pose.axes[2], pose.steering[i].sin()),
                )
            })
        });
        for _ in 0..3 {
            let pose = Self::solve_axles(t, p, steer, travel, axles, result.as_ref())
                .or_else(|| Self::solve_axles(t, p, steer, travel, axles, None))?;
            axles = Some(std::array::from_fn(|i| {
                add(
                    scale(pose.axes[0], pose.steering[i].cos()),
                    scale(pose.axes[2], pose.steering[i].sin()),
                )
            }));
            result = Some(pose);
        }
        result
    }
    fn solve_axles(
        t: &Terrain,
        p: Pose,
        steer: f64,
        travel: [f64; 6],
        axles: Option<[[f64; 3]; 6]>,
        seed: Option<&Self>,
    ) -> Option<Self> {
        let steer_angles = ackermann(curvature(steer));
        let support_wheel = |index: usize, e: f64, n: f64| {
            let h = p.heading + steer_angles[index];
            support_axle(
                t,
                e,
                n,
                axles.map(|a| a[index]).unwrap_or([-h.cos(), h.sin(), 0.]),
            )
        };
        let mut centres = [[0.; 3]; 6];
        let mut contact = [[0.; 3]; 6];
        let mut rocker = [0.; 2];
        let mut bogie = [0.; 2];
        let mut pivots = [0.; 2];
        let mut residual: f64 = 0.;
        for side in 0..2 {
            let start = side * 3;
            let positions = |q: [f64; 3]| -> [[f64; 3]; 3] {
                let b = rotate(-0.52, -0.73, q[1]);
                std::array::from_fn(|j| {
                    let c = CENTRES[start + j];
                    let yz = if j == 0 {
                        rotate(c[1] - 1.17, c[2], q[1])
                    } else {
                        let v = rotate(c[1] - 0.65, c[2] + 0.73, q[2]);
                        [b[0] + v[0], b[1] + v[1]]
                    };
                    [
                        p.east - c[0] * p.heading.cos() + yz[1] * p.heading.sin(),
                        p.north + c[0] * p.heading.sin() + yz[1] * p.heading.cos(),
                        q[0] + yz[0],
                    ]
                })
            };
            let evaluate = |q: [f64; 3]| -> Option<[f64; 3]> {
                let ps = positions(q);
                let mut r = [0.; 3];
                for j in 0..3 {
                    r[j] = ps[j][2] - support_wheel(start + j, ps[j][0], ps[j][1])?.0;
                }
                Some(r)
            };
            let cf = CENTRES[start];
            let mut q;
            if let Some(previous) = seed {
                q = [
                    previous.centres[start][2]
                        - rotate(cf[1] - 1.17, cf[2], previous.rocker[side])[0],
                    previous.rocker[side],
                    previous.bogie[side],
                ];
            } else {
                // Nominal XY positions do not depend on chassis height. Real
                // tyre supports below determine q[0]; a gap under the chassis
                // must not prevent a restart when all six tyres are supported.
                q = [0., 0., 0.];
                // Seed from all three tyre supports, rather than a horizontal chassis.
                // This selects the raised equilibrium when a front tyre meets a rock.
                let nominal = positions(q);
                let mut levels = [0.; 3];
                for j in 0..3 {
                    levels[j] = support_wheel(start + j, nominal[j][0], nominal[j][1])?.0;
                }
                let cm = CENTRES[start + 1];
                let cr = CENTRES[start + 2];

                let dy = cm[1] - cr[1];
                let dz = cm[2] - cr[2];
                q[2] = ((levels[1] - levels[2]) / dy.hypot(dz))
                    .clamp(-0.6, 0.6)
                    .asin()
                    - dy.atan2(dz);
                let hb = levels[1] - rotate(cm[1] - 0.65, cm[2] + 0.73, q[2])[0];
                let fy = cf[1] - 0.65;
                let fz = cf[2] + 0.73;
                q[1] = ((levels[0] - hb) / fy.hypot(fz)).clamp(-0.5, 0.5).asin() - fy.atan2(fz);
                q[0] = levels[0] - rotate(cf[1] - 1.17, cf[2], q[1])[0];
            }
            for _ in 0..32 {
                let r = evaluate(q)?;
                if r.iter().all(|v| v.abs() < 0.0002) {
                    break;
                }
                let mut jac = [[0.; 3]; 3];
                for j in 0..3 {
                    let mut v = q;
                    v[j] += 0.0001;
                    let rr = evaluate(v)?;
                    for i in 0..3 {
                        jac[i][j] = (rr[i] - r[i]) / 0.0001;
                    }
                }
                let delta = solve3(jac, r.map(|v| -v))?;
                let score = |r: [f64; 3]| r.iter().map(|v| v * v).sum::<f64>();
                let mut accepted = false;
                for level in 0..9 {
                    let factor = 0.5_f64.powi(level);
                    let candidate =
                        std::array::from_fn(|j| q[j] + delta[j].clamp(-0.15, 0.15) * factor);
                    if let Some(rr) = evaluate(candidate) {
                        if score(rr) < score(r) {
                            q = candidate;
                            accepted = true;
                            break;
                        }
                    }
                }
                if !accepted {
                    break;
                }
            }
            if q[1].abs() > 0.55 || q[2].abs() > 0.7 {
                return None;
            }
            let errors = evaluate(q)?;
            for e in errors {
                residual = residual.max(e.abs());
            }
            if residual > 0.015 {
                return None;
            }
            let ps = positions(q);
            for j in 0..3 {
                centres[start + j] = ps[j];
                contact[start + j] = support_wheel(start + j, ps[j][0], ps[j][1])?.1;
            }
            pivots[side] = q[0];
            rocker[side] = q[1];
            bogie[side] = q[2];
        }
        let pitch = (rocker[0] + rocker[1]) * 0.5;
        let roll = ((pivots[1] - pivots[0]) / 2.125).atan();
        let (sh, ch) = p.heading.sin_cos();
        let (sp, cp) = pitch.sin_cos();
        let (sr, cr) = roll.sin_cos();
        let f = [sh * cp, ch * cp, sp];
        let x = [-ch, sh, 0.];
        let up = [-sh * sp, -ch * sp, cp];
        let axes = [
            add(scale(x, cr), scale(up, sr)),
            sub(scale(up, cr), scale(x, sr)),
            f,
        ];
        let origin = sub(
            [p.east, p.north, (pivots[0] + pivots[1]) * 0.5],
            scale(axes[1], 1.17),
        );
        let mut bones = [mat(0., 0., [0.; 3], [0.; 3]); 11];
        for i in 0..6 {
            let target = local(axes, sub(centres[i], origin));
            bones[1 + i] = mat(travel[i] / RADIUS, -steer_angles[i], CENTRES[i], target);
        }
        for side in 0..2 {
            let x = if side == 0 { -1.06 } else { 1.06 };
            let pivot = [x, 1.17, 0.];
            let b = rotate(-0.52, -0.73, rocker[side]);
            let world_b = [
                p.east - x * ch + b[1] * sh,
                p.north + x * sh + b[1] * ch,
                pivots[side] + b[0],
            ];
            bones[7 + side] = mat(-(rocker[side] - pitch), 0., pivot, pivot);
            bones[9 + side] = mat(
                -(bogie[side] - pitch),
                0.,
                [x, 0.65, -0.73],
                local(axes, sub(world_b, origin)),
            );
        }
        Some(Self {
            origin,
            axes,
            centres,
            contact,
            rocker,
            bogie,
            steering: steer_angles,
            max_residual_m: residual,
            bones,
        })
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn plane(gx: f64, gn: f64) -> Terrain {
        let mut t = Terrain::load(&crate::repository().join("datasets/mars_demo/stereo")).unwrap();
        let [rows, cols] = t.manifest.grid_shape;
        let step = t.manifest.sample_spacing_m;
        for y in 0..rows {
            for x in 0..cols {
                let e = (x as f64 + 0.5) * step - 25.;
                let n = 25. - (y as f64 + 0.5) * step;
                t.heights[y * cols + x] = (gx * e + gn * n) as f32;
            }
        }
        t.surface = None;
        t.coverage = Some(vec![1; rows * cols]);
        t
    }
    #[test]
    fn six_tyres_support_rover_on_flat_and_sloping_ground() {
        for (gx, gn) in [(0., 0.), (0.08, 0.12), (-0.1, 0.05)] {
            let t = plane(gx, gn);
            let p = ContactPose::solve(&t, Pose::default(), 0., [0.; 6]).unwrap();
            assert!(p.max_residual_m < 0.001);
            for i in 0..6 {
                assert!({
                    let axle = p.axes[0];
                    let normal = [-gx, -gn, 1.];
                    let radial = (dot(normal, normal) - dot(normal, axle).powi(2))
                        .max(0.)
                        .sqrt();
                    let expected = RADIUS * radial + HALF_TREAD * dot(normal, axle).abs();
                    (p.centres[i][2] - gx * p.centres[i][0] - gn * p.centres[i][1] - expected).abs()
                        < 0.002
                });
                assert!(
                    (p.contact[i][2] - t.height(p.contact[i][0], p.contact[i][1]).unwrap()).abs()
                        < 1e-8
                );
            }
            assert!(p.bones.iter().flatten().all(|v| v.is_finite()));
        }
    }
    #[test]
    fn sand_slip_separates_wheel_roll_from_motion_and_allows_reverse_recovery() {
        let t = plane(0., 23_f64.to_radians().tan());
        let mut d = crate::mars_drive::Drive::default();
        d.mode = crate::mars_drive::Mode::Free;
        d.speed_m_s = 0.42;
        d.soil = Some(crate::mars_soil::Soil::Sand);
        d.contact = ContactPose::solve(&t, d.pose, 0., d.wheel_travel);
        assert!(d.contact.is_some());
        for _ in 0..10 {
            d.tick(&t, 0.1, 1., 0.);
            assert!(!d.blocked);
        }
        assert!(d.slip > 0.95 && d.pose.north < 0.);
        assert!(d.wheel_travel[0] > d.distance_m * 3.);
        let before = d.pose.north;
        let roll = d.wheel_travel[0];
        d.tick(&t, 0.1, -1., 0.);
        assert!(d.pose.north < before && d.wheel_travel[0] < roll && d.slip < 0.2);
        let before = d.pose.north;
        d.tick(&t, 0.1, 0., 0.);
        assert_eq!(d.pose.north, before);
        assert!(d.contact.unwrap().max_residual_m < 0.015);
    }
    #[test]
    fn wheels_settle_into_geometric_sand_and_stay_on_the_deformed_surface() {
        let t = plane(0., 0.);
        let mut d = crate::mars_drive::Drive::default();
        d.mode = crate::mars_drive::Mode::Free;
        d.speed_m_s = 0.042;
        d.soil = Some(crate::mars_soil::Soil::Sand);
        d.contact = ContactPose::solve(&t, d.pose, 0., [0.; 6]);
        let start = d.contact.as_ref().unwrap().origin[2];
        for _ in 0..60 {
            d.tick(&t, 0.1, 0., 0.);
        }
        let c = d.contact.as_ref().unwrap();
        assert!(
            start - c.origin[2] > 0.008,
            "The body must actually sink, not just its tread texture"
        );
        for p in c.contact {
            assert!((t.height(p[0], p[1]).unwrap() - p[2]).abs() < 1e-8);
            assert!(t.base_height(p[0], p[1]).unwrap() - p[2] > 0.005);
        }
        for _ in 0..30 {
            d.tick(&t, 0.1, 1., 0.);
            assert!(!d.blocked);
        }
        assert!(t.rut_depth() > 0.02);
        t.reset_soil();
        assert_eq!(t.rut_depth(), 0.);
    }
    #[test]
    fn measured_rock_course_with_ruts_survives_pause_and_variable_frames() {
        let t = Terrain::load(&crate::repository().join("datasets/mars_demo/stereo")).unwrap();
        let mut d = crate::mars_drive::Drive::default();
        d.mode = crate::mars_drive::Mode::Free;
        d.speed_m_s = 0.21;
        d.soil = Some(crate::mars_soil::Soil::Mixed);
        d.pose = rock_pose(&t, 0.);
        d.contact = ContactPose::solve(&t, d.pose, 0., [0.; 6]);
        assert!(d.contact.is_some());
        let mut paused = false;
        for i in 0..4000 {
            if !paused && d.distance_m > 0.25 {
                for _ in 0..20 {
                    d.tick(&t, 0.025, 0., 0.);
                }
                paused = true;
            }
            d.tick(&t, [0.016, 0.1, 0.033][i % 3], 1., 0.);
            assert!(!d.blocked, "Measured course blocked at {} m", d.distance_m);
            if d.distance_m >= ROCK_DRIVE_LENGTH {
                assert!(t.rut_depth() > 0.01);
                return;
            }
        }
        panic!("Rock course did not finish");
    }
    #[test]
    fn steering_tracks_share_a_turn_centre_and_reverse_unwinds_wheels() {
        let k = curvature(0.4);
        let angles = ackermann(k);
        assert_eq!(angles[1], 0.);
        assert_eq!(angles[4], 0.);
        assert!(angles[0] > angles[3]);
        assert!(angles[0] > 0. && angles[2] < 0.);
        for i in [0, 2, 3, 5] {
            assert!(
                (angles[i].tan() - (k * CENTRES[i][2]) / (1. + k * CENTRES[i][0])).abs() < 1e-12
            );
        }
        let t = plane(0., 0.);
        let mut d = crate::mars_drive::Drive::default();
        d.mode = crate::mars_drive::Mode::Free;
        d.speed_m_s = 0.42;
        for _ in 0..100 {
            d.tick(&t, 0.1, 1., 0.);
        }
        assert!((d.pose.north - 4.2).abs() < 1e-8);
        for _ in 0..100 {
            d.tick(&t, 0.1, -1., 0.);
        }
        assert!(d.pose.north.abs() < 1e-8 && d.wheel_travel.iter().all(|v| v.abs() < 1e-8));
    }
    #[test]
    fn missing_ground_under_one_wheel_stops_the_whole_rover() {
        let mut t = plane(0., 0.);
        let step = t.manifest.sample_spacing_m;
        let cols = t.manifest.grid_shape[1];
        let c = CENTRES[0];
        let e = -c[0];
        let n = c[2];
        let x = ((e + 25.) / step) as usize;
        let y = ((25. - n) / step) as usize;
        for j in y - 3..=y + 3 {
            for i in x - 3..=x + 3 {
                t.coverage.as_mut().unwrap()[j * cols + i] = 0;
            }
        }
        assert!(ContactPose::solve(&t, Pose::default(), 0., [0.; 6]).is_none());
        let mut d = crate::mars_drive::Drive::default();
        d.mode = crate::mars_drive::Mode::Free;
        d.tick(&t, 0.1, 1., 1.);
        assert!(d.blocked);
        assert_eq!(d.pose.north, 0.);
        assert_eq!(d.pose.heading, 0.);
    }
    #[test]
    fn real_rock_approach_keeps_all_six_contacts_during_an_eight_metre_turn() {
        let t = Terrain::load(&crate::repository().join("datasets/mars_demo/stereo")).unwrap();
        let mut d = crate::mars_drive::Drive::default();
        d.reset(&t);
        d.mode = crate::mars_drive::Mode::Free;
        d.speed_m_s = 0.42;
        let mut max_bogie: f64 = 0.;
        for _ in 0..200 {
            d.tick(&t, 0.1, 1., 1.);
            assert!(!d.blocked, "unexpected stop at {} m", d.distance_m);
            let c = ContactPose::solve(&t, d.pose, d.steering, d.wheel_travel).unwrap();
            assert!(c.max_residual_m < 0.015);
            max_bogie = max_bogie.max((c.bogie[0] - c.rocker[0]).abs());
        }
        assert!(d.distance_m > 8.3 && d.pose.heading > 1.3);
        assert!(max_bogie > 0.02);
        assert!(d.wheel_travel[3] > d.wheel_travel[0]);
    }
    #[test]
    fn measured_site_has_a_valid_start_and_rocker_response() {
        let t = Terrain::load(&crate::repository().join("datasets/mars_demo/stereo")).unwrap();
        let p = t.at(0.);
        let solution =
            ContactPose::solve(&t, p, 0., [0.; 6]).expect("start has all six measured contacts");
        assert!(solution.max_residual_m < 0.015);
        // The exact rigid transforms uploaded to the GPU must put each source
        // wheel centre at the centre used by the tyre contact solver.
        for i in 0..6 {
            let m = solution.bones[1 + i];
            let v = CENTRES[i];
            let q: [f64; 3] = std::array::from_fn(|r| {
                m[r] as f64 * v[0]
                    + m[4 + r] as f64 * v[1]
                    + m[8 + r] as f64 * v[2]
                    + m[12 + r] as f64
            });
            let world = add(
                solution.origin,
                add(
                    add(scale(solution.axes[0], q[0]), scale(solution.axes[1], q[1])),
                    scale(solution.axes[2], q[2]),
                ),
            );
            assert!(
                sub(world, solution.centres[i])
                    .iter()
                    .all(|v| v.abs() < 1e-6)
            );
        }

        assert!((solution.bogie[0] - solution.rocker[0]).abs() > 0.001);
        assert!(ContactPose::solve(&t, Pose { east: 22., ..p }, 0., [0.; 6]).is_none());
    }
}
