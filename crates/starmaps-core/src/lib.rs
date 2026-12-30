//! Scientific calculations independent of file formats and graphics.

/// Native ICRS direction. No epoch propagation is implied by this conversion.
pub fn icrs_direction(ra_deg: Option<f64>, dec_deg: Option<f64>) -> Option<[f64; 3]> {
    let (ra, dec) = (ra_deg?, dec_deg?);
    if !ra.is_finite()
        || !dec.is_finite()
        || !(0.0..360.0).contains(&ra)
        || !(-90.0..=90.0).contains(&dec)
    {
        return None;
    }
    let (ra, dec) = (ra.to_radians(), dec.to_radians());
    Some([dec.cos() * ra.cos(), dec.cos() * ra.sin(), dec.sin()])
}

/// Conservative processing policy, not a posterior distance or a quality proof.
pub fn inverse_parallax_pc(parallax_mas: Option<f64>, error_mas: Option<f64>) -> Option<f64> {
    let (p, error) = (parallax_mas?, error_mas?);
    if !p.is_finite() || !error.is_finite() || p <= 0.0 || error <= 0.0 || p / error < 10.0 {
        return None;
    }
    Some(1000.0 / p)
}

pub fn absolute_magnitude(apparent: Option<f64>, distance_pc: Option<f64>) -> Option<f64> {
    let (m, d) = (apparent?, distance_pc?);
    (m.is_finite() && d.is_finite() && d > 0.0).then(|| m - 5.0 * d.log10() + 5.0)
}

pub const STAR_COLOURS: [[u8; 3]; 7] = [
    [140, 176, 255],
    [170, 191, 255],
    [202, 215, 255],
    [248, 247, 255],
    [255, 233, 12],
    [255, 165, 12],
    [255, 100, 12],
];

/// Native spectral classification only; a photometric colour is not a class.
pub fn spectral_class(text: &str) -> Option<usize> {
    let text = text.trim_start().as_bytes();
    let first = *text.first()?;
    if text
        .get(1)
        .is_some_and(|c| !c.is_ascii_digit() && !b". :+/\t".contains(c))
    {
        return None;
    }
    b"OBAFGKM".iter().position(|v| *v == first)
}

/// Illustrative display bins, not calibrated RGB, extinction or temperature.
pub fn colour_bin(value: Option<f64>, bv: bool) -> Option<usize> {
    let value = value.filter(|v| v.is_finite() && (-1.0..=5.0).contains(v))?;
    let boundaries = if bv {
        [-0.3, -0.05, 0.2, 0.5, 0.75, 1.3]
    } else {
        [-0.2, 0.1, 0.6, 0.9, 1.3, 2.0]
    };
    Some(boundaries.iter().filter(|v| value >= **v).count())
}

pub fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    a.iter().zip(b).map(|(x, y)| x * y).sum()
}
fn combine(a: [f64; 3], b: [f64; 3], ca: f64, cb: f64) -> [f64; 3] {
    std::array::from_fn(|i| ca * a[i] + cb * b[i])
}

#[derive(Clone, Debug)]
pub struct Camera {
    pub rows: [[f64; 3]; 3],
}

/// ICRS -> Galactic rotation, checked against Astropy's ICRS basis transform.
pub const ICRS_TO_GALACTIC: [[f64; 3]; 3] = [
    [
        -0.054875657712591654,
        -0.8734370519556157,
        -0.48383507361671546,
    ],
    [
        0.49410943719272676,
        -0.44482972122329517,
        0.7469821839866674,
    ],
    [
        -0.8676661375596576,
        -0.19807633727300053,
        0.4559838136873017,
    ],
];
pub fn galactic_to_icrs(v: [f64; 3]) -> [f64; 3] {
    std::array::from_fn(|i| (0..3).map(|j| ICRS_TO_GALACTIC[j][i] * v[j]).sum())
}

/// Rendering reference, in Sun-centred Galactic pc; not a measured star.
pub const GALACTIC_CENTRE_DISTANCE_PC: f64 = 8200.;
pub fn galactic_centre_icrs() -> [f64; 3] {
    galactic_to_icrs([GALACTIC_CENTRE_DISTANCE_PC, 0., 0.])
}

impl Camera {
    pub fn galaxy_face_on() -> Self {
        Self {
            rows: [
                ICRS_TO_GALACTIC[0],
                ICRS_TO_GALACTIC[1].map(|v| -v),
                ICRS_TO_GALACTIC[2].map(|v| -v),
            ],
        }
    }
    pub fn galaxy_edge_on() -> Self {
        Self {
            rows: [
                ICRS_TO_GALACTIC[0],
                ICRS_TO_GALACTIC[2].map(|v| -v),
                ICRS_TO_GALACTIC[1],
            ],
        }
    }
    /// ICRS world -> right, down, forward; celestial north up and east left.
    pub fn north_up(ra: f64, dec: f64) -> Self {
        let (r, d) = (ra.to_radians(), dec.to_radians());
        Self {
            rows: [
                [r.sin(), -r.cos(), 0.0],
                [d.sin() * r.cos(), d.sin() * r.sin(), -d.cos()],
                [d.cos() * r.cos(), d.cos() * r.sin(), d.sin()],
            ],
        }
    }
    /// Turn the head around a fixed observer, using current camera axes.
    pub fn turn(&mut self, right: f64, up: f64) {
        let (s, c) = right.sin_cos();
        let old = self.rows;
        self.rows[0] = combine(old[0], old[2], c, -s);
        self.rows[2] = combine(old[0], old[2], s, c);
        let (s, c) = up.sin_cos();
        let old = self.rows;
        self.rows[1] = combine(old[1], old[2], c, s);
        self.rows[2] = combine(old[1], old[2], -s, c);
    }
    pub fn rotate(&self, v: [f64; 3]) -> [f64; 3] {
        self.rows.map(|row| dot(row, v))
    }
    pub fn sky(&self, direction: [f64; 3], size: [f64; 2], fov: f64) -> Option<[f64; 2]> {
        let [x, y, z] = self.rotate(direction);
        if !z.is_finite() || z <= 0.01 * dot(direction, direction).sqrt() {
            return None;
        }
        let focal = size[0].max(size[1]) / (2.0 * (fov.to_radians() / 2.0).tan());
        Some([size[0] / 2.0 + focal * x / z, size[1] / 2.0 + focal * y / z])
    }
    pub fn external(&self, point: [f64; 3], size: [f64; 2], radius: f64) -> Option<[f64; 2]> {
        self.external_about(point, [0.; 3], size, radius)
    }
    /// Orbit a fixed world pivot without altering any catalogue coordinates.
    pub fn external_about(
        &self,
        point: [f64; 3],
        pivot: [f64; 3],
        size: [f64; 2],
        radius: f64,
    ) -> Option<[f64; 2]> {
        let [x, y, z] = self.rotate(std::array::from_fn(|i| point[i] - pivot[i]));
        let scale = size[0].min(size[1]) * 0.44 / radius;
        let depth = 3.0 * radius + z;
        if !depth.is_finite() || depth <= 0.01 * radius {
            return None;
        }
        let factor = 3.0 * radius / depth;
        Some([
            size[0] / 2.0 + x * scale * factor,
            size[1] / 2.0 + y * scale * factor,
        ])
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn galaxy_orbit_keeps_core_fixed_and_sun_at_reference_radius() {
        let pivot = galactic_centre_icrs();
        let mut c = Camera::galaxy_face_on();
        let size = [1000., 700.];
        for _ in 0..360 {
            c.turn(0.017, 0.011);
            assert_eq!(
                c.external_about(pivot, pivot, size, 30000.),
                Some([500., 350.])
            );
            let sun = c.rotate(pivot.map(|v| -v));
            assert!((dot(sun, sun).sqrt() - 8200.).abs() < 1e-8);
        }
        let sun = Camera::galaxy_face_on()
            .external_about([0.; 3], pivot, size, 30000.)
            .unwrap();
        assert!((sun[0] - (500. - 8200. * 700. * 0.44 / 30000.)).abs() < 1e-9);
        assert!((sun[1] - 350.).abs() < 1e-9);
        assert!(
            Camera::galaxy_edge_on()
                .external_about(pivot, pivot, size, 100.)
                .is_some()
        );
    }

    #[test]
    fn galactic_preview_axes_and_camera_preserve_physical_scale() {
        let c = Camera::galaxy_face_on();
        let p = galactic_to_icrs([12000., 0., 0.]);
        let v = c.rotate(p);
        assert!((v[0] - 12000.).abs() < 1e-8 && v[1].abs() < 1e-8 && v[2].abs() < 1e-8);
        let xy = c.external(p, [1000., 700.], 30000.).unwrap();
        assert!((xy[0] - (500. + 12000. * 700. * 0.44 / 30000.)).abs() < 1e-10);
        let north = galactic_to_icrs([0., 0., 1000.]);
        assert!((c.rotate(north)[2] + 1000.).abs() < 1e-9);
        assert!((Camera::galaxy_edge_on().rotate(north)[1] + 1000.).abs() < 1e-9);
    }

    #[test]
    fn directions_have_known_axes_and_nulls_stay_null() {
        assert_eq!(icrs_direction(Some(0.0), Some(0.0)), Some([1.0, 0.0, 0.0]));
        assert!(icrs_direction(Some(90.0), Some(0.0)).unwrap()[1] > 0.999999999);
        assert!(icrs_direction(Some(0.0), Some(90.0)).unwrap()[2] > 0.999999999);
        assert_eq!(icrs_direction(None, Some(0.0)), None);
        assert_eq!(icrs_direction(Some(360.0), Some(0.0)), None);
    }

    #[test]
    fn distance_units_sign_and_snr_are_explicit() {
        assert_eq!(inverse_parallax_pc(Some(100.0), Some(1.0)), Some(10.0));
        assert_eq!(inverse_parallax_pc(Some(10.0), Some(1.0)), Some(100.0));
        for p in [-1.0, 0.0, 9.99] {
            assert_eq!(inverse_parallax_pc(Some(p), Some(1.0)), None);
        }
        assert_eq!(inverse_parallax_pc(Some(100.0), None), None);
        assert_eq!(absolute_magnitude(Some(5.0), Some(100.0)), Some(0.0));
        assert_eq!(absolute_magnitude(Some(5.0), Some(10.0)), Some(5.0));
    }

    #[test]
    fn camera_turns_without_changing_unit_lengths_or_observer() {
        let mut camera = Camera::north_up(84.0, -2.0);
        let center = icrs_direction(Some(84.0), Some(-2.0)).unwrap();
        let xy = camera.sky(center, [1000.0, 700.0], 60.0).unwrap();
        assert!((xy[0] - 500.0).abs() < 1e-10 && (xy[1] - 350.0).abs() < 1e-10);
        camera.turn(15_f64.to_radians(), 0.0);
        assert!(camera.sky(center, [1000.0, 700.0], 60.0).unwrap()[0] < 500.0);
        for i in 0..3 {
            for j in 0..3 {
                assert!(
                    (dot(camera.rows[i], camera.rows[j]) - if i == j { 1.0 } else { 0.0 }).abs()
                        < 1e-12
                );
            }
        }
        assert!(
            camera
                .sky(center.map(|v| -v), [1000.0, 700.0], 60.0)
                .is_none()
        );
    }

    #[test]
    fn native_colour_and_classification_stay_separate() {
        assert_eq!(spectral_class("M2Ib"), Some(6));
        assert_eq!(spectral_class("B8Ia"), Some(1));
        assert_eq!(spectral_class("sdB"), None);
        assert_eq!(colour_bin(Some(2.4), false), Some(6));
        assert_eq!(colour_bin(Some(-0.2), false), Some(1));
        assert_eq!(colour_bin(None, false), None);
    }
}
