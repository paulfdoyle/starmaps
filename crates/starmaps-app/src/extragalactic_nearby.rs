//! Bounded real Gaia core for the Sun drill-down; no synthetic stellar positions.
use crate::extragalactic_model::Particle;
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use std::path::Path;
pub const RADIUS_PC: f64 = 50.;
pub const VIEW_SCALE_MPC: f64 = 0.00006;
pub const STAR_SCALE_MPC: f64 = 0.0000008;
/// IAU nominal solar radius (695,700 km), converted to Mpc.
pub const SOLAR_RADIUS_MPC: f64 = 6.957e8 / 3.0856775814913673e22;
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Estimate {
    pub value: f64,
    pub error_plus: Option<f64>,
    pub error_minus: Option<f64>,
    pub reference: String,
    pub reference_url: Option<String>,
    pub source_column: String,
    pub source_planet: String,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct StellarParameters {
    pub radius_solar: Option<Estimate>,
    pub temperature_k: Option<Estimate>,
    pub spectral_types: Vec<String>,
    pub source: String,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct NearbyStar {
    pub source_id: String,
    pub position_pc: [f64; 3],
    pub distance_pc: f64,
    pub g_mag: Option<f64>,
    pub rgb: [u8; 3],
    #[serde(default)]
    pub colour_source: String,
    pub stellar_parameters: Option<StellarParameters>,
    #[serde(default)]
    pub names: Vec<String>,
    #[serde(default)]
    pub planets: Vec<String>,
    #[serde(default)]
    pub planetary_system: Vec<crate::extragalactic_planets::Planet>,
    pub name_source: Option<String>,
    pub ra_deg: Option<f64>,
    pub dec_deg: Option<f64>,
    pub bp_mag: Option<f64>,
    pub rp_mag: Option<f64>,
    pub parallax_mas: Option<f64>,
    pub parallax_error_mas: Option<f64>,
    pub formal_sigma_pc: Option<f64>,
    pub review_sigma_pc: Option<f64>,
}
impl NearbyStar {
    pub fn radius_mpc(&self) -> Option<f64> {
        self.stellar_parameters
            .as_ref()?
            .radius_solar
            .as_ref()
            .map(|r| r.value * SOLAR_RADIUS_MPC)
    }
    pub fn photosphere_scale(&self) -> f64 {
        self.radius_mpc().map(|r| r * 3.2).unwrap_or(STAR_SCALE_MPC)
    }
    pub fn system_radius_mpc(&self) -> Option<f64> {
        self.planetary_system
            .iter()
            .filter_map(|p| {
                p.semi_major_au.as_ref().map(|a| {
                    a.value * (1. + p.eccentricity()) * crate::extragalactic_planets::AU_MPC
                })
            })
            .reduce(f64::max)
    }
    pub fn inspection_scale(&self) -> f64 {
        self.system_radius_mpc()
            .map(|r| r.max(self.radius_mpc().unwrap_or(0.) * 4.) * 1.35)
            .unwrap_or(self.photosphere_scale())
    }
    pub fn label(&self) -> String {
        self.names
            .first()
            .cloned()
            .unwrap_or_else(|| format!("Gaia {}", self.source_id))
    }
    pub fn position_mpc(&self) -> [f64; 3] {
        self.position_pc.map(|p| p / 1e6)
    }
}
#[derive(Debug, Serialize, Deserialize)]
pub struct Nearby {
    pub format: String,
    pub frame: String,
    pub epoch: String,
    pub radius_pc: f64,
    pub provenance: serde_json::Value,
    pub stars: Vec<NearbyStar>,
}
impl Nearby {
    pub fn particles(&self) -> Vec<Particle> {
        self.stars
            .iter()
            .map(|s| Particle {
                offset: s.position_pc.map(|p| p / RADIUS_PC),
                rgb: s.rgb,
                light: 0.65,
                component: 3,
            })
            .collect()
    }
    pub fn load(root: &Path) -> Result<Self> {
        let bytes = std::fs::read(root.join("nearby-gaia.json"))
            .context("Build the nearby Gaia snapshot with export-nearby-gaia")?;
        let manifest: serde_json::Value =
            serde_json::from_slice(&std::fs::read(root.join("nearby-gaia-manifest.json"))?)?;
        ensure!(
            bytes.len() < 20_000_000 && manifest["sha256"] == crate::extragalactic::hash(&bytes),
            "Nearby Gaia snapshot checksum mismatch"
        );
        let data: Self = serde_json::from_slice(&bytes)?;
        ensure!(
            data.format == "starmaps.nearby-gaia.v1"
                && data.frame == "ICRS"
                && data.radius_pc == RADIUS_PC
                && !data.stars.is_empty()
                && data.stars.len() <= 50000,
            "Invalid nearby Gaia snapshot"
        );
        let mut ids = std::collections::HashSet::new();
        for s in &data.stars {
            let distance = s.position_pc.iter().map(|v| v * v).sum::<f64>().sqrt();
            ensure!(
                s.source_id.parse::<u64>().is_ok_and(|id| id > 0)
                    && ids.insert(&s.source_id)
                    && distance.is_finite()
                    && distance > 0.
                    && distance <= RADIUS_PC
                    && (distance - s.distance_pc).abs() < 1e-8,
                "Invalid nearby Gaia position/membership"
            );
            let mut planet_names = std::collections::HashSet::new();
            for planet in &s.planetary_system {
                ensure!(
                    !planet.name.is_empty() && planet_names.insert(&planet.name),
                    "Duplicate/empty planet identity"
                );
                for q in [
                    &planet.radius_earth,
                    &planet.semi_major_au,
                    &planet.period_days,
                    &planet.mass_earth,
                ]
                .into_iter()
                .flatten()
                {
                    ensure!(
                        q.value.is_finite() && q.value > 0.,
                        "Invalid planetary size/orbit value"
                    );
                }
                if let Some(q) = &planet.eccentricity {
                    ensure!(
                        q.value.is_finite() && (0. ..1.).contains(&q.value),
                        "Invalid eccentricity"
                    );
                }
                if let Some(q) = &planet.inclination_deg {
                    ensure!(
                        q.value.is_finite() && (0. ..=180.).contains(&q.value),
                        "Invalid inclination"
                    );
                }
            }
            if let Some(parameters) = &s.stellar_parameters {
                for estimate in [&parameters.radius_solar, &parameters.temperature_k]
                    .into_iter()
                    .flatten()
                {
                    ensure!(
                        estimate.value.is_finite() && estimate.value > 0.,
                        "Invalid stellar physical parameter"
                    );
                }
            }
        }
        Ok(data)
    }
}

/// Continuous, deliberately approximate observed BP−RP display colours.
/// No temperature or radius is inferred from this fallback.
pub fn photometric_rgb(bp_rp: Option<f64>) -> [u8; 3] {
    let Some(c) = bp_rp.filter(|c| c.is_finite()) else {
        return [240, 240, 240];
    };
    let stops: [(f64, [f64; 3]); 6] = [
        (-0.5, [160., 185., 255.]),
        (0., [215., 226., 255.]),
        (0.82, [255., 245., 233.]),
        (1.5, [255., 219., 182.]),
        (2.5, [255., 185., 135.]),
        (4.5, [255., 152., 100.]),
    ];
    for pair in stops.windows(2) {
        if c <= pair[1].0 {
            let t = ((c - pair[0].0) / (pair[1].0 - pair[0].0)).clamp(0., 1.);
            return std::array::from_fn(|i| {
                (pair[0].1[i] * (1. - t) + pair[1].1[i] * t).round() as u8
            });
        }
    }
    stops[5].1.map(|v| v as u8)
}

#[cfg(test)]
mod appearance_tests {
    use super::*;
    #[test]
    fn published_radius_uses_physical_mpc_and_missing_radius_stays_a_point() {
        let mut star: NearbyStar=serde_json::from_value(serde_json::json!({"source_id":"5853498713190525696","position_pc":[1.,0.,0.],"distance_pc":1.,"rgb":[255,182,103]})).unwrap();
        assert_eq!(star.radius_mpc(), None);
        assert_eq!(star.inspection_scale(), STAR_SCALE_MPC);
        star.stellar_parameters = Some(StellarParameters {
            radius_solar: Some(Estimate {
                value: 0.141,
                error_plus: Some(0.021),
                error_minus: Some(-0.021),
                reference: "Published".into(),
                reference_url: None,
                source_column: "st_rad".into(),
                source_planet: "Proxima Cen b".into(),
            }),
            temperature_k: None,
            spectral_types: vec![],
            source: "NASA Exoplanet Archive".into(),
        });
        let radius = star.radius_mpc().unwrap();
        assert!((radius * 3.0856775814913673e19 - 98093.7).abs() < 1e-8);
        assert_eq!(star.inspection_scale(), radius * 3.2);
        assert!(star.inspection_scale() < STAR_SCALE_MPC * 1e-7);
    }
    #[test]
    fn photometric_fallback_is_continuous_and_unknown_is_neutral() {
        assert_eq!(photometric_rgb(None), [240; 3]);
        assert_eq!(photometric_rgb(Some(f64::NAN)), [240; 3]);
        let blue = photometric_rgb(Some(-0.5));
        let warm = photometric_rgb(Some(3.));
        assert!(blue[2] > blue[0] && warm[0] > warm[2]);
        for c in [0., 0.82, 1.5, 2.5] {
            let a = photometric_rgb(Some(c - 0.0001));
            let b = photometric_rgb(Some(c + 0.0001));
            assert!((0..3).all(|i| a[i].abs_diff(b[i]) <= 1));
        }
    }
}
