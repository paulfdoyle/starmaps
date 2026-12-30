//! One resident-cache target; visible datasets are protected, inactive ones LRU.
use serde_json::json;
use starmaps_app::Catalogue;
use std::{
    collections::HashMap,
    time::{Duration, Instant},
};

#[derive(Clone, Debug)]
struct Entry {
    key: String,
    bytes: usize,
    active: bool,
}
pub struct Budget {
    pub limit: usize,
    last_check: Instant,
    tick: u64,
    used: HashMap<String, u64>,
    measured: HashMap<String, (usize, usize)>,
    entries: Vec<Entry>,
    pub evictions: usize,
}
impl Default for Budget {
    fn default() -> Self {
        let mib = std::env::var("STARMAPS_CACHE_BUDGET_MIB")
            .ok()
            .and_then(|v| v.parse::<usize>().ok())
            .filter(|v| (64..=16384).contains(v))
            .unwrap_or(2048);
        Self {
            limit: mib * 1024 * 1024,
            last_check: Instant::now() - Duration::from_secs(10),
            tick: 0,
            used: HashMap::new(),
            measured: HashMap::new(),
            entries: vec![],
            evictions: 0,
        }
    }
}
impl Budget {
    fn measure(&mut self, key: &str, identity: usize, f: impl FnOnce() -> usize) -> usize {
        if let Some((id, size)) = self.measured.get(key) {
            if *id == identity {
                return *size;
            }
        }
        let size = f();
        self.measured.insert(key.into(), (identity, size));
        size
    }
    fn choose(&mut self, entries: Vec<Entry>) -> Vec<String> {
        self.tick += 1;
        for e in &entries {
            let used = self.used.entry(e.key.clone()).or_insert(self.tick);
            if e.active {
                *used = self.tick;
            }
        }
        let mut total = entries.iter().map(|e| e.bytes).sum::<usize>();
        let mut inactive = entries
            .iter()
            .filter(|e| !e.active && e.bytes > 0)
            .collect::<Vec<_>>();
        inactive.sort_by_key(|e| (self.used[&e.key], &e.key));
        let mut victims = vec![];
        for e in inactive {
            if total <= self.limit {
                break;
            }
            total = total.saturating_sub(e.bytes);
            victims.push(e.key.clone());
        }
        self.entries = entries;
        for key in &victims {
            if let Some(e) = self.entries.iter_mut().find(|e| &e.key == key) {
                e.bytes = 0;
            }
            self.measured.remove(key);
            self.evictions += 1;
        }
        victims
    }
    pub fn audit(&self) -> serde_json::Value {
        json!({"managed_target_bytes":self.limit,"managed_resident_bytes_estimate":self.entries.iter().map(|e|e.bytes).sum::<usize>(),"protected_active_bytes_estimate":self.entries.iter().filter(|e|e.active).map(|e|e.bytes).sum::<usize>(),"evictions":self.evictions,"policy":"Inactive least-recently-used caches; active views protected; estimates exclude allocator overhead and in-flight work","entries":self.entries.iter().map(|e|json!({"cache":e.key,"bytes_estimate":e.bytes,"active":e.active})).collect::<Vec<_>>()})
    }
}
fn catalogue_bytes(c: &Catalogue) -> usize {
    c.stars.capacity() * std::mem::size_of::<starmaps_app::Star>()
        + c.stars
            .iter()
            .map(|s| {
                [
                    &s.id,
                    &s.name,
                    &s.colour_source,
                    &s.magnitude_band,
                    &s.magnitude_source,
                    &s.astrometry_source,
                    &s.photometry_scope,
                ]
                .iter()
                .map(|s| s.capacity())
                .sum::<usize>()
            })
            .sum::<usize>()
        + c.archive_points.capacity() * std::mem::size_of::<starmaps_catalog::archive::Point>()
        + c.archive_points
            .iter()
            .map(|p| {
                p.region.capacity()
                    + p.native_type.as_ref().map_or(0, String::capacity)
                    + p.type_flag.as_ref().map_or(0, String::capacity)
                    + p.type_mode.as_ref().map_or(0, String::capacity)
            })
            .sum::<usize>()
        + c.galaxy.as_ref().map_or(0, |p| {
            p.records.capacity() * std::mem::size_of::<starmaps_catalog::structure::PreviewRecord>()
                + p.records
                    .iter()
                    .map(|r| {
                        r.stratum.capacity() + r.model_library.as_ref().map_or(0, String::capacity)
                    })
                    .sum::<usize>()
        })
        + c.galaxy_layers.as_ref().map_or(0, |l| {
            l.core.records.capacity() * std::mem::size_of::<starmaps_app::gaia_core::CoreRecord>()
                + c.stars.len() * std::mem::size_of::<Option<usize>>()
        })
        + c.young.as_ref().map_or(0, |y| {
            y.measurements.capacity() * std::mem::size_of::<starmaps_app::young::Measurement>()
                + y.measurements
                    .iter()
                    .map(|m| m.native_type.capacity() + m.hot_flag.capacity())
                    .sum::<usize>()
        })
}
impl super::App {
    pub fn maintain_caches(&mut self) {
        if self.cache_budget.last_check.elapsed() < Duration::from_secs(2) {
            return;
        }
        self.cache_budget.last_check = Instant::now();
        // Diagnostic windows can overlay the still-visible stellar scene.
        let root_active = !self.galaxies.active;
        let integrated = self.galaxies.integrated_view_active();
        let native = self.galaxies.native_view_active() && !integrated;
        let atlas = self.galaxies.active && self.galaxies.uses_shared_layers();
        let native_images =
            native && matches!(self.galaxies.catalogue.source.as_str(), "hecate" | "sga");
        let image_gpu_visible=(root_active&&self.sky_layers.photos.uses_gpu_cache())
            ||(atlas&&self.galaxies.layers.photos.uses_gpu_cache())
            ||(native_images&&self.galaxies.catalogue.image_gpu_active())
            ||(integrated&&self.galaxies.integrated_image_gpu_active());
        let mut entries = vec![];
        for (name, data) in &self.loaded {
            let key = format!("stellar:{name}");
            let bytes =
                self.cache_budget
                    .measure(&key, std::sync::Arc::as_ptr(data) as usize, || {
                        catalogue_bytes(data)
                    });
            entries.push(Entry {
                key,
                bytes,
                active: root_active && *name == self.active,
            });
        }
        for (key, bytes, active) in [
            ("integrated-galaxies",self.galaxies.integrated_cached_bytes(),integrated),
            ("integrated-images",self.galaxies.integrated_image_bytes(),integrated),
            (
                "native-galaxies",
                self.galaxies.catalogue.cached_bytes(),
                native,
            ),
            (
                "shared-sky",
                starmaps_app::sky_layers::shared_cache_bytes(),
                root_active || atlas || native_images,
            ),
            (
                "root-images",
                self.sky_layers.photos.cached_bytes(),
                root_active,
            ),
            (
                "atlas-images",
                self.galaxies.layers.photos.cached_bytes(),
                atlas,
            ),
            (
                "native-images",
                self.galaxies.catalogue.image_cache_bytes(),
                native_images,
            ),
            ("atlas-models", self.galaxies.cached_bytes(), atlas),
            (
                "explorer-models",
                self.galaxies.explorer_cached_bytes(),
                self.galaxies.explorer_view_active(),
            ),
            (
                "gaia-sky",
                self.gaia_sky.cached_bytes(),
                root_active && self.options.sky && self.gaia_sky.enabled,
            ),
            (
                "gaia-diagnostics",
                self.gaia_diagnostics.cached_bytes(),
                root_active && self.gaia_diagnostics.open,
            ),
        ] {
            entries.push(Entry {
                key: key.into(),
                bytes,
                active,
            });
        }
        for key in self.cache_budget.choose(entries) {
            match key.as_str() {
                "integrated-galaxies"=>{self.galaxies.release_integrated_cache();if !native {if let Some(state)=&self.cache_gpu{super::extragalactic_gpu::release_cache(&mut state.renderer.write().callback_resources);}}},
                "integrated-images"=>self.galaxies.release_integrated_images(),
                "native-galaxies" => {
                    self.galaxies.catalogue.release_cache();
                    if let Some(state) = &self.cache_gpu {if !integrated {
                        super::extragalactic_gpu::release_cache(
                            &mut state.renderer.write().callback_resources,
                        );
                    }}
                }
                "shared-sky" => {
                    self.sky_layers.release_metadata_cache();
                    self.galaxies.layers.release_metadata_cache();
                    starmaps_app::sky_layers::release_shared_cache();
                }
                "root-images" => self.sky_layers.photos.release_cache(),
                "atlas-images" => self.galaxies.layers.photos.release_cache(),
                "native-images" => self.galaxies.catalogue.release_image_cache(),
                "atlas-models" => self.galaxies.release_cache(),
                "explorer-models" => self.galaxies.release_explorer_cache(),
                "gaia-sky" => self.gaia_sky.release_cache(),
                "gaia-diagnostics" => self.gaia_diagnostics.release_cache(),
                _ => {
                    if let Some(source) = key.strip_prefix("stellar:") {
                        if *source == self.active {
                            if let Some(id) = self.selected.and_then(|i| {
                                self.loaded
                                    .get(source)
                                    .and_then(|d| d.stars.get(i).map(|s| s.id.clone()))
                            }) {
                                self.cache_resume.insert(source.into(), id);
                            }
                            self.scene = vec![];
                            self.selection_rows = vec![];
                            self.selected = None;
                            self.dirty = true;
                        }
                        if let Some(data) = self.loaded.remove(source) {
                            std::thread::spawn(move || drop(data));
                        }
                    }
                }
            }
            if key.ends_with("images") && !image_gpu_visible {
                if let Some(state) = &self.cache_gpu {
                    super::galaxy_images_ui::release_gpu_cache(
                        &mut state.renderer.write().callback_resources,
                    );
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn e(key: &str, bytes: usize, active: bool) -> Entry {
        Entry {
            key: key.into(),
            bytes,
            active,
        }
    }
    #[test]
    fn shared_budget_evicts_oldest_inactive_and_protects_active_over_target() {
        let mut b = Budget::default();
        b.limit = 100;
        assert!(
            b.choose(vec![e("old", 40, true), e("new", 40, false)])
                .is_empty()
        );
        assert!(
            b.choose(vec![e("old", 40, false), e("new", 40, true)])
                .is_empty()
        );
        assert_eq!(
            b.choose(vec![
                e("old", 40, false),
                e("new", 40, false),
                e("visible", 50, true)
            ]),
            vec!["old"]
        );
        assert_eq!(
            b.choose(vec![e("new", 40, false), e("visible", 150, true)]),
            vec!["new"]
        );
        assert_eq!(b.audit()["protected_active_bytes_estimate"], 150);
    }
}
