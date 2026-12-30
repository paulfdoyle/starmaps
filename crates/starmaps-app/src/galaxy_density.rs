//! Area-normalized Horvitz–Thompson sample counts, without filling unknown strata.
//! Interval spreading is an illustration of the central published interval,
//! not a reconstructed posterior or confidence interval on the density.
use serde::{Deserialize, Serialize};
use starmaps_catalog::structure::{DISTANCE_EDGES_PC, Preview};
use starmaps_core::{Camera, dot};

pub const INTERVAL_SAMPLES: usize = 17;
pub const COVERAGE_PROBES: usize = 128;

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct MapView {
    pub camera_rows: [[f64; 3]; 3],
    pub target_icrs_pc: [f64; 3],
    pub scale_pc: f64,
    pub size: [f64; 2],
    pub half_depth_pc: f64,
}
impl MapView {
    pub fn camera(&self) -> Camera {
        Camera {
            rows: self.camera_rows,
        }
    }
    pub fn factor(&self) -> f64 {
        self.size[0].min(self.size[1]) * 0.44 / self.scale_pc
    }
    pub fn project(&self, point: [f64; 3]) -> [f64; 2] {
        let v = self
            .camera()
            .rotate(std::array::from_fn(|i| point[i] - self.target_icrs_pc[i]));
        [
            self.size[0] / 2. + v[0] * self.factor(),
            self.size[1] / 2. + v[1] * self.factor(),
        ]
    }
    pub fn world(&self, x: f64, y: f64, depth: f64) -> [f64; 3] {
        let local = [
            (x - self.size[0] / 2.) / self.factor(),
            (y - self.size[1] / 2.) / self.factor(),
            depth,
        ];
        std::array::from_fn(|i| {
            self.target_icrs_pc[i]
                + (0..3)
                    .map(|j| self.camera_rows[j][i] * local[j])
                    .sum::<f64>()
        })
    }
}

/// Nested HEALPix nside=4. Equatorial/polar face coordinates are interleaved.
/// Inputs are ICRS Cartesian directions; no catalogue-dependent nearest match.
pub fn sky_cell(v: [f64; 3]) -> usize {
    let norm = dot(v, v).sqrt();
    let z = (v[2] / norm).clamp(-1., 1.);
    let za = z.abs();
    let t = v[1].atan2(v[0]).rem_euclid(std::f64::consts::TAU) / std::f64::consts::FRAC_PI_2;
    let (face, x, y) = if za <= 2. / 3. {
        let a = (4. * (0.5 + t) - 3. * z).floor() as i32;
        let b = (4. * (0.5 + t) + 3. * z).floor() as i32;
        let af = a / 4;
        let bf = b / 4;
        let face = if af == bf {
            af | 4
        } else if af < bf {
            af
        } else {
            bf + 8
        };
        (face, a32_mod4(b), 3 - a32_mod4(a))
    } else {
        let quadrant = (t.floor() as i32).min(3);
        let phase = t - quadrant as f64;
        let r = 4. * (3. * (1. - za)).sqrt();
        let a = ((phase * r).floor() as i32).min(3);
        let b = (((1. - phase) * r).floor() as i32).min(3);
        if z >= 0. {
            (quadrant, 3 - b, 3 - a)
        } else {
            (quadrant + 8, a, b)
        }
    };
    let spread = |n: i32| (n & 1) | ((n & 2) << 1);
    (face * 16 + spread(x) + (spread(y) << 1)) as usize
}
fn a32_mod4(v: i32) -> i32 {
    v.rem_euclid(4)
}

pub fn shell(distance: f64) -> Option<usize> {
    if !distance.is_finite() || distance <= 0. {
        return None;
    }
    DISTANCE_EDGES_PC
        .windows(2)
        .position(|e| distance >= e[0] && distance < e[1])
}

/// Piecewise log-distance interpolation inside p16..p84, renormalized over
/// that interval. There is deliberately no extrapolation into unavailable tails.
pub fn interval_distance(lo: f64, median: f64, hi: f64, fraction: f64) -> f64 {
    let (a, b, t) = if fraction < 0.5 {
        (lo, median, 2. * fraction)
    } else {
        (median, hi, 2. * fraction - 1.)
    };
    (a.ln() * (1. - t) + b.ln() * t).exp()
}

#[derive(Debug, Serialize)]
pub struct DensityMap {
    pub format: &'static str,
    pub fingerprint: String,
    pub view: MapView,
    pub width: usize,
    pub height: usize,
    pub pixel_area_kpc2: f64,
    pub input_records: usize,
    pub placed_records: usize,
    pub held_records: usize,
    pub input_weight: f64,
    pub held_weight: f64,
    pub median_visible_weight: f64,
    pub spread_visible_weight: f64,
    pub accounted_strata: usize,
    pub empty_strata: usize,
    pub known_column_pixels: usize,
    pub partial_column_pixels: usize,
    pub unknown_column_pixels: usize,
    pub median_weight: Vec<f64>,
    pub spread_weight: Vec<f64>,
    /// -1 outside selection; otherwise midpoint estimate of accounted geometric
    /// column length, including verified-empty strata. Never a source completeness.
    pub coverage_fraction: Vec<f64>,
}
impl DensityMap {
    fn bin(&self, point: [f64; 3]) -> Option<usize> {
        let v = self.view.camera().rotate(std::array::from_fn(|i| {
            point[i] - self.view.target_icrs_pc[i]
        }));
        if v[2].abs() > self.view.half_depth_pc {
            return None;
        }
        let xy = self.view.project(point);
        let x = xy[0] / self.view.size[0] * self.width as f64;
        let y = xy[1] / self.view.size[1] * self.height as f64;
        (x >= 0. && y >= 0. && x < self.width as f64 && y < self.height as f64)
            .then(|| y as usize * self.width + x as usize)
    }
    pub fn density(&self, i: usize, spread: bool) -> f64 {
        (if spread {
            self.spread_weight[i]
        } else {
            self.median_weight[i]
        }) / self.pixel_area_kpc2
    }
    pub fn sensitivity(&self, i: usize) -> f64 {
        let (a, b) = (self.median_weight[i], self.spread_weight[i]);
        if a + b > 0. {
            (a - b).abs() / (a + b)
        } else {
            0.
        }
    }
    pub fn max_density(&self, spread: bool) -> f64 {
        (0..self.median_weight.len())
            .map(|i| self.density(i, spread))
            .fold(0., f64::max)
    }
}

pub fn build(preview: &Preview, view: MapView) -> DensityMap {
    let width = 128;
    let height = (width as f64 * view.size[1] / view.size[0])
        .round()
        .clamp(32., 192.) as usize;
    let area = (view.size[0] / width as f64 / view.factor())
        * (view.size[1] / height as f64 / view.factor())
        / 1e6;
    let mut map = DensityMap {
        format: "starmaps.weighted-density.v1",
        fingerprint: preview.summary.input_sha256.clone(),
        view,
        width,
        height,
        pixel_area_kpc2: area,
        input_records: preview.records.len(),
        placed_records: 0,
        held_records: 0,
        input_weight: 0.,
        held_weight: 0.,
        median_visible_weight: 0.,
        spread_visible_weight: 0.,
        accounted_strata: preview.strata.len(),
        empty_strata: preview
            .strata
            .iter()
            .filter(|s| s.population_rows == 0)
            .count(),
        known_column_pixels: 0,
        partial_column_pixels: 0,
        unknown_column_pixels: 0,
        median_weight: vec![0.; width * height],
        spread_weight: vec![0.; width * height],
        coverage_fraction: vec![0.; width * height],
    };
    for r in &preview.records {
        let weight = r.population_weight;
        map.input_weight += weight;
        let (Some(_), Some(lo), Some(hi)) = (r.position, r.lower_pc, r.upper_pc) else {
            map.held_records += 1;
            map.held_weight += weight;
            continue;
        };
        map.placed_records += 1;
        if let Some(i) = map.bin(r.direction.map(|v| v * r.distance_pc)) {
            map.median_weight[i] += weight;
        }
        for j in 0..INTERVAL_SAMPLES {
            let d = interval_distance(
                lo,
                r.distance_pc,
                hi,
                (j as f64 + 0.5) / INTERVAL_SAMPLES as f64,
            );
            if let Some(i) = map.bin(r.direction.map(|v| v * d)) {
                map.spread_weight[i] += weight / INTERVAL_SAMPLES as f64;
            }
        }
    }
    let mut known = [[false; 192]; 9];
    for s in &preview.strata {
        known[s.shell][s.cell] = true;
    }
    for y in 0..height {
        for x in 0..width {
            let mut valid = 0;
            let mut accounted = 0;
            for z in 0..COVERAGE_PROBES {
                let depth =
                    map.view.half_depth_pc * (2. * (z as f64 + 0.5) / COVERAGE_PROBES as f64 - 1.);
                let p = map.view.world(
                    (x as f64 + 0.5) * map.view.size[0] / width as f64,
                    (y as f64 + 0.5) * map.view.size[1] / height as f64,
                    depth,
                );
                if let Some(shell) = shell(dot(p, p).sqrt()) {
                    valid += 1;
                    accounted += usize::from(known[shell][sky_cell(p)]);
                }
            }
            let value = if valid > 0 {
                accounted as f64 / valid as f64
            } else {
                -1.
            };
            map.coverage_fraction[y * width + x] = value;
            if value == 1. {
                map.known_column_pixels += 1;
            } else if value > 0. {
                map.partial_column_pixels += 1;
            } else if value == 0. {
                map.unknown_column_pixels += 1;
            }
        }
    }
    map.median_visible_weight = map.median_weight.iter().sum();
    map.spread_visible_weight = map.spread_weight.iter().sum();
    map
}

/// Log-scaled counts. Hatching is added separately, so unknown support remains
/// visible even when interval contributions land in an unaccounted column.
pub fn colour(density: f64, maximum: f64, sensitivity: Option<f64>) -> [u8; 3] {
    if let Some(v) = sensitivity {
        return [
            (20. + 205. * v) as u8,
            (18. + 65. * v) as u8,
            (30. + 205. * v) as u8,
        ];
    }
    if density <= 0. || maximum <= 0. {
        return [8, 17, 24];
    }
    let t = (density.ln_1p() / maximum.ln_1p()).clamp(0., 1.);
    let low = [15., 55., 91.];
    let mid = [22., 165., 162.];
    let high = [255., 231., 110.];
    let (a, b, f) = if t < 0.6 {
        (low, mid, t / 0.6)
    } else {
        (mid, high, (t - 0.6) / 0.4)
    };
    std::array::from_fn(|i| (a[i] * (1. - f) + b[i] * f) as u8)
}

#[cfg(test)]
mod tests {
    use super::*;
    use starmaps_catalog::structure::{
        PreviewRecord, PreviewSummary, SamplingProgress, StratumProgress,
    };
    fn fixture(records: Vec<PreviewRecord>, accounted: bool) -> Preview {
        let strata = if accounted {
            (0..9)
                .flat_map(|shell| {
                    (0..192).map(move |cell| StratumProgress {
                        id: format!("cell-{cell:02}-shell-{shell:02}"),
                        cell,
                        shell,
                        population_rows: 0,
                        sample_rows: 0,
                        coverage_complete: true,
                        detail_complete: true,
                    })
                })
                .collect()
        } else {
            Vec::new()
        };
        Preview {
            strata,
            summary: PreviewSummary {
                rows: records.len(),
                renderable: records.len(),
                held_invalid_interval: 0,
                completed_strata: 0,
                planned_strata: 1728,
                sky_cells: 0,
                distance_shells: 0,
                distance_range_pc: [0.; 2],
                represented_parent_rows: 200,
                input_sha256: "fixture".into(),
                partial: true,
            },
            progress: SamplingProgress {
                coverage_quota: 256,
                final_quota: 4096,
                coverage_complete_strata: 0,
                detail_complete_strata: 0,
            },
            records,
            cache: None,
        }
    }
    fn record(weight: f64, held: bool) -> PreviewRecord {
        PreviewRecord {
            source_id: 1,
            random_index: 1,
            stratum: "cell-70-shell-02".into(),
            ra_deg: 0.,
            dec_deg: 0.,
            direction: [1., 0., 0.],
            distance_pc: 2000.,
            lower_pc: Some(1000.),
            upper_pc: Some(3000.),
            position: (!held).then_some([2000., 0., 0.]),
            g_mag: None,
            bp_mag: None,
            rp_mag: None,
            parallax_mas: None,
            parallax_error_mas: None,
            unreliable_astrometry: None,
            model_library: None,
            mcmc_spread: None,
            population: 200,
            sample_rows: 1,
            inclusion_probability: weight.recip(),
            population_weight: weight,
        }
    }
    fn view() -> MapView {
        MapView {
            camera_rows: [[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]],
            target_icrs_pc: [0.; 3],
            scale_pc: 30000.,
            size: [1000., 700.],
            half_depth_pc: 30000.,
        }
    }
    #[test]
    fn native_weights_conserve_mass_under_interval_spread_and_sample_enrichment() {
        let first = build(
            &fixture(vec![record(200., false), record(77., true)], false),
            view(),
        );
        let second = build(
            &fixture(vec![record(100., false), record(100., false)], false),
            view(),
        );
        assert_eq!(first.input_weight, 277.);
        assert_eq!(first.held_weight, 77.);
        assert_eq!(first.held_records, 1);
        assert!((first.median_visible_weight - 200.).abs() < 1e-10);
        assert!((first.spread_visible_weight - 200.).abs() < 1e-10);
        assert_eq!(first.median_weight, second.median_weight);
        for (a, b) in first.spread_weight.iter().zip(&second.spread_weight) {
            assert!((a - b).abs() < 1e-10);
        }
        assert!(
            first.spread_weight.iter().filter(|v| **v > 0.).count()
                > first.median_weight.iter().filter(|v| **v > 0.).count()
        );
        let integral = (0..first.median_weight.len())
            .map(|i| first.density(i, true) * first.pixel_area_kpc2)
            .sum::<f64>();
        assert!((integral - 200.).abs() < 1e-10);
    }
    #[test]
    fn verified_empty_volume_and_unobserved_volume_remain_distinct() {
        let empty = build(&fixture(Vec::new(), true), view());
        let unknown = build(&fixture(Vec::new(), false), view());
        assert_eq!(empty.input_weight, 0.);
        assert_eq!(unknown.input_weight, 0.);
        assert_eq!(empty.empty_strata, 1728);
        assert_eq!(empty.known_column_pixels, empty.width * empty.height);
        assert_eq!(
            unknown.unknown_column_pixels,
            unknown.width * unknown.height
        );
    }
    #[test]
    fn interval_spread_respects_native_quantiles_and_never_fills_tails() {
        assert!((interval_distance(10., 20., 80., 0.) - 10.).abs() < 1e-12);
        assert!((interval_distance(10., 20., 80., 0.5) - 20.).abs() < 1e-12);
        assert!((interval_distance(10., 20., 80., 1.) - 80.).abs() < 1e-12);
        for i in 0..17 {
            assert!((10. ..=80.).contains(&interval_distance(
                10.,
                20.,
                80.,
                (i as f64 + 0.5) / 17.
            )));
        }
    }
    #[test]
    fn orthographic_projection_roundtrip_area_and_shell_boundaries() {
        let view = MapView {
            camera_rows: Camera::galaxy_face_on().rows,
            target_icrs_pc: [0.; 3],
            scale_pc: 30000.,
            size: [1000., 700.],
            half_depth_pc: 30000.,
        };
        let p = view.world(123., 456., 1000.);
        let xy = view.project(p);
        assert!((xy[0] - 123.).abs() < 1e-10 && (xy[1] - 456.).abs() < 1e-10);
        assert_eq!(shell(300.), Some(1));
        assert_eq!(shell(100001.), None);
        for (v, cell) in [([1., 0., 0.], 70), ([0., 0., 1.], 15), ([0., 0., -1.], 128)] {
            assert_eq!(sky_cell(v), cell);
        }
    }
}
