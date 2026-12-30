//! Bounded, hash-checked physical moon meshes. Colours describe an observed side,
//! not a measured global albedo map; photographic confidence is never opacity.
use serde::{Deserialize, Serialize};
use std::{
    collections::HashMap,
    sync::{Arc, Mutex, OnceLock},
};
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SurfaceModel {
    pub path: String,
    pub sha256: String,
    pub vertices: usize,
    pub triangles: usize,
    pub bounds_km: [[f64; 3]; 2],
    pub max_radius_km: f64,
    pub kind: String,
    #[serde(default)]
    pub orientation: String,
    pub source_page: String,
    pub credit: String,
    pub note: String,
    pub basis_icrf: [[f64; 3]; 3],
    pub photo_vertex_fraction: f64,
}
#[derive(Debug)]
pub struct SurfaceData {
    pub positions: Vec<[f32; 3]>,
    pub normals: Vec<[f32; 3]>,
    pub colours: Vec<[u8; 4]>,
    pub faces: Vec<[u32; 3]>,
}
impl SurfaceData {
    pub fn decode(bytes: &[u8]) -> Option<Self> {
        if bytes.len() < 16 || &bytes[..8] != b"SURF01\0\0" {
            return None;
        }
        let count = |at| u32::from_le_bytes(bytes[at..at + 4].try_into().unwrap()) as usize;
        let (nv, nf) = (count(8), count(12));
        if !(4..=50_000).contains(&nv)
            || !(4..=100_000).contains(&nf)
            || bytes.len() != 16 + 28 * nv + 12 * nf
        {
            return None;
        }
        let vectors = |start: usize| -> Option<Vec<[f32; 3]>> {
            (0..nv)
                .map(|i| {
                    let a = std::array::from_fn(|j| {
                        let at = start + 12 * i + 4 * j;
                        f32::from_le_bytes(bytes[at..at + 4].try_into().unwrap())
                    });
                    a.iter()
                        .all(|v| v.is_finite() && v.abs() < 10_000.)
                        .then_some(a)
                })
                .collect()
        };
        let positions = vectors(16)?;
        let normals = vectors(16 + 12 * nv)?;
        if normals
            .iter()
            .any(|n| (n.iter().map(|x| x * x).sum::<f32>() - 1.).abs() > 0.01)
        {
            return None;
        }
        let colours = bytes[16 + 24 * nv..16 + 28 * nv]
            .chunks_exact(4)
            .map(|c| c.try_into().unwrap())
            .collect();
        let faces: Vec<[u32; 3]> = bytes[16 + 28 * nv..]
            .chunks_exact(12)
            .map(|c| {
                std::array::from_fn(|j| u32::from_le_bytes(c[j * 4..j * 4 + 4].try_into().unwrap()))
            })
            .collect();
        if faces.iter().flatten().any(|&i| i as usize >= nv) {
            return None;
        }
        Some(Self {
            positions,
            normals,
            colours,
            faces,
        })
    }
}
impl SurfaceModel {
    /// Keep a close inspection clear of the parent's physical disc. Directions
    /// and radius use the same units; this changes only the inspection camera.
    pub fn inspection_basis(&self, offset: [f64; 3], parent_radius: f64) -> [[f64; 3]; 3] {
        let dot = |a: [f64; 3], b: [f64; 3]| (0..3).map(|i| a[i] * b[i]).sum::<f64>();
        let norm = |a: [f64; 3]| {
            let n = dot(a, a).sqrt().max(1e-30);
            a.map(|v| v / n)
        };
        let cross = |a: [f64; 3], b: [f64; 3]| {
            [
                a[1] * b[2] - a[2] * b[1],
                a[2] * b[0] - a[0] * b[2],
                a[0] * b[1] - a[1] * b[0],
            ]
        };
        let distance = dot(offset, offset).sqrt();
        let b = self.basis_icrf;
        if distance <= parent_radius || parent_radius <= 0. {
            return b;
        }
        let d = norm(offset);
        let alignment = dot(b[2], d);
        if (1. - alignment * alignment).max(0.).sqrt() > parent_radius / distance * 1.35 {
            return b;
        }
        let view = std::array::from_fn(|i| b[2][i] - alignment * d[i]);
        let z = if dot(view, view) > 1e-12 {
            norm(view)
        } else {
            norm(cross(d, b[0]))
        };
        let right = cross(b[1], z);
        let x = if dot(right, right) > 1e-12 {
            norm(right)
        } else {
            norm(cross(b[0], z))
        };
        [x, norm(cross(z, x)), z]
    }
    pub fn load(&self) -> Option<Arc<SurfaceData>> {
        type Cache = Mutex<HashMap<String, Option<Arc<SurfaceData>>>>;
        static CACHE: OnceLock<Cache> = OnceLock::new();
        let mut cache = CACHE
            .get_or_init(|| Mutex::new(HashMap::new()))
            .lock()
            .ok()?;
        if let Some(data) = cache.get(&self.sha256) {
            return data.clone();
        }
        let data = (|| {
            if !self.path.starts_with("solar_models/")
                || self.path.contains("..")
                || !self.path.ends_with(".smesh")
            {
                return None;
            }
            let path = crate::repository()
                .join("datasets/galaxy_atlas")
                .join(&self.path);
            if std::fs::metadata(&path).ok()?.len() > 3_000_000 {
                return None;
            }
            let bytes = std::fs::read(path).ok()?;
            if crate::extragalactic::hash(&bytes) != self.sha256 {
                return None;
            }
            let data = SurfaceData::decode(&bytes)?;
            if data.positions.len() != self.vertices || data.faces.len() != self.triangles {
                return None;
            }
            for v in &data.positions {
                for j in 0..3 {
                    if (v[j] as f64) < self.bounds_km[0][j] - 0.001
                        || v[j] as f64 > self.bounds_km[1][j] + 0.001
                    {
                        return None;
                    }
                }
            }
            Some(Arc::new(data))
        })();
        cache.insert(self.sha256.clone(), data.clone());
        data
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn assets_are_bounded_closed_and_decoder_rejects_bad_payloads() {
        let root = crate::repository().join("datasets/galaxy_atlas");
        let manifest: serde_json::Value =
            serde_json::from_slice(&std::fs::read(root.join("surface-models.json")).unwrap())
                .unwrap();
        for (name, patch) in manifest["patches"].as_object().unwrap() {
            let model: SurfaceModel =
                serde_json::from_value(patch["surface_model"].clone()).unwrap();
            let data = model.load().unwrap_or_else(|| panic!("Cannot load {name}"));
            let mut edges = HashMap::new();
            for f in &data.faces {
                for (a, b) in [(f[0], f[1]), (f[1], f[2]), (f[2], f[0])] {
                    *edges.entry((a.min(b), a.max(b))).or_insert(0) += 1;
                }
            }
            assert!(
                edges.values().all(|n| *n == 2),
                "{name} mesh must be closed"
            );
            assert_eq!(data.positions.len() + data.faces.len(), edges.len() + 2);
            let bytes = std::fs::read(root.join(&model.path)).unwrap();
            assert!(SurfaceData::decode(&bytes[..bytes.len() - 1]).is_none());
            let mut broken = bytes.clone();
            broken[16..20].copy_from_slice(&f32::NAN.to_le_bytes());
            assert!(SurfaceData::decode(&broken).is_none());
            let mut broken = bytes.clone();
            let last = broken.len() - 4;
            broken[last..].copy_from_slice(&u32::MAX.to_le_bytes());
            assert!(SurfaceData::decode(&broken).is_none());
            if model.orientation != "parent_locked"
                || !["Phobos", "Deimos"].contains(&name.as_str())
            {
                assert!(data.colours.iter().any(|c| c[3] == 0));
            }
            assert!(data.colours.iter().any(|c| c[3] > 200));
        }
    }
}

#[cfg(test)]
mod inspection_tests {
    use super::*;
    #[test]
    fn close_inspection_clears_the_parent_and_preserves_a_right_handed_camera() {
        let root = crate::repository().join("datasets/galaxy_atlas");
        let data: serde_json::Value =
            serde_json::from_slice(&std::fs::read(root.join("solar-system.json")).unwrap())
                .unwrap();
        let parents: Vec<crate::extragalactic_planets::Planet> =
            serde_json::from_value(data["star"]["planetary_system"].clone()).unwrap();
        let mut corrected = Vec::new();
        for p in parents {
            for m in &p.moons {
                let Some(model) = &m.surface_model else {
                    continue;
                };
                if model.orientation != "parent_locked" {
                    continue;
                }
                let s = m.states[0];
                let offset = [s[1], s[2], s[3]];
                let r = p.radius_mpc().unwrap() / crate::extragalactic_planets::AU_MPC;
                let b = model.inspection_basis(offset, r);
                let dot = |a: [f64; 3], b: [f64; 3]| (0..3).map(|i| a[i] * b[i]).sum::<f64>();
                let distance = dot(offset, offset).sqrt();
                let line = dot(offset, b[2]);
                assert!(
                    (distance * distance - line * line).max(0.).sqrt() > r * 1.35,
                    "{} approach occluded",
                    m.name
                );
                for i in 0..3 {
                    for j in 0..3 {
                        assert!((dot(b[i], b[j]) - if i == j { 1. } else { 0. }).abs() < 1e-12);
                    }
                }
                let [x, y, z] = b;
                let cross = [
                    x[1] * y[2] - x[2] * y[1],
                    x[2] * y[0] - x[0] * y[2],
                    x[0] * y[1] - x[1] * y[0],
                ];
                assert!(dot(cross, z) > 1. - 1e-12);
                if b != model.basis_icrf {
                    corrected.push(m.name.clone());
                }
            }
        }
        assert!(corrected.contains(&"Phobos".to_owned()));
        assert!(corrected.contains(&"Atlas".to_owned()));
    }
}
