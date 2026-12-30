//! Persistent, registered photographic light. No morphology-derived depth.
use super::*;

pub(super) fn smooth(a: f64, b: f64, x: f64) -> f32 {
    let t = ((x - a) / (b - a)).clamp(0., 1.) as f32;
    t * t * (3. - 2. * t)
}

// Only the fine overlay needs sampling; the full photographic outline remains.
pub(super) fn detail_points(diameter: f64) -> usize {
    (96. + 8096. * smooth(8., 256., diameter) as f64).ceil() as usize
}

/// When a registered photograph turns edge-on, its triangles cover no pixels.
/// Crossfade into the existing sampled light instead of fading away with the
/// photo. This changes neither its world axes nor any inferred depth.
pub(super) fn coverage(mesh:&egui::Mesh)->f32 {
    if mesh.vertices.is_empty(){return 0.;}
    let mut bounds=Rect::NOTHING;
    for v in &mesh.vertices {bounds.extend_with(v.pos);}
    let area=mesh.indices.chunks_exact(3).map(|t|{
        let a=mesh.vertices[t[1]as usize].pos-mesh.vertices[t[0]as usize].pos;
        let b=mesh.vertices[t[2]as usize].pos-mesh.vertices[t[0]as usize].pos;
        (a.x*b.y-a.y*b.x).abs()as f64*0.5
    }).sum::<f64>();
    smooth(0.35,1.25,area/(bounds.width().max(bounds.height())as f64).max(1e-12))
}

/// Subdivide for perspective-correct appearance under the GUI's affine texture
/// interpolation. The optional disc uses the same reviewed mean-depth function
/// as the existing light samples. It does not infer a new axis from the image.
pub(super) fn mesh(
    c: &Candidate,
    r: &Receipt,
    texture: egui::TextureId,
    centre: [f64; 3],
    radius: f64,
    rect: Rect,
    boost: f64,
    opacity: f32,
    project: &dyn Fn([f64; 3]) -> Option<[f64; 2]>,
) -> Option<egui::Mesh> {
    let corners = observed_corners(
        c,
        r.fov_deg,
        &r.provider,
        r.qa["width"].as_u64().unwrap_or(512) as f64,
        true,
    )?;
    let line = c.centre(true)?;
    let angular = volume::angular_radius(c);
    let disc = starmaps_app::extragalactic_structure::disc(c.native_pgc.unwrap_or(c.pgc));
    let anchor = project(centre)?;
    let mut mesh = egui::Mesh::with_texture(texture);
    const SIDE: usize = 16;
    let mut worlds = Vec::new();
    let mut projected = Vec::new();
    for y in 0..=SIDE {
        for x in 0..=SIDE {
            let (u, v) = (x as f64 / SIDE as f64, y as f64 / SIDE as f64);
            let offset = std::array::from_fn(|k| {
                (corners[0][k] - line[k]
                    + (corners[1][k] - corners[0][k]) * u
                    + (corners[3][k] - corners[0][k]) * v)
                    / angular
            });
            let depth = disc.map_or(0., |d| d.mean_depth(offset, c.ra, c.dec).clamp(-1.25, 1.25));
            let world = std::array::from_fn(|k| centre[k] + (offset[k] + line[k] * depth) * radius);
            let p = project(world);
            worlds.push(world);
            projected.push(p);
            let p = p.unwrap_or(anchor);
            mesh.vertices.push(egui::epaint::Vertex {
                pos: rect.min
                    + Vec2::new(
                        (anchor[0] + (p[0] - anchor[0]) * boost) as f32,
                        (anchor[1] + (p[1] - anchor[1]) * boost) as f32,
                    ),
                uv: Pos2::new(u as f32, v as f32),
                color: Color32::WHITE.gamma_multiply(opacity),
            });
        }
    }
    for y in 0..SIDE {
        for x in 0..SIDE {
            let a = (y * (SIDE + 1) + x) as u32;
            for tri in [
                [a, a + 1, a + (SIDE + 1) as u32],
                [a + 1, a + (SIDE + 2) as u32, a + (SIDE + 1) as u32],
            ] {
                if tri.iter().all(|i| projected[*i as usize].is_some()) {
                    mesh.add_triangle(tri[0], tri[1], tri[2]);
                } else if tri.iter().any(|i| projected[*i as usize].is_some()) {
                    // Clip only the crossing triangle, never discard the complete
                    // image because an outer corner is behind the near plane.
                    let mut polygon = Vec::new();
                    for j in 0..3 {
                        let (i, k) = (tri[j] as usize, tri[(j + 1) % 3] as usize);
                        if projected[i].is_some() {
                            polygon.push(mesh.vertices[i]);
                        }
                        if projected[i].is_some() != projected[k].is_some() {
                            let (mut inside, mut outside) = if projected[i].is_some() {
                                (0., 1.)
                            } else {
                                (1., 0.)
                            };
                            for _ in 0..28 {
                                let t = (inside + outside) * 0.5;
                                let world = std::array::from_fn(|q| {
                                    worlds[i][q] + (worlds[k][q] - worlds[i][q]) * t
                                });
                                if project(world).is_some() {
                                    inside = t;
                                } else {
                                    outside = t;
                                }
                            }
                            let world = std::array::from_fn(|q| {
                                worlds[i][q] + (worlds[k][q] - worlds[i][q]) * inside
                            });
                            if let Some(p) = project(world) {
                                polygon.push(egui::epaint::Vertex {
                                    pos: rect.min
                                        + Vec2::new(
                                            (anchor[0] + (p[0] - anchor[0]) * boost) as f32,
                                            (anchor[1] + (p[1] - anchor[1]) * boost) as f32,
                                        ),
                                    uv: mesh.vertices[i]
                                        .uv
                                        .lerp(mesh.vertices[k].uv, inside as f32),
                                    color: Color32::WHITE.gamma_multiply(opacity),
                                });
                            }
                        }
                    }
                    let base = mesh.vertices.len() as u32;
                    mesh.vertices.extend(polygon);
                    for i in 1..mesh.vertices.len().saturating_sub(base as usize + 1) {
                        mesh.add_triangle(base, base + i as u32, base + i as u32 + 1);
                    }
                }
            }
        }
    }
    (!mesh.indices.is_empty()).then_some(mesh)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn visibility_blend_has_no_threshold_jump() {
        assert_eq!(smooth(1., 5., 1.), 0.);
        assert_eq!(smooth(1., 5., 5.), 1.);
        for i in 0..600 {
            let d = i as f64 / 100.;
            assert!((smooth(1., 5., d + 0.001) - smooth(1., 5., d)).abs() < 0.001);
        }
    }
}
