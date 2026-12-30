//! Population-balanced overview samples at real catalogue positions. The
//! spatial tree selects visibility, never the order in which detail is spent.
use super::*;

const PER_METHOD: usize = 8;
const CACHE_BYTES: usize = 48 * 1024 * 1024;

#[derive(Default)]
pub(super) struct Cache {
    rows: HashMap<(usize, usize), Vec<Record>>,
    bytes: usize,
}

impl Cache { pub(super) fn bytes(&self) -> usize { self.bytes + self.rows.capacity() * 64 } }

// Stable display-only permutation; independent of tree traversal and camera.
fn priority(mut id: u64) -> u64 {
    id = (id ^ (id >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    id = (id ^ (id >> 27)).wrapping_mul(0x94d049bb133111eb);
    id ^ (id >> 31)
}

fn quotas(counts: [u64; 5], budget: usize) -> [usize; 5] {
    let total = counts.iter().sum::<u64>();
    if total <= budget as u64 {
        return counts.map(|v| v as usize);
    }
    let mut result = counts.map(|c| usize::from(c > 0));
    let reserved = result.iter().sum::<usize>();
    let remaining = budget - reserved;
    let capacity = total - reserved as u64;
    let mut residual = vec![];
    for (m, count) in counts.into_iter().enumerate() {
        let numerator = count.saturating_sub(1) * remaining as u64;
        result[m] += (numerator / capacity) as usize;
        residual.push((numerator % capacity, m));
    }
    residual.sort_unstable_by(|a, b| b.cmp(a));
    let rest = budget - result.iter().sum::<usize>();
    for (_, m) in residual.into_iter().take(rest) {
        result[m] += 1;
    }
    result
}

struct Leaf {
    id: usize,
    counts: [u32; 5],
    boundary: bool,
    weights: Vec<(u8, u32)>,
}

impl Store {
    pub(super) fn sample_visible(&mut self, view: &View, scene: &mut Scene) -> Result<()> {
        let mask = (view.mask & 7) as usize;
        let mut leaves = vec![];
        let mut stack = vec![0usize];
        while let Some(id) = stack.pop() {
            let n = &self.nodes[id];
            if n.counts[mask].iter().all(|c| *c == 0) || view.bounds(n).is_none() {
                continue;
            }
            let volume = view.volume(n);
            if volume < 0 {
                continue;
            }
            if n.length == 0 {
                // Stable native leaf order. Sampling below spans the complete
                // visible population, not just the first refined octants.
                stack.extend(
                    n.children
                        .iter()
                        .rev()
                        .filter(|&&c| c != NONE)
                        .map(|&c| c as usize),
                );
            } else {
                let counts = if volume > 0 {
                    n.counts[mask]
                } else {
                    self.clipped_node(view, id, mask)?.counts[mask]
                };
                if counts.iter().any(|c| *c > 0) {
                    leaves.push(Leaf {
                        id,
                        counts,
                        boundary: volume == 0,
                        weights: vec![],
                    });
                }
            }
        }
        let totals: [u64; 5] =
            std::array::from_fn(|m| leaves.iter().map(|l| l.counts[m] as u64).sum());
        let limits = quotas(totals, MAX_PRIMITIVES);
        for method in 0..5 {
            let count = totals[method];
            let limit = limits[method] as u64;
            let mut index = 0;
            let mut base = 0;
            for j in 0..limit {
                let start = j * count / limit;
                let end = (j + 1) * count / limit;
                // One actual object per population stratum; integral weights
                // add to the exact admitted total, separately for each method.
                let rank = start + priority(j ^ ((method as u64 + 1) << 48)) % (end - start);
                while rank >= base + leaves[index].counts[method] as u64 {
                    base += leaves[index].counts[method] as u64;
                    index += 1;
                }
                leaves[index]
                    .weights
                    .push((method as u8, (end - start) as u32));
            }
        }
        for leaf in leaves.iter().filter(|l| !l.weights.is_empty()) {
            let wanted: [usize; 5] = std::array::from_fn(|m| {
                leaf.weights
                    .iter()
                    .filter(|(k, _)| *k as usize == m)
                    .count()
            });
            let key = (leaf.id, mask);
            let small = !leaf.boundary && wanted.iter().all(|n| *n <= PER_METHOD);
            let records = if small && self.samples.rows.contains_key(&key) {
                self.samples.rows[&key].clone()
            } else {
                scene.leaf_bytes += self.nodes[leaf.id].length * 40;
                let mut records = self
                    .page(leaf.id)?
                    .iter()
                    .filter(|r| r.masks & (1 << mask) != 0 && (!leaf.boundary || view.admits(r)))
                    .cloned()
                    .collect::<Vec<_>>();
                records.sort_unstable_by_key(|r| (r.method, priority(r.id), r.id));
                if !leaf.boundary && !self.samples.rows.contains_key(&key) {
                    let mut seen = [0; 5];
                    let compact = records
                        .iter()
                        .filter(|r| {
                            let n = &mut seen[r.method as usize];
                            *n += 1;
                            *n <= PER_METHOD
                        })
                        .cloned()
                        .collect::<Vec<_>>();
                    let size = compact.capacity() * std::mem::size_of::<Record>();
                    // Bound resident payload and map overhead; evict in batches
                    // to avoid a whole-cache flush during a slow orbit.
                    if self.samples.bytes + size > CACHE_BYTES || self.samples.rows.len() >= 90_000
                    {
                        let keys = self
                            .samples
                            .rows
                            .keys()
                            .take(self.samples.rows.len() / 4 + 1)
                            .copied()
                            .collect::<Vec<_>>();
                        for k in keys {
                            if let Some(v) = self.samples.rows.remove(&k) {
                                self.samples.bytes -= v.capacity() * std::mem::size_of::<Record>();
                            }
                        }
                    }
                    self.samples.bytes += size;
                    self.samples.rows.insert(key, compact);
                }
                records
            };
            let mut used = [0; 5];
            let offsets: [usize; 5] =
                std::array::from_fn(|m| records.partition_point(|r| (r.method as usize) < m));
            for &(method, weight) in &leaf.weights {
                let r = records
                    .get(offsets[method as usize] + used[method as usize])
                    .filter(|r| r.method == method)
                    .context("Missing admitted catalogue representative")?
                    .clone();
                used[method as usize] += 1;
                scene.bytes.extend(
                    r.xyz
                        .map(|v| v as f32)
                        .into_iter()
                        .chain([(weight * 8 + method as u32) as f32])
                        .flat_map(f32::to_ne_bytes),
                );
                scene.items.push(Item {
                    xyz: r.xyz,
                    count: weight,
                    radius: r.radius,
                    record: Some(r),
                });
            }
        }
        scene.represented = totals.iter().sum();
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    #[test]
    fn quotas_keep_rare_methods_and_never_overspend_or_duplicate() {
        for counts in [
            [0, 1, 1, 80_000, 0],
            [12, 3, 7, 0, 1],
            [0, 2, 2, 39_997, 0],
            [1, 1, 1, 1, 24_000_000],
        ] {
            let q = quotas(counts, MAX_PRIMITIVES);
            assert_eq!(
                q.iter().sum::<usize>(),
                MAX_PRIMITIVES.min(counts.iter().sum::<u64>() as usize)
            );
            for m in 0..5 {
                assert!(q[m] as u64 <= counts[m]);
                assert_eq!(q[m] > 0, counts[m] > 0);
            }
        }
    }

    #[test]
    fn global_sample_spans_every_octant_at_native_positions_with_exact_method_weights() {
        let temp = tempfile::tempdir_in(crate::repository().join("datasets")).unwrap();
        let mut f = File::create(temp.path().join("leaves.bin")).unwrap();
        let mut nodes = vec![];
        let mut root = Node {
            centre: [0.; 3],
            half: [5.; 3],
            counts: [[0; 5]; 8],
            first: 0,
            length: 0,
            children: [NONE; 8],
        };
        let mut all = HashMap::new();
        for octant in 0..8 {
            let centre = std::array::from_fn(|k| if octant & (1 << k) == 0 { -3. } else { 3. });
            let mut n = Node {
                centre,
                half: [0.5; 3],
                counts: [[0; 5]; 8],
                first: (octant * 10_000) as u64,
                length: 10_000,
                children: [NONE; 8],
            };
            root.children[octant] = (octant + 1) as u32;
            for j in 0..10_000 {
                let id = (octant * 10_000 + j) as u64;
                let xyz: [f32; 3] = std::array::from_fn(|k| {
                    (centre[k] + (j % 100) as f64 * 0.00001 * (k + 1) as f64) as f32
                });
                let method = 1 + (j % 4).min(2) as u8;
                for v in xyz.into_iter().chain([1e-8]) {
                    f.write_all(&v.to_le_bytes()).unwrap();
                }
                f.write_all(&id.to_le_bytes()).unwrap();
                f.write_all(&0u64.to_le_bytes()).unwrap();
                f.write_all(&[254, 0, 1, method, 1, 1, 0, 0]).unwrap();
                all.insert(id, xyz.map(|v| v as f64));
                for mask in 1..8 {
                    n.counts[mask][method as usize] += 1;
                    root.counts[mask][method as usize] += 1;
                }
            }
            nodes.push(n);
        }
        nodes.insert(0, root);
        drop(f);
        let mut store = Store {
            root: temp.path().into(),
            manifest: Manifest {
                format: FORMAT.into(),
                generation: "sampling-test".into(),
                nodes: 9,
                variants: 80_000,
                totals: [0, 80_000, 80_000, 80_000, 80_000, 80_000, 80_000, 80_000],
                nearest_counts: [0; 8],
                shapes: 0,
                max_distances: [10.; 8],
                parts: vec![],
                coordinate_policy: String::new(),
                identity_policy: String::new(),
                nearest_policy: String::new(),
            },
            named: vec![],
            nodes,
            leaves: File::open(temp.path().join("leaves.bin")).unwrap(),
            shapes: File::create(temp.path().join("shapes.bin")).unwrap(),
            pages: page_cache::Cache::new(PAGE_BUDGET, 100_000),
            shape_cache: page_cache::Cache::new(4*1024*1024, 8192),
            image_records: HashMap::new(),
            image_active: Default::default(),
            image_frame_key: None,
            clip_signature: vec![],
            clipped_nodes: HashMap::new(),
            samples: Cache::default(),
        };
        let mut view = View {
            camera: Camera {
                rows: [[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]],
            },
            target: [0.; 3],
            scale: 20.,
            size: [1400., 900.],
            mask: 15,
            nearest: false,
            local_volume: false,
            slice: None,
            nearby_quality: false,
        };
        let scene = store.query_natural(&view).unwrap();
        assert_eq!(scene.represented, 80_000);
        assert_eq!(scene.items.len(), MAX_PRIMITIVES);
        let mut octants = [0; 8];
        let mut weights = [0u64; 5];
        let mut ids = std::collections::HashSet::new();
        for item in &scene.items {
            let r = item.record.as_ref().unwrap();
            assert_eq!(all[&r.id], item.xyz);
            assert!(ids.insert(r.id));
            octants[(r.id / 10_000) as usize] += 1;
            weights[r.method as usize] += item.count as u64;
        }
        assert_eq!(weights, [0, 20_000, 20_000, 40_000, 0]);
        assert!(
            octants.iter().all(|n| (n - 5000i32).abs() < 4),
            "No octant may consume the detail budget first: {octants:?}"
        );
        assert_eq!(
            scene.bytes,
            store.query_natural(&view).unwrap().bytes,
            "A fixed camera must not shimmer between queries"
        );
        view.slice = Some(Slice {
            origin: [0.; 3],
            normal: [0., 0., 1.],
            half_width: 2.9,
        });
        assert_eq!(
            store.query_natural(&view).unwrap().represented,
            0,
            "Do not fill real empty regions"
        );
        view.slice.as_mut().unwrap().half_width = 3.0005;
        let cut = store.query_natural(&view).unwrap();
        assert!(
            cut.items
                .iter()
                .all(|i| view.admits(i.record.as_ref().unwrap()))
        );
        assert_eq!(cut.represented, store.query(&view).unwrap().represented);
    }

    #[test]
    #[ignore = "Read-only benchmark against the installed full galaxy cache"]
    fn full_catalogue_overview_sampling_benchmark() {
        let mut store = Store::open(&default_cache()).unwrap();
        let mut reports = vec![];
        for scale in [40., 160., 1200., 5000.] {
            let mut view = View {
                camera: structure_camera(),
                target: [0.; 3],
                scale,
                size: [1600., 900.],
                mask: 15,
                nearest: false,
                local_volume: false,
                slice: Some(Slice {
                    origin: [0.; 3],
                    normal: structure_camera().rows[2],
                    half_width: scale,
                }),
                nearby_quality: true,
            };
            let mut old = None;
            for phase in 0..3 {
                if phase == 2 {
                    view.camera.turn(0.1, 0.03);
                }
                let s = store.query_natural(&view).unwrap();
                assert!(s.items.len() <= MAX_PRIMITIVES);
                assert!(s.items.iter().all(|i| i.record.is_some()));
                let weight: u64 = s
                    .bytes
                    .chunks_exact(16)
                    .map(|b| (f32_at(b, 12) / 8.).floor() as u64)
                    .sum();
                assert_eq!(weight, s.represented);
                if phase == 1 {
                    assert_eq!(old.as_ref().unwrap(), &s.bytes);
                }
                old = Some(s.bytes.clone());
                reports.push(serde_json::json!({"scale_mpc":scale,"phase":phase,"query_ms":s.elapsed_ms,"samples":s.items.len(),"represented":s.represented,"page_cache_bytes":store.pages.bytes(),"sample_cache_bytes":store.samples.bytes,"sample_cache_leaves":store.samples.rows.len()}));
            }
        }
        let output = crate::repository().join("datasets/performance/galaxy-places");
        fs::create_dir_all(&output).unwrap();
        fs::write(
            output.join("sampling-benchmark.json"),
            serde_json::to_vec_pretty(&reports).unwrap(),
        )
        .unwrap();
        println!("{}", serde_json::to_string_pretty(&reports).unwrap());
    }
}
