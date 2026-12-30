//! Illustrative terramechanics, separate from the measured terrain/contact solver.
//! Presets are assumptions, not a measured soil classification of the landing site.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum Soil {
    Firm,
    #[default]
    Mixed,
    Sand,
}
impl Soil {
    pub fn label(self) -> &'static str {
        match self {
            Self::Firm => "Firm ground",
            Self::Mixed => "Mixed regolith",
            Self::Sand => "Loose sand",
        }
    }
    pub fn softness(self) -> f64 {
        match self {
            Self::Firm => 0.12,
            Self::Mixed => 0.55,
            Self::Sand => 1.,
        }
    }
    fn parameters(self) -> (f64, f64, f64) {
        // Effective shear/normal force limit, rolling resistance, flat-ground slip.
        match self {
            Self::Firm => (0.8, 0.015, 0.01),
            Self::Mixed => (0.55, 0.045, 0.055),
            Self::Sand => (0.36, 0.075, 0.16),
        }
    }
}
#[derive(Clone, Copy, Debug, Default)]
pub struct Traction {
    pub slip: f64,
    pub slope_rad: f64,
    /// EN downhill displacement per metre of commanded wheel travel.
    pub drift: [f64; 2],
}
pub fn traction(soil: Soil, gradient: [f64; 2], heading: f64, throttle: f64) -> Traction {
    let [e, n] = gradient;
    let grade = e.hypot(n);
    let (grip, resistance, base) = soil.parameters();
    if throttle.abs() < 1e-10 {
        return Traction {
            slope_rad: grade.atan(),
            ..Default::default()
        };
    }
    let along = (e * heading.sin() + n * heading.cos()) * throttle.signum();
    let cross = (e * heading.cos() - n * heading.sin()).abs();
    let demand = along.max(0.) + resistance + cross * 0.25;
    let slip = base + (1. - base) * (demand / grip).powi(3).clamp(0., 1.);
    // A friction-cone approximation: beyond the holding limit the rover drifts
    // downhill, including across its commanded route. Brakes hold when paused.
    let slide = ((grade - grip) * 1.5).clamp(0., 0.7);
    Traction {
        slip,
        slope_rad: grade.atan(),
        drift: if grade > 1e-9 {
            [-e / grade * slide, -n / grade * slide]
        } else {
            [0.; 2]
        },
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn sand_spins_on_climbs_and_reverse_releases_the_rover() {
        let slope = [0., 23_f64.to_radians().tan()];
        let firm = traction(Soil::Firm, slope, 0., 1.);
        let sand = traction(Soil::Sand, slope, 0., 1.);
        assert!(firm.slip < 0.3);
        assert!(sand.slip > 0.95 && sand.drift[1] < 0.);
        assert!(traction(Soil::Sand, slope, 0., -1.).slip < 0.2);
        assert_eq!(traction(Soil::Sand, slope, 0., 0.).drift, [0.; 2]);
    }
    #[test]
    fn traction_is_directional_and_independent_of_time_acceleration() {
        for soil in [Soil::Firm, Soil::Mixed, Soil::Sand] {
            let a = traction(soil, [0.2, 0.], std::f64::consts::FRAC_PI_2, 1.);
            let b = traction(soil, [0., 0.2], 0., 1.);
            assert!((a.slip - b.slip).abs() < 1e-12);
            assert!(traction(soil, [0.; 2], 0., 1.).slip < a.slip);
        }
    }
}
