//! Preserve observed light; add depth only for explicit literature-constrained profiles.
//! Missing morphology never triggers an arbitrary structural model.
use super::*;

pub(crate) type Proxy = ([[f32; 3]; 3], [f32; 3]);
struct Random(u64);
impl Random {
    fn unit(&mut self) -> f64 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        ((self.0 >> 11) as f64 + 0.5) / ((1u64 << 53) as f64)
    }
    fn normal(&mut self) -> f64 {
        (-2. * self.unit().ln()).sqrt() * (std::f64::consts::TAU * self.unit()).cos()
    }
}
fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    (0..3).map(|k| a[k] * b[k]).sum()
}

/// The same registered pixels determine the detailed samples and distant proxy.
/// Pixel-cell variance is included, so even a one-pixel feature has finite width.
pub(crate) fn build(
    c: &Candidate,
    r: &Receipt,
    rgba: &[u8],
    [width, height]: [usize; 2],
    count: usize,
) -> (Vec<Point>, Option<Proxy>) {
    let radius = angular_radius(c);
    if count == 0
        || width == 0
        || height == 0
        || width.checked_mul(height).and_then(|n| n.checked_mul(4)) != Some(rgba.len())
        || !radius.is_finite()
        || radius <= 0.
    {
        return (vec![], None);
    }
    let Some(corners) = observed_corners(
        c,
        r.fov_deg,
        &r.provider,
        r.qa["width"].as_u64().unwrap_or(width as u64) as f64,
        true,
    ) else {
        return (vec![], None);
    };
    let Some(line) = c.centre(true) else {
        return (vec![], None);
    };
    let origin: [f64; 3] = std::array::from_fn(|k| (corners[0][k] - line[k]) / radius);
    let du: [f64; 3] = std::array::from_fn(|k| (corners[1][k] - corners[0][k]) / radius);
    let dv: [f64; 3] = std::array::from_fn(|k| (corners[3][k] - corners[0][k]) / radius);
    let position =
        |u: f64, v: f64| -> [f64; 3] { std::array::from_fn(|k| origin[k] + du[k] * u + dv[k] * v) };
    let (a, d) = (c.ra.to_radians(), c.dec.to_radians());
    let east = [-a.sin(), a.cos(), 0.];
    let north = [-d.sin() * a.cos(), -d.sin() * a.sin(), d.cos()];
    let mut cumulative = Vec::with_capacity(width * height);
    let mut total = 0.;
    let mut first = [0.; 2];
    let mut second = [0.; 3]; // ee, en, nn
    let mut rgb = [0.; 3];
    for (i, px) in rgba.chunks_exact(4).enumerate() {
        let lum = (0.2126 * px[0] as f64 + 0.7152 * px[1] as f64 + 0.0722 * px[2] as f64) / 255.;
        // Contrast-weight the existing signal mask. Linear alpha and a sublinear
        // JPEG luminance exponent made low-S/N sky pixels dominate the halo.
        // This only changes sample density, never the source RGB or pixel position.
        let weight = (px[3] as f64 / 255.).powi(2) * lum.powi(2);
        total += weight;
        cumulative.push(total);
        if weight == 0. {
            continue;
        }
        let base = position(
            ((i % width) as f64 + 0.5) / width as f64,
            ((i / width) as f64 + 0.5) / height as f64,
        );
        let (e, n) = (dot(base, east), dot(base, north));
        first[0] += weight * e;
        first[1] += weight * n;
        second[0] += weight * e * e;
        second[1] += weight * e * n;
        second[2] += weight * n * n;
        for k in 0..3 {
            rgb[k] += weight * px[k] as f64 / 255.;
        }
    }
    if !total.is_finite() || total <= 0. {
        return (vec![], None);
    }
    let jitter = |x: [f64; 3], y: [f64; 3]| {
        dot(du, x) * dot(du, y) / (12. * (width as f64).powi(2))
            + dot(dv, x) * dot(dv, y) / (12. * (height as f64).powi(2))
    };
    let ee = (second[0] / total - (first[0] / total).powi(2) + jitter(east, east)).max(0.);
    let en = second[1] / total - first[0] * first[1] / total.powi(2) + jitter(east, north);
    let nn = (second[2] / total - (first[1] / total).powi(2) + jitter(north, north)).max(0.);
    let discriminant = ((ee - nn).powi(2) + 4. * en * en).sqrt();
    let major = ((ee + nn + discriminant) / 2.).max(0.).sqrt();
    let minor = ((ee + nn - discriminant) / 2.).max(0.).sqrt();
    let angle = 0.5 * (2. * en).atan2(ee - nn);
    // No unseen axis is reconstructed from brightness, ellipticity or morphology.
    let bound = (1.5 / (2. * major).max(1.5)).min(1.);
    let axes = [
        std::array::from_fn(|k| {
            (2. * major * bound * (east[k] * angle.cos() + north[k] * angle.sin())) as f32
        }),
        std::array::from_fn(|k| {
            (2. * minor * bound * (-east[k] * angle.sin() + north[k] * angle.cos())) as f32
        }),
        [0.; 3],
    ];
    let disc=starmaps_app::extragalactic_structure::disc(c.native_pgc.unwrap_or(c.pgc));
    let mut axes=axes;
    if let Some(model)=disc {
        for axis in &mut axes[..2] {
            let depth=model.mean_depth(axis.map(f64::from),c.ra,c.dec);
            for k in 0..3 {axis[k]+=(line[k]*depth)as f32;}
        }
        axes[2]=line.map(|v|(v*0.15)as f32);
    }
    let proxy = Some((axes, rgb.map(|v| (v / total) as f32)));
    let mut rng = Random(c.pgc.wrapping_mul(0x9e3779b97f4a7c15) | 1);
    let mut points = Vec::with_capacity(count.min(100_000));
    for _ in 0..count.min(100_000) {
        let pick = rng.unit() * total;
        let pixel = cumulative.partition_point(|v| *v <= pick);
        let pixel = pixel.min(cumulative.len() - 1);
        let u = ((pixel % width) as f64 + rng.unit()) / width as f64;
        let v = ((pixel / width) as f64 + rng.unit()) / height as f64;
        let base = position(u, v);
        let px = &rgba[pixel * 4..pixel * 4 + 4];
        let depth=disc.map_or(0.,|model|model.depth(base,line,c.ra,c.dec,rng.normal()));
        points.push(Point {
            offset: std::array::from_fn(|k|(base[k]+line[k]*depth)as f32),
            rgb: [px[0], px[1], px[2]],
            light: ((0.64 + 0.25 * rng.unit()) * 230.) as u8,
        });
    }
    (points, proxy)
}
