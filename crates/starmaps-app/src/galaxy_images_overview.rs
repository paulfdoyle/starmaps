//! Bounded-resolution texture pages for every verified observation, without a
//! spatial/object-count cutoff. Source validation is shared with full detail.
use super::{Candidate, thumbnails, volume};
use eframe::egui::{self, Color32, Pos2, Rect};
use std::{
    collections::{HashMap, HashSet},
    path::{Path, PathBuf},
    sync::{Arc, mpsc},
    time::{Duration, Instant},
};

#[path = "galaxy_images_image_pool.rs"]
mod image_pool;

const SIDE: usize = thumbnails::SIDE;
const TILE: usize = SIDE + 2;
const ACROSS: usize = 60;
const PAGE: usize = TILE * ACROSS;
const PER_PAGE: usize = ACROSS * ACROSS;

pub(super) struct Entry {
    pub page: usize,
    pub uv: Rect,
    pub fov: f64,
    pub provider: String,
    pub pixels: usize,
    pub credit: String,
    pub sha256: String,
    pub model: Arc<Vec<volume::Point>>,
    pub source: Arc<super::lod::Source>,
}
struct Mini {
    pgc: u64,
    cache_hit: bool,
    rgba: Vec<u8>,
    entry: Entry,
}
type Finished = (u64, Result<Mini, String>);
pub(super) struct Overview {
    pub entries: HashMap<u64, Entry>,
    pub pages: Vec<egui::TextureHandle>,
    queued: HashSet<u64>,
    failed: HashMap<u64, (Instant, String)>,
    receive: Option<mpsc::Receiver<Finished>>,
    pool: Option<image_pool::Pool>,
    last_schedule: Instant,
    expected: usize,
    cache_hits: usize,
    cache_misses: usize,
    /// Optional isolated derivative directory for native cold-load verification.
    pub(super) thumbnail_root: Option<PathBuf>,
    pub(super) last_pump_ms: f64,
    pub(super) received_this_frame: usize,
    pub(super) pages_created_this_frame: usize,
}
impl Default for Overview {
    fn default() -> Self {
        Self {
            entries: HashMap::new(),
            pages: vec![],
            queued: HashSet::new(),
            failed: HashMap::new(),
            receive: None,
            pool: None,
            last_schedule: Instant::now() - Duration::from_secs(10),
            expected: 0,
            cache_hits: 0,
            cache_misses: 0,
            thumbnail_root: None,
            last_pump_ms: 0.,
            received_this_frame: 0,
            pages_created_this_frame: 0,
        }
    }
}
fn mini(loaded: thumbnails::Thumbnail) -> Mini {
    let small=image::RgbaImage::from_raw(SIDE as u32,SIDE as u32,loaded.rgba).unwrap();
    let mut rgba = vec![0; TILE * TILE * 4];
    for y in 0..TILE {
        for x in 0..TILE {
            rgba[(y * TILE + x) * 4..(y * TILE + x + 1) * 4].copy_from_slice(
                &small
                    .get_pixel(
                        x.saturating_sub(1).min(SIDE - 1) as u32,
                        y.saturating_sub(1).min(SIDE - 1) as u32,
                    )
                    .0,
            );
        }
    }
    let (model, proxy)=volume::sample_with_proxy(&loaded.candidate, &loaded.receipt, small.as_raw(), [SIDE; 2], volume::MINI_POINTS);
    let source=super::lod::Source::from_image(&model, &loaded.receipt, proxy);
    Mini {
        pgc: loaded.candidate.pgc,
        cache_hit: loaded.cache_hit,
        rgba,
        entry: Entry {
            model: source.points.clone(),
            source,
            page: 0,
            uv: Rect::NOTHING,
            fov: loaded.receipt.fov_deg,
            provider: loaded.receipt.provider,
            pixels: loaded.original_pixels,
            credit: loaded.receipt.credit,
            sha256: loaded.receipt.image_sha256,
        },
    }
}
/// Same photo-derived 3D samples, without allocating sky-view texture pages.
/// Used by the opt-in native 3D integration test.
pub(super) fn model_entry(loaded: thumbnails::Thumbnail) -> Entry {
    mini(loaded).entry
}
impl Overview {
    pub fn cached_bytes(&self)->usize {
        self.pages.len()*PAGE*PAGE*4+self.entries.values().map(|e|e.source.cached_bytes()+std::mem::size_of::<Entry>()).sum::<usize>()
    }
    pub fn pump(
        &mut self,
        ctx: &egui::Context,
        store: &Path,
        candidates: &[Candidate],
        known: &HashSet<u64>,
    ) {
        let started = Instant::now();
        self.received_this_frame = 0;
        self.pages_created_this_frame = 0;
        self.pump_inner(ctx, store, candidates, known);
        self.last_pump_ms = started.elapsed().as_secs_f64() * 1000.;
    }
    fn pump_inner(&mut self, ctx: &egui::Context, store: &Path,
        candidates: &[Candidate], known: &HashSet<u64>) {
        if candidates.is_empty() {return;}
        self.expected = candidates.iter().filter(|c| known.contains(&c.pgc)).count();
        let started = Instant::now();
        let mut disconnected = false;
        for _ in 0..64 {
            let result = self.receive.as_ref().map(|r| r.try_recv());
            match result {
                Some(Ok((pgc, Ok(mut m)))) => {
                    self.received_this_frame += 1;
                    if m.cache_hit {self.cache_hits+=1;} else {self.cache_misses+=1;}
                    self.queued.remove(&pgc);
                    self.failed.remove(&pgc);
                    if self.entries.contains_key(&pgc) {
                        continue;
                    }
                    let slot = self.entries.len();
                    let page = slot / PER_PAGE;
                    let cell = slot % PER_PAGE;
                    if page == self.pages.len() {
                        self.pages_created_this_frame += 1;
                        self.pages.push(ctx.load_texture(
                            format!("verified-galaxy-overview-page-{page}"),
                            egui::ColorImage::filled([PAGE; 2], Color32::TRANSPARENT),
                            egui::TextureOptions::LINEAR,
                        ));
                    }
                    let x = (cell % ACROSS) * TILE;
                    let y = (cell / ACROSS) * TILE;
                    self.pages[page].set_partial(
                        [x, y],
                        egui::ColorImage::from_rgba_unmultiplied([TILE; 2], &m.rgba),
                        egui::TextureOptions::LINEAR,
                    );
                    m.entry.page = page;
                    m.entry.uv = Rect::from_min_max(
                        Pos2::new((x + 1) as f32 / PAGE as f32, (y + 1) as f32 / PAGE as f32),
                        Pos2::new(
                            (x + 1 + SIDE) as f32 / PAGE as f32,
                            (y + 1 + SIDE) as f32 / PAGE as f32,
                        ),
                    );
                    self.entries.insert(m.pgc, m.entry);
                }
                Some(Ok((pgc, Err(error)))) => {
                    self.queued.remove(&pgc);
                    self.failed
                        .insert(pgc, (Instant::now() + Duration::from_secs(60), error));
                }
                Some(Err(mpsc::TryRecvError::Disconnected)) => {
                    disconnected = true;
                    break;
                }
                _ => break,
            }
            if started.elapsed() > Duration::from_millis(6) {
                break;
            }
        }
        if disconnected {
            self.receive = None;
            self.pool = None;
        }
        if self.last_schedule.elapsed() < Duration::from_secs(5) {
            return;
        }
        self.last_schedule = Instant::now();
        let mut wanted = candidates
            .iter()
            .filter(|c| {
                known.contains(&c.pgc)
                    && !self.entries.contains_key(&c.pgc)
                    && !self.queued.contains(&c.pgc)
                    && self
                        .failed
                        .get(&c.pgc)
                        .is_none_or(|(t, _)| Instant::now() >= *t)
            })
            .cloned()
            .collect::<Vec<_>>();
        wanted.sort_by_key(|c| c.pgc);
        if wanted.is_empty() {
            return;
        }
        self.queued.extend(wanted.iter().map(|c| c.pgc));
        let priority=self.pool.is_some();
        if self.pool.is_none() {
            let (pool,receive)=image_pool::Pool::start(store.to_owned(),self.thumbnail_root.clone(),ctx.clone());
            self.pool=Some(pool);self.receive=Some(receive);
        }
        self.pool.as_ref().unwrap().submit(wanted,priority);
    }
    pub fn pending(&self) -> usize {
        self.queued.len()
    }
    pub fn ready(&self) -> bool {
        self.queued.is_empty() && self.entries.len() + self.failed.len() >= self.expected
    }
    pub fn audit(&self) -> serde_json::Value {
        let mut ids = self.entries.keys().copied().collect::<Vec<_>>();
        ids.sort_unstable();
        let hash = starmaps_app::extragalactic::hash(
            &ids.iter().flat_map(|p| p.to_le_bytes()).collect::<Vec<_>>(),
        );
        serde_json::json!({"loaded_pgc_sha256_le_u64":hash,"loaded_images":self.entries.len(),"requested_population_images":self.expected,"pending_images":self.queued.len(),"failed_images":self.failed.len(),"first_error":self.failed.values().next().map(|(_,e)|e),"texture_pages":self.pages.len(),"texture_bytes":self.pages.len()*PAGE*PAGE*4,"thumbnail_pixels":SIDE,"persistent_thumbnail_hits":self.cache_hits,"persistent_thumbnail_misses":self.cache_misses,"thumbnail_cache_version":"masked-triangle-rgba32-v1","volume_points_per_entry":volume::MINI_POINTS,"volume_bytes":self.entries.values().map(|e|e.model.capacity()*std::mem::size_of::<volume::Point>()).sum::<usize>(),"object_count_limit":null,"workers":4,"source_validation":"Same native-ID, registration, source SHA256 and original-JPEG checks as full-resolution detail"})
    }
}
