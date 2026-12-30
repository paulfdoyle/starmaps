//! Bounded surface decals and short-lived near-wheel dust. No source mesh edits.
use crate::{mars_mobility::ContactPose, mars_soil::Soil};
use std::collections::VecDeque;
pub const MAX_TRACKS: usize = 8192;
pub const MAX_DUST: usize = 192;
const TREAD: f64 = std::f64::consts::TAU * 0.2625 / 48.;
struct Track {
    points: [[f64; 3]; 4],
    uv: [[f64; 2]; 4],
    opacity: f64,
}

#[cfg(test)]
mod tests {
    use super::*;
    fn pose(distance: f64) -> ContactPose {
        let centres = crate::mars_mobility::CENTRES.map(|p| [-p[0], distance + p[2], 0.2625]);
        ContactPose {
            origin: [0., distance, 0.],
            axes: [[-1., 0., 0.], [0., 0., 1.], [0., 1., 0.]],
            centres,
            contact: centres.map(|p| [p[0], p[1], 0.]),
            rocker: [0.; 2],
            bogie: [0.; 2],
            steering: [0.; 6],
            max_residual_m: 0.,
            bones: [[0.; 16]; 11],
        }
    }
    #[test]
    fn slow_driving_leaves_grounded_tracks_and_dust_settles_at_rest() {
        let mut fx = Effects::default();
        for i in 0..1000 {
            let d = i as f64 * 0.001;
            fx.update(
                |_, _| Some(0.),
                Some(&pose(d)),
                [d; 6],
                Soil::Sand,
                0.3,
                1. / 60.,
                true,
            );
        }
        assert!(fx.counts()[0] > 100 && fx.counts()[1] > 0);
        let count = fx.counts()[0];
        assert!(
            fx.vertices(0., [0., 0., 3.], true, false)
                .chunks_exact(12)
                .all(|p| (p[2] - 0.003).abs() < 1e-6)
        );
        for _ in 0..30 {
            fx.update(
                |_, _| Some(0.),
                Some(&pose(0.999)),
                [0.999; 6],
                Soil::Sand,
                0.,
                0.1,
                true,
            );
        }
        assert_eq!(fx.counts(), [count, 0]);
        fx.clear();
        assert_eq!(fx.counts(), [0, 0]);
    }
    #[test]
    fn decals_do_not_bridge_unknown_ground_or_resets_and_memory_is_bounded() {
        let mut fx = Effects::default();
        for i in 0..4 {
            let d = i as f64 * 0.05;
            fx.update(
                |_, _| None,
                Some(&pose(d)),
                [d; 6],
                Soil::Sand,
                0.9,
                0.1,
                true,
            );
        }
        assert_eq!(fx.counts()[0], 0);
        for i in 0..600 {
            let d = i as f64 * 0.04;
            fx.update(
                |_, _| Some(0.),
                Some(&pose(d)),
                [d; 6],
                Soil::Sand,
                0.9,
                0.001,
                true,
            );
        }
        assert!(fx.counts()[0] <= MAX_TRACKS && fx.counts()[1] <= MAX_DUST);
        let count = fx.counts()[0];
        fx.update(
            |_, _| Some(0.),
            Some(&pose(200.)),
            [200.; 6],
            Soil::Sand,
            0.9,
            0.1,
            true,
        );
        assert_eq!(fx.counts()[0], count);
    }
}
struct Dust {
    at: [f64; 3],
    age: f64,
    life: f64,
    seed: f64,
    strength: f64,
}
#[derive(Default)]
pub struct Effects {
    tracks: VecDeque<Track>,
    dust: VecDeque<Dust>,
    previous: Option<ContactPose>,
    wheel_phase: [f64; 6],
    mark_phase: [f64; 6],
    dust_distance: [f64; 6],
    serial: u32,
}
impl Effects {
    pub fn clear(&mut self) {
        *self = Self::default();
    }
    pub fn counts(&self) -> [usize; 2] {
        [self.tracks.len(), self.dust.len()]
    }
    pub fn update(
        &mut self,
        height: impl Fn(f64, f64) -> Option<f64>,
        pose: Option<&ContactPose>,
        wheel_travel: [f64; 6],
        soil: Soil,
        slip: f64,
        dt: f64,
        enabled: bool,
    ) {
        for d in &mut self.dust {
            d.age += dt.clamp(0., 0.1);
        }
        self.dust.retain(|d| d.age < d.life);
        let Some(c) = pose else {
            self.previous = None;
            return;
        };
        let advance = !enabled
            || self.previous.as_ref().is_none_or(|old| {
                (0..6).any(|i| {
                    (old.centres[i][0] - c.centres[i][0]).hypot(old.centres[i][1] - c.centres[i][1])
                        >= 0.025
                })
            });
        if let Some(old) = &self.previous {
            for i in 0..6 {
                let a = old.centres[i];
                let b = c.centres[i];
                let distance = (b[0] - a[0]).hypot(b[1] - a[1]);
                let spun = (wheel_travel[i] - self.wheel_phase[i]).abs();
                if distance > 0.6 {
                    continue;
                } // Teleport/reset, never connect unrelated positions.
                let soft = soil.softness();
                if enabled && advance && distance > 0.002 {
                    let steps = (distance / 0.04).ceil() as usize;
                    // Across the tyre, omit strips that are above the measured support:
                    // a wheel perched on a rock must not paint the ground beneath it.
                    for j in 0..steps {
                        for strip in 0..4 {
                            let u0 = strip as f64 / 4.;
                            let u1 = (strip + 1) as f64 / 4.;
                            let mut points = [[0.; 3]; 4];
                            let mut uv = [[0.; 2]; 4];
                            let mut valid = true;
                            for (v, (along, across)) in [
                                (j as f64 / steps as f64, u0),
                                (j as f64 / steps as f64, u1),
                                ((j + 1) as f64 / steps as f64, u1),
                                ((j + 1) as f64 / steps as f64, u0),
                            ]
                            .into_iter()
                            .enumerate()
                            {
                                let old_axle = [0, 1].map(|k| {
                                    old.axes[0][k] * old.steering[i].cos()
                                        + old.axes[2][k] * old.steering[i].sin()
                                });
                                let new_axle = [0, 1].map(|k| {
                                    c.axes[0][k] * c.steering[i].cos()
                                        + c.axes[2][k] * c.steering[i].sin()
                                });
                                let axle = [0, 1]
                                    .map(|k| old_axle[k] * (1. - along) + new_axle[k] * along);
                                let e =
                                    a[0] + (b[0] - a[0]) * along + (across - 0.5) * 0.30 * axle[0];
                                let n =
                                    a[1] + (b[1] - a[1]) * along + (across - 0.5) * 0.30 * axle[1];
                                let support =
                                    old.contact[i][2] * (1. - along) + c.contact[i][2] * along;
                                if let Some(z) =
                                    height(e, n).filter(|z| (*z - support).abs() < 0.075)
                                {
                                    points[v] = [e, n, z + 0.003];
                                } else {
                                    valid = false;
                                }
                                uv[v] = [
                                    across,
                                    (self.mark_phase[i]
                                        + (wheel_travel[i] - self.mark_phase[i]) * along)
                                        / TREAD,
                                ];
                            }
                            if valid {
                                self.tracks.push_back(Track {
                                    points,
                                    uv,
                                    opacity: (0.10 + 0.18 * soft + 0.12 * slip).min(0.4),
                                });
                            }
                        }
                    }
                }
                if enabled {
                    self.dust_distance[i] += spun * soft * (0.25 + slip * 1.5);
                    if self.dust_distance[i] > 0.09 && spun > 1e-7 {
                        self.dust_distance[i] %= 0.09;
                        self.serial = self.serial.wrapping_add(1);
                        let seed =
                            ((self.serial as f64 * 2.39996323).sin() * 0.5 + 0.5).clamp(0., 1.);
                        self.dust.push_back(Dust {
                            at: [c.contact[i][0], c.contact[i][1], c.contact[i][2] + 0.025],
                            age: 0.,
                            life: 1.2 + seed * 0.8,
                            seed,
                            strength: (0.055 + 0.065 * slip) * soft,
                        });
                    }
                }
            }
        }
        while self.tracks.len() > MAX_TRACKS {
            self.tracks.pop_front();
        }
        while self.dust.len() > MAX_DUST {
            self.dust.pop_front();
        }
        if advance {
            self.previous = Some(c.clone());
            self.mark_phase = wheel_travel;
        }
        self.wheel_phase = wheel_travel;
    }
    /// Same 48-byte vertex layout as the terrain; negative alpha denotes a dust billboard.
    pub fn vertices(&self, zero: f64, eye: [f64; 3], tracks: bool, dust: bool) -> Vec<f32> {
        let mut out = Vec::with_capacity((self.tracks.len() * 6 + self.dust.len() * 6) * 12);
        let mut vertex = |p: [f64; 3], n: [f32; 3], uv: [f64; 2], c: [f32; 4]| {
            out.extend([
                p[0] as f32,
                p[1] as f32,
                (p[2] - zero) as f32,
                n[0],
                n[1],
                n[2],
                uv[0] as f32,
                uv[1] as f32,
                c[0],
                c[1],
                c[2],
                c[3],
            ]);
        };
        if tracks {
            for t in &self.tracks {
                for i in [0, 1, 2, 0, 2, 3] {
                    vertex(
                        t.points[i],
                        [0., 0., 1.],
                        t.uv[i],
                        [0.12, 0.085, 0.055, t.opacity as f32],
                    );
                }
            }
        }
        if dust {
            let mut sorted: Vec<_> = self.dust.iter().collect();
            let dist = |p: [f64; 3]| (0..3).map(|i| (p[i] - eye[i]).powi(2)).sum::<f64>();
            sorted.sort_by(|a, b| dist(b.at).total_cmp(&dist(a.at)));
            for d in sorted {
                let t = d.age / d.life;
                let p = [
                    d.at[0] + d.age * (0.025 + (d.seed - 0.5) * 0.06),
                    d.at[1] + d.age * 0.018,
                    d.at[2] + 0.1 * (1. - (-d.age * 3.).exp()) - 0.025 * d.age,
                ];
                for uv in [
                    [-1., -1.],
                    [1., -1.],
                    [1., 1.],
                    [-1., -1.],
                    [1., 1.],
                    [-1., 1.],
                ] {
                    vertex(
                        p,
                        [(0.045 + d.age * 0.09) as f32, 0., 0.],
                        uv,
                        [0.46, 0.32, 0.21, -(d.strength * (1. - t).powi(2)) as f32],
                    );
                }
            }
        }
        out
    }
}
