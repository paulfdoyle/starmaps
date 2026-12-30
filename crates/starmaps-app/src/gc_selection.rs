//! Explicit Galactic-centre selection, independent of camera scale and sampling.
use serde::Serialize;
use starmaps_core::{ICRS_TO_GALACTIC, dot};

#[derive(Clone, Copy, Debug, PartialEq, Serialize)]
pub struct Volume {
    pub radius_pc: Option<f64>,
    pub half_height_pc: Option<f64>,
}

/// Counts of selected retained records, before the draw budget. Occupancy is
/// evidence of sampled positions, never a claim of survey completeness.
#[derive(Clone, Debug, Default, Serialize)]
pub struct Coverage {
    pub selected_rows: usize,
    pub sectors: [usize; 12],
    pub radial_rows: [usize; 7],
}
pub const RADIAL_EDGES_KPC: [f64; 8] = [0., 2., 5., 10., 20., 30., 50., f64::INFINITY];
impl Coverage {
    pub fn from_positions(positions: impl Iterator<Item = [f64; 3]>) -> Self {
        let mut result = Self::default();
        for p in positions {
            if p.iter().any(|v| !v.is_finite()) {
                continue;
            }
            let v = Volume::galactic(p);
            let radius = dot(v, v).sqrt() / 1000.;
            let band = RADIAL_EDGES_KPC[1..]
                .iter()
                .position(|end| radius < *end)
                .unwrap_or(6);
            result.selected_rows += 1;
            result.sectors[Volume::sector(p)] += 1;
            result.radial_rows[band] += 1;
        }
        result
    }
    pub fn occupied_sectors(&self) -> usize {
        self.sectors.iter().filter(|n| **n > 0).count()
    }
}
impl Default for Volume {
    fn default() -> Self {
        Self {
            radius_pc: Some(30000.),
            half_height_pc: None,
        }
    }
}
impl Volume {
    pub fn valid(self) -> bool {
        [self.radius_pc, self.half_height_pc]
            .into_iter()
            .all(|v| v.is_none_or(|x| x.is_finite() && x > 0.))
    }
    pub fn active(self) -> bool {
        self.radius_pc.is_some() || self.half_height_pc.is_some()
    }
    pub fn galactic(position: [f64; 3]) -> [f64; 3] {
        let mut v = ICRS_TO_GALACTIC.map(|axis| dot(axis, position));
        v[0] -= 8200.;
        v
    }
    pub fn contains(self, position: Option<[f64; 3]>) -> bool {
        let Some(p) = position else {
            return false;
        };
        if !self.valid() || p.iter().any(|v| !v.is_finite()) {
            return false;
        }
        let v = Self::galactic(p);
        self.radius_pc.is_none_or(|r| dot(v, v) <= r * r)
            && self.half_height_pc.is_none_or(|h| v[2].abs() <= h)
    }
    pub fn sector(position: [f64; 3]) -> usize {
        let v = Self::galactic(position);
        ((v[1].atan2(v[0]).rem_euclid(std::f64::consts::TAU) / std::f64::consts::TAU * 12.).floor()
            as usize)
            .min(11)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use starmaps_core::galactic_to_icrs;
    #[test]
    fn volume_is_centred_on_gc_and_not_the_sun() {
        let v = Volume {
            radius_pc: Some(1000.),
            half_height_pc: None,
        };
        assert!(v.contains(Some(galactic_to_icrs([8200., 0., 0.]))));
        assert!(v.contains(Some(galactic_to_icrs([8700., 0., 0.]))));
        assert!(!v.contains(Some([0.; 3])));
        assert!(!v.contains(Some(galactic_to_icrs([10200., 0., 0.]))));
    }
    #[test]
    fn height_is_an_explicit_optional_selection() {
        let p = Some(galactic_to_icrs([8200., 0., 2000.]));
        assert!(Volume::default().contains(p));
        assert!(
            !Volume {
                radius_pc: Some(30000.),
                half_height_pc: Some(1000.)
            }
            .contains(p)
        );
    }
    #[test]
    fn unknown_positions_and_invalid_bounds_are_never_selected() {
        assert!(!Volume::default().contains(None));
        assert!(
            !Volume {
                radius_pc: Some(f64::NAN),
                half_height_pc: None
            }
            .valid()
        );
        assert!(!Volume::default().contains(Some([f64::INFINITY, 0., 0.])));
    }
    #[test]
    fn removing_radius_cut_keeps_distant_model_positions() {
        let v = Volume::default();
        let p = Some(galactic_to_icrs([80000., 0., 0.]));
        assert!(!v.contains(p));
        let a = Volume {
            radius_pc: None,
            half_height_pc: None,
        };
        assert!(a.contains(p));
    }
    #[test]
    fn sector_angles_use_the_gc_origin() {
        assert_eq!(Volume::sector(galactic_to_icrs([18200., 100., 0.])), 0);
        assert_eq!(Volume::sector(galactic_to_icrs([8100., 10000., 0.])), 3);
        assert_eq!(Volume::sector(galactic_to_icrs([-1800., -100., 0.])), 6);
    }
    #[test]
    fn coverage_counts_selected_records_once() {
        let c = Coverage::from_positions(
            [[9200., 100., 0.], [18200., 100., 0.], [-1800., -100., 0.]]
                .into_iter()
                .map(galactic_to_icrs),
        );
        assert_eq!(c.selected_rows, 3);
        assert_eq!(c.occupied_sectors(), 2);
        assert_eq!(c.radial_rows.iter().sum::<usize>(), 3);
        assert_eq!(c.sectors.iter().sum::<usize>(), 3);
        assert_eq!(c.radial_rows[0], 1);
        assert_eq!(c.radial_rows[3], 2);
    }
}
