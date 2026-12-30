//! Deduplicate the reviewed nearby core and the independently sampled model layer.
use super::{
    Catalogue,
    gaia_core::{CoreRecord, NearbyCore},
};
use anyhow::{Result, ensure};
use serde::Serialize;
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, HashMap},
    sync::Arc,
};

#[derive(Debug)]
pub struct GalaxyLayers {
    pub core: Arc<NearbyCore>,
    row_core: Vec<Option<usize>>,
    pub overlaps: usize,
}
#[derive(Serialize)]
pub struct LayerCounts {
    pub nearby_core: usize,
    pub model_distance: usize,
}
impl GalaxyLayers {
    pub fn core_record(&self, row: usize) -> Option<&CoreRecord> {
        self.row_core
            .get(row)
            .copied()
            .flatten()
            .map(|i| &self.core.records[i])
    }
    pub fn counts(&self, rows: &[usize]) -> LayerCounts {
        let nearby_core = rows
            .iter()
            .filter(|i| self.core_record(**i).is_some())
            .count();
        LayerCounts {
            nearby_core,
            model_distance: rows.len() - nearby_core,
        }
    }
    pub fn summary(&self, c: &Catalogue) -> Value {
        json!({"nearby_core":self.core.provenance,"model_sample_rows":c.galaxy.as_ref().unwrap().records.len(),
            "overlapping_gaia_ids":self.overlaps,"unique_rows":c.stars.len(),
            "core_position_precedence":true,"model_measurements_and_original_weights_retained":true,
            "drawn_once":"Exact Gaia uint64 identity; overlapping IDs draw the reviewed core position; original model record retained separately",
            "core_is_not_a_weighted_random_sample":true})
    }
}
impl Catalogue {
    pub fn attach_core(&mut self, core: Arc<NearbyCore>) -> Result<()> {
        ensure!(self.archive.is_none(),"Bulk archive preview does not mix in the nearby core");
        ensure!(
            self.galaxy.is_some() && self.galaxy_layers.is_none(),
            "Core attachment requires an unmerged Galaxy sample"
        );
        let mut row_by_id = HashMap::new();
        for (i, s) in self.stars.iter().enumerate() {
            let id = s.id.parse::<u64>()?;
            ensure!(row_by_id.insert(id, i).is_none(), "Duplicate model Gaia ID");
        }
        let mut row_core = vec![None; self.stars.len()];
        let mut overlaps = 0;
        for (i, r) in core.records.iter().enumerate() {
            if let Some(row) = row_by_id.get(&r.source_id).copied() {
                ensure!(row_core[row].is_none(), "Duplicate nearby-core ID");
                // The model PreviewRecord remains unchanged, including its weight and interval.
                self.stars[row] = r.star();
                row_core[row] = Some(i);
                overlaps += 1;
            } else {
                row_by_id.insert(r.source_id, self.stars.len());
                self.stars.push(r.star());
                row_core.push(Some(i));
            }
        }
        self.source_rows = self.stars.len();
        self.sky_eligible = self.stars.len();
        self.external_eligible = self.stars.iter().filter(|s| s.position.is_some()).count();
        self.galaxy_layers = Some(GalaxyLayers {
            core,
            row_core,
            overlaps,
        });
        Ok(())
    }
    pub fn core_record(&self, row: usize) -> Option<&CoreRecord> {
        self.galaxy_layers.as_ref().and_then(|l| l.core_record(row))
    }
    pub fn model_record(&self, row: usize) -> Option<&starmaps_catalog::structure::PreviewRecord> {
        self.galaxy.as_ref().and_then(|p| p.records.get(row))
    }
    pub fn interval(&self, row: usize) -> Option<([f64; 3], f64, f64)> {
        if let Some(r) = self.core_record(row) {
            return Some((
                r.direction,
                r.distance_pc - r.formal_sigma_pc,
                r.distance_pc + r.formal_sigma_pc,
            ));
        }
        let r = self.model_record(row)?;
        Some((r.direction, r.lower_pc?, r.upper_pc?))
    }
    pub fn layer_name(&self, row: usize) -> &'static str {
        if self.young.is_some() {return "young_tracer_candidate";}
        if self.galaxy.is_none() {
            return "catalogue";
        }
        if self.core_record(row).is_some() {
            "nearby_core"
        } else {
            "model_distance"
        }
    }
    pub fn layer_counts(&self, rows: &[usize]) -> LayerCounts {
        self.galaxy_layers
            .as_ref()
            .map(|l| l.counts(rows))
            .unwrap_or(LayerCounts {
                nearby_core: 0,
                model_distance: rows.len(),
            })
    }
    pub(crate) fn spatial_budget(&self, rows: Vec<usize>, budget: usize) -> Vec<usize> {
        let mut core_groups = BTreeMap::<u64, Vec<usize>>::new();
        let mut model_groups = BTreeMap::<&str, Vec<usize>>::new();
        let preview = self.galaxy.as_ref().unwrap();
        for i in rows {
            if let Some(r) = self.core_record(i) {
                core_groups
                    .entry(r.source_id / (1 << 55))
                    .or_default()
                    .push(i);
            } else {
                model_groups
                    .entry(&preview.records[i].stratum)
                    .or_default()
                    .push(i);
            }
        }
        for group in core_groups.values_mut() {
            group.sort_by_key(|i| self.core_record(*i).unwrap().source_id);
        }
        for group in model_groups.values_mut() {
            group.sort_by_key(|i| preview.records[*i].random_index);
        }
        fn round_robin<K: Ord>(groups: BTreeMap<K, Vec<usize>>, limit: usize) -> Vec<usize> {
            let mut rows = Vec::new();
            let mut offset = 0;
            while rows.len() < limit {
                let before = rows.len();
                for g in groups.values() {
                    if let Some(i) = g.get(offset) {
                        rows.push(*i);
                        if rows.len() == limit {
                            break;
                        }
                    }
                }
                if rows.len() == before {
                    break;
                }
                offset += 1;
            }
            rows
        }
        let mut core = round_robin(core_groups, budget).into_iter();
        let mut model = round_robin(model_groups, budget).into_iter();
        let mut result = Vec::new();
        while result.len() < budget {
            let before = result.len();
            if let Some(i) = core.next() {
                result.push(i);
            }
            if result.len() < budget {
                if let Some(i) = model.next() {
                    result.push(i);
                }
            }
            if result.len() == before {
                break;
            }
        }
        result
    }
    pub fn core_audit(&self) -> Value {
        let Some(l) = &self.galaxy_layers else {
            return Value::Null;
        };
        json!({"provenance":l.core.provenance,"examples":l.core.records.iter().take(32).collect::<Vec<_>>()})
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        gaia_core::{fixture_core, fixture_record},
        galaxy_catalogue,
    };
    use starmaps_catalog::structure::{Preview, PreviewRecord, PreviewSummary, SamplingProgress};
    const OVERLAP: u64 = 9007199254740993;
    fn sample(extra: bool, held: bool) -> Catalogue {
        let records = (0..if extra { 3 } else { 2 })
            .map(|i| PreviewRecord {
                source_id: OVERLAP + i,
                random_index: i,
                stratum: format!("cell-{i:02}-shell-05"),
                ra_deg: 0.,
                dec_deg: 0.,
                direction: [1., 0., 0.],
                distance_pc: 12000.,
                lower_pc: Some(9600.),
                upper_pc: Some(14400.),
                position: if held && i == 0 {
                    None
                } else {
                    Some([12000., 0., 0.])
                },
                g_mag: Some(18.),
                bp_mag: Some(19.),
                rp_mag: Some(18.),
                parallax_mas: Some(0.1),
                parallax_error_mas: Some(0.1),
                unreliable_astrometry: Some(true),
                model_library: Some("MARCS".into()),
                mcmc_spread: Some(1.),
                population: 100,
                sample_rows: 1,
                inclusion_probability: 0.01,
                population_weight: 100.,
            })
            .collect::<Vec<_>>();
        let n = records.len();
        galaxy_catalogue(Preview {
            strata: Vec::new(),
            summary: PreviewSummary {
                rows: n,
                renderable: n - usize::from(held),
                held_invalid_interval: usize::from(held),
                completed_strata: n,
                planned_strata: 1728,
                sky_cells: n,
                distance_shells: 1,
                distance_range_pc: [12000.; 2],
                represented_parent_rows: n as u64 * 100,
                input_sha256: "fixture".into(),
                partial: true,
            },
            progress: SamplingProgress {
                coverage_quota: 1,
                final_quota: 1,
                coverage_complete_strata: n,
                detail_complete_strata: n,
            },
            records,
            cache: None,
        })
        .unwrap()
    }
    fn core() -> Arc<NearbyCore> {
        fixture_core(vec![
            fixture_record(OVERLAP, 10.),
            fixture_record(OVERLAP + 2, 20.),
        ])
        .unwrap()
    }
    #[test]
    fn exact_id_dedup_prefers_core_and_keeps_model_measurements_and_weights() {
        let mut c = sample(false, false);
        c.attach_core(core()).unwrap();
        assert_eq!(c.stars.len(), 3);
        assert_eq!(c.source_rows, 3);
        assert_eq!(c.external_eligible, 3);
        assert_eq!(c.galaxy_layers.as_ref().unwrap().overlaps, 1);
        assert_eq!(c.stars[0].distance_pc, Some(10.));
        assert_eq!(c.model_record(0).unwrap().distance_pc, 12000.);
        assert_eq!(c.model_record(0).unwrap().population_weight, 100.);
        assert_eq!(c.core_record(0).unwrap().formal_sigma_pc, 0.001);
        assert_eq!(c.interval(0), Some(([1., 0., 0.], 9.999, 10.001)));
        assert_eq!(c.interval(1), Some(([1., 0., 0.], 9600., 14400.)));
        assert_eq!(c.stars[0].id, OVERLAP.to_string());
    }
    #[test]
    fn small_budget_preserves_optional_layers_and_zoom_does_not_change_membership() {
        let mut c = sample(false, false);
        c.attach_core(core()).unwrap();
        let (rows, n) = c.scene(false, 30000., 2);
        assert_eq!(n, 3);
        let counts = c.layer_counts(&rows);
        assert_eq!((counts.nearby_core, counts.model_distance), (1, 1));
        let (rows, n) = c.scene(false, 15., 2);
        assert_eq!(n, 3);
        assert_eq!(rows.len(), 2);
        let counts = c.layer_counts(&rows);
        assert_eq!((counts.nearby_core, counts.model_distance), (1, 1));
    }

    fn dense_sample() -> Catalogue {
        let mut preview = sample(false, false).galaxy.take().unwrap();
        let template = preview.records[0].clone();
        preview.records = (0..272)
            .map(|i| {
                let mut r = template.clone();
                r.source_id += i;
                r.random_index = i;
                r.stratum = if i < 256 {
                    "dense"
                } else if i < 264 {
                    "sparse-a"
                } else {
                    "sparse-b"
                }
                .into();
                r.sample_rows = if i < 256 { 256 } else { 8 };
                r.population = 2560;
                r.population_weight = 2560. / r.sample_rows as f64;
                r.inclusion_probability = r.sample_rows as f64 / 2560.;
                r
            })
            .collect();
        preview.summary.rows = preview.records.len();
        preview.summary.renderable = preview.records.len();
        galaxy_catalogue(preview).unwrap()
    }

    #[test]
    fn balanced_prefixes_keep_all_cells_ranges_and_native_weights_intact() {
        let c = dense_sample();
        let original = serde_json::to_value(&c.galaxy.as_ref().unwrap().records).unwrap();
        let (rows, eligible) = c.galaxy_scene(8, 200000);
        assert_eq!((rows.len(), eligible), (24, 272));
        let audit = c.galaxy_display_audit(&rows, 8);
        assert_eq!(audit["represented_model_strata"], 3);
        for group in audit["strata"].as_array().unwrap() {
            assert_eq!(group["selected_rows"], 8);
            assert_eq!(group["display_population_weight"], 320.);
        }
        assert_eq!(&rows[..8], &(0..8).collect::<Vec<_>>());
        for scale in [100000., 8201., 8199., 100., 1., 0.01] {
            assert_eq!(c.scene(false, scale, 200000).0, rows);
        }
        let (tiny, _) = c.galaxy_scene(8, 3);
        assert_eq!(
            c.galaxy_display_audit(&tiny, 8)["represented_model_strata"],
            3
        );
        assert_eq!(
            serde_json::to_value(&c.galaxy.as_ref().unwrap().records).unwrap(),
            original
        );
    }

    #[test]
    fn source_order_refresh_and_holds_do_not_bias_stable_display_prefix() {
        let mut c = dense_sample();
        let original = c
            .galaxy_scene(8, 200000)
            .0
            .iter()
            .map(|i| c.stars[*i].id.clone())
            .collect::<Vec<_>>();
        let mut preview = dense_sample().galaxy.take().unwrap();
        preview.records.reverse();
        let shuffled = galaxy_catalogue(preview).unwrap();
        assert_eq!(
            shuffled
                .galaxy_scene(8, 200000)
                .0
                .iter()
                .map(|i| shuffled.stars[*i].id.clone())
                .collect::<Vec<_>>(),
            original
        );
        c.stars[0].position = None;
        let (rows, eligible) = c.galaxy_scene(8, 200000);
        assert_eq!((rows.len(), eligible), (24, 271));
        assert!(!rows.contains(&0));
        let audit = c.galaxy_display_audit(&rows, 8);
        assert!(audit["strata"][0]["display_population_weight"].is_null());
        assert_eq!(c.galaxy.as_ref().unwrap().records[0].population_weight, 10.);
    }
    #[test]
    fn refreshed_model_layer_reuses_pinned_core_and_resolves_new_overlap() {
        let pinned = core();
        let mut first = sample(false, false);
        first.attach_core(pinned.clone()).unwrap();
        let mut later = sample(true, false);
        later.attach_core(pinned.clone()).unwrap();
        assert!(Arc::ptr_eq(
            &first.galaxy_layers.as_ref().unwrap().core,
            &later.galaxy_layers.as_ref().unwrap().core
        ));
        assert_eq!(later.stars.len(), 3);
        assert_eq!(later.galaxy_layers.as_ref().unwrap().overlaps, 2);
        assert_eq!(later.stars[2].distance_pc, Some(20.));
        assert_eq!(later.model_record(2).unwrap().distance_pc, 12000.);
    }
    #[test]
    fn held_model_record_cannot_remove_an_approved_core_position() {
        let mut c = sample(false, true);
        c.attach_core(core()).unwrap();
        assert!(c.model_record(0).unwrap().position.is_none());
        assert_eq!(c.stars[0].position, Some([10., 0., 0.]));
        assert_eq!(c.galaxy.as_ref().unwrap().summary.held_invalid_interval, 1);
    }
}
