//! Immutable typed sky products. All world positions here are heliocentric ICRS pc.
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    collections::{HashMap, HashSet},
    fs,
    io::Read,
    path::{Path, PathBuf},
    sync::{Arc, OnceLock, Mutex, Weak},
};

#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Object {
    pub catalogue_id: String,
    pub source_id: String,
    pub name: String,
    pub kind: String,
    pub ra_deg: f64,
    pub dec_deg: f64,
    pub distance_pc: Option<f64>,
    #[serde(default)] pub rgb:Option<[u8;3]>,
    #[serde(default)] pub magnitude:Option<f64>,
    #[serde(default)]
    pub pattern_estimate_pc: Option<f64>,
    #[serde(default)]
    pub pattern_estimate_lower_pc: Option<f64>,
    #[serde(default)]
    pub pattern_estimate_upper_pc: Option<f64>,
    #[serde(default)]
    pub lower_pc: Option<f64>,
    #[serde(default)]
    pub upper_pc: Option<f64>,
    #[serde(default)]
    pub distance_method: String,
    #[serde(default)]
    pub aliases: Vec<String>,
    #[serde(default)]
    pub summary: Vec<String>,
    #[serde(default)]
    pub native_path: String,
    #[serde(default)]
    pub frame: String,
    #[serde(default)]
    pub epoch: String,
    #[serde(default)]
    pub measurements: Value,
    #[serde(default)]
    pub coordinate_source: String,
    #[serde(default)]
    pub population: String,
    #[serde(default)]
    pub quality_eligible: bool,
    #[serde(skip)]
    pub search_key: String,
}
impl Object {
    pub fn direction(&self) -> [f64; 3] {
        starmaps_core::icrs_direction(Some(self.ra_deg), Some(self.dec_deg)).unwrap()
    }
    pub fn position(&self) -> Option<[f64; 3]> {
        self.distance_pc.map(|d| self.direction().map(|v| v * d))
    }
    pub fn pattern_position(&self, include_uncertain: bool) -> Option<[f64; 3]> {
        self.distance_pc
            .or(if include_uncertain {
                self.pattern_estimate_pc
            } else {
                None
            })
            .map(|d| self.direction().map(|v| v * d))
    }
    fn validate(&mut self) -> Result<()> {
        ensure!(
            self.pattern_estimate_pc
                .is_none_or(|d| d.is_finite() && d > 0.),
            "Invalid uncertain pattern distance"
        );
        ensure!(
            starmaps_core::icrs_direction(Some(self.ra_deg), Some(self.dec_deg)).is_some(),
            "Invalid direction: {}",
            self.name
        );
        ensure!(
            self.distance_pc.is_none_or(|d| d.is_finite() && d > 0.),
            "Invalid distance: {}",
            self.name
        );
        ensure!(
            !self.source_id.is_empty() && !self.catalogue_id.is_empty(),
            "Missing release-qualified identity"
        );
        self.search_key = format!(
            "{} {} {} {}",
            self.catalogue_id,
            self.source_id,
            self.name,
            self.aliases.join(" ")
        )
        .to_lowercase();
        Ok(())
    }
}
#[derive(Debug, Deserialize)]
pub struct Pattern {
    pub id: String,
    pub name: String,
    pub aliases: Vec<String>,
    pub vertices: Vec<Object>,
    pub edges: Vec<[String; 2]>,
    pub centre_ra_deg: f64,
    pub centre_dec_deg: f64,
    pub fov_deg: f64,
}
#[derive(Deserialize)]
struct Patterns {
    patterns: Vec<Pattern>,
}
#[derive(Deserialize)]
struct Objects {
    objects: Vec<Object>,
}
pub struct Dataset {
    pub patterns: Vec<Pattern>,
    pub objects: Vec<Object>,
    pub manifest: Value,
    pub counts: std::collections::BTreeMap<String, [usize; 2]>,
    pub populations: std::collections::BTreeSet<String>,
    pub galaxy_extent_pc: f64,
    pub resident_bytes: usize,
}

pub fn default_cache() -> PathBuf {
    crate::repository().join("datasets/sky-layers/v1")
}
pub fn load(root: &Path) -> Result<Dataset> {
    let _activity=crate::user_activity::UserActivity::begin("Loading sky layers for the selected view");
    // Pin one immutable generation even if the publisher advances the symlink.
    let root = root
        .canonicalize()
        .context("Run scripts/build_sky_layers.py first")?;
    let mut manifest: Value = serde_json::from_slice(
        &fs::read(root.join("manifest.json")).context("Run scripts/build_sky_layers.py first")?,
    )?;
    ensure!(
        manifest["format"] == "starmaps.sky-layers.v1",
        "Unknown sky layer format"
    );
    let mut payloads = HashMap::new();
    for (name, digest) in manifest["files"]
        .as_object()
        .context("Missing product hashes")?
    {
        ensure!(
            !name.contains('/') && !name.contains('\\'),
            "Invalid product path"
        );
        let bytes = fs::read(root.join(name))?;
        ensure!(
            format!("{:x}", Sha256::digest(&bytes)) == digest.as_str().unwrap_or(""),
            "Sky product hash mismatch: {name}"
        );
        let normalized = name.strip_suffix(".gz").unwrap_or(name);
        if matches!(
            normalized,
            "patterns.json" | "planets.json" | "galaxies.json" | "tracers.json"
        ) {
            let bytes = if name.ends_with(".gz") {
                let mut data = Vec::new();
                flate2::read::GzDecoder::new(bytes.as_slice()).read_to_end(&mut data)?;
                data
            } else {
                bytes
            };
            payloads.insert(normalized.to_owned(), bytes);
        }
    }
    let mut patterns: Patterns = serde_json::from_slice(
        payloads
            .get("patterns.json")
            .context("Missing pattern publication")?,
    )?;
    for p in &mut patterns.patterns {
        let mut ids = HashSet::new();
        for v in &mut p.vertices {
            v.validate()?;
            ensure!(ids.insert(v.source_id.clone()), "Repeated pattern vertex");
        }
        let mut edges = HashSet::new();
        for [a, b] in &p.edges {
            ensure!(
                a != b && ids.contains(a) && ids.contains(b),
                "Invalid pattern edge"
            );
            let pair = if a < b { (a, b) } else { (b, a) };
            ensure!(edges.insert(pair), "Repeated pattern edge");
        }
    }
    let mut objects = Vec::new();
    for name in ["planets.json", "galaxies.json", "tracers.json"] {
        if let Some(bytes) = payloads.get(name) {
            objects.extend(serde_json::from_slice::<Objects>(bytes)?.objects);
        }
    }
    // Optional source-qualified SGA publication. This appends observations;
    // existing catalogue positions and distance measurements are never replaced.
    let sga_manifest = crate::repository().join("datasets/sga-2020/objects-manifest.json");
    if sga_manifest.exists() {
        let extra=(||->Result<Objects>{
        let m: Value = serde_json::from_slice(&fs::read(sga_manifest)?)?;
        ensure!(m["format"] == "starmaps.sga-render-objects.v1", "Unknown SGA publication");
        let path = crate::catalogue_path(m["path"].as_str().context("Missing SGA path")?);
        let started = std::time::Instant::now();
        let publication = crate::sky_publication_cache::load_verified(&path, m["sha256"].as_str().context("Missing SGA publication hash")?)?;
        let read_ms = started.elapsed().as_millis();
        crate::launch_diagnostics::event("sga_publication_decode_start", Some(&path));
        // Buffer the decompressor: serde's streaming reader otherwise asks for
        // individual bytes from the gzip decoder across a 482 MB JSON document.
        let reader = std::io::BufReader::with_capacity(64 * 1024,
            flate2::read::GzDecoder::new(publication.bytes.as_slice()));
        let extra: Objects = serde_json::from_reader(reader)?;
        crate::launch_diagnostics::event("sga_publication_decode_complete", Some(&path));
        manifest["sga_publication_io"] = json!({
            "source":if publication.cache_hit {"verified_local_compressed_cache"} else {"verified_original_publication"},
            "original_path":path,"sha256":m["sha256"],"compressed_bytes":publication.bytes.len(),
            "cache_path":publication.cache_path,"read_ms":read_ms,"read_and_decode_ms":started.elapsed().as_millis()
        });
        ensure!(extra.objects.len() as u64 == m["rows"].as_u64().unwrap_or(0), "SGA publication incomplete");
        ensure!(extra.objects.iter().all(|o| o.catalogue_id == "sga-2020"), "Unexpected SGA catalogue identity");
        Ok(extra)
        })();
        match extra {
            Ok(extra)=>{
                manifest["optional_sga"]=json!({"status":"verified","rows":extra.objects.len()});
                objects.extend(extra.objects);
            }
            Err(error)=>{
                // A disconnected optional data disk must not break Current,
                // Hipparcos, constellations or the existing local sky layers.
                manifest["optional_sga"]=json!({"status":"unavailable","error":format!("{error:#}")});
            }
        }
    }
    let mut identities = HashSet::new();
    for o in &mut objects {
        o.validate()?;
        ensure!(
            identities.insert((o.catalogue_id.clone(), o.source_id.clone())),
            "Duplicate typed-object identity"
        );
    }
    let mut counts = std::collections::BTreeMap::new();
    let mut populations = std::collections::BTreeSet::new();
    let mut galaxy_extent_pc = 1_f64;
    for o in &objects {
        let n = counts.entry(o.kind.clone()).or_insert([0usize; 2]);
        n[0] += 1;
        n[1] += usize::from(o.distance_pc.is_some());
        if !o.population.is_empty() {
            populations.insert(o.population.clone());
        }
        if o.kind == "galaxy" {
            galaxy_extent_pc = galaxy_extent_pc.max(o.distance_pc.unwrap_or(0.));
        }
    }
    let mut dataset = Dataset {
        patterns: patterns.patterns,
        objects,
        manifest,
        counts,
        populations,
        galaxy_extent_pc,
        resident_bytes: 0,
    };
    dataset.resident_bytes=dataset.objects.capacity()*std::mem::size_of::<Object>()
        + dataset.objects.iter().map(object_heap_bytes).sum::<usize>()
        + dataset.patterns.iter().map(|p|p.vertices.capacity()*std::mem::size_of::<Object>()+p.vertices.iter().map(object_heap_bytes).sum::<usize>()).sum::<usize>();
    Ok(dataset)
}
fn json_heap_bytes(v:&Value)->usize {
    match v {
        Value::String(s)=>s.capacity(),
        Value::Array(a)=>a.capacity()*std::mem::size_of::<Value>()+a.iter().map(json_heap_bytes).sum::<usize>(),
        Value::Object(m)=>m.iter().map(|(k,v)|k.capacity()+96+json_heap_bytes(v)).sum(),
        _=>0,
    }
}
fn object_heap_bytes(o:&Object)->usize {
    [&o.catalogue_id,&o.source_id,&o.name,&o.kind,&o.distance_method,&o.native_path,&o.frame,&o.epoch,&o.coordinate_source,&o.population,&o.search_key].iter().map(|s|s.capacity()).sum::<usize>()
        + o.aliases.capacity()*std::mem::size_of::<String>()+o.aliases.iter().map(String::capacity).sum::<usize>()
        + o.summary.capacity()*std::mem::size_of::<String>()+o.summary.iter().map(String::capacity).sum::<usize>()+json_heap_bytes(&o.measurements)
}
#[derive(Default)]
struct Shared { weak:Weak<Dataset>, retained:Option<Arc<Dataset>> }
fn shared_slot()->&'static Mutex<Shared>{static SLOT:OnceLock<Mutex<Shared>>=OnceLock::new();SLOT.get_or_init(||Mutex::new(Shared::default()))}
pub fn shared() -> Result<Arc<Dataset>, String> {
    let mut slot=shared_slot().lock().unwrap();
    if let Some(data)=slot.weak.upgrade(){return Ok(data);}
    let data=Arc::new(load(&default_cache()).map_err(|e|format!("{e:#}"))?);
    slot.weak=Arc::downgrade(&data);slot.retained=Some(data.clone());Ok(data)
}
pub fn shared_cache_bytes()->usize {shared_slot().try_lock().ok().and_then(|s|s.weak.upgrade()).map_or(0,|d|d.resident_bytes)}
pub fn release_shared_cache(){
    let data=shared_slot().try_lock().ok().and_then(|mut slot|slot.retained.take());
    if data.is_some(){std::thread::spawn(move||drop(data));}
}
impl Dataset {
    pub fn audit(&self) -> Value {
        json!({"counts_total_and_3d":self.counts,"patterns":self.patterns.iter().map(|p|json!({"id":p.id,"vertices":p.vertices.len(),"edges":p.edges.len(),"accepted_3d_vertices":p.vertices.iter().filter(|v|v.distance_pc.is_some()).count(),"uncertain_3d_vertices":p.vertices.iter().filter(|v|v.distance_pc.is_none()&&v.pattern_estimate_pc.is_some()).count()})).collect::<Vec<_>>(),"sga_publication_io":self.manifest["sga_publication_io"],"optional_sga":self.manifest["optional_sga"],"original_catalogues_sha256":self.manifest["original_catalogues_sha256"]})
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn published_patterns_have_resolved_edges_and_honest_distances() {
        let d = load(&default_cache()).unwrap();
        for id in ["ori", "uma", "big-dipper", "umi"] {
            assert!(d.patterns.iter().any(|p| p.id == id));
        }
        let big = d.patterns.iter().find(|p| p.id == "big-dipper").unwrap();
        assert_eq!((big.vertices.len(), big.edges.len()), (7, 7));
        let missing = d
            .patterns
            .iter()
            .find(|p| p.id == "uma")
            .unwrap()
            .vertices
            .iter()
            .find(|v| v.source_id == "55203")
            .unwrap();
        assert!(missing.coordinate_source.contains("fallback"));
        assert!(missing.position().is_none());
    }
    #[test]
    fn complete_planets_and_galaxies_keep_unknown_and_unlinked_objects() {
        let d = shared().unwrap();
        assert_eq!(d.counts["exoplanet"], [6488, 6460]);
        // Additional galaxy catalogues (including SGA) do not change the
        // retained native HECATE population or its distance completeness.
        let hecate = d.objects.iter().filter(|o| o.catalogue_id == "hecate-v1.1").collect::<Vec<_>>();
        assert_eq!([hecate.len(), hecate.iter().filter(|o| o.position().is_some()).count()], [204733, 204720]);
        assert!(d.objects.iter().any(|o| o.name == "Kepler-1711 b"));
        let unknown = d
            .objects
            .iter()
            .find(|o| o.name == "Kepler-1984 b")
            .unwrap();
        assert!(unknown.position().is_none());
        let m31 = d
            .objects
            .iter()
            .find(|o| o.catalogue_id == "hecate-v1.1" && o.source_id == "2557")
            .unwrap();
        let distance = starmaps_core::dot(m31.position().unwrap(), m31.position().unwrap()).sqrt();
        assert!((distance - m31.distance_pc.unwrap()).abs() < 1e-8);
        assert!(distance > 700000. && distance < 900000.);
        assert!(d.galaxy_extent_pc > 400e6);
    }
    #[test]
    fn orion_keeps_betelgeuse_and_other_bright_stars_as_explicit_uncertain_estimates() {
        let d = shared().unwrap();
        let p = d.patterns.iter().find(|p| p.id == "ori").unwrap();
        assert_eq!(
            p.vertices
                .iter()
                .filter(|v| v.distance_pc.is_some())
                .count(),
            7
        );
        assert_eq!(
            p.vertices
                .iter()
                .filter(|v| v.pattern_position(true).is_some())
                .count(),
            21
        );
        for id in ["27989", "24436", "25930", "26311", "26727", "27366"] {
            let v = p.vertices.iter().find(|v| v.source_id == id).unwrap();
            assert!(v.position().is_none());
            assert!(v.pattern_position(false).is_none());
            assert!(v.pattern_position(true).is_some());
            assert!(v.pattern_estimate_lower_pc.unwrap() < v.pattern_estimate_pc.unwrap());
            assert!(v.pattern_estimate_upper_pc.unwrap() > v.pattern_estimate_pc.unwrap());
        }
        assert!(
            p.vertices
                .iter()
                .find(|v| v.source_id == "28716")
                .unwrap()
                .pattern_position(true)
                .is_none()
        );
    }
    #[test]
    fn corrupted_product_is_rejected_before_display() {
        let tmp = tempfile::tempdir().unwrap();
        fs::write(
            tmp.path().join("patterns.json"),
            b"untrusted damaged product",
        )
        .unwrap();
        fs::write(
            tmp.path().join("manifest.json"),
            br#"{"format":"starmaps.sky-layers.v1","files":{"patterns.json":"bad-hash"}}"#,
        )
        .unwrap();
        assert!(
            load(tmp.path())
                .err()
                .unwrap()
                .to_string()
                .contains("hash mismatch")
        );
    }
}
