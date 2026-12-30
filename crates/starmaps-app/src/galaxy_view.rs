//! Display subsampling and camera scale are independent of catalogue membership.
use crate::Catalogue;
use serde::Serialize;
use starmaps_catalog::structure::Preview;
use starmaps_core::{Camera, galactic_centre_icrs};
use std::collections::{BTreeMap, HashSet};

#[derive(Clone, Debug, Serialize)]
pub struct PopulationSample {
    pub accounted_strata: usize,
    pub planned_strata: usize,
    pub partial_footprint: bool,
    pub safe_rank_bound_inclusive: Option<u64>,
    pub available_source_prefix: usize,
    pub selected_source_prefix: usize,
    pub held_from_selected_prefix: usize,
    pub selected_stars: usize,
    pub scope: &'static str,
}

/// Recover a global random-index prefix inside the verified footprint. Every
/// truncated native stratum contains its first k ranks. The smallest last rank
/// is therefore a bound below which no eligible source in that footprint can
/// be missing. Fully retained and empty populations impose no bound.
///
/// This removes equal-quota display allocation. It does not repair Gaia's
/// selection function, missing footprint or model-distance biases. The bound
/// and available count are reported; small retained prefixes can limit detail.
pub fn population_prefix(preview: &Preview, budget: usize) -> (Vec<usize>, PopulationSample) {
    let mut last_rank = BTreeMap::<&str, u64>::new();
    for r in &preview.records {
        last_rank
            .entry(&r.stratum)
            .and_modify(|rank| *rank = (*rank).max(r.random_index))
            .or_insert(r.random_index);
    }
    let bound = preview
        .strata
        .iter()
        .filter(|s| s.sample_rows < s.population_rows)
        .map(|s| {
            *last_rank
                .get(s.id.as_str())
                .expect("Verified nonempty stratum needs retained ranks")
        })
        .min();
    let mut prefix = preview
        .records
        .iter()
        .enumerate()
        .filter(|(_, r)| bound.is_none_or(|limit| r.random_index <= limit))
        .map(|(i, _)| i)
        .collect::<Vec<_>>();
    prefix.sort_unstable_by_key(|i| {
        (
            preview.records[*i].random_index,
            preview.records[*i].source_id,
        )
    });
    let available = prefix.len();
    prefix.truncate(budget);
    let selected_sources = prefix.len();
    prefix.retain(|i| preview.records[*i].renderable());
    let sample = PopulationSample {
        accounted_strata: preview.summary.completed_strata,
        planned_strata: preview.summary.planned_strata,
        partial_footprint: preview.summary.completed_strata < preview.summary.planned_strata,
        safe_rank_bound_inclusive: bound,
        available_source_prefix: available,
        selected_source_prefix: selected_sources,
        held_from_selected_prefix: selected_sources - prefix.len(),
        selected_stars: prefix.len(),
        scope: "Recovered random-index prefix of the verified Gaia/GSP-Phot footprint; capacity-limited survey sample, not the complete Milky Way population",
    };
    (prefix, sample)
}

pub const DEFAULT_SAMPLE_PER_STRATUM: usize = 8;
pub const MIN_VIEW_SCALE_PC: f64 = 0.01;
pub const MAX_VIEW_SCALE_PC: f64 = 100000.;

pub fn configured_sample_cap() -> anyhow::Result<usize> {
    let path = crate::repository().join("data/processed/planning/parallel_catalogue_budget.json");
    if !path.exists() {
        return Ok(DEFAULT_SAMPLE_PER_STRATUM);
    }
    let value: serde_json::Value = serde_json::from_slice(&std::fs::read(path)?)?;
    let cap = value["viewer_sample_per_stratum"]
        .as_u64()
        .unwrap_or(DEFAULT_SAMPLE_PER_STRATUM as u64) as usize;
    anyhow::ensure!(
        (1..=4096).contains(&cap),
        "Invalid configured display sample cap"
    );
    Ok(cap)
}

pub fn zoom(scale_pc: f64, wheel: f64) -> f64 {
    (scale_pc * (-wheel * 0.002).exp()).clamp(MIN_VIEW_SCALE_PC, MAX_VIEW_SCALE_PC)
}

pub fn project(
    camera: &Camera,
    point: [f64; 3],
    target: [f64; 3],
    size: [f64; 2],
    scale_pc: f64,
) -> Option<[f64; 2]> {
    let [x, y, z] = camera.rotate(std::array::from_fn(|i| point[i] - target[i]));
    let depth = 3. * scale_pc + z;
    let near = (scale_pc * 0.0001).max(1e-8);
    if !depth.is_finite() || depth <= near || !scale_pc.is_finite() || scale_pc <= 0. {
        return None;
    }
    let focal = size[0].min(size[1]) * 1.32;
    let xy = [
        size[0] / 2. + focal * x / depth,
        size[1] / 2. + focal * y / depth,
    ];
    xy.iter().all(|v| v.is_finite()).then_some(xy)
}

#[derive(Debug, Serialize)]
pub struct DisplayStratum {
    pub id: String,
    pub population_rows: u64,
    pub acquired_rows: usize,
    pub drawable_rows: usize,
    pub selected_rows: usize,
    pub native_population_weight: f64,
    // Unknown-distance/invalid-interval holds and optional core precedence mean
    // a simple first-k population weight is not justified for those strata.
    pub display_population_weight: Option<f64>,
}

impl Catalogue {
    pub fn archive_limit(&self,candidates:Vec<usize>,budget:usize)->Vec<usize> {
        let summary=self.archive.as_ref().expect("Archive required");let p=self.galaxy.as_ref().unwrap();
        if starmaps_catalog::archive::population_policy(&summary.policy) {
            let mut rows=candidates;
            rows.sort_unstable_by_key(|i|(p.records[*i].random_index,p.records[*i].source_id));
            rows.truncate(budget);
            return rows;
        }
        let mut groups=BTreeMap::<String,Vec<usize>>::new();
        for i in candidates{groups.entry(p.records[i].stratum.clone()).or_default().push(i);}
        let mut groups=groups.into_values().collect::<Vec<_>>();
        groups.sort_by(|a,b|{
            let key=|i:usize|starmaps_catalog::archive::voxel(p.records[i].position.unwrap(),summary.voxel_size_pc);
            starmaps_catalog::archive::key_radius(key(a[0]),summary.voxel_size_pc).total_cmp(&starmaps_catalog::archive::key_radius(key(b[0]),summary.voxel_size_pc)).then(a[0].cmp(&b[0]))
        });
        for g in &mut groups{g.sort_by_key(|i|(p.records[*i].random_index,p.records[*i].source_id));}
        let mut rows=Vec::new();for offset in 0..summary.per_voxel {for g in &groups {if let Some(i)=g.get(offset){rows.push(*i);if rows.len()==budget{return rows;}}}}rows
    }
    pub fn archive_scene(&self,budget:usize)->(Vec<usize>,usize){(self.archive_limit((0..self.stars.len()).collect(),budget),self.stars.len())}
    pub fn archive_population(&self)->bool { self.archive.as_ref().is_some_and(|s|starmaps_catalog::archive::population_policy(&s.policy)) }
    pub fn archive_sampling_name(&self)->&str {if self.archive_population(){"population_random_prefix"}else{"galactocentric_centre_detail"}}
    pub fn matches_distance_quality(&self,row:usize,filter:crate::distance_quality::Filter)->bool {
        self.archive_points.get(row).is_some_and(|p|filter.matches(p))
    }
    pub fn galaxy_population_scene(&self, budget: usize) -> (Vec<usize>, usize, PopulationSample) {
        assert!(self.archive.is_none(),"Archive uses Galactocentric spatial prefixes, not the original global source prefix");
        assert!(
            self.galaxy_layers.is_none(),
            "Population prefix needs the model-only catalogue"
        );
        let preview = self.galaxy.as_ref().expect("Galaxy preview required");
        let (rows, summary) = population_prefix(preview, budget);
        (rows, self.external_eligible, summary)
    }
    /// Full native data remains available. Choose a stable first-k rank prefix
    /// per verified cell/distance pair; never filter by the camera's zoom scale.
    pub fn galaxy_scene(&self, per_stratum: usize, budget: usize) -> (Vec<usize>, usize) {
        if self.archive.is_some(){return self.archive_scene(budget);}
        assert!(self.galaxy.is_some() && per_stratum > 0);
        let preview = self.galaxy.as_ref().unwrap();
        let mut groups = BTreeMap::<&str, Vec<usize>>::new();
        let mut core = Vec::new();
        let mut eligible = 0;
        for (i, star) in self.stars.iter().enumerate() {
            if star.position.is_none() {
                continue;
            }
            eligible += 1;
            if self.core_record(i).is_some() {
                core.push(i);
            } else if let Some(record) = preview.records.get(i) {
                groups.entry(&record.stratum).or_default().push(i);
            }
        }
        let mut rows = Vec::new();
        for group in groups.values_mut() {
            group.sort_by_key(|i| {
                (
                    preview.records[*i].random_index,
                    preview.records[*i].source_id,
                )
            });
            rows.extend(group.iter().take(per_stratum).copied());
        }
        rows.extend(core);
        if rows.len() > budget {
            rows = self.spatial_budget(rows, budget);
        }
        (rows, eligible)
    }

    pub fn galaxy_display_audit(&self, rows: &[usize], per_stratum: usize) -> serde_json::Value {
        if let Some(y)=&self.young {return serde_json::json!({"data":"verified_Gaia_ap_hot_candidates","loaded_union_rows":y.summary.rows,"selected_model_rows":rows.len(),"weights_applied":false,"sky_quotas_applied":false,"camera_zoom_changes_membership":false,"scope":"Declared nearby candidate profiles; not volume complete or confirmed arm membership"});}
        if let Some(a)=&self.archive {
            let mut bands=vec![0usize;starmaps_catalog::archive::RADII.len()-1];
            for i in rows{let r=starmaps_catalog::archive::radius(self.stars[*i].position.unwrap());if let Some(j)=starmaps_catalog::archive::RADII.windows(2).position(|w|r>=w[0]&&r<w[1]){bands[j]+=1;}}
            return serde_json::json!({"data":"verified_Gaia_bulk_archive","selection":self.archive_sampling_name(),"source_rows_processed":a.source_rows,"valid_parent_3d_rows":a.valid_3d_rows,"retained_lod_points":self.stars.len(),"selected_model_rows":rows.len(),"selected_core_rows":0,"galactocentric_drawn_bands":bands,"camera_zoom_changes_membership":false,"voxel_size_pc":if self.archive_population(){None}else{Some(a.voxel_size_pc)},"weight_scope":"N/k of the unfiltered valid matched parent in processed complete regions only; no correction for unseen regions, dust or model bias. Filtered draw-budget subsets do not acquire a new population weight."});
        }
        let Some(preview) = &self.galaxy else {
            return serde_json::Value::Null;
        };
        let selected = rows.iter().copied().collect::<HashSet<_>>();
        let mut strata = BTreeMap::<&str, DisplayStratum>::new();
        for (i, record) in preview.records.iter().enumerate() {
            let entry = strata
                .entry(&record.stratum)
                .or_insert_with(|| DisplayStratum {
                    id: record.stratum.clone(),
                    population_rows: record.population,
                    acquired_rows: 0,
                    drawable_rows: 0,
                    selected_rows: 0,
                    native_population_weight: record.population_weight,
                    display_population_weight: None,
                });
            entry.acquired_rows += 1;
            if self.stars[i].position.is_some() && self.core_record(i).is_none() {
                entry.drawable_rows += 1;
                entry.selected_rows += usize::from(selected.contains(&i));
            }
        }
        for entry in strata.values_mut() {
            if entry.selected_rows > 0 && entry.drawable_rows == entry.acquired_rows {
                entry.display_population_weight =
                    Some(entry.population_rows as f64 / entry.selected_rows as f64);
            }
        }
        serde_json::json!({"per_stratum_cap":per_stratum,"selected_model_rows":strata.values().map(|p|p.selected_rows).sum::<usize>(),
            "available_model_strata":strata.len(),"represented_model_strata":strata.values().filter(|p|p.selected_rows>0).count(),
            "selected_core_rows":self.layer_counts(rows).nearby_core,"camera_zoom_changes_membership":false,
            "weight_scope":"Display first-k prefix weight N/k; null when native holds or optional core precedence prevent that interpretation; native weights unchanged. No density rendering.",
            "strata":strata.values().collect::<Vec<_>>()})
    }
}

pub fn target(focus_sun: bool) -> [f64; 3] {
    if focus_sun {
        [0.; 3]
    } else {
        galactic_centre_icrs()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use starmaps_catalog::structure::{
        PreviewRecord, PreviewSummary, SamplingProgress, StratumProgress,
    };
    use starmaps_core::galactic_to_icrs;

    fn population_fixture() -> Preview {
        let make = |id, rank, stratum: &str| PreviewRecord {
            source_id: id,
            random_index: rank,
            stratum: stratum.into(),
            ra_deg: 0.,
            dec_deg: 0.,
            direction: [1., 0., 0.],
            distance_pc: 100.,
            lower_pc: Some(90.),
            upper_pc: Some(110.),
            position: Some([100., 0., 0.]),
            g_mag: Some(10.),
            bp_mag: Some(11.),
            rp_mag: Some(9.),
            parallax_mas: Some(10.),
            parallax_error_mas: Some(1.),
            unreliable_astrometry: Some(false),
            model_library: Some("fixture".into()),
            mcmc_spread: Some(1.),
            population: 100,
            sample_rows: 2,
            inclusion_probability: 0.02,
            population_weight: 50.,
        };
        Preview {
            records: vec![
                make(4, 12, "b"),
                make(2, 8, "a"),
                make(3, 3, "b"),
                make(1, 1, "a"),
            ],
            strata: vec![
                StratumProgress {
                    id: "a".into(),
                    cell: 0,
                    shell: 0,
                    population_rows: 100,
                    sample_rows: 2,
                    coverage_complete: true,
                    detail_complete: true,
                },
                StratumProgress {
                    id: "b".into(),
                    cell: 1,
                    shell: 0,
                    population_rows: 100,
                    sample_rows: 2,
                    coverage_complete: true,
                    detail_complete: true,
                },
            ],
            summary: PreviewSummary {
                rows: 4,
                renderable: 4,
                held_invalid_interval: 0,
                completed_strata: 2,
                planned_strata: 3,
                sky_cells: 2,
                distance_shells: 1,
                distance_range_pc: [100., 100.],
                represented_parent_rows: 200,
                input_sha256: String::new(),
                partial: true,
            },
            progress: SamplingProgress {
                coverage_quota: 2,
                final_quota: 2,
                coverage_complete_strata: 2,
                detail_complete_strata: 2,
            },
            cache: None,
        }
    }

    #[test]
    fn population_prefix_recovers_global_order_without_equal_bin_quotas() {
        let p = population_fixture();
        let (rows, s) = population_prefix(&p, 100);
        assert_eq!(s.safe_rank_bound_inclusive, Some(8));
        assert_eq!(
            rows.iter()
                .map(|i| p.records[*i].random_index)
                .collect::<Vec<_>>(),
            vec![1, 3, 8]
        );
        assert_eq!(s.available_source_prefix, 3);
        assert!(s.partial_footprint);
        let (rows, s) = population_prefix(&p, 2);
        assert_eq!(
            rows.iter()
                .map(|i| p.records[*i].source_id)
                .collect::<Vec<_>>(),
            vec![1, 3]
        );
        assert_eq!(s.selected_source_prefix, 2);
    }

    #[test]
    fn population_prefix_holds_invalid_distances_without_backfilling_later_ranks() {
        let mut p = population_fixture();
        p.records[2].position = None;
        let (rows, s) = population_prefix(&p, 2);
        assert_eq!(rows, vec![3]);
        assert_eq!(s.held_from_selected_prefix, 1);
        assert_eq!(s.selected_source_prefix, 2);
        assert_eq!(s.selected_stars, 1);
    }

    #[test]
    fn population_prefix_grows_on_extension_and_full_or_empty_strata_do_not_limit() {
        let mut p = population_fixture();
        let (old, _) = population_prefix(&p, 100);
        let mut extension = p.records[1].clone();
        extension.source_id = 5;
        extension.random_index = 15;
        p.records.push(extension);
        p.strata[0].sample_rows = 3;
        let (rows, s) = population_prefix(&p, 100);
        assert_eq!(s.safe_rank_bound_inclusive, Some(12));
        assert!(old.iter().all(|i| rows.contains(i)));
        p.strata[0].population_rows = 3;
        p.strata[1].population_rows = 2;
        p.strata.push(StratumProgress {
            id: "empty".into(),
            cell: 2,
            shell: 0,
            population_rows: 0,
            sample_rows: 0,
            coverage_complete: true,
            detail_complete: true,
        });
        p.summary.completed_strata = 3;
        let (rows, s) = population_prefix(&p, 100);
        assert_eq!(s.safe_rank_bound_inclusive, None);
        assert_eq!(rows.len(), 5);
        assert!(!s.partial_footprint);
    }

    #[test]
    fn named_volume_zoom_keeps_guides_fixed_while_stars_magnify() {
        let camera=Camera::north_up(84.,-2.);
        let size=[1000.,700.];
        for plane in 0..3 {
            for i in 0..48 {
                let angle=i as f64/48.*std::f64::consts::TAU;
                let point=|radius:f64| {
                    let mut p=[0.;3];p[plane]=radius*angle.cos();p[(plane+1)%3]=radius*angle.sin();p
                };
                let a=project(&camera,point(10.),[0.;3],size,10.).unwrap();
                let b=project(&camera,point(100.),[0.;3],size,100.).unwrap();
                assert!((a[0]-b[0]).abs()<1e-10 && (a[1]-b[1]).abs()<1e-10);
            }
        }
        let star=camera.rows[0]; // Same physical position, one pc to camera right.
        let close=project(&camera,star,[0.;3],size,10.).unwrap();
        let far=project(&camera,star,[0.;3],size,100.).unwrap();
        assert!(close[0]-500.>(far[0]-500.)*9.9);
    }

    #[test]
    fn centre_remains_visible_during_continuous_dolly_and_rotation() {
        let target = target(false);
        let mut camera = Camera::galaxy_face_on();
        let mut scale = MAX_VIEW_SCALE_PC;
        for _ in 0..2500 {
            assert_eq!(
                project(&camera, target, target, [1000., 700.], scale),
                Some([500., 350.])
            );
            camera.turn(0.01, -0.003);
            scale = zoom(scale, 4.);
        }
        assert_eq!(scale, MIN_VIEW_SCALE_PC);
    }

    #[test]
    fn zoom_is_continuous_reversible_and_never_uses_sun_distance() {
        let camera = Camera::galaxy_face_on();
        let target = target(false);
        let point = galactic_to_icrs([8200.1, 0., 0.]);
        for scale in [30000., 8201., 8200., 8199., 1000., 1.] {
            let a = project(&camera, point, target, [1000., 700.], scale).unwrap();
            let b = project(&camera, point, target, [1000., 700.], zoom(scale, 0.001)).unwrap();
            assert!((a[0] - b[0]).abs() < 0.001);
            assert!((zoom(zoom(scale, 1.), -1.) - scale).abs() < 1e-10);
        }
        // A star slightly in front of the camera is judged by camera depth.
        let near = galactic_to_icrs([8200., 0., 2.995]);
        assert!(project(&camera, near, target, [1000., 700.], 1.).is_some());
        assert!(
            project(
                &camera,
                galactic_to_icrs([8200., 0., 3.1]),
                target,
                [1000., 700.],
                1.
            )
            .is_none()
        );
    }
}
