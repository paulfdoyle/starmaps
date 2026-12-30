//! Verified observations, conservatively placed as image light in the 3D map.
use eframe::egui::{self, Color32, Pos2, Rect, Vec2};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::{HashMap, HashSet},
    path::{Component, Path, PathBuf},
    sync::mpsc,
    time::{Duration, Instant},
};
#[path = "galaxy_images_overview.rs"]
mod overview;
#[path = "galaxy_images_volume.rs"]
mod volume;
#[path = "galaxy_images_lod.rs"]
mod lod;
#[path = "galaxy_image_thumbnails.rs"]
mod thumbnails;
#[path = "galaxy_image_shape_cache.rs"]
mod shape_cache;
#[path = "galaxy_images_surface.rs"]
mod surface;
#[path = "galaxy_images_index.rs"]
mod index;
#[path = "galaxy_images_reconnect.rs"]
mod reconnect;
#[path = "galaxy_images_stress.rs"]
pub(crate) mod stress;
#[path = "galaxy_images_downloaded_stress.rs"]
pub(crate) mod downloaded_stress;
#[path = "galaxy_images_loading_stress.rs"]
pub(crate) mod loading_stress;
pub(crate) use volume::inspection_camera;
pub fn release_gpu_cache(resources:&mut eframe::egui_wgpu::CallbackResources){lod::gpu::release_cache(resources);}

struct Hit {
    pgc: u64,
    points: [Pos2; 4],
    area: f32,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Candidate {
    /// Legacy field name: HECATE uses PGC; SGA uses internal 2^62 + SGA_ID.
    /// The tagged number must never be shown as a scientific PGC identifier.
    pub pgc: u64,
    /// Exact reviewed PGC link, distinct from the internal image render key.
    pub native_pgc: Option<u64>,
    pub ra: f64,
    pub dec: f64,
    /// The caller's unmodified world units (pc or Mpc); absent in sky-only records.
    pub distance: Option<f64>,
    pub units: &'static str,
    pub semi_major_arcmin: f64,
}
impl Candidate {
    pub fn from_object(o: &starmaps_app::sky_layers::Object) -> Option<Self> {
        if !matches!(o.catalogue_id.as_str(), "hecate-v1.1" | "sga-2020") || o.kind != "galaxy" {
            return None;
        }
        if o.catalogue_id == "sga-2020" {
            let id = o.source_id.parse::<u64>().ok()?;
            if id >= (1_u64 << 62) { return None; }
            let diameter = o.measurements["D26"].as_f64().filter(|v| *v > 0.)
                .or_else(||o.measurements["D25_LEDA"].as_f64().filter(|v| *v > 0.))?;
            return Some(Self {pgc:(1_u64<<62)+id,
                native_pgc:o.measurements["_linked_distance"].is_object().then(||o.measurements["PGC"].as_u64()).flatten(),
                ra:o.ra_deg,dec:o.dec_deg,distance:o.distance_pc,units:"pc",
                semi_major_arcmin:diameter*0.5});
        }
        Some(Self {
            pgc: o.source_id.parse().ok()?,
            native_pgc: o.source_id.parse().ok(),
            ra: o.ra_deg,
            dec: o.dec_deg,
            distance: o.distance_pc,
            units: "pc",
            semi_major_arcmin: o.measurements["R1"]
                .as_str()
                .and_then(|s| s.parse().ok())
                .unwrap_or(f64::NAN),
        })
    }
    pub fn image_fov_deg(&self)->f64 {
        if self.pgc>=(1_u64<<62) {(2.*self.semi_major_arcmin*1.25/60.).max(0.001)}
        else {(2.*self.semi_major_arcmin*1.4/60.).max(0.01)}
    }
    pub fn centre(&self, sky: bool) -> Option<[f64; 3]> {
        let line = starmaps_core::icrs_direction(Some(self.ra), Some(self.dec))?;
        if sky {
            Some(line)
        } else {
            self.distance
                .filter(|d| d.is_finite() && *d > 0.)
                .map(|d| line.map(|v| v * d))
        }
    }
    /// Tangent-plane source pixels, north up/east left, centred at native position.
    pub fn corners(&self, fov: f64, sky: bool) -> Option<[[f64; 3]; 4]> {
        let centre = self.centre(sky)?;
        let a = self.ra.to_radians();
        let d = self.dec.to_radians();
        let east = [-a.sin(), a.cos(), 0.];
        let north = [-d.sin() * a.cos(), -d.sin() * a.sin(), d.cos()];
        let radius = if sky { 1. } else { self.distance? } * (fov.to_radians() * 0.5).tan();
        Some([(1., 1.), (-1., 1.), (-1., -1.), (1., -1.)].map(|(e, n)| {
            std::array::from_fn(|k| centre[k] + radius * (east[k] * e + north[k] * n))
        }))
    }
}

/// Angular image framing comes from the same verified native HECATE row;
/// positions/distances always come from the currently selected catalogue cache.
pub fn native_candidates(
    data: &starmaps_app::extragalactic_catalogue::Data,
    filter: &starmaps_app::extragalactic_catalogue::Filter,
) -> Vec<Candidate> {
    if !matches!(data.source.source.as_str(), "hecate" | "sga") {
        return vec![];
    }
    let Ok(objects) = starmaps_app::sky_layers::shared() else {
        return vec![];
    };
    // Image browsing also includes native sky-only records. A photograph does
    // not supply their missing distance; centre(false) still holds them out.
    let indices = data
        .rows
        .iter()
        .enumerate()
        .filter(|(_, row)| filter.metadata_matches(row) && row.direction().is_some())
        .filter_map(|(i, row)| row.id.parse::<u64>().ok().map(|p| (p + if data.source.source=="sga" {1_u64<<62}else{0}, i)))
        .collect::<HashMap<_, _>>();
    objects
        .objects
        .iter()
        .filter(|o|o.catalogue_id==if data.source.source=="sga" {"sga-2020"}else{"hecate-v1.1"})
        .filter_map(|o| {
            let mut c = Candidate::from_object(o)?;
            let row = &data.rows[*indices.get(&c.pgc)?];
            if row.ra != c.ra || row.dec != c.dec {
                return None;
            }
            c.distance = row.position().map(|_| row.distance);
            c.units = "Mpc";
            Some(c)
        })
        .collect()
}
#[derive(Clone, Debug, Deserialize, serde::Serialize, PartialEq)]
pub struct Receipt {
    format: String,
    pub pgc: u64,
    catalogue_id: String,
    pub ra_deg: f64,
    pub dec_deg: f64,
    pub distance_mpc: Option<f64>,
    pub fov_deg: f64,
    projection: String,
    north_up_east_left: bool,
    image_path: String,
    pub image_sha256: String,
    bytes: u64,
    pub credit: String,
    pub policy_url: String,
    pub license_url: String,
    pub url: String,
    pub band: String,
    pub processing: String,
    qa: Value,
    native_catalogue_sha256: String,
    provider: String,
    native_row: Value,
}
fn observed_corners(
    c: &Candidate,
    fov: f64,
    provider: &str,
    pixels: f64,
    sky: bool,
) -> Option<[[f64; 3]; 4]> {
    let centre = c.centre(sky)?;
    let a = c.ra.to_radians();
    let d = c.dec.to_radians();
    let east = [-a.sin(), a.cos(), 0.];
    let north = [-d.sin() * a.cos(), -d.sin() * a.sin(), d.cos()];
    // Checked against real FITS headers: Legacy supplies TAN pixel scale;
    // HiPS2FITS supplies angular FOV and uses CRPIX=(256,256).
    let half = if matches!(provider, "legacy" | "sga") {
        fov.to_radians() / 2.
    } else {
        (fov.to_radians() / 2.).tan()
    };
    let shift = if provider == "dss2" {
        half / pixels
    } else {
        0.
    };
    let radial = if sky { 1. } else { c.distance? };
    Some([(1., 1.), (-1., 1.), (-1., -1.), (1., -1.)].map(|(e, n)| {
        std::array::from_fn(|k| {
            centre[k] + radial * ((half * e - shift) * east[k] + (half * n + shift) * north[k])
        })
    }))
}
struct Loaded {
    candidate: Candidate,
    receipt: Receipt,
    rgba: Vec<u8>,
    size: [usize; 2],
    model: Vec<volume::Point>,
    source: std::sync::Arc<lod::Source>,
    model_limit: usize,
}
struct Cached {
    receipt: Receipt,
    texture: egui::TextureHandle,
    thumbnail: Option<egui::TextureHandle>,
    used: u64,
    model: Vec<volume::Point>,
    source: std::sync::Arc<lod::Source>,
    model_limit: usize,
}
type Finished = mpsc::Receiver<Vec<(Candidate, Result<Loaded, String>)>>;
pub struct State {
    pub enabled: bool,
    pub show_markers: bool,
    pub all_images: bool,
    /// Integrated-map requests are bounded independently of the gallery.
    pub detail_batch_limit: usize,
    pub point_budget: usize,
    volume_centres: HashMap<u64, [f64; 3]>,
    pub(crate) comparison_points: bool,
    integrated_dense: bool,
    integrated_readable: bool,
    dense_requests: HashMap<u64,usize>,
    protected_images: HashMap<u64, Instant>,
    image_arrivals: HashMap<u64, Instant>,
    drawn_surfaces: usize,
    atlas_pgcs: HashSet<u64>,
    enlarge_unresolved: bool,
    pub error: String,
    control: PathBuf,
    store: Option<PathBuf>,
    known_pgcs: Option<HashSet<u64>>,
    status: Value,
    last_probe: Instant,
    index_probe: Option<index::Probe>,
    pub poll_ms: f64,
    pending: Option<Finished>,
    priority_pending: Option<(u64, Finished)>,
    pending_epoch: u64,
    priority_epoch: u64,
    load_epoch: std::sync::Arc<std::sync::atomic::AtomicU64>,
    retired_loads: Vec<Finished>,
    volumes: reconnect::Watch,
    cached: HashMap<u64, Cached>,
    retry: HashMap<u64, Instant>,
    tick: u64,
    pub checks: Vec<Value>,
    drawn_images: usize,
    thumbnail_pgcs: HashSet<u64>,
    overview: overview::Overview,
    hits: Vec<Hit>,
    detail_pgc: Option<u64>,
    drawn_points: usize,
    render_ms: f64,
    lod: lod::Cache,
    cache_revision: u64,
    drawn_proxies: usize,
}
impl Default for State {
    fn default() -> Self {
        Self {
            enabled: true,
            show_markers: true,
            all_images: false,
            detail_batch_limit: 24,
            point_budget: volume::FRAME_POINTS,
            volume_centres: HashMap::new(),
            comparison_points: false,
            integrated_dense: false,
            integrated_readable: false,
            dense_requests: HashMap::new(),
            protected_images: HashMap::new(),
            image_arrivals: HashMap::new(),
            drawn_surfaces: 0,
            atlas_pgcs: HashSet::new(),
            enlarge_unresolved: true,
            error: String::new(),
            control: starmaps_app::repository().join("datasets/galaxy-images"),
            store: None,
            known_pgcs: None,
            status: Value::Null,
            last_probe: Instant::now() - Duration::from_secs(10),
            index_probe: None,
            poll_ms: 0.,
            pending: None,
            priority_pending: None,
            pending_epoch: 0,
            priority_epoch: 0,
            load_epoch: Default::default(),
            retired_loads: Vec::new(),
            volumes: Default::default(),
            cached: HashMap::new(),
            retry: HashMap::new(),
            tick: 0,
            checks: vec![],
            drawn_images: 0,
            thumbnail_pgcs: Default::default(),
            overview: Default::default(),
            hits: vec![],
            detail_pgc: None,
            drawn_points: 0,
            render_ms: 0.,
            lod: Default::default(),
            cache_revision: 0,
            drawn_proxies: 0,
        }
    }
}
#[cfg(test)]
fn load(store: &Path, candidate: &Candidate) -> anyhow::Result<Loaded> {
    load_with_points(store, candidate, volume::PREVIEW_POINTS)
}
struct ValidatedObservation {
    receipt: Receipt,
    receipt_sha256: String,
    bytes: Vec<u8>,
    store: PathBuf,
}
fn validated_observation(store: &Path, candidate: &Candidate) -> anyhow::Result<ValidatedObservation> {
    use anyhow::{Context, ensure};
    let sga = candidate.pgc >= (1_u64 << 62);
    let sga_store = starmaps_app::repository().join("datasets/sga-2020/objects-manifest.json");
    let sga_path;
    let store = if sga {
        let m: Value = serde_json::from_slice(&std::fs::read(sga_store)?)?;
        sga_path = starmaps_app::catalogue_path(m["path"].as_str().context("Missing SGA store")?).parent().context("Invalid SGA store")?.to_path_buf();
        sga_path.as_path()
    } else { store };
    let path = store
        .join("verified")
        .join((candidate.pgc / 1024).to_string())
        .join(format!("{}.json", candidate.pgc));
    ensure!(
        std::fs::metadata(&path)?.len() < 128 * 1024,
        "Observation receipt exceeds cap"
    );
    let receipt_bytes = std::fs::read(path)?;
    let receipt_sha256 = starmaps_app::extragalactic::hash(&receipt_bytes);
    let r: Receipt = serde_json::from_slice(&receipt_bytes)?;
    ensure!(
        r.format == "starmaps.galaxy-observation.v1"
            && r.catalogue_id == if sga { "sga-2020" } else { "hecate-v1.1" }
            && r.pgc == candidate.pgc,
        "Observation identity mismatch"
    );
    ensure!(
        (r.ra_deg - candidate.ra).abs() < 1e-10 && (r.dec_deg - candidate.dec).abs() < 1e-10,
        "Observation registration differs from native position"
    );
    ensure!(
        r.projection == "TAN"
            && r.north_up_east_left
            && r.fov_deg.is_finite()
            && r.fov_deg > 0.
            && r.fov_deg < 30.,
        "Unsupported observation registration"
    );
    ensure!(
        r.native_catalogue_sha256 == if sga {
            "f5af6dd009bb69bd46f305a3fe330f4d4213171fb68ff7fc7cd7f69ba9438ef5"
        } else { "5fdac28e04939c815ce3ddca2307ab26546255dd7526ec34a902908e9556fa7f" },
        "Native source changed"
    );
    ensure!(
        !r.credit.is_empty()
            && r.policy_url.starts_with("https://")
            && r.license_url.starts_with("https://"),
        "Missing image provenance"
    );
    ensure!(
        if sga {r.provider == "sga"} else {matches!(r.provider.as_str(), "legacy" | "dss2")},
        "Unknown observation provider"
    );
    if sga {
        ensure!(r.native_row["SGA_ID"].as_u64().and_then(|id|id.checked_add(1_u64<<62))==Some(candidate.pgc)
            && r.url.starts_with("https://portal.nersc.gov/project/cosmo/data/sga/2020/data/")
            && r.url.ends_with("-largegalaxy-image-grz.jpg")
            && r.qa["wcs_roundtrip_error_pixels"].as_f64().is_some_and(|v|v>=0.&&v<=1e-5),
            "Invalid SGA native identity or observed-image/WCS provenance");
    }
    let p = Path::new(&r.image_path);
    ensure!(
        p.starts_with("images")
            && p.components().all(|c| matches!(c, Component::Normal(_)))
            && p.extension().is_some_and(|s| s == "jpg"),
        "Unsafe image path"
    );
    let p = store.join(p).canonicalize()?;
    ensure!(
        p.starts_with(store.join("images").canonicalize()?),
        "Image escaped cache"
    );
    ensure!(
        std::fs::metadata(&p)?.len() == r.bytes && r.bytes <= 4 * 1024 * 1024,
        "Image size changed"
    );
    let bytes = std::fs::read(p)?;
    ensure!(
        starmaps_app::extragalactic::hash(&bytes) == r.image_sha256,
        "Image checksum changed"
    );
    Ok(ValidatedObservation { receipt:r, receipt_sha256, bytes, store:store.to_path_buf() })
}
fn load_with_points(store: &Path, candidate: &Candidate, count: usize) -> anyhow::Result<Loaded> {
    let _activity=starmaps_app::user_activity::UserActivity::begin("Loading the requested galaxy observation");
    let selected = count == volume::DETAIL_POINTS;
    if selected {starmaps_app::launch_diagnostics::event("selected_galaxy_source_read_start",None);}
    let verified = validated_observation(store, candidate)?;
    let original = verified.store.join(&verified.receipt.image_path);
    if selected {starmaps_app::launch_diagnostics::event("selected_galaxy_source_verified",Some(&original));}
    let loaded = decode_observation(candidate, verified.receipt, &verified.bytes, count)?;
    if selected {starmaps_app::launch_diagnostics::event("selected_galaxy_model_ready",Some(&original));}
    Ok(loaded)
}
fn load_prepared_atlas(c:&Candidate,count:usize)->anyhow::Result<Loaded>{
    use anyhow::{Context,ensure};
    let root=starmaps_app::repository().join("datasets/galaxy_atlas");
    let(g,guide)=starmaps_app::extragalactic::load_single_guide(&root,c.pgc)?;
    ensure!((g.ra_deg-c.ra).abs()<1e-10&&(g.dec_deg-c.dec).abs()<1e-10,"Prepared model registration differs from native position");
    let spec=&guide.spec;
    let observation=g.details.observations.iter().find(|o|o.sha256==spec.source_image_sha256&&o.path==spec.texture.rgb_path).context("Missing attributed model source")?;
    let r=Receipt{format:"starmaps.prepared-atlas-volume.v1".into(),pgc:c.pgc,catalogue_id:"hecate-v1.1".into(),ra_deg:g.ra_deg,dec_deg:g.dec_deg,
        distance_mpc:Some(g.distance_mpc),fov_deg:g.fov_deg,projection:"TAN".into(),north_up_east_left:true,image_path:observation.path.clone(),
        image_sha256:observation.sha256.clone(),bytes:0,credit:spec.credit.clone(),policy_url:observation.policy_url.clone(),license_url:spec.license_url.clone(),
        url:observation.url.clone(),band:observation.band.clone(),processing:"Validated registered survey photograph preview; depth unknown".into(),qa:json!({"prepared_atlas":true}),
        native_catalogue_sha256:"5fdac28e04939c815ce3ddca2307ab26546255dd7526ec34a902908e9556fa7f".into(),provider:"prepared-atlas".into(),native_row:serde_json::from_str(&g.native_json)?};
    let mut r=r;
    if starmaps_app::extragalactic_structure::disc(c.native_pgc.unwrap_or(c.pgc)).is_some(){r.qa["structure_profile_pgc"]=json!(c.native_pgc.unwrap_or(c.pgc));}
    // Use the registered photograph directly, including prepared Local Group
    // guides. Do not feed it through the old morphology/inclination deprojection.
    let (rgba,size)=if count>volume::PREVIEW_POINTS {
        let detail=starmaps_app::extragalactic_mesh::detail(&root,&guide.spec)?;
        (detail.rgba,detail.size)
    }else{(guide.preview_rgba,[starmaps_app::extragalactic::THUMB_SIZE as usize; 2])};
    let (model, proxy) = shape_cache::sample(c, &r, &rgba, size, count);
    let source = lod::Source::from_image(&model, &r, proxy);
    Ok(Loaded { candidate: c.clone(), receipt: r, rgba,
        size, model, source, model_limit: count })
}
fn decode_observation(candidate: &Candidate, r: Receipt, bytes: &[u8], count: usize) -> anyhow::Result<Loaded> {
    use anyhow::{Context, ensure};
    let sga = candidate.pgc >= (1_u64 << 62);
    let image = image::load_from_memory_with_format(&bytes, image::ImageFormat::Jpeg)?.into_rgba8();
    ensure!(
        matches!(image.width(), 512 | 1024)
            && image.width() == image.height()
            && r.qa["width"].as_u64() == Some(image.width() as u64),
        "Image dimensions changed"
    );
    let background = r.qa["alpha_background"]
        .as_f64()
        .context("Missing alpha background")?;
    let noise = r.qa["alpha_noise"]
        .as_f64()
        .context("Missing alpha noise")?;
    ensure!(
        background.is_finite() && noise.is_finite() && noise >= 1.,
        "Invalid image alpha statistics"
    );
    let size = image.width() as usize;
    let mut rgba = image.into_raw();
    for pixel in rgba.chunks_exact_mut(4) {
        // RGB is unchanged. Alpha only suppresses measured sky background.
        let signal = *pixel[..3].iter().max().unwrap() as f64 - background - 1.5 * noise;
        pixel[3] = (255. * (signal / (6. * noise)).clamp(0., 1.)).round() as u8;
    }
    // A native D25 aperture suppresses surrounding sky; it never creates RGB.
    let native_number = |key: &str| {
        r.native_row[key]
            .as_str()
            .and_then(|s| s.parse::<f64>().ok())
            .or_else(||r.native_row[key].as_f64())
            .filter(|v| v.is_finite())
    };
    let r1 = if sga { native_number("D26").filter(|v| *v>0.).or_else(||native_number("D25_LEDA")).map(|v|v*0.5) } else { native_number("R1") };
    if let Some(r1) = r1.filter(|v| *v > 0.) {
        let pa = native_number("PA");
        // SGA's observed orientation stays in its pixels. A circular D26
        // aperture avoids imposing an interpretation of its PA convention.
        let r2 = if sga {None} else {native_number("R2")}.filter(|v| *v > 0.);
        let half = if matches!(r.provider.as_str(), "legacy" | "sga") {
            r.fov_deg.to_radians() / 2.
        } else {
            (r.fov_deg.to_radians() / 2.).tan()
        };
        let shift = if r.provider == "dss2" {
            half / size as f64
        } else {
            0.
        };
        let major_radius = (r1 / 60.).to_radians().tan();
        let minor_radius = r2
            .map(|v| (v / 60.).to_radians().tan())
            .unwrap_or(major_radius);
        for (y, row) in rgba.chunks_exact_mut(size * 4).enumerate() {
            for (x, pixel) in row.chunks_exact_mut(4).enumerate() {
                let east = (1. - 2. * (x as f64 + 0.5) / size as f64) * half - shift;
                let north = (1. - 2. * (y as f64 + 0.5) / size as f64) * half + shift;
                let radius = if let Some(pa) = pa.filter(|_| r2.is_some()) {
                    let p = pa.to_radians();
                    ((east * p.sin() + north * p.cos()).powi(2) / major_radius.powi(2)
                        + (east * p.cos() - north * p.sin()).powi(2) / minor_radius.powi(2))
                    .sqrt()
                } else {
                    east.hypot(north) / major_radius
                };
                pixel[3] = (pixel[3] as f64 * ((1.3 - radius) / 0.3).clamp(0., 1.)).round() as u8;
            }
        }
    }
    let mut r=r;
    if starmaps_app::extragalactic_structure::disc(candidate.native_pgc.unwrap_or(candidate.pgc)).is_some(){r.qa["structure_profile_pgc"]=json!(candidate.native_pgc.unwrap_or(candidate.pgc));}
    let (model, proxy) = shape_cache::sample(candidate, &r, &rgba, [size, size], count);
    let source = lod::Source::from_image(&model, &r, proxy);
    Ok(Loaded {
        source,
        model,
        model_limit: count,
        candidate: candidate.clone(),
        receipt: r,
        rgba,
        size: [size, size],
    })
}
const IMAGE_CACHE_BUDGET:usize=256*1024*1024;
impl Cached {
    fn estimated_bytes(&self)->usize {
        let bytes=|t:&egui::TextureHandle|{let [w,h]=t.size();w*h*4};
        bytes(&self.texture)+self.thumbnail.as_ref().map_or(0,bytes)
            + self.model.capacity()*std::mem::size_of::<volume::Point>() + self.source.cached_bytes()
    }
}
impl State {
    fn resident_image_bytes(&self)->usize {self.cached.values().map(Cached::estimated_bytes).sum()}
    pub fn cached_bytes(&self)->usize {self.resident_image_bytes()+self.overview.cached_bytes()+self.lod.cached_bytes()}
    pub fn uses_gpu_cache(&self)->bool {self.drawn_proxies>0}
    pub fn release_cache(&mut self) {
        self.load_epoch.fetch_add(1, std::sync::atomic::Ordering::AcqRel);
        self.retire_image_loads();
        self.index_probe=None;self.cached=HashMap::new();self.overview=Default::default();
        self.lod=Default::default();self.retry.clear();self.hits.clear();self.checks.clear();
        self.thumbnail_pgcs.clear();self.protected_images.clear();self.image_arrivals.clear();self.last_probe=Instant::now()-Duration::from_secs(10);
    }
    fn pump_overview(&mut self,ctx:&egui::Context,candidates:&[Candidate]){
        if self.all_images {
            if let (Some(store),Some(known))=(&self.store,&self.known_pgcs){
                self.overview.pump(ctx,store,candidates,known);
            }
        }
    }
    pub fn poll(&mut self, ctx: &egui::Context) {
        let started=Instant::now();
        self.poll_inner(ctx);
        self.poll_ms=started.elapsed().as_secs_f64()*1000.;
    }
    fn poll_inner(&mut self, ctx:&egui::Context) {
        self.poll_reconnect(ctx);
        if let Some(result)=self.index_probe.as_ref().and_then(|p|p.receive.try_recv().ok()) {
            let probe=self.index_probe.take().unwrap();
            if let Some(next)=result {
                let changed=self.known_pgcs!=next.known;
                let old=index::Snapshot {
                    known:std::mem::replace(&mut self.known_pgcs,next.known),
                    store:std::mem::replace(&mut self.store,next.store),
                    status:std::mem::replace(&mut self.status,next.status),
                };
                if changed {self.cache_revision=self.cache_revision.wrapping_add(1);}
                let _=probe.retire.send(old);
            }
        }
        if self.index_probe.is_none() && self.last_probe.elapsed()>Duration::from_secs(5) {
            self.last_probe=Instant::now();
            self.index_probe=Some(index::Probe::start(self.control.clone(),ctx.clone()));
        }
        let mut completed = vec![];
        let epoch = self.load_epoch.load(std::sync::atomic::Ordering::Acquire);
        if let Some(p) = &self.pending {
            match p.try_recv() {
                Ok(results) => {
                    self.pending = None;
                    if self.pending_epoch == epoch { completed.extend(results); }
                }
                Err(mpsc::TryRecvError::Disconnected) => self.pending = None,
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }
        if let Some((_, p)) = &self.priority_pending {
            match p.try_recv() {
                Ok(results) => {
                    self.priority_pending = None;
                    if self.priority_epoch == epoch { completed.extend(results); }
                }
                Err(mpsc::TryRecvError::Disconnected) => self.priority_pending = None,
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }
        for (c, result) in completed {
            match result {
                Ok(loaded) => {
                    // An older background preview must not replace the
                    // selected galaxy's newer dense result.
                    if self.cached.get(&c.pgc)
                        .is_some_and(|a| a.model_limit > loaded.model_limit && a.receipt == loaded.receipt) {
                        continue;
                    }
                    self.cache_revision = self.cache_revision.wrapping_add(1);
                    let incoming=loaded.size[0]*loaded.size[1]*4*if self.thumbnail_pgcs.contains(&c.pgc) || self.detail_pgc == Some(c.pgc) {2}else{1}
                        + loaded.model.capacity()*std::mem::size_of::<volume::Point>() + loaded.source.cached_bytes();
                    while !self.cached.is_empty() && ((self.cached.len()>=192&&!self.cached.contains_key(&c.pgc))
                        || self.resident_image_bytes()-self.cached.get(&c.pgc).map_or(0,Cached::estimated_bytes)+incoming>IMAGE_CACHE_BUDGET) {
                        let victim = self.cached.iter()
                            .filter(|(id, _)| **id != c.pgc && Some(**id) != self.detail_pgc
                                && !self.protected_images.contains_key(id))
                            .min_by_key(|(_, cached)| cached.used).map(|(&id, _)| id);
                        let Some(victim) = victim else { break; };
                        self.cached.remove(&victim);
                        self.image_arrivals.remove(&victim);
                    }
                    if (self.cached.len()>=192 && !self.cached.contains_key(&c.pgc)) || self.resident_image_bytes().saturating_sub(self.cached.get(&c.pgc).map_or(0,Cached::estimated_bytes)) + incoming > IMAGE_CACHE_BUDGET {
                        // Never blank a visible image to admit its replacement.
                        self.retry.insert(c.pgc, Instant::now()+Duration::from_secs(2));
                        continue;
                    }
                    self.image_arrivals.entry(c.pgc).or_insert_with(Instant::now);
                    let texture = ctx.load_texture(
                        format!("observed-galaxy-{}", loaded.candidate.pgc),
                        egui::ColorImage::from_rgba_unmultiplied(loaded.size, &loaded.rgba),
                        egui::TextureOptions::LINEAR,
                    );
                    let thumbnail = (self.thumbnail_pgcs.contains(&c.pgc) || self.detail_pgc == Some(c.pgc)).then(|| {
                        let mut original = loaded.rgba.clone();
                        for pixel in original.chunks_exact_mut(4) {
                            pixel[3] = 255;
                        }
                        ctx.load_texture(
                            format!("original-cutout-{}", c.pgc),
                            egui::ColorImage::from_rgba_unmultiplied(loaded.size, &original),
                            egui::TextureOptions::LINEAR,
                        )
                    });
                    self.cached.insert(
                        c.pgc,
                        Cached {
                            source: loaded.source,
                            model_limit: loaded.model_limit,
                            model: loaded.model,
                            receipt: loaded.receipt,
                            texture,
                            thumbnail,
                            used: self.tick,
                        },
                    );
                    self.retry.remove(&c.pgc);
                    if self.detail_pgc == Some(c.pgc) { self.error.clear(); }
                }
                Err(error) => {
                    self.retry
                        .insert(c.pgc, Instant::now() + Duration::from_secs(30));
                    if !error.contains("No such file") {
                        self.error = error;
                    }
                }
            }
        }
        if self.pending.is_some() || self.priority_pending.is_some() || !self.retry.is_empty() {
            // Idle windows must wake up to receive completions and retry a
            // failed selected photo without requiring mouse movement.
            ctx.request_repaint_after(reconnect::INTERVAL);
        }
    }
    pub fn controls(&mut self, ui: &mut egui::Ui) {
        self.poll(ui.ctx());
        ui.checkbox(&mut self.enabled, "Photo-coloured 3D shapes / sky images");
        ui.checkbox(
            &mut self.show_markers,
            "Catalogue markers without displayed images",
        );
        if self.enabled {
            ui.checkbox(
                &mut self.enlarge_unresolved,
                "Enlarge unresolved galaxy shapes",
            );
        }
        ui.small(format!(
            "{} survey images verified · {} resident",
            self.status["verified_images"].as_u64().unwrap_or(0),
            self.cached.len()
        ));
        ui.small(format!("{} SGA-2020 observed mosaics verified",self.status["sga"]["verified_images"].as_u64().unwrap_or(0)));
        if self.all_images {
            ui.small(format!(
                "{} atlas thumbnails ready · {} loading · no galaxy-count cutoff",
                self.overview.entries.len(),
                self.overview.pending()
            ));
        }
        ui.small("HECATE and SGA follow their photographic outlines and colours. Only a small line-of-sight thickness is estimated in 3D. Photographs stay in sky views and the inspector.");
        if !self.show_markers {
            ui.small("Catalogue-only markers hidden; all records remain searchable.");
        }
        if self.enlarge_unresolved {
            ui.small(
                "Image glyphs may be enlarged to 6 px; catalogue centres/distances stay fixed.",
            );
        }
        if self.status["phase"] == "provider_backoff" {
            ui.small("Image service cooldown · verified images remain available");
        }
        if !self.error.is_empty() {
            ui.small(&self.error);
        }
    }
    pub fn available(&self, pgc: u64) -> bool {
        self.cached.contains_key(&pgc) || self.atlas_pgcs.contains(&pgc) || self.known_pgcs
            .as_ref()
            .is_some_and(|ids| ids.contains(&pgc))
    }
    pub fn use_prepared_atlas(&mut self,ids:impl Iterator<Item=u64>){self.atlas_pgcs=ids.collect();}
    pub fn model_cached(&self,id:u64)->bool{self.cached.contains_key(&id)}
    /// Navigation can proceed with background photographs still loading.
    /// A selected object's own bounded priority slot remains part of readiness.
    pub fn foreground_ready(&self)->bool {
        !self.enabled || self.detail_pgc.is_none_or(|id|
            (self.cached.contains_key(&id)||self.retry.contains_key(&id))
            && self.priority_pending.as_ref().is_none_or(|(pending,_)|*pending!=id))
    }
    #[cfg(test)]
    pub fn visual_ready(&self)->bool { !self.enabled || (self.protected_images.keys().all(|id| self.cached.contains_key(id) || self.retry.contains_key(id)) && self.priority_pending.is_none() && self.pending.is_none()) }
    pub fn extent(&self, candidates: &[Candidate]) -> Option<f64> {
        candidates
            .iter()
            .filter(|c| self.available(c.pgc))
            .filter_map(|c| c.distance)
            .filter(|d| d.is_finite() && *d > 0.)
            .max_by(f64::total_cmp)
    }
    pub fn atlas_summary(&self) -> String {
        format!(
            "{} survey images in view · {}/{} atlas thumbnails ready",
            self.drawn_images,
            self.overview.entries.len(),
            self.known_pgcs.as_ref().map_or(0, HashSet::len)
        )
    }
    pub fn pick(&self, p: Pos2) -> Option<u64> {
        self.hits
            .iter()
            .filter(|hit| {
                let centre = Pos2::new(
                    hit.points.iter().map(|p| p.x).sum::<f32>() / 4.,
                    hit.points.iter().map(|p| p.y).sum::<f32>() / 4.,
                );
                let width = hit.points[0]
                    .distance(hit.points[1])
                    .max(hit.points[1].distance(hit.points[2]));
                if width < 24. && p.distance(centre) <= 6. {
                    return true;
                }
                if hit.area <= 1e-8 || !Rect::from_points(&hit.points).contains(p) {
                    return false;
                }
                let mut positive = false;
                let mut negative = false;
                for k in 0..4 {
                    let a = hit.points[k];
                    let b = hit.points[(k + 1) % 4];
                    let cross = (b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x);
                    positive |= cross > 0.001;
                    negative |= cross < -0.001;
                }
                !(positive && negative)
            })
            .min_by(|a, b| a.area.total_cmp(&b.area))
            .map(|h| h.pgc)
    }
    /// Read only sealed local observations for the current browser page.
    pub fn request_thumbnails(&mut self, candidates: &[Candidate]) {
        self.thumbnail_pgcs = candidates.iter().map(|c| c.pgc).collect();
        for (&pgc, asset) in &mut self.cached {
            if !self.thumbnail_pgcs.contains(&pgc) && self.detail_pgc != Some(pgc) {
                asset.thumbnail = None;
            }
        }
        let wanted = candidates
            .iter()
            .filter(|c| {
                self.available(c.pgc)
                    && self
                        .cached
                        .get(&c.pgc)
                        .is_none_or(|a| a.thumbnail.is_none())
                    && self.retry.get(&c.pgc).is_none_or(|t| Instant::now() >= *t)
            })
            .take(24)
            .cloned()
            .collect::<Vec<_>>();
        self.load_requested(wanted, false);
    }
    pub fn thumbnail(&mut self, ui: &mut egui::Ui, c: &Candidate, width: f32) -> bool {
        if let Some(asset) = self
            .cached
            .get_mut(&c.pgc)
            .filter(|a| a.thumbnail.is_some())
        {
            self.tick += 1;
            asset.used = self.tick;
            let clicked = ui
                .add(
                    egui::Image::new((asset.thumbnail.as_ref().unwrap().id(), Vec2::splat(width)))
                        .sense(egui::Sense::click()),
                )
                .on_hover_cursor(egui::CursorIcon::PointingHand)
                .clicked();
            ui.add(
                egui::Label::new(egui::RichText::new(&asset.receipt.credit).size(9.)).truncate(),
            )
            .on_hover_text(&asset.receipt.credit);
            clicked
        } else {
            let (rect, response) = ui.allocate_exact_size(Vec2::splat(width), egui::Sense::click());
            ui.painter().text(
                rect.center(),
                egui::Align2::CENTER_CENTER,
                "Loading verified image…",
                egui::FontId::proportional(11.),
                Color32::LIGHT_GRAY,
            );
            response.clicked()
        }
    }
    fn load_requested(&mut self, mut wanted: Vec<Candidate>, promote: bool) {
        wanted.retain(|c| !self.image_store_missing(c.pgc));
        if wanted.is_empty() { return; }
        // One independent selected-object slot avoids waiting behind a batch
        // of unrelated external image reads. Retargeting reuses this bounded
        // slot once its current read completes; it cannot spawn unbounded jobs.
        let priority = self.detail_pgc.filter(|id| wanted.iter().any(|c| c.pgc == *id));
        if let Some(id) = priority {
            if self.priority_pending.is_some() { return; }
            wanted.retain(|c| c.pgc == id);
        } else if self.pending.is_some() {
            return;
        }
        if priority.is_none() { wanted.truncate(self.detail_batch_limit.max(1)); }
        let store = self.store.clone();
        let control = self.control.clone();
        let detail_pgc = self.detail_pgc;
        let atlas_pgcs=self.atlas_pgcs.clone();
        let dense_requests=self.dense_requests.clone();
        let retained_limits=wanted.iter().filter_map(|c|self.cached.get(&c.pgc).map(|a|(c.pgc,a.model_limit))).collect::<HashMap<_,_>>();
        let epoch = self.load_epoch.load(std::sync::atomic::Ordering::Acquire);
        let live_epoch = self.load_epoch.clone();
        let (send, receive) = mpsc::channel();
        std::thread::spawn(move || {
            let mut result = vec![];
            for c in wanted {
                if live_epoch.load(std::sync::atomic::Ordering::Acquire) != epoch { break; }
                let count=dense_requests.get(&c.pgc).copied().unwrap_or_else(||if detail_pgc == Some(c.pgc) {volume::DETAIL_POINTS} else {volume::PREVIEW_POINTS}).max(retained_limits.get(&c.pgc).copied().unwrap_or(0));
                let loaded = if atlas_pgcs.contains(&c.pgc){load_prepared_atlas(&c,count).map_err(|e|format!("{e:#}"))}else{store
                    .as_ref()
                    .ok_or_else(|| "Image cache not initialized".to_string())
                    .and_then(|s| load_with_points(s, &c, count).map_err(|e| format!("{e:#}")))};
                if live_epoch.load(std::sync::atomic::Ordering::Acquire) != epoch { break; }
                if promote && loaded.is_err() && !control.join("STOP").exists() {
                    let requests = control.join("requests");
                    let _ = std::fs::create_dir_all(&requests);
                    let path = requests.join(format!("{}.json", c.pgc));
                    if !path.exists() {
                        let _ = std::fs::write(path, json!({"pgc":c.pgc}).to_string());
                    }
                }
                result.push((c, loaded));
            }
            let _ = send.send(result);
        });
        if let Some(id) = priority {
            self.priority_epoch = epoch;
            self.priority_pending = Some((id, receive));
        } else {
            self.pending_epoch = epoch;
            self.pending = Some(receive);
        }
    }
    /// Draw registered image light in the map or sky. Returns drawn IDs.
    pub fn draw_integrated(
        &mut self, painter:&egui::Painter, rect:Rect, camera:&starmaps_core::Camera,
        candidates:&[Candidate], centres:HashMap<u64,[f64;3]>,
        project:&dyn Fn([f64;3])->Option<[f64;2]>, selected:Option<u64>,
        readable_images:bool,
    )->HashSet<u64> {
        self.volume_centres=centres;
        self.integrated_dense=true;
        self.integrated_readable=readable_images;
        self.poll(painter.ctx());
        let drawn=self.draw_volumes(painter,rect,camera,candidates,&HashSet::new(),project,selected);
        self.integrated_dense=false;
        self.integrated_readable=false;
        self.dense_requests.clear();
        self.volume_centres.clear();
        drawn
    }
    pub fn draw(
        &mut self,
        painter: &egui::Painter,
        rect: Rect,
        sky: bool,
        camera: &starmaps_core::Camera,
        candidates: &[Candidate],
        represented: &HashSet<u64>,
        project: &dyn Fn([f64; 3]) -> Option<[f64; 2]>,
        selected: Option<u64>,
    ) -> HashSet<u64> {
        self.poll(painter.ctx());
        if !sky {
            return self.draw_volumes(painter, rect, camera, candidates, represented, project, selected);
        }
        self.lod.pause(painter.ctx());
        self.draw_observed_planes(painter,rect,sky,candidates,represented,project,selected)
    }
    fn draw_observed_planes(&mut self,painter:&egui::Painter,rect:Rect,sky:bool,
        candidates:&[Candidate],represented:&HashSet<u64>,project:&dyn Fn([f64;3])->Option<[f64;2]>,selected:Option<u64>)->HashSet<u64>{
        self.detail_pgc = selected;
        self.drawn_points = 0;
        self.thumbnail_pgcs.clear();
        for (&pgc, asset) in &mut self.cached {
            if selected != Some(pgc) { asset.thumbnail = None; }
        }
        self.tick += 1;
        self.checks.clear();
        self.hits.clear();
        self.drawn_images = 0;
        let mut drawn = HashSet::new();
        if !self.enabled {
            return drawn;
        }
        self.pump_overview(painter.ctx(),candidates);
        let sga_replaces = candidates.iter().filter(|c|c.pgc >= (1_u64<<62)
            && (self.cached.contains_key(&c.pgc) || self.overview.entries.contains_key(&c.pgc)))
            .filter_map(|c|c.native_pgc).collect::<HashSet<_>>();
        let mut wanted = vec![];
        let mut visible = vec![];
        for c in candidates {
            if c.native_pgc.is_some_and(|p|represented.contains(&p))
                || (c.pgc < (1_u64<<62) && sga_replaces.contains(&c.pgc)) {
                continue;
            }
            if selected != Some(c.pgc)
                && self
                    .known_pgcs
                    .as_ref()
                    .is_some_and(|ids| !ids.contains(&c.pgc))
            {
                continue;
            }
            if represented.contains(&c.pgc) {
                continue;
            }
            let Some(xy) = c.centre(sky).and_then(project) else {
                continue;
            };
            if !c.semi_major_arcmin.is_finite() || c.semi_major_arcmin <= 0. {
                continue;
            }
            let mini = self.overview.entries.get(&c.pgc);
            let fov = self.cached.get(&c.pgc).map_or_else(
                || mini.map_or(c.image_fov_deg(), |a| a.fov),
                |a| a.receipt.fov_deg,
            );
            let Some(world) = self.cached.get(&c.pgc).map_or_else(
                || {
                    mini.map_or_else(
                        || c.corners(fov, sky),
                        |a| observed_corners(c, fov, &a.provider, a.pixels as f64, sky),
                    )
                },
                |a| {
                    observed_corners(
                        c,
                        fov,
                        &a.receipt.provider,
                        a.receipt.qa["width"].as_u64().unwrap_or(512) as f64,
                        sky,
                    )
                },
            ) else {
                continue;
            };
            let Some(projected) = world
                .iter()
                .map(|&v| project(v))
                .collect::<Option<Vec<_>>>()
            else {
                continue;
            };
            // Enlarge relative offsets in f64 before converting to GUI pixels;
            // tiny distant fields otherwise collapse during f32 subtraction.
            let length = |a: usize, b: usize| {
                (projected[a][0] - projected[b][0]).hypot(projected[a][1] - projected[b][1])
            };
            let width = length(0, 1).max(length(1, 2));
            let area = ((projected[1][0] - projected[0][0]) * (projected[3][1] - projected[0][1])
                - (projected[1][1] - projected[0][1]) * (projected[3][0] - projected[0][0]))
                .abs();
            if !width.is_finite() || !area.is_finite() || width <= 0. || area <= 0. {
                continue;
            }
            let boost = if self.enlarge_unresolved {
                (6. / width).max(1.)
            } else {
                1.
            };
            if width * boost < 2. || (!self.all_images && area * boost * boost < 1.) {
                continue;
            }
            let native_points = projected
                .iter()
                .map(|p| rect.min + Vec2::new(p[0] as f32, p[1] as f32))
                .collect::<Vec<_>>();
            let points = projected
                .iter()
                .map(|p| {
                    rect.min
                        + Vec2::new(
                            (xy[0] + (p[0] - xy[0]) * boost) as f32,
                            (xy[1] + (p[1] - xy[1]) * boost) as f32,
                        )
                })
                .collect::<Vec<_>>();
            // A zoomed/panned galaxy remains visible while any of its image
            // intersects the viewport, even if its catalogue centre is outside.
            if !rect.intersects(Rect::from_points(&points)) {
                continue;
            }
            visible.push((
                if selected == Some(c.pgc) {
                    f64::MAX
                } else {
                    width
                },
                c,
                world,
                points,
                fov,
                native_points,
                boost,
            ));
        }
        // Full-resolution resources remain bounded; atlas thumbnails have no
        // object-count or spatial quota. Every valid on-screen image is drawn.
        visible.sort_by(|a, b| b.0.total_cmp(&a.0).then_with(|| a.1.pgc.cmp(&b.1.pgc)));
        if !self.all_images {
            visible.truncate(96);
        }
        let mut pages = std::collections::BTreeMap::<usize, egui::Mesh>::new();
        let mut details = vec![];
        let mut credits = std::collections::BTreeSet::<String>::new();
        for (rank, (width, c, world, points, fov, native_points, boost)) in
            visible.into_iter().enumerate()
        {
            let detail = !self.all_images || selected == Some(c.pgc) || (rank < 96 && width >= 24.);
            let mut registration = None;
            if let Some(asset) = self.cached.get_mut(&c.pgc).filter(|_| detail) {
                asset.used = self.tick;
                let mut mesh = egui::Mesh::with_texture(asset.texture.id());
                for (i, uv) in [
                    Pos2::new(0., 0.),
                    Pos2::new(1., 0.),
                    Pos2::new(1., 1.),
                    Pos2::new(0., 1.),
                ]
                .iter()
                .enumerate()
                {
                    mesh.vertices.push(egui::epaint::Vertex {
                        pos: points[i],
                        uv: *uv,
                        color: Color32::WHITE,
                    });
                }
                mesh.indices.extend([0, 1, 2, 0, 2, 3]);
                details.push(mesh);
                drawn.insert(c.pgc);
                credits.insert(asset.receipt.credit.clone());
                registration = Some((
                    asset.receipt.provider.clone(),
                    asset.receipt.image_sha256.clone(),
                    "full_resolution",
                ));
            } else {
                if let Some(a) = self.overview.entries.get(&c.pgc) {
                    let mesh = pages.entry(a.page).or_insert_with(|| {
                        egui::Mesh::with_texture(self.overview.pages[a.page].id())
                    });
                    let start = mesh.vertices.len() as u32;
                    for (i, uv) in [
                        a.uv.left_top(),
                        a.uv.right_top(),
                        a.uv.right_bottom(),
                        a.uv.left_bottom(),
                    ]
                    .iter()
                    .enumerate()
                    {
                        mesh.vertices.push(egui::epaint::Vertex {
                            pos: points[i],
                            uv: *uv,
                            color: Color32::WHITE,
                        });
                    }
                    mesh.indices
                        .extend([start, start + 1, start + 2, start, start + 2, start + 3]);
                    drawn.insert(c.pgc);
                    credits.insert(a.credit.clone());
                    registration =
                        Some((a.provider.clone(), a.sha256.clone(), "overview_thumbnail"));
                }
                if detail && self.retry.get(&c.pgc).is_none_or(|t| Instant::now() >= *t) {
                    wanted.push((
                        if selected == Some(c.pgc) {
                            f64::MAX
                        } else {
                            width
                        },
                        c.clone(),
                    ));
                }
            }
            if let Some((provider, hash, lod)) = registration {
                let area = ((points[1].x - points[0].x) * (points[3].y - points[0].y)
                    - (points[1].y - points[0].y) * (points[3].x - points[0].x))
                    .abs();
                self.hits.push(Hit {
                    pgc: c.pgc,
                    points: points.clone().try_into().unwrap(),
                    area,
                });
                if self.checks.len() < 64 || selected == Some(c.pgc) {
                    self.checks.push(json!({"pgc":c.pgc,"render_key":c.pgc,"catalogue_id":if c.pgc>=(1_u64<<62){"sga-2020"}else{"hecate-v1.1"},"native_source_id":if c.pgc>=(1_u64<<62){c.pgc-(1_u64<<62)}else{c.pgc},"reviewed_pgc_link":c.native_pgc,"native_ra_deg":c.ra,"native_dec_deg":c.dec,"native_distance":c.distance,"world_units":c.units,"centre_world":c.centre(sky),"corners_world":world,"native_corners_logical":native_points.iter().map(|p|[p.x,p.y]).collect::<Vec<_>>(),"corners_logical":points.iter().map(|p|[p.x,p.y]).collect::<Vec<_>>(),"display_size_boost":boost,"fov_deg":fov,"provider":provider,"image_sha256":hash,"generated_depth":false,"representation":"registered_observed_plane","image_level_of_detail":lod}));
                }
            }
        }
        for mesh in pages.into_values().chain(details) {
            painter.add(egui::Shape::mesh(mesh));
        }
        if !wanted.is_empty() {
            wanted.sort_by(|a, b| b.0.total_cmp(&a.0));
            wanted.truncate(24);
            self.load_requested(wanted.into_iter().map(|(_, c)| c).collect(), true);
        }
        if !drawn.is_empty() {
            painter.text(
                rect.left_bottom() + Vec2::new(8., -8.),
                egui::Align2::LEFT_BOTTOM,
                "Observed survey image planes · depth unknown · per-image credits in inspector",
                egui::FontId::proportional(11.),
                Color32::LIGHT_GRAY,
            );
            let galley = painter.layout(
                credits.into_iter().collect::<Vec<_>>().join("\n"),
                egui::FontId::proportional(10.),
                Color32::LIGHT_GRAY,
                (rect.width() - 16.).max(40.),
            );
            painter.galley(
                rect.left_bottom() + Vec2::new(8., -24. - galley.size().y),
                galley,
                Color32::LIGHT_GRAY,
            );
        }
        self.drawn_images = drawn.len();
        drawn
    }
    pub fn inspect(&mut self, ui: &mut egui::Ui, pgc: u64) {
        self.inspect_presentation(ui,pgc,true);
    }
    pub fn inspect_presentation(&mut self, ui: &mut egui::Ui, pgc: u64, detailed:bool) {
        if let Some(a) = self.cached.get(&pgc) {
            ui.strong("Source survey photograph");
            if let Some(original) = &a.thumbnail {
                let size = original.size_vec2();
                let width = ui.available_width().min(420.);
                ui.image((original.id(), size * (width / size.x)));
                ui.small("Source RGB, including the surrounding sky; preview may be resampled.");
            } else {
                ui.small("Preparing the source photograph for comparison…");
            }
            if !detailed {
                ui.label(&a.receipt.credit);
                ui.small("The map includes estimated structure. Enable Accuracy & estimates for methods, measurements and limitations.");
                return;
            }
            ui.strong("Image / model evidence");
            if let Some(model)=a.receipt.qa["structure_profile_pgc"].as_u64().and_then(starmaps_app::extragalactic_structure::disc) {
                ui.colored_label(Color32::from_rgb(235,190,115),"Inferred 3D structure · constrained disc model");
                ui.small(format!("{}: approximate inclination {}°, position angle {}°. The source image fixes projected light and colour; published kinematics constrain the disc orientation.",model.name,model.inclination_deg,model.pa_deg));
                ui.small("Thickness, central rounding and simplified tilt sense are model assumptions, not measured star depths. Depth stays bounded by the native galaxy size. No unseen spiral arms are invented; real warps and multiple populations are unresolved.");
                ui.hyperlink_to("Disc orientation / kinematic evidence",model.source);
            } else {
                ui.small("The source image supplies projected light and colour; its internal depth is unresolved. This does not mean a physically flat galaxy. Samples are light, not identified stars. Independent distance tracers, if enabled, appear separately in the map.");
            }
            ui.label(&a.receipt.credit);
            ui.small(&a.receipt.band);
            ui.small(format!(
                "Native image-source distance: {} Mpc",
                a.receipt
                    .distance_mpc
                    .map_or("unknown".into(), |d| format!("{d:.6}"))
            ));
            ui.small(&a.receipt.processing);
            ui.small("Map samples suppress sky background within the native angular aperture; the comparison photo keeps the full field. Bright foreground/background sources may remain; these are not confirmed galaxy members.");
            if let Some(caveat) = a.receipt.qa["caveat"].as_str() {
                ui.small(caveat);
            }
            ui.hyperlink_to("Original survey cutout", &a.receipt.url);
            ui.hyperlink_to("Image terms / attribution", &a.receipt.policy_url);
        } else {
            if self.image_store_missing(pgc) {
                let name = self.image_store(pgc).map(reconnect::root)
                    .and_then(|p| p.file_name().map(|n| n.to_string_lossy().into_owned()))
                    .unwrap_or_else(|| "the image drive".into());
                ui.small(format!("Waiting for {name}. The photo and 3D view will retry automatically when the drive returns."));
            } else {
                ui.small("Loading verified photo and 3D view… Failed reads retry automatically.");
            }
        }
    }
    pub fn request_inspection(&mut self, candidate: &Candidate, ctx: &egui::Context) {
        self.detail_pgc = Some(candidate.pgc);
        let needed = self.cached.get(&candidate.pgc).is_none_or(|a|
            a.model_limit < volume::DETAIL_POINTS || a.thumbnail.is_none());
        if needed && self.retry.get(&candidate.pgc).is_none_or(|t| Instant::now() >= *t) {
            self.load_requested(vec![candidate.clone()], false);
        }
        if needed { ctx.request_repaint_after(Duration::from_millis(100)); }
    }
    pub fn ready_for(&self, pgc: u64) -> bool {
        self.cached.contains_key(&pgc) && self.priority_pending.as_ref().is_none_or(|(id,_)| *id != pgc)
    }
    pub fn ready(&self) -> bool {
        self.pending.is_none() && self.priority_pending.is_none() && (!self.all_images || !self.enabled || (self.overview.ready() && !self.lod.pending()))
    }
    pub fn pause_geometry(&mut self,ctx:&egui::Context) {
        self.lod.pause(ctx);
        self.clear_frame();
    }
    pub fn clear_frame(&mut self) {
        self.checks.clear();
        self.hits.clear();
        self.drawn_images = 0;
        self.drawn_points = 0;
        self.drawn_proxies = 0;
        self.drawn_surfaces = 0;
    }
    pub fn audit(&self) -> Value {
        let mut known = self
            .known_pgcs
            .as_ref()
            .map(|s| s.iter().copied().collect::<Vec<_>>())
            .unwrap_or_default();
        known.sort_unstable();
        let known_hash = starmaps_app::extragalactic::hash(
            &known
                .iter()
                .flat_map(|p| p.to_le_bytes())
                .collect::<Vec<_>>(),
        );
        json!({"resident_model_points_max":self.cached.values().map(|c|c.model.len()).max().unwrap_or(0),"shape_asset_cache":shape_cache::audit(),"known_pgc_sha256_le_u64":known_hash,"all_verified_images_enabled":self.all_images,"overview":self.overview.audit(),"enabled":self.enabled,"catalogue_markers_enabled":self.show_markers,"verified_images":self.status["verified_images"],"resident_images":self.cached.len(),"original_thumbnail_images":self.cached.values().filter(|a|a.thumbnail.is_some()).count(),"thumbnail_page_budget":24,"thumbnails_original_rgb":true,"drawn_images":self.drawn_images,"image_resident_budget":192,"resident_image_bytes_estimate":self.resident_image_bytes(),"image_cache_budget_bytes":IMAGE_CACHE_BUDGET,"remaining_records_keep_markers":self.show_markers,"checks":self.checks,"generated_depth":self.checks.iter().any(|c|c["generated_depth"]==true),"photographic_geometry":if self.comparison_points{"photo-coloured point light estimates; Cloud thickness illustrative"}else{"unresolved photo planes or explicitly labelled constrained discs"},"drawn_points":self.drawn_points,"point_budget":self.point_budget.min(volume::FRAME_POINTS),"drawn_low_poly_volumes":self.drawn_proxies,"low_poly_triangles":self.drawn_proxies*8,"low_poly_instances":self.lod.records.len(),"low_poly_cached_bytes":self.lod.bytes.len(),"low_poly_cache_builds":self.lod.builds,"low_poly_cache_build_ms":self.lod.build_ms,"low_poly_background_pending":self.lod.pending(),"low_poly_foreground_ms":self.lod.foreground_ms,"low_poly_capture_ms":self.lod.capture_ms,"low_poly_publish_ms":self.lod.publish_ms,"low_poly_discarded_builds":self.lod.discarded(),"low_poly_published_generation":self.lod.generation,"selected_detail_limit":volume::DETAIL_POINTS,"selected_load_pending":self.priority_pending.as_ref().map(|(id,_)|id),"background_image_load_pending":self.pending.is_some(),"render_ms":self.render_ms,"photo_surfaces_in_3d":self.drawn_surfaces,"continuity_policy":"persistent registered image; visible-cache protection; no dense demotion; stale results rejected","error":self.error})
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn sga_angular_radius_is_native_and_image_padding_does_not_change_it() {
        let object:starmaps_app::sky_layers::Object=serde_json::from_value(json!({
            "catalogue_id":"sga-2020","source_id":"2","name":"PGC1283207","kind":"galaxy",
            "ra_deg":228.3770803831908,"dec_deg":5.423191398593787,"distance_pc":null,
            "measurements":{"D26":0.4947057366371155,"PGC":1283207,"Z_LEDA":0.03463229164481163}
        })).unwrap();
        let c=Candidate::from_object(&object).unwrap();
        assert_eq!(c.semi_major_arcmin,0.4947057366371155*0.5);
        assert_eq!(c.image_fov_deg(),0.4947057366371155*1.25/60.);
        assert!(c.centre(false).is_none(),"A redshift does not create an SGA distance");
        assert_ne!(c.pgc,1283207,"A source-qualified image key is not a PGC");
    }
    #[test]
    #[ignore = "Checks actual verified SGA image and catalogue links on the external disk"]
    fn sga_volume_keeps_native_identity_and_suppresses_duplicate_hecate_image() {
        let objects=starmaps_app::sky_layers::shared().unwrap();
        let object=objects.objects.iter().find(|o|o.catalogue_id=="sga-2020"&&o.source_id=="2").unwrap();
        let c=Candidate::from_object(object).unwrap();
        assert_eq!(c.pgc,(1_u64<<62)+2);
        assert_eq!(c.native_pgc,Some(1283207));
        assert_eq!(c.semi_major_arcmin,object.measurements["D26"].as_f64().unwrap()*0.5);
        let source=Path::new("/Volumes/STARMAP/starmaps-data/catalogues/galaxy-images/v1");
        let loaded=load(source,&c).unwrap();
        assert!(!loaded.model.is_empty(),"SGA uses the same explicitly illustrative 3D volume as HECATE");
        assert_eq!(loaded.receipt.catalogue_id,"sga-2020");
        let native=objects.objects.iter().find(|o|o.catalogue_id=="hecate-v1.1"&&o.source_id=="1283207").unwrap();
        let h=Candidate::from_object(native).unwrap();
        let candidates=vec![h.clone(),c.clone()];
        let mut state=State::default();state.all_images=true;
        let ctx=egui::Context::default();state.poll(&ctx);
        let pose=starmaps_app::extragalactic_camera::Pose{camera:starmaps_core::Camera::north_up(c.ra,c.dec),
            target:c.centre(false).unwrap(),scale:c.distance.unwrap()*0.001,perspective:0.};
        let deadline=Instant::now()+Duration::from_secs(30);
        loop {
            let _=ctx.run(egui::RawInput::default(),|ctx|{
                let painter=ctx.layer_painter(egui::LayerId::background());
                state.draw(&painter,Rect::from_min_size(Pos2::ZERO,Vec2::new(1000.,800.)),false,
                    &pose.camera,&candidates,&Default::default(),&|v|pose.project(v,[1000.,800.]),Some(c.pgc));
            });
            if state.checks.iter().any(|r|r["render_key"].as_u64()==Some(c.pgc)) {break;}
            assert!(Instant::now()<deadline,"{}",state.error);std::thread::sleep(Duration::from_millis(10));
        }
        assert_eq!(state.drawn_images,1);
        assert!(state.drawn_points>0);
        assert_eq!(state.checks[0]["generated_depth"],false);
        assert_eq!(Candidate::from_object(native).unwrap().centre(false),h.centre(false));
        let unknown=objects.objects.iter().find(|o|o.catalogue_id=="sga-2020"&&o.source_id=="3").unwrap();
        let unknown=Candidate::from_object(unknown).unwrap();
        assert!(unknown.centre(false).is_none());assert!(unknown.centre(true).is_some());
    }
    #[test]
    #[ignore = "Reads and validates 257 actual sealed images from the external disk"]
    fn full_atlas_draws_beyond_96_and_refreshes_without_moving_native_centres() {
        let objects = starmaps_app::sky_layers::shared().unwrap();
        let index: Value = serde_json::from_slice(
            &std::fs::read(starmaps_app::repository().join("datasets/galaxy-images/index.json"))
                .unwrap(),
        )
        .unwrap();
        let known = index["available_pgcs"]
            .as_array()
            .unwrap()
            .iter()
            .filter_map(Value::as_u64)
            .collect::<HashSet<_>>();
        let mut candidates = objects
            .objects
            .iter()
            .filter_map(Candidate::from_object)
            .filter(|c| known.contains(&c.pgc) && c.distance.is_some())
            .take(257)
            .collect::<Vec<_>>();
        assert_eq!(candidates.len(), 257);
        for c in &mut candidates {
            c.distance = c.distance.map(|d| d / 1e6);
            c.units = "Mpc";
        }
        // Validate the real external originals, then time rendering against a
        // disposable local mirror. Optional derivative fsync on a busy external
        // volume must not turn a rendering/refresh assertion into an I/O timeout.
        let _activity=starmaps_app::user_activity::UserActivity::begin("Verifying local galaxy rendering");
        let external=PathBuf::from(index["store"].as_str().unwrap());
        let local=tempfile::Builder::new().prefix("atlas-source-test-").tempdir_in(starmaps_app::repository().join("datasets/galaxy-images")).unwrap();
        for c in &candidates {
            let verified=validated_observation(&external,c).unwrap();
            let receipt=PathBuf::from(format!("verified/{}/{}.json",c.pgc/1024,c.pgc));
            let image=local.path().join(&verified.receipt.image_path);
            std::fs::create_dir_all(local.path().join(&receipt).parent().unwrap()).unwrap();
            std::fs::create_dir_all(image.parent().unwrap()).unwrap();
            std::fs::copy(external.join(&receipt),local.path().join(receipt)).unwrap();
            std::fs::write(image,verified.bytes).unwrap();
        }
        let camera = starmaps_core::Camera::north_up(170., 35.);
        let scale = candidates
            .iter()
            .filter_map(|c| c.distance)
            .max_by(f64::total_cmp)
            .unwrap()
            * 1.12;
        let pose = starmaps_app::extragalactic_camera::Pose {
            camera: camera.clone(),
            target: [0.; 3],
            scale,
            perspective: 1.,
        };
        let mut s = State::default();
        s.all_images = true;
        s.store = Some(local.path().to_path_buf());
        s.known_pgcs = Some(candidates[..256].iter().map(|c| c.pgc).collect());
        let ctx = egui::Context::default();
        let draw = |s: &mut State| {
            s.last_probe = Instant::now();
            let mut result = HashSet::new();
            let _ = ctx.run(Default::default(), |ctx| {
                let painter = ctx.layer_painter(egui::LayerId::background());
                let rect = Rect::from_min_size(Pos2::ZERO, Vec2::new(1200., 800.));
                result = s.draw(
                    &painter,
                    rect,
                    false,
                    &camera,
                    &candidates,
                    &Default::default(),
                    &|v| pose.project(v, [1200., 800.]),
                    None,
                );
            });
            result
        };
        let deadline = Instant::now() + Duration::from_secs(120);
        loop {
            let drawn = draw(&mut s);
            if s.overview.entries.len() == 256 && !s.lod.pending() {
                assert_eq!(drawn.len(), 256);
                break;
            }
            assert!(Instant::now() < deadline, "{}", s.overview.audit());
            std::thread::sleep(Duration::from_millis(10));
        }
        let centres = candidates
            .iter()
            .map(|c| c.centre(false))
            .collect::<Vec<_>>();
        s.known_pgcs.as_mut().unwrap().insert(candidates[256].pgc);
        loop {
            let drawn = draw(&mut s);
            if s.overview.entries.len() == 257 && !s.lod.pending() {
                assert_eq!(drawn.len(), 257);
                break;
            }
            assert!(Instant::now() < deadline);
            std::thread::sleep(Duration::from_millis(10));
        }
        assert_eq!(
            centres,
            candidates
                .iter()
                .map(|c| c.centre(false))
                .collect::<Vec<_>>()
        );
        assert!(s.overview.audit()["object_count_limit"].is_null());
        let c = &candidates[0];
        let centre = c.centre(false).unwrap();
        let close = starmaps_app::extragalactic_camera::Pose {
            camera: starmaps_core::Camera::north_up(c.ra, c.dec),
            target: centre,
            scale: c.distance.unwrap() * (c.semi_major_arcmin / 60.).to_radians().tan() * 2.,
            perspective: 0.,
        };
        let _ = ctx.run(Default::default(), |ctx| {
            let p = ctx.layer_painter(egui::LayerId::background());
            s.draw(
                &p,
                Rect::from_min_size(Pos2::ZERO, Vec2::new(1200., 800.)),
                false,
                &close.camera,
                std::slice::from_ref(c),
                &Default::default(),
                &|v| close.project(v, [1200., 800.]),
                Some(c.pgc),
            );
        });
        let hit = s.hits.iter().find(|h| h.pgc == c.pgc).unwrap();
        let point = hit.points[0] + (hit.points[2] - hit.points[0]) * 0.15;
        assert!(point.distance(Pos2::new(600., 400.)) > 20.);
        assert_eq!(s.pick(point), Some(c.pgc));
        assert_eq!(s.checks[0]["generated_depth"],false);
        let mut panned = close.clone();
        panned.target =
            std::array::from_fn(|k| centre[k] + panned.camera.rows[0][k] * panned.scale * 2.);
        assert!(panned.project(centre, [1200., 800.]).unwrap()[0] < 0.);
        let _ = ctx.run(Default::default(), |ctx| {
            let painter = ctx.layer_painter(egui::LayerId::background());
            let drawn = s.draw(
                &painter,
                Rect::from_min_size(Pos2::ZERO, Vec2::new(1200., 800.)),
                false,
                &close.camera,
                std::slice::from_ref(c),
                &Default::default(),
                &|v| panned.project(v, [1200., 800.]),
                Some(c.pgc),
            );
            assert!(
                drawn.contains(&c.pgc),
                "A partly visible real image must survive an off-screen centre"
            );
        });
        let loading_deadline=Instant::now()+Duration::from_secs(30);
        while s.pending.is_some() || s.priority_pending.is_some(){s.last_probe=Instant::now();s.poll(&ctx);assert!(Instant::now()<loading_deadline);std::thread::sleep(Duration::from_millis(1));}
    }
    #[test]
    #[ignore = "Reads one actual verified observation from the external disk"]
    fn observed_pixels_are_unchanged_and_corrupt_or_misregistered_images_are_rejected() {
        let store = Path::new("/Volumes/STARMAP/starmaps-data/catalogues/galaxy-images/v1");
        let receipt: Value =
            serde_json::from_slice(&std::fs::read(store.join("verified/2/2429.json")).unwrap())
                .unwrap();
        let c = Candidate {
            pgc: 2429,
            native_pgc: Some(2429),
            ra: receipt["ra_deg"].as_f64().unwrap(),
            dec: receipt["dec_deg"].as_f64().unwrap(),
            distance: receipt["distance_mpc"].as_f64(),
            units: "Mpc",
            semi_major_arcmin: receipt["r1_arcmin"].as_f64().unwrap(),
        };
        let loaded = load(store, &c).unwrap();
        let original = image::open(store.join(receipt["image_path"].as_str().unwrap()))
            .unwrap()
            .into_rgba8();
        for (a, b) in original
            .as_raw()
            .chunks_exact(4)
            .zip(loaded.rgba.chunks_exact(4))
        {
            assert_eq!(&a[..3], &b[..3]);
        }
        assert!(loaded.rgba.chunks_exact(4).any(|p| p[3] > 0));
        assert!(loaded.rgba.chunks_exact(4).any(|p| p[3] == 0));
        let bad = Candidate {
            ra: c.ra + 0.001,
            ..c.clone()
        };
        assert!(load(store, &bad).is_err());
        let root = starmaps_app::repository().join("datasets/galaxy-images");
        let temp = tempfile::tempdir_in(root).unwrap();
        let mut r = receipt.clone();
        r["image_path"] = json!("images/test.jpg");
        std::fs::create_dir_all(temp.path().join("verified/2")).unwrap();
        std::fs::create_dir_all(temp.path().join("images")).unwrap();
        std::fs::write(
            temp.path().join("verified/2/2429.json"),
            serde_json::to_vec(&r).unwrap(),
        )
        .unwrap();
        let mut bytes = std::fs::read(store.join(receipt["image_path"].as_str().unwrap())).unwrap();
        bytes[20] ^= 1;
        std::fs::write(temp.path().join("images/test.jpg"), bytes).unwrap();
        assert!(
            load(temp.path(), &c)
                .err()
                .unwrap()
                .to_string()
                .contains("checksum")
        );
    }
    #[test]
    fn native_centres_and_tangent_registration_remain_fixed_without_generated_depth() {
        let c = Candidate {
            pgc: 1,
            native_pgc: Some(1),
            ra: 31.2,
            dec: -20.,
            distance: Some(12.345),
            units: "Mpc",
            semi_major_arcmin: 1.,
        };
        let corners = c.corners(0.05, false).unwrap();
        let centre = c.centre(false).unwrap();
        for k in 0..3 {
            assert!((corners.iter().map(|p| p[k]).sum::<f64>() / 4. - centre[k]).abs() < 1e-12);
        }
        let line = starmaps_core::icrs_direction(Some(c.ra), Some(c.dec)).unwrap();
        for p in corners {
            let depth = (0..3).map(|k| (p[k] - centre[k]) * line[k]).sum::<f64>();
            assert!(depth.abs() < 1e-12);
        }
        let camera = starmaps_core::Camera::north_up(c.ra, c.dec);
        let sky = c
            .corners(0.05, true)
            .unwrap()
            .map(|p| camera.sky(p, [1000., 800.], 1.).unwrap());
        assert!(sky[0][0] < 500. && sky[0][1] < 400.);
        assert!(sky[2][0] > 500. && sky[2][1] > 400.);
        let unknown = Candidate {
            distance: None,
            ..c
        };
        assert!(unknown.corners(0.05, false).is_none());
        assert!(unknown.corners(0.05, true).is_some());
    }
}

#[cfg(test)]
#[path = "galaxy_image_refresh_tests.rs"]
mod refresh_tests;
