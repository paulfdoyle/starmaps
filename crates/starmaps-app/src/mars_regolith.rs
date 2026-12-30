//! Reversible simulated soil offsets over an immutable measured base surface.
//! Centimetre depths are illustrative presets, not measured site soil properties.
use crate::{mars_mobility::ContactPose, mars_soil::Soil};
pub const SIDE: usize = 1001;
pub const STEP: f64 = 0.05;
pub const ORIGIN: f64 = -25.;
pub struct Upload {
    pub origin: [u32; 2],
    pub size: [u32; 2],
    pub values: Vec<f32>,
}
pub struct Edit(Vec<(usize, f32)>);
impl Edit {
    pub fn changed(&self) -> bool {
        !self.0.is_empty()
    }
}
pub struct Regolith {
    values: Vec<f32>,
    dirty: Option<[usize; 4]>,
    max_depth: f64,
}
impl Default for Regolith {
    fn default() -> Self {
        Self {
            values: vec![0.; SIDE * SIDE],
            dirty: None,
            max_depth: 0.,
        }
    }
}
fn smooth(a: f64, b: f64, x: f64) -> f64 {
    let t = ((x - a) / (b - a)).clamp(0., 1.);
    t * t * (3. - 2. * t)
}
impl Regolith {
    pub fn clear(&mut self) {
        self.values.fill(0.);
        self.dirty = Some([0, 0, SIDE - 1, SIDE - 1]);
        self.max_depth = 0.;
    }
    pub fn max_depth(&self) -> f64 {
        self.max_depth
    }
    /// Captures only: avoid serializing a million cells in per-frame telemetry.
    pub fn snapshot(&self) -> Vec<(u32, f32)> {
        self.values
            .iter()
            .enumerate()
            .filter(|(_, v)| v.abs() > 1e-7)
            .map(|(i, v)| (i as u32, *v))
            .collect()
    }
    /// Manual bilinear sampling is also used in both GPU vertex shaders.
    pub fn sample(&self, e: f64, n: f64) -> f64 {
        let x = (e - ORIGIN) / STEP;
        let y = (n - ORIGIN) / STEP;
        if !x.is_finite()
            || !y.is_finite()
            || x < 0.
            || y < 0.
            || x > (SIDE - 1) as f64
            || y > (SIDE - 1) as f64
        {
            return 0.;
        }
        let ix = (x.floor() as usize).min(SIDE - 2);
        let iy = (y.floor() as usize).min(SIDE - 2);
        let u = x - ix as f64;
        let v = y - iy as f64;
        let at = |i, j| self.values[j * SIDE + i] as f64;
        (at(ix, iy) * (1. - u) + at(ix + 1, iy) * u) * (1. - v)
            + (at(ix, iy + 1) * (1. - u) + at(ix + 1, iy + 1) * u) * v
    }
    fn set(&mut self, i: usize, value: f32) {
        self.values[i] = value;
        self.max_depth = self.max_depth.max(-(value as f64));
        let x = i % SIDE;
        let y = i / SIDE;
        self.dirty = Some(
            self.dirty
                .map(|b| [b[0].min(x), b[1].min(y), b[2].max(x), b[3].max(y)])
                .unwrap_or([x, y, x, y]),
        );
    }
    pub fn rollback(&mut self, edit: Edit) {
        for (i, v) in edit.0.into_iter().rev() {
            self.set(i, v);
        }
        self.max_depth = self.values.iter().map(|v| -(*v as f64)).fold(0., f64::max);
    }
    pub fn take_upload(&mut self) -> Option<Upload> {
        let b = self.dirty.take()?;
        let width = b[2] - b[0] + 1;
        let mut values = Vec::with_capacity(width * (b[3] - b[1] + 1));
        for y in b[1]..=b[3] {
            values.extend_from_slice(&self.values[y * SIDE + b[0]..y * SIDE + b[2] + 1]);
        }
        Some(Upload {
            origin: [b[0] as u32, b[1] as u32],
            size: [width as u32, (b[3] - b[1] + 1) as u32],
            values,
        })
    }
    pub fn compact(
        &mut self,
        base: impl Fn(f64, f64) -> Option<f64>,
        previous: Option<&ContactPose>,
        pose: &ContactPose,
        wheel_delta: [f64; 6],
        soil: Soil,
        slip: f64,
        seconds: f64,
    ) -> Edit {
        let mut edit = Edit(Vec::new());
        let (static_depth, drive_depth) = match soil {
            Soil::Firm => return edit,
            Soil::Mixed => (0.006, 0.012 + 0.012 * slip),
            Soil::Sand => (0.018, 0.035 + 0.035 * slip),
        };
        for i in 0..6 {
            let a = previous.unwrap_or(pose).centres[i];
            let b = pose.centres[i];
            let distance = (b[0] - a[0]).hypot(b[1] - a[1]);
            if distance > 0.6 {
                continue;
            } // No earthworks connecting teleports.
            let steps = (distance / 0.035).ceil().max(1.) as usize;
            let depth = if distance > 1e-7 || wheel_delta[i].abs() > 1e-7 {
                drive_depth
            } else {
                static_depth
            };
            let gain = 1.
                - (-(seconds.max(0.) * 0.9 + distance / 0.09 + wheel_delta[i].abs() * slip / 0.12)
                    / steps as f64)
                    .exp();
            if gain < 1e-9 {
                continue;
            }
            let steer = pose.steering[i];
            let axle =
                [0, 1].map(|k| pose.axes[0][k] * steer.cos() + pose.axes[2][k] * steer.sin());
            let norm = axle[0].hypot(axle[1]).max(1e-9);
            let axle = axle.map(|v| v / norm);
            let forward = [-axle[1], axle[0]];
            for step in 1..=steps {
                let t = step as f64 / steps as f64;
                let e = a[0] + (b[0] - a[0]) * t;
                let n = a[1] + (b[1] - a[1]) * t;
                let Some(z) = base(e, n) else {
                    continue;
                };
                let samples = [
                    base(e + 0.24, n),
                    base(e - 0.24, n),
                    base(e, n + 0.24),
                    base(e, n - 0.24),
                    base(e + 0.17, n + 0.17),
                    base(e - 0.17, n - 0.17),
                    base(e + 0.17, n - 0.17),
                    base(e - 0.17, n + 0.17),
                ];
                let Some(s) = samples.into_iter().collect::<Option<Vec<_>>>() else {
                    continue;
                };
                let gradient = [(s[0] - s[1]) / 0.48, (s[2] - s[3]) / 0.48];
                let offsets = [
                    [0.24, 0.],
                    [-0.24, 0.],
                    [0., 0.24],
                    [0., -0.24],
                    [0.17, 0.17],
                    [-0.17, -0.17],
                    [0.17, -0.17],
                    [-0.17, 0.17],
                ];
                let rough = s
                    .iter()
                    .zip(offsets)
                    .map(|(h, p)| (h - z - gradient[0] * p[0] - gradient[1] * p[1]).abs())
                    .fold(0., f64::max);
                // Resolved rocks/curtains resist deformation; roughness comes only
                // from the immutable mesh, so an existing rut is never a rock mask.
                let yielding = (1. - smooth(0.018, 0.055, rough))
                    * (1. - smooth(0.7, 1., gradient[0].hypot(gradient[1])));
                if yielding < 0.01 {
                    continue;
                }
                let lo = [e - 0.39, n - 0.39].map(|v| {
                    (((v - ORIGIN) / STEP).floor() as isize).clamp(0, (SIDE - 1) as isize) as usize
                });
                let hi = [e + 0.39, n + 0.39].map(|v| {
                    (((v - ORIGIN) / STEP).ceil() as isize).clamp(0, (SIDE - 1) as isize) as usize
                });
                for y in lo[1]..=hi[1] {
                    for x in lo[0]..=hi[0] {
                        let world = [ORIGIN + x as f64 * STEP, ORIGIN + y as f64 * STEP];
                        let q = [world[0] - e, world[1] - n];
                        let across = (q[0] * axle[0] + q[1] * axle[1]).abs();
                        let along = (q[0] * forward[0] + q[1] * forward[1]).abs();
                        if across > 0.33 || along > 0.18 {
                            continue;
                        }
                        let Some(h) = base(world[0], world[1]) else {
                            continue;
                        };
                        if (h - z - gradient[0] * q[0] - gradient[1] * q[1]).abs() > 0.055 {
                            continue;
                        }
                        let core = 1. - smooth(0.16, 0.23, across);
                        let bank = (-((across - 0.27) / 0.033).powi(2)).exp();
                        // Broad tyre-width floor, shallow displaced berms; most volume
                        // reduction is compaction. No unbounded digging or deep pits.
                        let target = depth
                            * yielding
                            * (1. - smooth(0.08, 0.18, along))
                            * (-core + 0.28 * bank);
                        let index = y * SIDE + x;
                        let old = self.values[index] as f64;
                        let change = if target < 0. {
                            (target - old).min(0.) * gain
                        } else if old >= 0. {
                            (target - old).max(0.) * gain
                        } else {
                            0.
                        };
                        let next = (old + change.clamp(-0.003, 0.003)).clamp(-0.07, 0.02) as f32;
                        if (next - self.values[index]).abs() > 1e-6 {
                            edit.0.push((index, self.values[index]));
                            self.set(index, next);
                        }
                    }
                }
            }
        }
        edit
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn wheel_pose() -> ContactPose {
        ContactPose {
            origin: [0.; 3],
            axes: [[-1., 0., 0.], [0., 0., 1.], [0., 1., 0.]],
            centres: std::array::from_fn(|i| [i as f64 * 2. - 5., 0., 0.2625]),
            contact: std::array::from_fn(|i| [i as f64 * 2. - 5., 0., 0.]),
            rocker: [0.; 2],
            bogie: [0.; 2],
            steering: [0.; 6],
            max_residual_m: 0.,
            bones: [[0.; 16]; 11],
        }
    }
    #[test]
    fn real_height_offsets_have_a_floor_banks_bounds_and_reversible_updates() {
        let mut r = Regolith::default();
        let p = wheel_pose();
        let edit = r.compact(|_, _| Some(0.), None, &p, [0.05; 6], Soil::Sand, 0.4, 0.1);
        assert!(edit.changed());
        assert!(r.sample(-5., 0.) < 0.);
        assert!(r.sample(-4.73, 0.) > 0.);
        r.rollback(edit);
        assert_eq!(r.sample(-5., 0.), 0.);
        for _ in 0..300 {
            r.compact(|_, _| Some(0.), None, &p, [0.05; 6], Soil::Sand, 1., 0.1);
        }
        assert!(r.sample(-5., 0.) < -0.06 && r.max_depth() <= 0.070001);
        assert!((r.sample(-5.15, 0.) - r.sample(-5., 0.)).abs() < 0.005);
        let u = r.take_upload().unwrap();
        assert!(u.values.len() < (SIDE * SIDE) / 4);
        assert!(r.take_upload().is_none());
        r.clear();
        assert_eq!(r.max_depth(), 0.);
        assert_eq!(r.sample(-5., 0.), 0.);
    }
    #[test]
    fn firm_ground_unknown_cells_and_resolved_rocks_do_not_yield() {
        let p = wheel_pose();
        let mut r = Regolith::default();
        assert!(
            !r.compact(|_, _| Some(0.), None, &p, [0.1; 6], Soil::Firm, 1., 1.)
                .changed()
        );
        assert!(
            !r.compact(|_, _| None, None, &p, [0.1; 6], Soil::Sand, 1., 1.)
                .changed()
        );
        assert!(
            !r.compact(
                |_, n| Some(if n.abs() < 0.1 { 0.3 } else { 0. }),
                None,
                &p,
                [0.1; 6],
                Soil::Sand,
                1.,
                1.
            )
            .changed()
        );
    }
}
