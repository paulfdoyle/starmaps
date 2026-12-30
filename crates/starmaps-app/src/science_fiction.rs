//! Fiction is appearance metadata over independent real catalogue positions.
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Default, Deserialize, Serialize, PartialEq)]
pub struct Selection {
    #[serde(default)]
    pub universe: String,
    #[serde(default)]
    pub work: String,
    #[serde(default, alias = "works")]
    pub combined_works: Vec<String>,
    #[serde(default, alias = "every")]
    pub match_all: bool,
}
#[derive(Clone, Debug, Deserialize)]
pub struct Association {
    pub work_id: String,
    pub source_url: String,
    #[serde(default)]
    pub locator: String,
    #[serde(default)]
    pub confidence: String,
    #[serde(default)]
    pub association_type: String,
}
#[derive(Clone, Debug, Deserialize)]
pub struct Record {
    pub id: String,
    pub name: String,
    pub kind: String,
    pub position_pc: Option<[f64; 3]>,
    #[serde(default)]
    pub work_ids: Vec<String>,
    #[serde(default)]
    pub universe_ids: Vec<String>,
    #[serde(default)]
    pub associations: Vec<Association>,
    #[serde(default)]
    pub position_note: String,
    #[serde(default)]
    pub note: String,
    #[serde(default)]
    pub astrometry_source: String,
}
#[derive(Clone, Debug, Deserialize)]
pub struct Scope {
    pub id: String,
    pub title: String,
    #[serde(default)]
    pub universe_id: String,
    #[serde(default)]
    pub coverage: String,
    #[serde(default)]
    pub indexed_records: Option<usize>,
    #[serde(default)]
    pub placed_records: Option<usize>,
}
#[derive(Clone, Debug, Deserialize)]
pub struct Dataset {
    pub records: Vec<Record>,
    pub works: Vec<Scope>,
    pub universes: Vec<Scope>,
}
impl Selection {
    pub fn matches(&self, r: &Record) -> bool {
        (self.universe.is_empty() || r.universe_ids.contains(&self.universe))
            && (self.work.is_empty() || r.work_ids.contains(&self.work))
            && (self.combined_works.is_empty()
                || if self.match_all {
                    self.combined_works.iter().all(|w| r.work_ids.contains(w))
                } else {
                    self.combined_works.iter().any(|w| r.work_ids.contains(w))
                })
    }
}
impl Dataset {
    pub fn load() -> anyhow::Result<Self> {
        let bytes =
            std::fs::read(crate::repository().join("datasets/galaxy_atlas/scifi-stars.json"))?;
        Ok(serde_json::from_slice(&bytes)?)
    }
    pub fn members<'a>(&'a self, selection: &'a Selection) -> impl Iterator<Item = &'a Record> {
        self.records.iter().filter(|r| selection.matches(r))
    }
    pub fn bounds(&self, selection: &Selection) -> Option<([f64; 3], f64)> {
        let points: Vec<_> = self
            .members(selection)
            .filter_map(|r| r.position_pc)
            .collect();
        if points.is_empty() {
            return None;
        }
        let lo: [f64; 3] =
            std::array::from_fn(|k| points.iter().map(|p| p[k]).reduce(f64::min).unwrap());
        let hi: [f64; 3] =
            std::array::from_fn(|k| points.iter().map(|p| p[k]).reduce(f64::max).unwrap());
        let centre = std::array::from_fn(|k| (lo[k] + hi[k]) * 0.5);
        let radius = points
            .iter()
            .map(|p| {
                (0..3)
                    .map(|k| (p[k] - centre[k]).powi(2))
                    .sum::<f64>()
                    .sqrt()
            })
            .reduce(f64::max)
            .unwrap()
            .max(1.0)
            * 1.3;
        Some((centre, radius))
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn all_six_books_have_sourced_members_without_invented_coordinates() {
        let data = Dataset::load().unwrap();
        for i in 1..=6 {
            let id = format!("bob-{i}");
            let selection = Selection {
                work: id.clone(),
                ..Default::default()
            };
            let records: Vec<_> = data.members(&selection).collect();
            assert!(!records.is_empty(), "{id}");
            assert!(records.iter().any(|r| r.position_pc.is_some()));
            assert!(records.iter().all(|r| {
                r.associations
                    .iter()
                    .any(|a| a.work_id == id && !a.source_url.is_empty())
            }));
        }
        for r in &data.records {
            if r.kind == "fictional" {
                assert!(r.position_pc.is_none());
            }
        }
    }
    #[test]
    fn combined_subsets_are_deduplicated_and_fit_every_placed_member() {
        let d = Dataset::load().unwrap();
        let mut s = Selection {
            combined_works: vec!["phm-book".into(), "bob-1".into()],
            match_all: true,
            ..Default::default()
        };
        let names: Vec<_> = d.members(&s).map(|r| r.name.as_str()).collect();
        assert_eq!(names, vec!["Sun", "40 Eridani A"]);
        s.match_all = false;
        let (c, r) = d.bounds(&s).unwrap();
        for p in d.members(&s).filter_map(|r| r.position_pc) {
            assert!((0..3).map(|k| (p[k] - c[k]).powi(2)).sum::<f64>().sqrt() < r);
        }
    }
}
