//! Bounded spatial queries over immutable unified catalogue generations.
//! No images, complete source tables, or strings are loaded for a map frame.
use anyhow::{Context, Result, ensure};
use serde::Deserialize;
use starmaps_core::Camera;
use std::{
    collections::HashMap,
    fs::{self, File},
    io::{Read, Seek, SeekFrom},
    path::{Path, PathBuf},
};
#[path = "extragalactic_point_sampling.rs"]
mod sampling;
#[path = "extragalactic_page_cache.rs"]
mod page_cache;
#[path = "extragalactic_detail_index.rs"]
pub mod detail_index;
#[cfg(test)]
#[path = "extragalactic_runtime_cache_tests.rs"]
mod runtime_cache_tests;

pub const FORMAT: &str = "starmaps.unified-galaxies.v1.4";
/// Bounded metadata cache, independent of the point-sampling/drawing budget.
/// Keep the same admitted image records through camera rotations.
pub const MAX_RESOLVED_IMAGES: usize = 2048;
pub const MAX_PRIMITIVES: usize = 40_000;
const PAGE_BUDGET: usize = 32 * 1024 * 1024;
const NONE: u32 = u32::MAX;
pub const SOURCE_LABELS: [&str; 4] = ["HECATE", "NED-LVS", "GLADE+", "SGA imaging"];
/// Face the supergalactic plane; rows derived from the same Astropy ICRS basis
/// used by the independent observed-count audit. Free orbiting is unchanged.
pub fn structure_camera() -> Camera {
    Camera {
        rows: [
            [0.37501555570303163, 0.3413588718562475, 0.8618801851683191],
            [
                0.8983204377276138,
                0.09572710024885137,
                -0.42878516000301947,
            ],
            [
                -0.2288749093754375,
                0.9350456902649069,
                -0.27075049949244595,
            ],
        ],
    }
}

pub fn default_cache() -> PathBuf {
    std::env::var_os("STARMAPS_UNIFIED_CACHE")
        .map(PathBuf::from)
        .unwrap_or_else(|| {
            PathBuf::from(std::env::var_os("HOME").unwrap_or_default())
                .join("Library/Caches/Starmaps/unified-galaxies-v1")
        })
}
#[derive(Clone, Debug, Deserialize)]
pub struct Part {
    pub path: PathBuf,
    pub sha256: String,
    pub source: u8,
}
#[derive(Clone, Debug, Deserialize)]
pub struct Manifest {
    pub format: String,
    pub generation: String,
    pub nodes: usize,
    pub variants: usize,
    pub totals: [u64; 8],
    pub nearest_counts: [usize; 8],
    pub shapes: usize,
    pub max_distances: [f64; 8],
    pub parts: Vec<Part>,
    pub coordinate_policy: String,
    pub identity_policy: String,
    pub nearest_policy: String,
}
#[derive(Deserialize)]
struct Pointer {
    format: String,
    path: PathBuf,
    generation: String,
}
#[derive(Clone, Debug, Deserialize)]
pub struct NamedVariant {
    pub id: u64,
    pub xyz: [f64; 3],
    pub masks: u16,
    pub locator: u64,
    pub source: u8,
}
#[derive(Clone, Debug, Deserialize)]
pub struct Named {
    pub label: String,
    pub pgc: u64,
    pub aliases: Vec<String>,
    pub variants: Vec<NamedVariant>,
}
#[derive(Clone, Debug)]
struct Node {
    centre: [f64; 3],
    half: [f64; 3],
    counts: [[u32; 5]; 8],
    first: u64,
    length: usize,
    children: [u32; 8],
}
#[derive(Clone, Debug)]
pub struct Record {
    pub xyz: [f64; 3],
    pub radius: f64,
    pub id: u64,
    pub locator: u64,
    pub masks: u16,
    pub source: u8,
    pub method: u8,
    pub nearest: bool,
    pub members: u8,
}
fn f32_at(b: &[u8], i: usize) -> f64 {
    f32::from_le_bytes(b[i..i + 4].try_into().unwrap()) as f64
}
fn f64_at(b: &[u8], i: usize) -> f64 {
    f64::from_le_bytes(b[i..i + 8].try_into().unwrap())
}
fn u32_at(b: &[u8], i: usize) -> u32 {
    u32::from_le_bytes(b[i..i + 4].try_into().unwrap())
}
fn u64_at(b: &[u8], i: usize) -> u64 {
    u64::from_le_bytes(b[i..i + 8].try_into().unwrap())
}
impl Record {
    fn decode(b: &[u8]) -> Result<Self> {
        let r = Self {
            xyz: std::array::from_fn(|k| f32_at(b, k * 4)),
            radius: f32_at(b, 12),
            id: u64_at(b, 16),
            locator: u64_at(b, 24),
            masks: u16::from_le_bytes(b[32..34].try_into().unwrap()),
            source: b[34],
            method: b[35],
            nearest: b[36] != 0,
            members: b[37],
        };
        ensure!(
            r.xyz.iter().all(|v| v.is_finite())
                && r.radius.is_finite()
                && r.radius > 0.
                && r.method < 5
                && matches!(r.source, 1 | 2 | 4),
            "Invalid unified galaxy record"
        );
        Ok(r)
    }
}
#[derive(Clone, Debug)]
pub struct Shape {
    pub id: u64,
    pub render_key: u64,
    pub pgc: u64,
    pub ra: f64,
    pub dec: f64,
    pub major: f64,
    pub ratio: f64,
    pub pa: f64,
    pub morphology: f64,
    pub source: u8,
}
impl Shape {
    fn decode(b: &[u8]) -> Result<Self> {
        let s = Self {
            id: u64_at(b, 0),
            render_key: u64_at(b, 8),
            pgc: u64_at(b, 16),
            ra: f64_at(b, 24),
            dec: f64_at(b, 32),
            major: f32_at(b, 40),
            ratio: f32_at(b, 44),
            pa: f32_at(b, 48),
            morphology: f32_at(b, 52),
            source: u32_at(b, 56) as u8,
        };
        ensure!(
            s.ra.is_finite()
                && s.dec.is_finite()
                && s.major > 0.
                && s.major.is_finite()
                && s.ratio.is_finite()
                && s.pa.is_finite(),
            "Invalid angular shape"
        );
        Ok(s)
    }
    pub fn radius(&self, distance: f64) -> f64 {
        distance * (self.major / 60.).to_radians().tan()
    }
    /// Native apparent ellipse in its observed sky plane. Unseen depth is unknown.
    pub fn axes(&self) -> [[f64; 3]; 3] {
        let a = self.ra.to_radians();
        let d = self.dec.to_radians();
        let p = self.pa.to_radians();
        let east = [-a.sin(), a.cos(), 0.];
        let north = [-d.sin() * a.cos(), -d.sin() * a.sin(), d.cos()];
        let line = [d.cos() * a.cos(), d.cos() * a.sin(), d.sin()];
        let major = std::array::from_fn(|k| north[k] * p.cos() + east[k] * p.sin());
        let minor = std::array::from_fn(|k| (-north[k] * p.sin() + east[k] * p.cos()) * self.ratio);
        [major, minor, line.map(|_| 0.)]
    }
}
#[derive(Clone, Debug)]
pub struct Slice {
    pub origin: [f64; 3],
    pub normal: [f64; 3],
    pub half_width: f64,
}
impl PartialEq for Slice {
    fn eq(&self, other: &Self) -> bool {
        self.origin == other.origin
            && self.normal == other.normal
            && self.half_width == other.half_width
    }
}
impl Slice {
    pub fn contains(&self, xyz: [f64; 3]) -> bool {
        (0..3)
            .map(|k| (xyz[k] - self.origin[k]) * self.normal[k])
            .sum::<f64>()
            .abs()
            <= self.half_width
    }
    fn volume(&self, centre: [f64; 3], half: [f64; 3]) -> i8 {
        let d = (0..3)
            .map(|k| (centre[k] - self.origin[k]) * self.normal[k])
            .sum::<f64>()
            .abs();
        let extent = (0..3).map(|k| half[k] * self.normal[k].abs()).sum::<f64>();
        if d - extent > self.half_width {
            -1
        } else if d + extent <= self.half_width {
            1
        } else {
            0
        }
    }
}
#[derive(Clone, Debug)]
pub struct View {
    pub camera: Camera,
    pub target: [f64; 3],
    pub scale: f64,
    pub size: [f64; 2],
    pub mask: u8,
    pub nearest: bool,
    pub local_volume: bool,
    pub slice: Option<Slice>,
    /// Hold uncertain near-zero radial solutions from the nearby map. Native
    /// rows remain accessible; this does not filter distant photometric data.
    pub nearby_quality: bool,
}
impl View {
    pub fn project(&self, xyz: [f64; 3]) -> Option<[f64; 2]> {
        crate::extragalactic_catalogue::project(
            &self.camera,
            xyz,
            self.target,
            self.size,
            self.scale,
            false,
            60.,
        )
    }
    fn bounds(&self, n: &Node) -> Option<f64> {
        let q = self
            .camera
            .rotate(std::array::from_fn(|k| n.centre[k] - self.target[k]));
        let extent = self.camera.rows.map(|row| {
            row.iter()
                .zip(n.half)
                .map(|(r, h)| r.abs() * h)
                .sum::<f64>()
        });
        let depth = 3. * self.scale + q[2];
        if depth + extent[2] <= 0.01 * self.scale {
            return None;
        }
        if depth - extent[2] <= 0.01 * self.scale {
            return Some(f64::INFINITY);
        }
        let factor = self.size[0].min(self.size[1]) * 1.32 / (depth - extent[2]);
        // Use the far depth for a conservative *lower* screen bound. The
        // near-depth magnification estimates detail but cannot prove culling.
        let far_factor = self.size[0].min(self.size[1]) * 1.32 / (depth + extent[2]);
        if (q[0].abs() - extent[0]) * far_factor > self.size[0] * 0.5
            || (q[1].abs() - extent[1]) * far_factor > self.size[1] * 0.5
        {
            return None;
        }
        Some(2. * extent[0].max(extent[1]) * factor)
    }
    fn contains(&self, xyz: [f64; 3]) -> bool {
        self.slice.as_ref().is_none_or(|s| s.contains(xyz))
            && (!self.local_volume
                || xyz
                    .iter()
                    .zip(self.target)
                    .map(|(v, t)| (v - t).powi(2))
                    .sum::<f64>()
                    <= self.scale * self.scale)
    }
    fn admits(&self, r: &Record) -> bool {
        self.contains(r.xyz)
            && (!self.nearby_quality || r.nearest || r.xyz.iter().map(|v| v * v).sum::<f64>() >= 4.)
    }
    /// -1 outside, 0 boundary, +1 wholly inside the explored spherical volume.
    fn volume(&self, n: &Node) -> i8 {
        let mut sliced = self
            .slice
            .as_ref()
            .map_or(1, |s| s.volume(n.centre, n.half));
        if sliced < 0 {
            return -1;
        }
        let near_origin = (0..3)
            .map(|k| (n.centre[k].abs() - n.half[k]).max(0.).powi(2))
            .sum::<f64>();
        if self.nearby_quality && near_origin < 4. {
            sliced = 0;
        }
        if !self.local_volume {
            // Inside 2 Mpc the per-record eligibility flag must be checked,
            // even if the whole node lies inside the slab.
            return sliced;
        }
        let near = (0..3)
            .map(|k| {
                ((n.centre[k] - self.target[k]).abs() - n.half[k])
                    .max(0.)
                    .powi(2)
            })
            .sum::<f64>();
        if near > self.scale * self.scale {
            return -1;
        }
        let far = (0..3)
            .map(|k| ((n.centre[k] - self.target[k]).abs() + n.half[k]).powi(2))
            .sum::<f64>();
        if far <= self.scale * self.scale {
            sliced
        } else {
            0
        }
    }
}
#[derive(Clone, Debug)]
pub struct Item {
    pub xyz: [f64; 3],
    pub count: u32,
    pub radius: f64,
    pub record: Option<Record>,
}
#[derive(Clone, Debug)]
pub struct Resolved {
    pub record: Record,
    pub shape: Option<Shape>,
    pub alternate_shape: Option<Shape>,
    pub radius: f64,
}
pub struct Scene {
    pub generation: String,
    pub bytes: Vec<u8>,
    pub items: Vec<Item>,
    pub resolved: Vec<Resolved>,
    pub mask: u8,
    pub nearest: bool,
    pub total: u64,
    pub represented: u64,
    pub leaf_bytes: usize,
    pub elapsed_ms: f64,
    pub local_volume: bool,
    pub slice: Option<Slice>,
    pub nearby_quality: bool,
    /// True when overview glyphs are a weighted sample of actual catalogue
    /// positions rather than octree-centre aggregates.
    pub sampled_positions: bool,
}
pub struct Store {
    pub root: PathBuf,
    pub manifest: Manifest,
    pub named: Vec<Named>,
    nodes: Vec<Node>,
    leaves: File,
    shapes: File,
    pages: page_cache::Cache<usize, Vec<Record>>,
    shape_cache: page_cache::Cache<(u64, u8), Vec<Shape>>,
    image_records: HashMap<u64, Record>,
    image_active: std::collections::HashSet<u64>,
    image_frame_key: Option<([u64;4],u8)>,
    clip_signature: Vec<u64>,
    clipped_nodes: HashMap<usize, Node>,
    samples: sampling::Cache,
}
impl Store {
    pub fn open(cache: &Path) -> Result<Self> {
        let pointer: Pointer = serde_json::from_slice(&fs::read(cache.join("index.json"))?)?;
        ensure!(pointer.format == FORMAT, "Outdated unified map index");
        // A cache generation can survive a volume remount under a different name.
        let root = if pointer.path.file_name() == Some(pointer.generation.as_ref()) {
            cache.join(&pointer.generation)
        } else {
            pointer.path
        };
        ensure!(
            root.canonicalize()?.starts_with(cache.canonicalize()?),
            "Unified index escaped cache"
        );
        let mut manifest: Manifest = serde_json::from_slice(&fs::read(root.join("manifest.json"))?)?;
        for part in &mut manifest.parts {
            part.path = crate::catalogue_path(&part.path);
        }
        ensure!(
            manifest.format == FORMAT && manifest.generation == pointer.generation,
            "Mixed unified map generations"
        );
        ensure!(
            manifest.nodes < 2_000_000 && manifest.variants <= 100_000_000,
            "Unified index exceeds budget"
        );
        let bytes = fs::read(root.join("nodes.bin"))?;
        ensure!(
            bytes.len() == manifest.nodes * 256,
            "Truncated spatial nodes"
        );
        let mut nodes = Vec::with_capacity(manifest.nodes);
        for b in bytes.chunks_exact(256) {
            let node = Node {
                centre: std::array::from_fn(|k| f64_at(b, k * 8)),
                half: std::array::from_fn(|k| f64_at(b, 24 + k * 8)),
                counts: std::array::from_fn(|m| {
                    std::array::from_fn(|k| u32_at(b, 48 + (m * 5 + k) * 4))
                }),
                first: u64_at(b, 208),
                length: u32_at(b, 216) as usize,
                children: std::array::from_fn(|k| u32_at(b, 220 + k * 4)),
            };
            ensure!(
                node.centre.iter().all(|v| v.is_finite())
                    && node.half.iter().all(|v| v.is_finite() && *v >= 0.),
                "Invalid node bounds"
            );
            ensure!(
                node.first + node.length as u64 <= manifest.variants as u64,
                "Invalid spatial leaf range"
            );
            ensure!(
                node.children
                    .iter()
                    .all(|&c| c == NONE
                        || (c as usize > nodes.len() && (c as usize) < manifest.nodes)),
                "Invalid spatial children"
            );
            nodes.push(node);
        }
        if let Some(n) = nodes.first() {
            for mask in 0..8 {
                ensure!(
                    n.counts[mask].iter().map(|&v| v as u64).sum::<u64>() == manifest.totals[mask],
                    "Population count mismatch"
                );
            }
        }
        let leaves = File::open(root.join("leaves.bin"))?;
        let shapes = File::open(root.join("shapes.bin"))?;
        ensure!(
            leaves.metadata()?.len() == manifest.variants as u64 * 40
                && shapes.metadata()?.len() == manifest.shapes as u64 * 64,
            "Truncated unified index"
        );
        let named = serde_json::from_slice(&fs::read(root.join("named.json"))?)?;
        Ok(Self {
            root,
            manifest,
            named,
            nodes,
            leaves,
            shapes,
            pages: page_cache::Cache::new(PAGE_BUDGET, 100_000),
            shape_cache: page_cache::Cache::new(4 * 1024 * 1024, 8192),
            image_records: HashMap::new(),
            image_active: Default::default(),
            image_frame_key: None,
            clip_signature: vec![],
            clipped_nodes: HashMap::new(),
            samples: sampling::Cache::default(),
        })
    }
    fn page(&mut self, node_id: usize) -> Result<&[Record]> {
        if self.pages.get(&node_id).is_none() {
            let n = &self.nodes[node_id];
            ensure!(n.length <= 1_000_000, "Spatial leaf exceeds read budget");
            let mut bytes = vec![0; n.length * 40];
            self.leaves.seek(SeekFrom::Start(n.first * 40))?;
            self.leaves.read_exact(&mut bytes)?;
            let data = bytes
                .chunks_exact(40)
                .map(Record::decode)
                .collect::<Result<Vec<_>>>()?;
            let bytes = data.capacity() * std::mem::size_of::<Record>();
            self.pages.insert(node_id, data, bytes);
        }
        Ok(self.pages.peek(&node_id).unwrap())
    }
    fn shape(&mut self, id: u64, mask: u8) -> Result<Vec<Shape>> {
        if let Some(s) = self.shape_cache.get(&(id, mask)) {
            return Ok(s.clone());
        }
        let (mut low, mut high) = (0, self.manifest.shapes);
        let mut b = [0; 64];
        while low < high {
            let mid = (low + high) / 2;
            self.shapes.seek(SeekFrom::Start(mid as u64 * 64))?;
            self.shapes.read_exact(&mut b)?;
            if u64_at(&b, 0) < id {
                low = mid + 1;
            } else {
                high = mid;
            }
        }
        let mut found = vec![];
        for i in low..self.manifest.shapes.min(low + 4) {
            self.shapes.seek(SeekFrom::Start(i as u64 * 64))?;
            self.shapes.read_exact(&mut b)?;
            if u64_at(&b, 0) != id {
                break;
            }
            let s = Shape::decode(&b)?;
            if s.source & mask != 0 {
                found.push(s);
            }
        }
        let bytes = found.capacity() * std::mem::size_of::<Shape>();
        self.shape_cache.insert((id, mask), found.clone(), bytes);
        Ok(found)
    }
    fn clipped_node(&mut self, view: &View, id: usize, mask: usize) -> Result<Node> {
        if let Some(node) = self.clipped_nodes.get(&id) {
            return Ok(node.clone());
        }
        let mut counts = [[0u32; 5]; 8];
        let mut sum = [0.; 3];
        let mut total = 0u64;
        let mut stack = vec![id];
        while let Some(i) = stack.pop() {
            let n = &self.nodes[i];
            let volume = view.volume(n);
            if volume < 0 {
                continue;
            }
            if volume > 0 {
                let count = n.counts[mask].iter().map(|&v| v as u64).sum::<u64>();
                counts[mask]
                    .iter_mut()
                    .zip(n.counts[mask])
                    .for_each(|(a, b)| *a += b);
                for k in 0..3 {
                    sum[k] += n.centre[k] * count as f64;
                }
                total += count;
            } else if n.length > 0 {
                for r in self
                    .page(i)?
                    .iter()
                    .filter(|r| r.masks & (1 << mask) != 0 && view.admits(r))
                {
                    counts[mask][r.method as usize] += 1;
                    for k in 0..3 {
                        sum[k] += r.xyz[k];
                    }
                    total += 1;
                }
            } else {
                stack.extend(
                    n.children
                        .iter()
                        .filter(|&&c| c != NONE)
                        .map(|&c| c as usize),
                );
            }
        }
        let node = Node {
            centre: sum.map(|v| v / total.max(1) as f64),
            half: self.nodes[id].half,
            counts,
            first: 0,
            length: 0,
            children: [NONE; 8],
        };
        if self.clipped_nodes.len() >= 4096 {
            self.clipped_nodes.clear();
        }
        self.clipped_nodes.insert(id, node.clone());
        Ok(node)
    }
    /// Fetch nearby metadata independently of the sparse, all-depth drawing
    /// sample. A foreground galaxy must not lose its image just because many
    /// distant sources project behind it. This adds no population points/counts.
    fn foreground_records(&mut self,view:&View)->Result<Vec<Record>> {
        use std::{cmp::Reverse,collections::BinaryHeap};
        let mask=(view.mask&7)as usize;
        if self.nodes.is_empty()||mask==0{return Ok(vec![]);}
        let radius2=(view.scale*4.).powi(2);
        let gap=|n:&Node|(0..3).map(|k|((n.centre[k]-view.target[k]).abs()-n.half[k]).max(0.).powi(2)).sum::<f64>();
        let mut heap=BinaryHeap::new();heap.push(Reverse((0_u64,0_usize)));
        let mut records=vec![];let mut pages=0;let mut visited=0;
        while let Some(Reverse((_,id)))=heap.pop(){
            visited+=1;if visited>4096||pages>=128||records.len()>=MAX_RESOLVED_IMAGES{break;}
            let n=&self.nodes[id];
            if gap(n)>radius2||n.counts[mask].iter().all(|c|*c==0){continue;}
            if n.length==0 {
                for child in n.children.iter().copied().filter(|c|*c!=NONE){
                    let distance=gap(&self.nodes[child as usize]);
                    if distance<=radius2{heap.push(Reverse((distance.to_bits(),child as usize)));}
                }
            }else{
                pages+=1;
                for r in self.page(id)?{
                    if r.masks&(1<<mask)!=0 && view.admits(r)
                        && (0..3).map(|k|(r.xyz[k]-view.target[k]).powi(2)).sum::<f64>()<=radius2 {
                        records.push(r.clone());if records.len()>=MAX_RESOLVED_IMAGES{break;}
                    }
                }
            }
        }Ok(records)
    }
    pub fn query(&mut self, view: &View) -> Result<Scene> {
        self.query_mode(view, false)
    }
    pub fn query_natural(&mut self, view: &View) -> Result<Scene> {
        self.query_mode(view, true)
    }
    fn query_mode(&mut self, view: &View, sampled_positions: bool) -> Result<Scene> {
        let start = std::time::Instant::now();
        let mask = (view.mask & 7) as usize;
        ensure!(
            view.scale.is_finite()
                && view.scale > 0.
                && view.size.iter().all(|v| v.is_finite() && *v > 0.),
            "Invalid map viewport"
        );
        if let Some(s) = &view.slice {
            ensure!(
                s.origin.iter().chain(&s.normal).all(|v| v.is_finite())
                    && s.half_width.is_finite()
                    && s.half_width > 0.
                    && (s.normal.iter().map(|v| v * v).sum::<f64>() - 1.).abs() < 1e-8,
                "Invalid structure slice"
            );
        }
        let mut signature = vec![
            mask as u64,
            view.local_volume as u64,
            view.nearby_quality as u64,
        ];
        if view.local_volume {
            signature.extend(view.target.map(f64::to_bits));
            signature.push(view.scale.to_bits());
        }
        if let Some(s) = &view.slice {
            signature.extend(s.origin.map(f64::to_bits));
            signature.extend(s.normal.map(f64::to_bits));
            signature.push(s.half_width.to_bits());
        }
        if self.clip_signature != signature {
            self.clipped_nodes.clear();
            self.clip_signature = signature;
        }
        let mut scene = Scene {
            generation: self.manifest.generation.clone(),
            bytes: vec![],
            items: vec![],
            resolved: vec![],
            mask: view.mask,
            nearest: view.nearest,
            local_volume: view.local_volume,
            slice: view.slice.clone(),
            nearby_quality: view.nearby_quality,
            total: if view.nearest {
                self.manifest.nearest_counts[mask] as u64
            } else {
                self.manifest.totals[mask]
            },
            represented: 0,
            leaf_bytes: 0,
            elapsed_ms: 0.,
            sampled_positions,
        };
        if view.nearest {
            let offset = self.manifest.nearest_counts[..mask].iter().sum::<usize>() * 40;
            let mut bytes = vec![0; self.manifest.nearest_counts[mask] * 40];
            let mut f = File::open(self.root.join("nearest.bin"))?;
            f.seek(SeekFrom::Start(offset as u64))?;
            f.read_exact(&mut bytes)?;
            for b in bytes.chunks_exact(40) {
                let r = Record::decode(b)?;
                if view.admits(&r) {
                    Self::add_record(&mut scene, r);
                }
            }
        } else if sampled_positions && !self.nodes.is_empty() && mask > 0 {
            self.sample_visible(view, &mut scene)?;
        } else if !self.nodes.is_empty() && mask > 0 {
            let mut stack = vec![0usize];
            while let Some(i) = stack.pop() {
                let n = &self.nodes[i];
                let count = n.counts[mask].iter().map(|&v| v as u64).sum::<u64>();
                if count == 0 {
                    continue;
                }
                let volume = view.volume(n);
                if volume < 0 {
                    continue;
                }
                let Some(pixels) = view.bounds(n) else {
                    continue;
                };
                let reserve = 5 * (stack.len() + 8);
                let coarse = pixels < 10.
                    || (n.length > 0 && pixels < 80.)
                    || scene.bytes.len() / 16 + reserve + n.length.max(40) >= MAX_PRIMITIVES;
                if coarse {
                    if volume > 0 {
                        Self::add_node(&mut scene, n, mask);
                    } else {
                        let clipped = self.clipped_node(view, i, mask)?;
                        Self::add_node(&mut scene, &clipped, mask);
                    }
                } else if n.length > 0 {
                    scene.leaf_bytes += n.length * 40;
                    for r in self
                        .page(i)?
                        .iter()
                        .filter(|r| r.masks & (1 << mask) != 0 && view.admits(r))
                    {
                        Self::add_record(&mut scene, r.clone());
                    }
                } else {
                    // Spend the refinement budget near the target first. A
                    // fixed octant walk can exhaust it on distant foreground
                    // cells and leave the galaxy being approached aggregated.
                    let mut children = n
                        .children
                        .iter()
                        .copied()
                        .filter(|&c| c != NONE)
                        .collect::<Vec<_>>();
                    let distance = |id: u32| {
                        let c = &self.nodes[id as usize];
                        (0..3)
                            .map(|k| {
                                ((c.centre[k] - view.target[k]).abs() - c.half[k])
                                    .max(0.)
                                    .powi(2)
                            })
                            .sum::<f64>()
                    };
                    children.sort_unstable_by(|&a, &b| distance(b).total_cmp(&distance(a)));
                    stack.extend(children.into_iter().map(|c| c as usize));
                }
            }
        }
        ensure!(
            scene.bytes.len() / 16 <= MAX_PRIMITIVES + 512,
            "Spatial query exceeded its draw budget"
        );
        // Preserve the current image cohort during an orbit, but choose the
        // appropriate neighbourhood again after zooming, panning or refocusing.
        let key=([view.target[0].to_bits(),view.target[1].to_bits(),view.target[2].to_bits(),view.scale.to_bits()],view.mask);
        if self.image_frame_key!=Some(key) {self.image_active.clear();self.image_frame_key=Some(key);}
        let named_ids=self.named.iter().flat_map(|n|n.variants.iter().map(|v|v.id)).collect::<std::collections::HashSet<_>>();
        let foreground=if sampled_positions&&!view.local_volume&&!view.nearest&&view.scale<1. {
            self.foreground_records(view)?
        }else{vec![]};
        // Resolve only large, on-screen objects. All other detail stays on disk.
        let mut near = scene
            .items
            .iter()
            .filter_map(|item| item.record.as_ref())
            .chain(foreground.iter())
            .chain(self.image_records.values())
            .filter(|r| view.admits(r) && r.masks & (1 << mask) != 0)
            .filter_map(|r| {
                let xy = view.project(r.xyz)?;
                let q = view.camera.rotate(std::array::from_fn(|k| r.xyz[k] - view.target[k]));
                let factor = view.size[0].min(view.size[1]) * 1.32
                    / (3. * view.scale + q[2]).max(view.scale * 0.01);
                // Retain a partly visible photograph even after its catalogue
                // centre moves outside the canvas. The maximum display boost
                // is used conservatively; the UI still clips to the viewport.
                let pad=(r.radius*factor*32.).max(64.);
                if xy[0]< -pad || xy[1]< -pad || xy[0]>view.size[0]+pad || xy[1]>view.size[1]+pad {
                    return None;
                }
                (2. * r.radius * factor >= 0.05).then_some((factor, r.clone()))
            })
            .collect::<Vec<_>>();
        // A sparse overview sample must not decide whether a known galaxy
        // image exists. Retain named image placements and previously resolved
        // records independently of the point budget, at native positions.
        // This adds no catalogue counts or synthetic galaxy positions.
        for n in &self.named {
            let Some(v)=n.variants.iter().find(|v|v.masks&(1<<mask)!=0) else {continue;};
            if near.iter().any(|(_,r)|r.id==v.id) {continue;}
            let radius=match n.pgc {17223=>0.0047,3085=>0.0027,_=>0.02};
            let r=Record{xyz:v.xyz,radius,id:v.id,locator:v.locator,masks:v.masks,source:v.source,method:0,nearest:true,members:1};
            if !view.admits(&r) {continue;}
            let Some(xy)=view.project(r.xyz) else {continue;};
            let q=view.camera.rotate(std::array::from_fn(|k|r.xyz[k]-view.target[k]));
            let factor=view.size[0].min(view.size[1])*1.32/(3.*view.scale+q[2]).max(view.scale*0.01);
            let pad=(r.radius*factor*32.).max(64.);
            if xy[0]< -pad||xy[1]< -pad||xy[0]>view.size[0]+pad||xy[1]>view.size[1]+pad {continue;}
            near.push((factor,r));
        }
        // Do not rerank a small top-N set by camera depth: that makes portraits
        // turn into dots while their centres are still on screen. Resolve up
        // to the existing metadata-cache bound, with camera-independent rank.
        let rank=|r:&Record|(0..3).map(|k|(r.xyz[k]-view.target[k]).powi(2)).sum::<f64>()/r.radius.powi(2);
        near.sort_unstable_by(|a,b|self.image_active.contains(&b.1.id).cmp(&self.image_active.contains(&a.1.id))
            .then_with(||{let nearby=|r:&Record|r.xyz.iter().map(|v|v*v).sum::<f64>()<=25.;nearby(&b.1).cmp(&nearby(&a.1))})
            .then_with(||named_ids.contains(&b.1.id).cmp(&named_ids.contains(&a.1.id)))
            .then_with(||rank(&a.1).total_cmp(&rank(&b.1))).then_with(||a.1.id.cmp(&b.1.id)));
        let mut ids=std::collections::HashSet::new();
        near.retain(|(_,r)| ids.insert(r.id));
        near.truncate(MAX_RESOLVED_IMAGES);
        let protected=near.iter().map(|(_,r)|r.id).collect::<std::collections::HashSet<_>>();
        for (factor, r) in near {
            let shapes = self.shape(r.id, view.mask)?;
            let shape = shapes.first().cloned();
            let d = r.xyz.iter().map(|v| v * v).sum::<f64>().sqrt();
            let radius = shape
                .as_ref()
                .map_or(0.01_f64.min(2. / factor), |s| s.radius(d));
            if radius * factor * 2. >= 0.05 || self.named.iter().any(|n|matches!(n.pgc,17223|3085|2557|5818)&&n.variants.iter().any(|v|v.id==r.id)) {
                if shape.is_some() {
                    if self.image_records.len()>=MAX_RESOLVED_IMAGES && !self.image_records.contains_key(&r.id) {
                        let distance=|r:&Record| (0..3).map(|k|(r.xyz[k]-view.target[k]).powi(2)).sum::<f64>();
                        if let Some(id)=self.image_records.values().filter(|r|!protected.contains(&r.id)).max_by(|a,b|distance(a).total_cmp(&distance(b))).map(|r|r.id) {
                            self.image_records.remove(&id);
                        }
                    }
                    if self.image_records.len()<MAX_RESOLVED_IMAGES || self.image_records.contains_key(&r.id) {
                        self.image_records.insert(r.id,r.clone());
                    }
                }
                scene.resolved.push(Resolved {
                    record: r,
                    shape,
                    alternate_shape: shapes.get(1).cloned(),
                    radius,
                });
            }
        }
        self.image_active=scene.resolved.iter().filter(|r|r.shape.is_some()).map(|r|r.record.id).collect();
        scene.elapsed_ms = start.elapsed().as_secs_f64() * 1000.;
        Ok(scene)
    }
    fn add_record(scene: &mut Scene, r: Record) {
        scene.bytes.extend(
            r.xyz
                .map(|v| v as f32)
                .into_iter()
                .chain([8. + r.method as f32])
                .flat_map(f32::to_ne_bytes),
        );
        scene.represented += 1;
        scene.items.push(Item {
            xyz: r.xyz,
            count: 1,
            radius: r.radius,
            record: Some(r),
        });
    }
    fn add_node(scene: &mut Scene, n: &Node, mask: usize) {
        let mut total = 0;
        for (method, &count) in n.counts[mask].iter().enumerate() {
            if count > 0 {
                // Counts are exact; a coarse cell's projected location is approximate.
                // Split weights above f32's integer range so no counts are rounded.
                let mut remaining = count;
                while remaining > 0 {
                    let weight = remaining.min(1_000_000);
                    remaining -= weight;
                    scene.bytes.extend(
                        n.centre
                            .map(|v| v as f32)
                            .into_iter()
                            .chain([(weight * 8 + method as u32) as f32])
                            .flat_map(f32::to_ne_bytes),
                    );
                }
                total += count;
            }
        }
        if total > 0 {
            scene.represented += total as u64;
            scene.items.push(Item {
                xyz: n.centre,
                count: total,
                radius: n.half.iter().map(|v| v * v).sum::<f64>().sqrt(),
                record: None,
            });
        }
    }
    pub fn cache_audit(&self) -> serde_json::Value {
        let metadata=self.image_records.capacity()*(std::mem::size_of::<Record>()+24)
            +self.image_active.capacity()*24+self.clipped_nodes.capacity()*(std::mem::size_of::<Node>()+24)
            +self.clip_signature.capacity()*8;
        serde_json::json!({"pages":self.pages.audit(),"shapes":self.shape_cache.audit(),
            "resident_bytes":self.nodes.capacity()*std::mem::size_of::<Node>()+self.pages.bytes()+self.shape_cache.bytes()+self.samples.bytes()+metadata,
            "metadata_bytes":metadata,
            "overview_samples_bytes":self.samples.bytes()})
    }
    /// Compatibility path for callers without a retained detail worker.
    /// The UI owns a persistent Reader on its independent bounded I/O lane.
    pub fn detail(&self, r: &Record) -> Result<serde_json::Value> {
        detail_index::Reader::new(std::sync::Arc::new(self.manifest.clone()), None).detail(r)
    }
}

#[derive(Clone, Copy)]
pub struct Region {
    pub label: &'static str,
    pub ra: f64,
    pub dec: f64,
    pub distance: f64,
    pub scale: f64,
}
impl Region {
    pub fn target(&self) -> [f64; 3] {
        starmaps_core::icrs_direction(Some(self.ra), Some(self.dec))
            .unwrap()
            .map(|v| v * self.distance)
    }
}
// Bookmarks are labelled regions, not asserted physical membership lists.
pub const REGIONS: [Region; 8] = [
    Region {
        label: "Local Group region",
        ra: 10.6847,
        dec: 41.2688,
        distance: 0.38,
        scale: 1.6,
    },
    Region {
        label: "Virgo region · M87",
        ra: 187.7059,
        dec: 12.3911,
        distance: 16.123,
        scale: 12.,
    },
    Region {
        label: "Fornax region · NGC 1399",
        ra: 54.6209,
        dec: -35.4506,
        distance: 20.2167,
        scale: 10.,
    },
    Region {
        label: "Centaurus region",
        ra: 192.2058,
        dec: -41.3109,
        distance: 37.1289,
        scale: 18.,
    },
    Region {
        label: "Norma / Great Attractor region",
        ra: 243.8627,
        dec: -60.9157,
        distance: 72.6571,
        scale: 32.,
    },
    Region {
        label: "Perseus region · NGC 1275",
        ra: 49.9507,
        dec: 41.5117,
        distance: 68.8652,
        scale: 22.,
    },
    Region {
        label: "Perseus–Pisces region",
        ra: 40.,
        dec: 35.,
        distance: 70.,
        scale: 45.,
    },
    Region {
        label: "Coma region",
        ra: 194.95,
        dec: 27.98,
        distance: 100.,
        scale: 25.,
    },
];

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn structure_slice_preserves_exact_counts_on_coarse_cells_and_reuses_clipping() {
        use std::io::Write;
        let temp = tempfile::tempdir_in(crate::repository().join("datasets")).unwrap();
        let mut leaves = File::create(temp.path().join("leaves.bin")).unwrap();
        for (i, z) in [0_f32, 0.1, 0.5, -0.5].into_iter().enumerate() {
            for f in [0.1_f32, 0.1, z, 0.000001] {
                leaves.write_all(&f.to_le_bytes()).unwrap();
            }
            leaves.write_all(&(i as u64).to_le_bytes()).unwrap();
            leaves.write_all(&0_u64.to_le_bytes()).unwrap();
            leaves
                .write_all(&[254, 0, 1, 1, if i == 3 { 0 } else { 1 }, 1, 0, 0])
                .unwrap();
        }
        drop(leaves);
        let mut counts = [[0; 5]; 8];
        for c in counts.iter_mut().skip(1) {
            c[1] = 4;
        }
        let mut store = Store {
            root: temp.path().into(),
            manifest: Manifest {
                format: FORMAT.into(),
                generation: "slice-test".into(),
                nodes: 1,
                variants: 4,
                totals: [0, 4, 4, 4, 4, 4, 4, 4],
                nearest_counts: [0; 8],
                shapes: 0,
                max_distances: [1.; 8],
                parts: vec![],
                coordinate_policy: String::new(),
                identity_policy: String::new(),
                nearest_policy: String::new(),
            },
            named: vec![],
            nodes: vec![Node {
                centre: [0.; 3],
                half: [1.; 3],
                counts,
                first: 0,
                length: 4,
                children: [NONE; 8],
            }],
            leaves: File::open(temp.path().join("leaves.bin")).unwrap(),
            shapes: File::create(temp.path().join("shapes.bin")).unwrap(),
            pages: page_cache::Cache::new(PAGE_BUDGET, 100_000),
            shape_cache: page_cache::Cache::new(4 * 1024 * 1024, 8192),
            image_records: HashMap::new(),
            image_active: Default::default(),
            image_frame_key: None,
            clip_signature: vec![],
            clipped_nodes: HashMap::new(),
            samples: sampling::Cache::default(),
        };
        let mut view = View {
            camera: Camera {
                rows: [[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]],
            },
            target: [0.; 3],
            scale: 100.,
            size: [1400., 900.],
            mask: 15,
            nearest: false,
            local_volume: false,
            slice: Some(Slice {
                origin: [0.; 3],
                normal: [0., 0., 1.],
                half_width: 0.15,
            }),
            nearby_quality: false,
        };
        let s = store.query(&view).unwrap();
        assert_eq!(s.represented, 2);
        assert!(
            s.items.iter().all(|i| i.record.is_none()),
            "This must exercise coarse boundary aggregation"
        );
        assert_eq!(store.clipped_nodes.len(), 1);
        let signature = store.clip_signature.clone();
        view.camera.turn(0.2, 0.1);
        assert_eq!(store.query(&view).unwrap().represented, 2);
        assert_eq!(store.clip_signature, signature);
        view.slice.as_mut().unwrap().origin[2] = 0.5;
        view.slice.as_mut().unwrap().half_width = 0.1;
        assert_eq!(store.query(&view).unwrap().represented, 1);
        assert_ne!(store.clip_signature, signature);
        view.slice = None;
        assert_eq!(store.query(&view).unwrap().represented, 4);
        view.nearby_quality = true;
        assert_eq!(store.query(&view).unwrap().represented, 3);
        view.nearby_quality = false;
        assert_eq!(store.query(&view).unwrap().represented, 4);
        // A wide screen can retain a centre outside the old radial boundary.
        assert!(view.contains([101., 0., 0.]));
        view.slice = Some(Slice {
            origin: [0.; 3],
            normal: [0., 0., 2.],
            half_width: 1.,
        });
        assert!(store.query(&view).is_err());
    }
    #[test]
    fn conservative_bounds_keep_near_plane_and_reject_offscreen_boxes() {
        let view = View {
            camera: Camera {
                rows: [[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]],
            },
            target: [0.; 3],
            scale: 1.,
            size: [1000., 800.],
            mask: 7,
            nearest: false,
            local_volume: false,
            slice: None,
            nearby_quality: false,
        };
        let mut node = Node {
            centre: [0., 0., -3.],
            half: [1.; 3],
            counts: [[0; 5]; 8],
            first: 0,
            length: 0,
            children: [NONE; 8],
        };
        assert!(view.bounds(&node).unwrap().is_infinite());
        node.centre = [1000., 0., 0.];
        assert!(view.bounds(&node).is_none());
        node.centre = [0., 0., 0.];
        assert!(view.bounds(&node).is_some());
        node.centre = [200., 0., 100.];
        node.half = [10., 1., 680.];
        let wide = View {
            scale: 200.,
            size: [1400., 900.],
            ..view
        };
        assert!(
            wide.bounds(&node).is_some(),
            "Near-depth magnification must not cull a box containing visible far points"
        );
    }
    #[test]
    fn weighted_encoding_preserves_large_counts() {
        let mut scene = Scene {
            generation: String::new(),
            bytes: vec![],
            items: vec![],
            resolved: vec![],
            mask: 7,
            nearest: false,
            total: 0,
            represented: 0,
            leaf_bytes: 0,
            elapsed_ms: 0.,
            local_volume: false,
            slice: None,
            nearby_quality: false,
            sampled_positions: false,
        };
        let mut n = Node {
            centre: [0.; 3],
            half: [1.; 3],
            counts: [[0; 5]; 8],
            first: 0,
            length: 0,
            children: [NONE; 8],
        };
        n.counts[7][3] = 22_431_348;
        Store::add_node(&mut scene, &n, 7);
        let count: u64 = scene
            .bytes
            .chunks_exact(16)
            .map(|b| (f32_at(b, 12) / 8.).floor() as u64)
            .sum();
        assert_eq!(count, 22_431_348);
        assert_eq!(scene.represented, count);
    }
    #[test]
    #[ignore = "Read-only neighbourhood transition against the prepared local catalogue"]
    fn zooming_from_home_reprioritizes_nearby_named_galaxy_images() {
        let mut store=Store::open(&default_cache()).unwrap();
        let mut view=View {camera:Camera::north_up(170.,35.),target:crate::extragalactic_milky_way::centre(),scale:0.06,
            size:[1600.,1000.],mask:15,nearest:false,local_volume:false,slice:None,nearby_quality:true};
        store.query_natural(&view).unwrap();
        view.scale=12.*0.44*1000./1600.;view.camera=structure_camera();
        let scene=store.query_natural(&view).unwrap();let mut checked=0;
        for pgc in [2557,5818,28630,50063,48082] {
            let Some(n)=store.named.iter().find(|n|n.pgc==pgc)else{continue;};
            let Some(v)=n.variants.iter().find(|v|v.masks&(1<<7)!=0)else{continue;};
            let Some(p)=view.project(v.xyz)else{continue;};
            if p[0]<16.||p[1]<16.||p[0]>1584.||p[1]>984. {continue;}
            assert!(scene.resolved.iter().any(|r|r.record.id==v.id&&r.shape.is_some()),"Nearby named galaxy {pgc} was crowded out by old Home records");checked+=1;
        }
        assert!(checked>=3);
    }
    #[test]
    #[ignore = "Read-only full-orbit continuity check against the prepared local catalogue"]
    fn natural_image_records_stay_visible_through_a_full_orbit() {
        let mut store=Store::open(&default_cache()).unwrap();
        let mut previous:Vec<Resolved>=vec![];let mut checked=0;let mut reports=vec![];
        for i in 0..=72 {
            let mut camera=Camera::north_up(170.,35.);
            camera.turn(i as f64*std::f64::consts::TAU/72.,0.2);
            let view=View {camera,target:crate::extragalactic_milky_way::centre(),scale:3.4,
                size:[1400.,900.],mask:15,nearest:false,local_volume:false,slice:None,nearby_quality:true};
            let scene=store.query_natural(&view).unwrap();
            let ids=scene.resolved.iter().map(|r|r.record.id).collect::<std::collections::HashSet<_>>();
            for r in &previous {
                let Some(p)=view.project(r.record.xyz)else{continue;};
                if p[0]<32.||p[1]<32.||p[0]>1368.||p[1]>868. {continue;}
                let q=view.camera.rotate(std::array::from_fn(|k|r.record.xyz[k]-view.target[k]));
                let diameter=2.*r.radius*view.size[0].min(view.size[1])*1.32/(3.*view.scale+q[2]);
                if diameter<0.05 {continue;}
                assert!(ids.contains(&r.record.id),"Onscreen image {} disappeared at orbit step {i}",r.record.id);
                checked+=1;
            }
            reports.push(serde_json::json!({"frame":i,"resolved":scene.resolved.len(),"query_ms":scene.elapsed_ms}));
            previous=scene.resolved.into_iter().filter(|r|r.shape.is_some()).collect();
        }
        assert!(checked>1000,"Must check an actual population across the whole rotation");
        let output=crate::repository().join("datasets/performance/galaxy-rotation");std::fs::create_dir_all(&output).unwrap();
        std::fs::write(output.join("catalogue-orbit.json"),serde_json::to_vec_pretty(&serde_json::json!({"checked_persistent_images":checked,"frames":reports})).unwrap()).unwrap();
        println!("Full orbit: {checked} on-screen image continuity checks passed");
    }
    #[test]
    fn angular_shape_preserves_apparent_ellipse_without_inventing_depth() {
        let s = Shape {
            id: 1,
            render_key: 1,
            pgc: 1,
            ra: 10.,
            dec: 40.,
            major: 2.,
            ratio: 0.3,
            pa: 45.,
            morphology: 3.,
            source: 1,
        };
        let a = s.axes();
        assert_eq!(a[2], [0.; 3]);
        assert!((starmaps_core::dot(a[0], a[0]) - 1.).abs() < 1e-10);
        assert!((starmaps_core::dot(a[1], a[1]) - s.ratio.powi(2)).abs() < 1e-10);
        let mut elliptical = s.clone(); elliptical.morphology = -5.;
        assert_eq!(a, elliptical.axes(), "Morphology does not measure unseen depth");
        assert!(starmaps_core::dot(a[0], a[1]).abs() < 1e-10);
    }
}
