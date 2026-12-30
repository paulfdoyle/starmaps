//! Presentation of the verified raster. Native maps and weights stay unchanged.
use super::galaxy_density::DensityMap;

pub const SIGMA_CELLS: f64 = 0.85;
pub const ASINH_STRETCH: f64 = 300.;

pub fn soften(values: &[f64], support: &[bool], width: usize, height: usize) -> Vec<f64> {
    let mut result = vec![0.; values.len()];
    for y in 0..height {
        for x in 0..width {
            let value = values[y * width + x];
            if value == 0. {
                continue;
            }
            let mut neighbours = Vec::with_capacity(49);
            let mut total = 0.;
            for dy in -3_i32..=3 {
                for dx in -3_i32..=3 {
                    let (xx, yy) = (x as i32 + dx, y as i32 + dy);
                    if xx < 0 || yy < 0 || xx >= width as i32 || yy >= height as i32 {
                        continue;
                    }
                    let i = yy as usize * width + xx as usize;
                    if !support[i] {
                        continue;
                    }
                    let weight =
                        (-(dx * dx + dy * dy) as f64 / (2. * SIGMA_CELLS * SIGMA_CELLS)).exp();
                    neighbours.push((i, weight));
                    total += weight;
                }
            }
            if total == 0. {
                result[y * width + x] += value;
            } else {
                for (i, w) in neighbours {
                    result[i] += value * w / total;
                }
            }
        }
    }
    result
}

pub struct Raster {
    pub median: Vec<f64>,
    pub spread: Vec<f64>,
    pub support: Vec<bool>,
    pub cap: f64,
}
impl Raster {
    pub fn new(map: &DensityMap, spread: bool, smooth: bool, exposure: f64) -> Self {
        let support = (0..map.median_weight.len())
            .map(|i| {
                map.coverage_fraction[i] > 0.
                    || map.median_weight[i] > 0.
                    || map.spread_weight[i] > 0.
            })
            .collect::<Vec<_>>();
        let apply = |values: &[f64]| {
            if smooth {
                soften(values, &support, map.width, map.height)
            } else {
                values.to_vec()
            }
        };
        let median = apply(&map.median_weight);
        let band = apply(&map.spread_weight);
        let mut positive = (if spread { &band } else { &median })
            .iter()
            .copied()
            .filter(|v| *v > 0.)
            .collect::<Vec<_>>();
        positive.sort_by(f64::total_cmp);
        let cap = if positive.is_empty() {
            0.
        } else {
            positive[((positive.len() - 1) as f64 * 0.999) as usize]
                / map.pixel_area_kpc2
                / exposure
        };
        Self {
            median,
            spread: band,
            support,
            cap,
        }
    }
    pub fn sample(&self, values: &[f64], width: usize, height: usize, x: f64, y: f64) -> f64 {
        let nearest = (y.round().clamp(0., (height - 1) as f64) as usize) * width
            + x.round().clamp(0., (width - 1) as f64) as usize;
        if !self.support[nearest] {
            return 0.;
        }
        let x = x.clamp(0., (width - 1) as f64);
        let y = y.clamp(0., (height - 1) as f64);
        let (ix, iy) = (x.floor() as usize, y.floor() as usize);
        let (fx, fy) = (x - ix as f64, y - iy as f64);
        let mut value = 0.;
        let mut sum = 0.;
        for (xx, wx) in [(ix, 1. - fx), ((ix + 1).min(width - 1), fx)] {
            for (yy, wy) in [(iy, 1. - fy), ((iy + 1).min(height - 1), fy)] {
                let i = yy * width + xx;
                let w = wx * wy;
                if self.support[i] {
                    value += values[i] * w;
                    sum += w;
                }
            }
        }
        if sum > 0. { value / sum } else { 0. }
    }
}

pub fn density_colour(value: f64, cap: f64) -> [u8; 3] {
    if value <= 0. || cap <= 0. {
        return [6, 10, 14];
    }
    let t = ((ASINH_STRETCH * value / cap).asinh() / ASINH_STRETCH.asinh()).clamp(0., 1.);
    let stops = [
        [6., 10., 14.],
        [21., 32., 49.],
        [56., 76., 94.],
        [152., 128., 98.],
        [248., 218., 166.],
    ];
    let i = (t * 4.).floor().min(3.) as usize;
    let f = t * 4. - i as f64;
    std::array::from_fn(|c| (stops[i][c] * (1. - f) + stops[i + 1][c] * f) as u8)
}
pub fn coverage_colour(fraction: f64) -> [u8; 3] {
    if fraction < 0. {
        return [6, 10, 14];
    }
    let t = fraction.sqrt();
    std::array::from_fn(|i| ([24., 28., 35.][i] * (1. - t) + [154., 182., 198.][i] * t) as u8)
}
pub fn sensitivity_colour(change: f64, strength: f64, cap: f64) -> [u8; 3] {
    if strength <= 0. {
        return [6, 10, 14];
    }
    let opacity = if cap > 0. {
        ((ASINH_STRETCH * strength / cap).asinh() / ASINH_STRETCH.asinh()).clamp(0., 1.)
    } else {
        0.
    };
    let lo = [32., 44., 64.];
    let hi = [192., 136., 157.];
    let bg = [6., 10., 14.];
    std::array::from_fn(|i| {
        ((lo[i] * (1. - change) + hi[i] * change) * opacity + bg[i] * (1. - opacity)) as u8
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn presentation_conserves_weight_and_keeps_unsupported_gaps_empty() {
        let input = vec![0., 100., 0., 0., 0., 0., 0., 20., 0.];
        let support = vec![true, true, true, false, false, false, true, true, true];
        let output = soften(&input, &support, 3, 3);
        assert!((output.iter().sum::<f64>() - 120.).abs() < 1e-12);
        for i in [3, 4, 5] {
            assert_eq!(output[i], 0.);
        }
        assert_eq!(input[1], 100.);
        assert!(output[0] > 0. && output[1] < 100.);
    }
    #[test]
    fn blank_density_and_outside_coverage_have_the_same_quiet_background() {
        assert_eq!(density_colour(0., 100.), [6, 10, 14]);
        assert_eq!(coverage_colour(-1.), [6, 10, 14]);
        assert_ne!(coverage_colour(0.), coverage_colour(1.));
        assert_eq!(density_colour(100., 100.), density_colour(10000., 100.));
    }
}
