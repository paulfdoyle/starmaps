//! Exact upper-surface queries against the same stereo triangles sent to the GPU.
//! Closed reconstructions contain a downward-facing underside: it is never ground.
#[derive(Debug)]
pub struct Surface {
    triangles: Vec<[[f64; 3]; 3]>,
    bins: Vec<Vec<u32>>,
    width: usize,
    height: usize,
    origin: [f64; 2],
    step: f64,
}
impl Surface {
    pub fn from_mesh(bytes: &[u8]) -> anyhow::Result<Self> {
        anyhow::ensure!(
            bytes.len() >= 16 && bytes.get(..8) == Some(b"MARSMSH1"),
            "Invalid stereo contact mesh"
        );
        let nv = u32::from_le_bytes(bytes[8..12].try_into().unwrap()) as usize;
        let nf = u32::from_le_bytes(bytes[12..16].try_into().unwrap()) as usize;
        anyhow::ensure!(
            nv > 3
                && nv < 1_000_000
                && nf > 1
                && nf < 1_000_000
                && bytes.len() == 16 + nv * 48 + nf * 12,
            "Invalid contact mesh budget"
        );
        let vertices: Vec<[f64; 3]> = bytes[16..16 + nv * 48]
            .chunks_exact(48)
            .map(|p| {
                std::array::from_fn(|i| {
                    f32::from_le_bytes(p[i * 4..i * 4 + 4].try_into().unwrap()) as f64
                })
            })
            .collect();
        anyhow::ensure!(
            vertices
                .iter()
                .flatten()
                .all(|v| v.is_finite() && v.abs() < 10_000.),
            "Invalid contact vertices"
        );
        let mut triangles = Vec::new();
        for face in bytes[16 + nv * 48..].chunks_exact(12) {
            let ids: [usize; 3] = std::array::from_fn(|i| {
                u32::from_le_bytes(face[i * 4..i * 4 + 4].try_into().unwrap()) as usize
            });
            anyhow::ensure!(ids.iter().all(|i| *i < nv), "Invalid contact indices");
            let t = ids.map(|i| vertices[i]);
            let a: [f64; 3] = std::array::from_fn(|i| t[1][i] - t[0][i]);
            let b: [f64; 3] = std::array::from_fn(|i| t[2][i] - t[0][i]);
            let n = [
                a[1] * b[2] - a[2] * b[1],
                a[2] * b[0] - a[0] * b[2],
                a[0] * b[1] - a[1] * b[0],
            ];
            let length = n.iter().map(|v| v * v).sum::<f64>().sqrt();
            let edge = (0..3)
                .map(|j| {
                    (0..3)
                        .map(|i| (t[j][i] - t[(j + 1) % 3][i]).powi(2))
                        .sum::<f64>()
                        .sqrt()
                })
                .fold(0., f64::max);
            if n[2] > length * 0.02 && n[2] > 1e-12 && edge <= 0.6 && t.iter().all(|v| v[2] < -1.) {
                triangles.push(t);
            }
        }
        Self::new(triangles)
    }
    fn new(triangles: Vec<[[f64; 3]; 3]>) -> anyhow::Result<Self> {
        anyhow::ensure!(!triangles.is_empty(), "No upper stereo contact surface");
        let origin = std::array::from_fn(|i| {
            triangles
                .iter()
                .flatten()
                .map(|p| p[i])
                .fold(f64::INFINITY, f64::min)
        });
        let max: [f64; 2] = std::array::from_fn(|i| {
            triangles
                .iter()
                .flatten()
                .map(|p| p[i])
                .fold(f64::NEG_INFINITY, f64::max)
        });
        let step = 0.15;
        let width = ((max[0] - origin[0]) / step).ceil() as usize + 1;
        let height = ((max[1] - origin[1]) / step).ceil() as usize + 1;
        anyhow::ensure!(width * height < 100_000, "Contact extent exceeds budget");
        let mut result = Self {
            triangles,
            bins: vec![Vec::new(); width * height],
            width,
            height,
            origin,
            step,
        };
        for (i, t) in result.triangles.iter().enumerate() {
            let lo: [usize; 2] = std::array::from_fn(|a| {
                ((t.iter().map(|p| p[a]).fold(f64::INFINITY, f64::min) - origin[a]) / step)
                    .floor()
                    .max(0.) as usize
            });
            let hi: [usize; 2] = std::array::from_fn(|a| {
                ((t.iter().map(|p| p[a]).fold(f64::NEG_INFINITY, f64::max) - origin[a]) / step)
                    .floor()
                    .max(0.) as usize
            });
            for y in lo[1]..=hi[1].min(height - 1) {
                for x in lo[0]..=hi[0].min(width - 1) {
                    result.bins[y * width + x].push(i as u32);
                }
            }
        }
        Ok(result)
    }
    pub fn height(&self, e: f64, n: f64) -> Option<f64> {
        let x = (e - self.origin[0]) / self.step;
        let y = (n - self.origin[1]) / self.step;
        if !x.is_finite()
            || !y.is_finite()
            || x < 0.
            || y < 0.
            || x >= self.width as f64
            || y >= self.height as f64
        {
            return None;
        }
        let mut top = f64::NEG_INFINITY;
        for &id in &self.bins[y as usize * self.width + x as usize] {
            let t = self.triangles[id as usize];
            let b = [t[1][0] - t[0][0], t[1][1] - t[0][1]];
            let c = [t[2][0] - t[0][0], t[2][1] - t[0][1]];
            let d = [e - t[0][0], n - t[0][1]];
            let den = b[0] * c[1] - b[1] * c[0];
            let u = (d[0] * c[1] - d[1] * c[0]) / den;
            let v = (b[0] * d[1] - b[1] * d[0]) / den;
            if u >= -1e-8 && v >= -1e-8 && u + v <= 1.00000001 {
                top = top.max(t[0][2] + u * (t[1][2] - t[0][2]) + v * (t[2][2] - t[0][2]));
            }
        }
        top.is_finite().then_some(top)
    }
    pub fn triangle_count(&self) -> usize {
        self.triangles.len()
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn upper_surface_is_order_independent_and_gaps_stay_unknown() {
        let a = [[0., 0., 1.], [1., 0., 1.], [0., 1., 1.]];
        let b = a.map(|mut p| {
            p[2] = 0.;
            p
        });
        for faces in [vec![a, b], vec![b, a]] {
            let s = Surface::new(faces).unwrap();
            assert_eq!(s.height(0.2, 0.2), Some(1.));
            assert!(s.height(0.9, 0.9).is_none());
        }
    }
}
