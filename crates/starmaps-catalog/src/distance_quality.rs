//! Explicit cuts on native measurements, without replacing a distance.
use serde::{Deserialize, Serialize};
use crate::archive::Point;

#[derive(Clone, Copy, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Filter {
    pub max_relative_half_interval: Option<f64>,
    pub min_parallax_snr: Option<f64>,
}
impl Filter {
    pub fn active(self) -> bool {
        self.max_relative_half_interval.is_some() || self.min_parallax_snr.is_some()
    }
    pub fn valid(self) -> bool {
        self.max_relative_half_interval.is_none_or(|v| v.is_finite() && v > 0.)
            && self.min_parallax_snr.is_none_or(|v| v.is_finite() && v > 0.)
    }
    pub fn matches(self, point: &Point) -> bool {
        self.matches_measurements(point.distance, point.lower, point.upper, point.parallax, point.parallax_error)
    }
    pub fn matches_measurements(self, d:f64, lo:f64, hi:f64, parallax:Option<f64>, error:Option<f64>) -> bool {
        if !self.valid() { return false; }
        if let Some(maximum) = self.max_relative_half_interval {
            if !(d.is_finite() && d>0. && lo.is_finite() && hi.is_finite()
                && lo>0. && lo<=d && d<=hi && (hi-lo)/(2.*d)<=maximum) { return false; }
        }
        if let Some(minimum) = self.min_parallax_snr {
            if !parallax.zip(error).is_some_and(|(p,e)| p.is_finite() && e.is_finite() && e>0. && p/e>=minimum) { return false; }
        }
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn interval_cut_uses_native_half_width_and_includes_exact_boundary() {
        let f=Filter{max_relative_half_interval:Some(0.2),..Filter::default()};
        assert!(f.matches_measurements(100.,80.,120.,None,None));
        assert!(!f.matches_measurements(100.,79.,120.,None,None));
        assert!(!f.matches_measurements(100.,101.,120.,None,None));
        assert!(!f.matches_measurements(100.,80.,f64::NAN,None,None));
    }
    #[test]
    fn parallax_cut_rejects_missing_negative_and_zero_error_without_imputation() {
        let f=Filter{min_parallax_snr:Some(10.),..Filter::default()};
        assert!(f.matches_measurements(100.,80.,120.,Some(1.),Some(0.1)));
        for (p,e) in [(None,Some(0.1)),(Some(-1.),Some(0.1)),(Some(1.),None),
                      (Some(1.),Some(0.)),(Some(f64::NAN),Some(0.1)),(Some(1.),Some(0.11))] {
            assert!(!f.matches_measurements(100.,80.,120.,p,e));
        }
        assert!(Filter::default().matches_measurements(100.,80.,120.,Some(-1.),None));
    }
    #[test]
    fn combined_cuts_require_both_and_validate_thresholds() {
        let f=Filter{min_parallax_snr:Some(10.),max_relative_half_interval:Some(0.2)};
        assert!(f.matches_measurements(100.,80.,120.,Some(1.),Some(0.1)));
        assert!(!f.matches_measurements(100.,50.,150.,Some(1.),Some(0.1)));
        assert!(!f.matches_measurements(100.,80.,120.,Some(1.),Some(0.2)));
        assert!(!Filter{min_parallax_snr:Some(0.),..f}.valid());
        assert!(!Filter{max_relative_half_interval:Some(f64::NAN),..f}.valid());
    }
}
