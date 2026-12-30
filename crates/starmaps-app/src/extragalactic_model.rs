//! Deterministic illustrative light distributions, not observed stars or dynamics.
use crate::extragalactic::Galaxy;

#[derive(Clone, Debug, PartialEq)]
pub struct Particle {
    /// Unit-radius offset in the fixed equatorial frame, never camera-facing.
    pub offset: [f64; 3],
    pub rgb: [u8; 3],
    pub light: f32,
    pub component: u8, // 0 disc, 1 bulge/spheroid, 2 irregular volume, 3 observed image light
}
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
pub fn axes(g: &Galaxy) -> [[f64; 3]; 3] {
    let (a, d) = (g.ra_deg.to_radians(), g.dec_deg.to_radians());
    let north = [-d.sin() * a.cos(), -d.sin() * a.sin(), d.cos()];
    let east = [-a.sin(), a.cos(), 0.];
    let line = g.direction();
    let pa = g
        .details
        .orientation
        .position_angle_deg
        .unwrap_or(0.)
        .to_radians();
    let inc = g
        .details
        .orientation
        .inclination_deg
        .unwrap_or(45.)
        .to_radians();
    let major = std::array::from_fn(|k| north[k] * pa.cos() + east[k] * pa.sin());
    let minor = std::array::from_fn(|k| {
        (east[k] * pa.cos() - north[k] * pa.sin()) * inc.cos() + line[k] * inc.sin()
    });
    let normal = [
        major[1] * minor[2] - major[2] * minor[1],
        major[2] * minor[0] - major[0] * minor[2],
        major[0] * minor[1] - major[1] * minor[0],
    ];
    [major, minor, normal]
}
pub fn build(g: &Galaxy, count: usize) -> Vec<Particle> {
    let mut rng = Random(g.pgc.wrapping_mul(0x9e3779b97f4a7c15) | 1);
    let basis = axes(g);
    let class = &g.details.classification;
    let t = class.hecate_t.unwrap_or(4.).clamp(0., 10.);
    let bar = match class.bar.as_str() {
        "Strong bar" => 0.24,
        "Intermediate bar" => 0.14,
        _ => 0.,
    };
    let spiral = g.morphology == "Spiral";
    let irregular = g.morphology == "Irregular";
    let elliptical = g.morphology == "Elliptical";
    let lenticular = g.morphology == "Lenticular";
    let unknown = g.morphology == "Unknown";
    let bulge = if elliptical {
        1.
    } else if lenticular {
        0.5
    } else if irregular {
        0.04
    } else {
        (0.34 - t * 0.025).clamp(0.08, 0.34)
    };
    let pitch = (12. + t * 2.2).to_radians();
    let mut output = Vec::with_capacity(count.min(120_000));
    for _ in 0..count.min(120_000) {
        let component = rng.unit();
        let (position, rgb, light) = if unknown {
            (
                [rng.normal() * 0.3, rng.normal() * 0.3, rng.normal() * 0.3],
                [190, 195, 205],
                0.5,
            )
        } else if component < bulge {
            let r = if elliptical { 0.35 } else { 0.12 };
            (
                [
                    rng.normal() * r,
                    rng.normal() * r * 0.82,
                    rng.normal() * r * 0.65,
                ],
                [255, 218, 162],
                0.65,
            )
        } else if component < bulge + bar {
            (
                [
                    rng.normal() * 0.25,
                    rng.normal() * 0.035,
                    rng.normal() * 0.025,
                ],
                [255, 207, 148],
                0.7,
            )
        } else if irregular {
            let clump = (rng.unit() * 5.).floor();
            let angle = clump * 2.39996323;
            let radius = 0.15 + clump * 0.12;
            let hot = rng.unit() < 0.12;
            (
                [
                    angle.cos() * radius + rng.normal() * 0.17,
                    angle.sin() * radius * 0.7 + rng.normal() * 0.17,
                    rng.normal() * 0.12,
                ],
                if hot {
                    [248, 139, 166]
                } else {
                    [153, 201, 255]
                },
                0.48,
            )
        } else {
            let r = (-(rng.unit() * rng.unit()).ln() * 0.22).min(1.);
            let angle = if spiral && rng.unit() < 0.73 {
                (r + 0.06).ln() / pitch.tan()
                    + (rng.unit() * 2.).floor() * std::f64::consts::PI
                    + rng.normal() * 0.15
            } else {
                rng.unit() * std::f64::consts::TAU
            };
            let rgb = if lenticular {
                [232, 205, 163]
            } else if rng.unit() < 0.08 {
                [232, 151, 186]
            } else {
                [160, 201, 255]
            };
            (
                [r * angle.cos(), r * angle.sin(), rng.normal() * 0.028],
                rgb,
                0.48,
            )
        };
        let offset = std::array::from_fn(|k| (0..3).map(|j| basis[j][k] * position[j]).sum());
        output.push(Particle {
            offset,
            rgb,
            light: light * (0.6 + rng.unit() as f32 * 0.8),
            component: if elliptical || component < bulge {
                1
            } else if irregular {
                2
            } else {
                0
            },
        });
    }
    output
}

/// Photographic light with preserved observed projection. Unknown structure stays
/// unresolved; only explicitly registered literature profiles add modelled depth.
/// The separate `build` path remains explicitly illustrative (e.g. Milky Way).
pub fn from_image(
    g: &Galaxy,
    grid: &crate::extragalactic_mesh::Grid,
    rgba: &[u8],
    size: [usize; 2],
    count: usize,
) -> Vec<Particle> {
    let [width, height] = size;
    if width == 0 || height == 0 || rgba.len() != width * height * 4
        || grid.segments == 0 || grid.positions.len() != (grid.segments + 1).pow(2) {
        return vec![];
    }
    let mut cumulative = Vec::with_capacity(width * height);
    let mut total = 0.;
    for px in rgba.chunks_exact(4) {
        let lum = (0.2126 * px[0] as f64 + 0.7152 * px[1] as f64 + 0.0722 * px[2] as f64) / 255.;
        total += (px[3] as f64 / 255.).powi(2) * lum.powi(2);
        cumulative.push(total);
    }
    if !total.is_finite() || total <= 0. { return vec![]; }
    let mut rng = Random(g.pgc.wrapping_mul(0x9e3779b97f4a7c15) | 1);
    let line = g.direction();
    let mut points = Vec::with_capacity(count.min(120_000));
    for _ in 0..count.min(120_000) {
        let pick = rng.unit() * total;
        let pixel = cumulative.partition_point(|v| *v <= pick);
        let pixel = pixel.min(cumulative.len() - 1);
        let u = ((pixel % width) as f64 + rng.unit()) / width as f64;
        let v = ((pixel / width) as f64 + rng.unit()) / height as f64;
        let base = interpolate(grid, u, v);
        let los = dot(base, line);
        let projected=std::array::from_fn(|k|base[k]-los*line[k]);
        let depth=crate::extragalactic_structure::disc(g.pgc)
            .map_or(0.,|model|model.depth(projected,line,g.ra_deg,g.dec_deg,rng.normal()));
        let px = &rgba[pixel * 4..pixel * 4 + 4];
        points.push(Particle {
            offset: std::array::from_fn(|k| projected[k]+depth*line[k]),
            rgb: [px[0], px[1], px[2]],
            light: 0.64 + 0.25 * rng.unit() as f32,
            component: 3, // observed image light, not identified stars/components
        });
    }
    points
}

fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    (0..3).map(|k| a[k] * b[k]).sum()
}
fn interpolate(grid: &crate::extragalactic_mesh::Grid, u: f64, v: f64) -> [f64; 3] {
    let x = u * grid.segments as f64;
    let y = v * grid.segments as f64;
    let ix = (x.floor() as usize).min(grid.segments - 1);
    let iy = (y.floor() as usize).min(grid.segments - 1);
    let (fx, fy) = (x - ix as f64, y - iy as f64);
    let side = grid.segments + 1;
    let a = iy * side + ix;
    std::array::from_fn(|k| {
        grid.positions[a][k] * (1. - fx) * (1. - fy)
            + grid.positions[a + 1][k] * fx * (1. - fy)
            + grid.positions[a + side][k] * (1. - fx) * fy
            + grid.positions[a + side + 1][k] * fx * fy
    })
}
/// Begin at the actual photographic viewing direction; orbit remains available.
pub fn inspection_camera(g: &Galaxy) -> starmaps_core::Camera {
    starmaps_core::Camera::north_up(g.ra_deg, g.dec_deg)
}

/// Bounded screen-space visibility boost, not a change to catalogue dimensions.
pub const OVERVIEW_BASE_POINTS: usize = 1_536;
pub const OVERVIEW_POINT_BUDGET: usize = 240_000;
pub const OVERVIEW_DETAIL_LIMIT: usize = 4;
pub fn overview_diameter(physical_pixels: f64, neighbour_pixels: f64) -> f64 {
    physical_pixels.max((neighbour_pixels * 0.6).clamp(3., 9.))
}
/// A small, continuous recognition allowance for the catalogue overview.
/// Readable photographic portraits add at most 104 logical pixels; large/close galaxies converge
/// to physical size. This never changes centres, distances or catalogue radii.
/// Unlike a minimum glyph size, subpixel galaxies remain subpixel at distance.
pub const RECOGNITION_EXTRA:f64=7.;
pub const RECOGNITION_SCALE_PIXELS:f64=40.;
pub fn recognition_boost(physical_pixels: f64, enabled: bool) -> f64 {
    if !enabled || !physical_pixels.is_finite() || physical_pixels <= 0. { return 1.; }
    1. + RECOGNITION_EXTRA * (-physical_pixels / RECOGNITION_SCALE_PIXELS).exp()
}
pub fn overview_points(diameter_pixels: f64) -> usize {
    if diameter_pixels < 14. {
        96
    } else if diameter_pixels < 32. {
        384
    } else if diameter_pixels < 64. {
        1_536
    } else if diameter_pixels < 128. {
        6_144
    } else if diameter_pixels < 256. {
        24_576
    } else {
        100_000
    }
}
/// Cursor-centred dolly: the anchor's projected coordinates remain unchanged.
pub fn zoom_target(target: [f64; 3], anchor: [f64; 3], ratio: f64) -> [f64; 3] {
    std::array::from_fn(|k| anchor[k] + (target[k] - anchor[k]) * ratio)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn recognition_is_bounded_and_grows_continuously_with_approach() {
        let mut previous = 0.;
        for i in 1..=10_000 {
            let physical = i as f64 / 100.;
            let boost = recognition_boost(physical, true);
            let displayed = physical * boost;
            assert!((1. ..=8.).contains(&boost));
            assert!(displayed >= previous && displayed >= physical);
            assert!(displayed - physical < 104.);
            assert_eq!(recognition_boost(physical, false), 1.);
            previous = displayed;
        }
        // A 40 kpc galaxy in a 3 Mpc / 1200 px Local Group view is
        // recognisable, without occupying its neighbours' intervening space.
        let andromeda = 0.04 / 3. * 1200.;
        let displayed = andromeda * recognition_boost(andromeda, true);
        assert!((90. ..94.).contains(&displayed));
        assert!(recognition_boost(600., true) < 1.00001);
        assert!(0.01 * recognition_boost(0.01, true) < 0.08);
    }
    #[test]
    fn models_preserve_centres_and_use_fixed_orthonormal_catalogue_axes() {
        let root = crate::repository().join("datasets/galaxy_atlas");
        if !root.join("galaxies.json").exists() {
            return;
        }
        let payload: serde_json::Value =
            serde_json::from_slice(&std::fs::read(root.join("galaxies.json")).unwrap()).unwrap();
        let rows: Vec<Galaxy> = serde_json::from_value(payload["galaxies"].clone()).unwrap();
        for pgc in [2557, 3085, 17223] {
            let g = rows
                .iter()
                .find(|g| g.pgc == pgc)
                .expect("Required Local Group galaxy");
            let before = g.position();
            let basis = axes(g);
            for i in 0..3 {
                for j in 0..3 {
                    let dot: f64 = (0..3).map(|k| basis[i][k] * basis[j][k]).sum();
                    assert!((dot - if i == j { 1. } else { 0. }).abs() < 1e-10);
                }
            }
            let model = build(g, 512);
            assert_eq!(model, build(g, 512));
            assert!(model.iter().all(|p| p.offset.iter().all(|v| v.is_finite())));
            assert!(model.iter().any(|p| {
                basis[2]
                    .iter()
                    .zip(p.offset)
                    .map(|(a, b)| a * b)
                    .sum::<f64>()
                    .abs()
                    > 0.01
            }));
            assert_eq!(g.position(), before);
        }
    }
    #[test]
    fn image_samples_preserve_projection_without_invented_depth_or_morphology() {
        let root = crate::repository().join("datasets/galaxy_atlas");
        let payload: serde_json::Value =
            serde_json::from_slice(&std::fs::read(root.join("galaxies.json")).unwrap()).unwrap();
        let rows: Vec<Galaxy> = serde_json::from_value(payload["galaxies"].clone()).unwrap();
        let mut g = rows.into_iter().find(|g| g.pgc == 2557).unwrap();
        g.pgc=999_999_999; // no independent structural profile for this fixture
        let (a, d) = (g.ra_deg.to_radians(), g.dec_deg.to_radians());
        let east = [-a.sin(), a.cos(), 0.];
        let north = [-d.sin() * a.cos(), -d.sin() * a.sin(), d.cos()];
        let segments = 8;
        let positions = (0..=segments)
            .flat_map(|y| {
                (0..=segments).map(move |x| {
                    let (e, n) = (
                        (x as f64 / segments as f64 - 0.5) * 1.6,
                        (y as f64 / segments as f64 - 0.5) * 1.6,
                    );
                    std::array::from_fn(|k| e * east[k] + n * north[k])
                })
            })
            .collect();
        let grid = crate::extragalactic_mesh::Grid {
            segments,
            positions,
            thickness: vec![0.; 81],
        };
        let colours = [[31, 67, 103], [217, 181, 137], [89, 147, 193]];
        let rgba: Vec<u8> = (0..64)
            .flat_map(|i| {
                let c = colours[i % 3];
                [c[0], c[1], c[2], 255]
            })
            .collect();
        let original = g.position();
        let points = from_image(&g, &grid, &rgba, [8, 8], 100_000);
        assert_eq!(points.len(), 100_000);
        assert_eq!(points, from_image(&g, &grid, &rgba, [8, 8], 100_000));
        assert!(points
            .iter()
            .all(|p| colours.contains(&p.rgb) && p.offset.iter().all(|v| v.is_finite())));
        assert!(points.iter().all(|p| dot(p.offset, g.direction()).abs() < 1e-10));
        assert_eq!(g.position(), original);
        let baseline = from_image(&g, &grid, &rgba, [8, 8], 4_000);
        for morphology in ["Elliptical", "Irregular", "Spiral"] {
            g.morphology = morphology.into();
            g.details.orientation.inclination_deg = Some(89.);
            assert_eq!(baseline, from_image(&g, &grid, &rgba, [8, 8], 4_000));
        }
        assert!(from_image(&g, &grid, &[], [0, 0], 100).is_empty());
        let camera = inspection_camera(&g);
        for i in 0..3 {
            for j in 0..3 {
                assert!(
                    (dot(camera.rows[i], camera.rows[j]) - if i == j { 1. } else { 0. }).abs()
                        < 1e-10
                );
            }
        }
    }
    #[test]
    fn overview_lod_is_compact_monotone_and_cursor_zoom_is_reversible() {
        assert_eq!(overview_diameter(0.01, 100.), 9.);
        assert_eq!(overview_diameter(0.01, 2.), 3.);
        let mut previous = 0;
        for diameter in [
            1., 9., 14., 31., 32., 63., 64., 127., 128., 255., 256., 1000.,
        ] {
            let count = overview_points(diameter);
            assert!(count >= previous && count <= 100_000);
            previous = count;
            assert!(overview_diameter(diameter, 100.) >= diameter);
        }
        let camera = starmaps_core::Camera::north_up(170., 35.);
        let (target, anchor, scale) = ([1., 2., 3.], [4., 5., 6.], 8.);
        let ratio = 0.4;
        let moved = zoom_target(target, anchor, ratio);
        let before =
            crate::extragalactic::project(&camera, anchor, target, [900., 700.], scale).unwrap();
        let after =
            crate::extragalactic::project(&camera, anchor, moved, [900., 700.], scale * ratio)
                .unwrap();
        assert!(before.iter().zip(after).all(|(a, b)| (a - b).abs() < 1e-10));
        assert!(zoom_target(moved, anchor, 1. / ratio)
            .iter()
            .zip(target)
            .all(|(a, b)| (a - b).abs() < 1e-12));
    }
}
