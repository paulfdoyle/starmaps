//! Versioned background preparation of camera-independent galaxy geometry.
use super::*;
use starmaps_app::extragalactic_model;
use std::{
    ops::Deref,
    sync::{
        Arc, Condvar, Mutex,
        atomic::{AtomicU64, AtomicUsize, Ordering},
    },
};
#[path = "galaxy_images_lod_gpu.rs"]
pub(super) mod gpu;
#[path = "galaxy_images_lod_worker.rs"]
mod worker;
use worker::{Input, Retired, Worker};
pub(super) const TINY_DIAMETER: f64 = 14.;
const CAPTURE_BUDGET: Duration = Duration::from_millis(2);
const RETIRED_LIMIT: usize = 2;
static NEXT_TOKEN: AtomicU64 = AtomicU64::new(1);

/// Made by the image workers, then shared by snapshots without copying light
/// samples or borrowing GUI textures/receipts on the geometry worker.
pub(super) struct Source {
    pub points: Arc<Vec<volume::Point>>,
    pub proxy: Option<([[f32; 3]; 3], [f32; 3])>,
    pub provider: String,
    pub hash: String,
    pub credit: String,
}
impl Source {
    pub fn from_model(points: &[volume::Point], receipt: &Receipt) -> Arc<Self> {
        Arc::new(Self {
            points: Arc::new(points[..points.len().min(volume::MINI_POINTS)].to_vec()),
            proxy: None,
            provider: receipt.provider.clone(),
            hash: receipt.image_sha256.clone(),
            credit: receipt.credit.clone(),
        })
    }
    pub fn from_image(
        points: &[volume::Point],
        receipt: &Receipt,
        proxy: Option<([[f32; 3]; 3], [f32; 3])>,
    ) -> Arc<Self> {
        let mut source = Self::from_model(points, receipt);
        Arc::get_mut(&mut source).unwrap().proxy = proxy;
        source
    }
    pub fn cached_bytes(&self) -> usize {
        std::mem::size_of::<Self>()
            + self.points.capacity() * std::mem::size_of::<volume::Point>()
            + self.provider.capacity()
            + self.hash.capacity()
            + self.credit.capacity()
    }
}
#[derive(Default)]
pub(super) struct Prepared {
    pub candidates: Arc<Vec<Candidate>>,
    represented: Arc<HashSet<u64>>,
    revision: (u64, usize),
    pub records: Vec<Record>,
    pub sources: Vec<Arc<Source>>,
    pub by_candidate: Vec<Option<usize>>,
    pub by_pgc: HashMap<u64, usize>,
    pub replacements: HashSet<u64>,
    pub credits: std::collections::BTreeSet<String>,
    pub bytes: Arc<Vec<u8>>,
    pub token: u64,
    pub generation: u64,
    pub build_ms: f64,
}
pub(super) struct Record {
    pub centre: [f64; 3],
    pub radius: f64,
    pub axes: [[f32; 3]; 3],
    pub rgb: [f32; 3],
}
fn same_candidate(a: &Candidate, b: &Candidate) -> bool {
    a.pgc == b.pgc
        && a.native_pgc == b.native_pgc
        && a.ra.to_bits() == b.ra.to_bits()
        && a.dec.to_bits() == b.dec.to_bits()
        && a.distance.map(f64::to_bits) == b.distance.map(f64::to_bits)
        && a.semi_major_arcmin.to_bits() == b.semi_major_arcmin.to_bits()
        && a.units == b.units
}
fn same_candidates(a: &[Candidate], b: &[Candidate]) -> bool {
    a.len() == b.len() && a.iter().zip(b).all(|(a, b)| same_candidate(a, b))
}

struct Capture {
    generation: u64,
    revision: (u64, usize),
    length: usize,
    candidates: Vec<Candidate>,
    represented: Arc<HashSet<u64>>,
    sources: Vec<Option<Arc<Source>>>,
    known: Vec<bool>,
}
impl Capture {
    fn new(
        generation: u64,
        revision: (u64, usize),
        length: usize,
        represented: &HashSet<u64>,
    ) -> Self {
        Self {
            generation,
            revision,
            length,
            candidates: Vec::with_capacity(length),
            represented: Arc::new(represented.clone()),
            sources: Vec::with_capacity(length),
            known: Vec::with_capacity(length),
        }
    }
    fn matches(&self, candidates: &[Candidate], represented: &HashSet<u64>) -> bool {
        self.length == candidates.len()
            && *self.represented == *represented
            && same_candidates(
                &self.candidates,
                &candidates[..self.candidates.len().min(candidates.len())],
            )
    }
    fn finish(self) -> Input {
        Input {
            generation: self.generation,
            revision: self.revision,
            candidates: Arc::new(self.candidates),
            represented: self.represented,
            sources: self.sources,
            known: self.known,
        }
    }
    fn estimated_bytes(&self) -> usize {
        self.candidates.capacity() * std::mem::size_of::<Candidate>()
            + self.sources.capacity() * std::mem::size_of::<Option<Arc<Source>>>()
            + self.known.capacity()
            + self.represented.capacity() * 9
    }
}
struct Request {
    candidates: Arc<Vec<Candidate>>,
    represented: Arc<HashSet<u64>>,
}
impl Request {
    fn matches(&self, candidates: &[Candidate], represented: &HashSet<u64>) -> bool {
        *self.represented == *represented && same_candidates(&self.candidates, candidates)
    }
}
#[derive(Default)]
pub(super) struct Cache {
    active: Arc<Prepared>,
    capture: Option<Capture>,
    outbox: Option<Input>,
    request: Option<Request>,
    garbage: Option<Retired>,
    worker: Option<Worker>,
    request_generation: u64,
    pub builds: usize,
    pub foreground_ms: f64,
    pub capture_ms: f64,
    pub publish_ms: f64,
}
impl Deref for Cache {
    type Target = Prepared;
    fn deref(&self) -> &Prepared {
        &self.active
    }
}
impl Cache {
    pub fn pending(&self) -> bool {
        self.capture.is_some()
            || self.outbox.is_some()
            || self.request.is_some()
            || self.garbage.is_some()
    }
    pub fn snapshot_candidates(&self) -> Arc<Vec<Candidate>> {
        self.active.candidates.clone()
    }
    pub fn discarded(&self) -> usize {
        self.worker
            .as_ref()
            .map_or(0, |w| w.shared.discarded.load(Ordering::Relaxed))
    }
    pub fn cached_bytes(&self) -> usize {
        self.active.cached_bytes()
            + self.capture.as_ref().map_or(0, Capture::estimated_bytes)
            + self.outbox.as_ref().map_or(0, Input::estimated_bytes)
            + self
                .worker
                .as_ref()
                .map_or(0, |w| w.shared.working_bytes.load(Ordering::Relaxed))
    }
    fn defer_drop(&mut self, garbage: Retired) {
        if let Err(garbage) = self.worker.as_ref().unwrap().retire(garbage) {
            self.garbage = Some(garbage);
        }
    }
    pub fn pause(&mut self, ctx: &egui::Context) {
        if self.worker.is_none() {
            return;
        }
        if let Some(garbage) = self.garbage.take() {
            self.defer_drop(garbage);
        }
        if self.pending() && self.garbage.is_none() {
            self.request_generation = self.request_generation.wrapping_add(1);
            self.worker
                .as_ref()
                .unwrap()
                .invalidate(self.request_generation);
            self.request = None;
            if let Some(c) = self.capture.take() {
                self.defer_drop(Retired::Capture(c));
            }
            if let Some(i) = self.outbox.take() {
                self.defer_drop(Retired::Input(i));
            }
        }
        if self.garbage.is_some() {
            ctx.request_repaint_after(Duration::from_millis(16));
        }
    }
    pub fn sync(
        &mut self,
        ctx: &egui::Context,
        candidates: &[Candidate],
        represented: &HashSet<u64>,
        known: &Option<HashSet<u64>>,
        cached: &HashMap<u64, Cached>,
        overview: &overview::Overview,
        revision: u64,
    ) -> bool {
        let started = Instant::now();
        self.capture_ms = 0.;
        self.publish_ms = 0.;
        if self.worker.is_none() {
            self.worker = Some(Worker::new(ctx.clone()));
        }
        if let Some(garbage) = self.garbage.take() {
            if let Err(garbage) = self.worker.as_ref().unwrap().retire(garbage) {
                self.garbage = Some(garbage);
                ctx.request_repaint_after(Duration::from_millis(16));
                self.foreground_ms = started.elapsed().as_secs_f64() * 1000.;
                return false;
            }
        }
        let key = (revision, overview.entries.len());
        let matches = if let Some(c) = &self.capture {
            c.matches(candidates, represented)
        } else if let Some(i) = &self.outbox {
            *i.represented == *represented && same_candidates(&i.candidates, candidates)
        } else if let Some(r) = &self.request {
            r.matches(candidates, represented)
        } else {
            *self.active.represented == *represented
                && same_candidates(&self.active.candidates, candidates)
        };
        if !matches {
            self.request_generation = self.request_generation.wrapping_add(1);
            self.worker
                .as_ref()
                .unwrap()
                .invalidate(self.request_generation);
            self.request = None;
            if let Some(c) = self.capture.take() {
                self.defer_drop(Retired::Capture(c));
            }
            if let Some(i) = self.outbox.take() {
                self.defer_drop(Retired::Input(i));
            }
        }
        let mut published = false;
        if self.garbage.is_none() {
            if let Some(built) = self
                .worker
                .as_ref()
                .unwrap()
                .take_ready(self.request_generation)
            {
                let publish = Instant::now();
                let old = std::mem::replace(&mut self.active, built.prepared);
                self.defer_drop(Retired::Prepared(old));
                self.request = None;
                self.builds += 1;
                published = true;
                self.publish_ms = publish.elapsed().as_secs_f64() * 1000.;
            }
        }
        // Source arrivals are coalesced while a build is in flight. Its valid
        // immutable snapshot can publish, followed by the newest source epoch.
        // Structural changes above cancel immediately, before any publication.
        if self.garbage.is_none()
            && !self.pending()
            && (self.active.token == 0 || self.active.revision != key || !matches)
        {
            self.request_generation = self.request_generation.wrapping_add(1);
            self.worker
                .as_ref()
                .unwrap()
                .invalidate(self.request_generation);
            self.capture = Some(Capture::new(
                self.request_generation,
                key,
                candidates.len(),
                represented,
            ));
        }
        if self.garbage.is_none() {
            if let Some(capture) = &mut self.capture {
                let capture_started = Instant::now();
                for (index, c) in candidates.iter().enumerate().skip(capture.candidates.len()) {
                    capture.candidates.push(c.clone());
                    capture.sources.push(
                        cached
                            .get(&c.pgc)
                            .map(|s| s.source.clone())
                            .or_else(|| overview.entries.get(&c.pgc).map(|s| s.source.clone())),
                    );
                    capture
                        .known
                        .push(known.as_ref().is_some_and(|k| k.contains(&c.pgc)));
                    if index % 128 == 127 && capture_started.elapsed() >= CAPTURE_BUDGET {
                        break;
                    }
                }
                self.capture_ms = capture_started.elapsed().as_secs_f64() * 1000.;
                if capture.candidates.len() == capture.length {
                    self.outbox = Some(self.capture.take().unwrap().finish());
                }
            }
        }
        if let Some(input) = self.outbox.take() {
            let request = Request {
                candidates: input.candidates.clone(),
                represented: input.represented.clone(),
            };
            match self.worker.as_ref().unwrap().submit(input) {
                Ok(()) => self.request = Some(request),
                Err(input) => self.outbox = Some(input),
            }
        }
        if self.pending() || self.garbage.is_some() {
            ctx.request_repaint_after(Duration::from_millis(16));
        }
        self.foreground_ms = started.elapsed().as_secs_f64() * 1000.;
        published
    }
}
impl Drop for Cache {
    fn drop(&mut self) {
        if let Some(worker) = &self.worker {
            let mut garbage = vec![Retired::Prepared(std::mem::take(&mut self.active))];
            if let Some(c) = self.capture.take() {
                garbage.push(Retired::Capture(c));
            }
            if let Some(i) = self.outbox.take() {
                garbage.push(Retired::Input(i));
            }
            if let Some(g) = self.garbage.take() {
                garbage.push(g);
            }
            worker.stop(garbage);
        }
    }
}

/// A covariance ellipsoid of the same light samples, with nonzero thickness.
/// Cholesky columns preserve the cloud's orientation without an eigensolver.
fn proxy(points: &[volume::Point]) -> ([[f32; 3]; 3], [f32; 3]) {
    let mut covariance = [[0_f64; 3]; 3];
    let mut rgb = [0_f32; 3];
    for p in points {
        for i in 0..3 {
            rgb[i] += p.rgb[i] as f32;
            for j in 0..3 {
                covariance[i][j] += p.offset[i] as f64 * p.offset[j] as f64;
            }
        }
    }
    let n = points.len().max(1) as f64;
    for i in 0..3 {
        rgb[i] /= n as f32 * 255.;
        for j in 0..3 {
            covariance[i][j] /= n;
        }
        covariance[i][i] += 0.0004;
    }
    let mut l = [[0_f64; 3]; 3];
    for i in 0..3 {
        for j in 0..=i {
            let residual = covariance[i][j] - (0..j).map(|k| l[i][k] * l[j][k]).sum::<f64>();
            l[i][j] = if i == j {
                residual.max(0.0001).sqrt()
            } else {
                residual / l[j][j]
            };
        }
    }
    let max_axis = (0..3)
        .map(|i| (0..3).map(|j| (l[j][i] * 2.).powi(2)).sum::<f64>().sqrt())
        .fold(0., f64::max);
    let bound = (1.5 / max_axis.max(1.5)).min(1.);
    (
        std::array::from_fn(|i| std::array::from_fn(|j| (l[j][i] * 2. * bound) as f32)),
        rgb,
    )
}

impl Prepared {
    fn cached_bytes(&self) -> usize {
        self.bytes.capacity() * 2
            + self.records.capacity() * std::mem::size_of::<Record>()
            + self.candidates.capacity() * std::mem::size_of::<Candidate>()
            + self.sources.capacity() * std::mem::size_of::<Arc<Source>>()
            + self.by_candidate.capacity() * std::mem::size_of::<Option<usize>>()
            + self.by_pgc.capacity() * (std::mem::size_of::<(u64, usize)>() + 1)
            + (self.represented.capacity() + self.replacements.capacity()) * 9
            + self.credits.iter().map(|s| s.capacity()).sum::<usize>()
    }
    fn build(input: Input, latest: &AtomicU64) -> Option<Self> {
        let started = Instant::now();
        let generation = input.generation;
        let mut prepared = Self {
            candidates: input.candidates,
            represented: input.represented,
            revision: input.revision,
            generation,
            ..Default::default()
        };
        for (index, c) in prepared.candidates.iter().enumerate() {
            if index % 256 == 0 && latest.load(Ordering::Acquire) != generation {
                return None;
            }
            if c.pgc >= (1_u64 << 62) && input.sources[index].is_some() {
                if let Some(pgc) = c.native_pgc {
                    prepared.replacements.insert(pgc);
                }
            }
        }
        prepared
            .by_candidate
            .resize(prepared.candidates.len(), None);
        let mut bytes = Vec::with_capacity(prepared.candidates.len() * 80);
        for (index, c) in prepared.candidates.iter().enumerate() {
            if index % 256 == 0 && latest.load(Ordering::Acquire) != generation {
                return None;
            }
            if prepared.represented.contains(&c.pgc)
                || c.native_pgc
                    .is_some_and(|p| prepared.represented.contains(&p))
                || (c.pgc < (1_u64 << 62) && prepared.replacements.contains(&c.pgc))
                || !input.known[index]
            {
                continue;
            }
            let Some(centre) = c.centre(false) else {
                continue;
            };
            let radius = c.distance.unwrap() * volume::angular_radius(c);
            if !radius.is_finite() || radius <= 0. {
                continue;
            }
            let Some(source) = input.sources[index]
                .as_ref()
                .filter(|s| !s.points.is_empty())
            else {
                continue;
            };
            let (axes, rgb) = source.proxy.unwrap_or_else(|| proxy(&source.points));
            let values = [
                centre[0] as f32,
                centre[1] as f32,
                centre[2] as f32,
                radius as f32,
                axes[0][0] * radius as f32,
                axes[0][1] * radius as f32,
                axes[0][2] * radius as f32,
                0.,
                axes[1][0] * radius as f32,
                axes[1][1] * radius as f32,
                axes[1][2] * radius as f32,
                0.,
                axes[2][0] * radius as f32,
                axes[2][1] * radius as f32,
                axes[2][2] * radius as f32,
                0.,
                rgb[0],
                rgb[1],
                rgb[2],
                1.,
            ];
            bytes.extend(values.into_iter().flat_map(f32::to_ne_bytes));
            prepared.by_candidate[index] = Some(prepared.records.len());
            prepared.by_pgc.insert(c.pgc, prepared.records.len());
            prepared.records.push(Record {
                centre,
                radius,
                axes,
                rgb,
            });
            prepared.sources.push(source.clone());
            if !prepared.credits.contains(&source.credit) {
                prepared.credits.insert(source.credit.clone());
            }
        }
        if latest.load(Ordering::Acquire) != generation {
            return None;
        }
        prepared.bytes = Arc::new(bytes);
        prepared.token = NEXT_TOKEN.fetch_add(1, Ordering::Relaxed);
        prepared.build_ms = started.elapsed().as_secs_f64() * 1000.;
        Some(prepared)
    }
}

#[derive(Clone, Debug)]
pub(super) struct Projection {
    pub anchor: [f64; 3],
    pub xy: [f64; 2],
    pub factor: f64,
    pub depth: f64,
    pub camera: starmaps_core::Camera,
    pub size: [f64; 2],
}
impl Projection {
    /// Recover the shared perspective/orthographic camera from the caller's
    /// projector, retaining compatibility with pc, Mpc and camera flights.
    pub fn new(
        camera: &starmaps_core::Camera,
        size: [f64; 2],
        anchor: [f64; 3],
        project: &dyn Fn([f64; 3]) -> Option<[f64; 2]>,
    ) -> Option<Self> {
        let xy = project(anchor)?;
        let unit = anchor.iter().map(|v| v * v).sum::<f64>().sqrt().max(1e-4) * 0.1;
        let along = |right: f64, forward: f64| {
            project(std::array::from_fn(|k| {
                anchor[k] + unit * (right * camera.rows[0][k] + forward * camera.rows[2][k])
            }))
        };
        let f0 = (along(1., 0.)?[0] - xy[0]) / unit;
        let f1 = (along(1., 1.)?[0] - along(0., 1.)?[0]) / unit;
        if !f0.is_finite() || !f1.is_finite() || f0 <= 0. || f1 <= 0. {
            return None;
        }
        let depth = (f0 / f1 - 1.) / unit;
        Some(Self {
            anchor,
            xy: [xy[0] - size[0] / 2., xy[1] - size[1] / 2.],
            factor: f0,
            depth,
            camera: camera.clone(),
            size,
        })
    }
    pub fn project(&self, point: [f64; 3], radius: f64) -> Option<([f64; 2], f64)> {
        let q = self
            .camera
            .rotate(std::array::from_fn(|k| point[k] - self.anchor[k]));
        let denominator = 1. + q[2] * self.depth;
        let near = denominator - 2. * radius * self.depth.abs();
        if near <= 0. {
            return None;
        }
        Some((
            [
                self.size[0] / 2. + (self.xy[0] + q[0] * self.factor) / denominator,
                self.size[1] / 2. + (self.xy[1] + q[1] * self.factor) / denominator,
            ],
            4. * radius * self.factor.abs() / near,
        ))
    }
    pub fn uniforms(&self, enlarge: bool, selected: Option<usize>, recognition:bool) -> Vec<f32> {
        let mut values = Vec::with_capacity(28);
        for row in self.camera.rows {
            values.extend(row.map(|v| v as f32));
            values.push(0.);
        }
        values.extend(self.anchor.map(|v| v as f32));
        values.push(0.);
        values.extend([
            self.xy[0] as f32,
            self.xy[1] as f32,
            self.factor as f32,
            self.depth as f32,
        ]);
        values.extend([
            self.size[0] as f32,
            self.size[1] as f32,
            if enlarge { 6. } else { 0. },
            TINY_DIAMETER as f32,
        ]);
        values.extend([selected.map_or(-1., |i| i as f32), f32::from(recognition), extragalactic_model::RECOGNITION_EXTRA as f32, (2.*extragalactic_model::RECOGNITION_SCALE_PIXELS)as f32]);
        values
    }
}

#[cfg(test)]
#[path = "galaxy_images_lod_tests.rs"]
mod tests;
