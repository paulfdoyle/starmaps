//! Textured physical ellipsoids, Saturn's ring geometry, and bounded belt samples.
use eframe::egui::{self, Color32, Pos2, Rect, Vec2};
use starmaps_app::{
    extragalactic_planets::{AU_MPC, Planet},
    extragalactic_solar as solar,
};
use starmaps_core::Camera;
const KM_MPC: f64 = 1000. / 3.0856775814913673e22;
fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    (0..3).map(|i| a[i] * b[i]).sum()
}
fn cross(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}
fn norm(a: [f64; 3]) -> [f64; 3] {
    let n = dot(a, a).sqrt().max(1e-30);
    a.map(|v| v / n)
}
pub fn basis(planet: &Planet, days: f64) -> [[f64; 3]; 3] {
    if let Some(model) = &planet.surface_model {
        if model.orientation != "parent_locked" {
            return model.basis_icrf;
        }
    }
    if planet.tidal_lock && !planet.states.is_empty() {
        let hi = planet
            .states
            .partition_point(|r| r[0] < days)
            .min(planet.states.len() - 1);
        let state = planet.states[hi];
        let x = norm([-state[1], -state[2], -state[3]]);
        let z = norm(cross(
            [state[1], state[2], state[3]],
            [state[4], state[5], state[6]],
        ));
        return [x, norm(cross(z, x)), z];
    }
    let [ra, dec] = planet.pole_ra_dec.unwrap_or([0., 90.]).map(f64::to_radians);
    let z = [dec.cos() * ra.cos(), dec.cos() * ra.sin(), dec.sin()];
    let x = if z[2].abs() > 0.99999 {
        [1., 0., 0.]
    } else {
        norm(cross([0., 0., 1.], z))
    };
    [x, norm(cross(z, x)), z]
}
pub fn texture(ctx: &egui::Context, p: &Planet) -> Option<egui::TextureHandle> {
    map_texture(ctx, p.texture.as_ref()?)
}
pub fn map_texture(
    ctx: &egui::Context,
    map: &starmaps_app::extragalactic_planets::TextureMap,
) -> Option<egui::TextureHandle> {
    if !map.path.starts_with("solar_assets/") || map.path.contains("..") {
        return None;
    }
    let id = egui::Id::new(("solar-map", &map.path));
    if let Some(texture) = ctx.data(|d| d.get_temp::<egui::TextureHandle>(id)) {
        return Some(texture);
    }
    let path = starmaps_app::repository()
        .join("datasets/galaxy_atlas")
        .join(&map.path);
    let bytes = std::fs::read(path).ok()?;
    if starmaps_app::extragalactic::hash(&bytes) != map.sha256 {
        return None;
    }
    let image = image::load_from_memory(&bytes).ok()?.to_rgba8();
    let size = [image.width() as usize, image.height() as usize];
    let texture = ctx.load_texture(
        &map.path,
        egui::ColorImage::from_rgba_unmultiplied(size, image.as_raw()),
        egui::TextureOptions::LINEAR,
    );
    ctx.data_mut(|d| d.insert_temp(id, texture.clone()));
    Some(texture)
}
pub fn paint(
    painter: &egui::Painter,
    rect: Rect,
    p: &Planet,
    world: [f64; 3],
    sun: [f64; 3],
    camera: &Camera,
    days: f64,
    project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
) -> serde_json::Value {
    let radius = p.radius_mpc().unwrap_or(0.);
    if radius <= 0. {
        return serde_json::Value::Null;
    }
    let axes = p
        .shape_axes_km
        .unwrap_or([radius / KM_MPC; 3])
        .map(|v| v * KM_MPC);
    let Some(xy) = project(world) else {
        return serde_json::Value::Null;
    };
    let Some(edge) = project(std::array::from_fn(|i| {
        world[i] + camera.rows[0][i] * radius
    })) else {
        return serde_json::Value::Null;
    };
    let pixels = (edge[0] - xy[0]).hypot(edge[1] - xy[1]);
    let centre = rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
    let t = ((pixels - 1.5) / 2.5).clamp(0., 1.) as f32;
    let alpha = t * t * (3. - 2. * t);
    let irregular = p.surface_model.as_ref().and_then(|m| m.load());
    let bound = p
        .surface_model
        .as_ref()
        .map(|m| m.max_radius_km * KM_MPC)
        .unwrap_or_else(|| axes.iter().copied().reduce(f64::max).unwrap());
    let extent = pixels * (bound / radius).max(if p.name == "Saturn" { 2.5 } else { 1. });
    let visible = alpha > 0.
        && rect.intersects(Rect::from_center_size(
            centre,
            Vec2::splat(extent as f32 * 2.),
        ));
    let mut textured = false;
    if visible {
        let orientation = basis(p, days);
        let light = norm(std::array::from_fn(|i| sun[i] - world[i]));
        if p.name == "Saturn" {
            rings(
                painter,
                rect,
                world,
                orientation,
                axes,
                light,
                camera,
                alpha,
                true,
                project,
            );
        }
        if let Some(data) = &irregular {
            textured = p.texture.is_some();
            paint_irregular(
                painter,
                rect,
                data,
                world,
                orientation,
                light,
                camera,
                alpha,
                project,
            );
        } else {
            let map = texture(painter.ctx(), p);
            textured = map.is_some();
            let mut mesh = map
                .as_ref()
                .map(|t| egui::Mesh::with_texture(t.id()))
                .unwrap_or_default();
            let uv_rect = p
                .texture
                .as_ref()
                .and_then(|t| t.uv_rect)
                .unwrap_or([0., 0., 1., 1.]);
            let mut facing = Vec::new();
            let rows = 64;
            let cols = 128;
            for row in 0..=rows {
                let v = row as f64 / rows as f64;
                let lat = std::f64::consts::FRAC_PI_2 - v * std::f64::consts::PI;
                for col in 0..=cols {
                    let u = col as f64 / cols as f64;
                    let lon = u * std::f64::consts::TAU;
                    let local = [lat.cos() * lon.cos(), lat.cos() * lon.sin(), lat.sin()];
                    let offset = std::array::from_fn::<_, 3, _>(|i| {
                        (0..3)
                            .map(|j| orientation[j][i] * local[j] * axes[j])
                            .sum::<f64>()
                    });
                    let normal = norm(std::array::from_fn(|i| {
                        (0..3).map(|j| orientation[j][i] * local[j] / axes[j]).sum()
                    }));
                    facing.push(dot(normal, camera.rows[2]) < 0.);
                    let point = std::array::from_fn(|i| world[i] + offset[i]);
                    let at = project(point).unwrap_or(xy);
                    let mut diffuse = dot(normal, light).max(0.);
                    if p.name == "Saturn" {
                        if let Some(r) = &solar::data().rings {
                            let denominator = dot(light, orientation[2]);
                            if denominator.abs() > 1e-8 {
                                let distance = -dot(offset, orientation[2]) / denominator;
                                if distance > 0. {
                                    let hit =
                                        std::array::from_fn(|i| offset[i] + light[i] * distance);
                                    let radial = dot(hit, hit).sqrt() / KM_MPC;
                                    if r.bands_km.iter().any(|b| radial > b[0] && radial < b[1]) {
                                        diffuse *= 0.3;
                                    }
                                }
                            }
                        }
                    }
                    let shade = (0.075 + 0.925 * diffuse) as f32;
                    let rgb = if textured {
                        [255, 255, 255]
                    } else {
                        p.display_rgb.unwrap_or([185, 182, 175])
                    };
                    let color = Color32::from_rgba_unmultiplied(
                        (rgb[0] as f32 * shade) as u8,
                        (rgb[1] as f32 * shade) as u8,
                        (rgb[2] as f32 * shade) as u8,
                        (alpha * 255.) as u8,
                    );
                    mesh.vertices.push(egui::epaint::Vertex {
                        pos: rect.min + Vec2::new(at[0] as f32, at[1] as f32),
                        uv: if textured {
                            Pos2::new(
                                uv_rect[0] + u as f32 * (uv_rect[2] - uv_rect[0]),
                                uv_rect[1] + v as f32 * (uv_rect[3] - uv_rect[1]),
                            )
                        } else {
                            egui::epaint::WHITE_UV
                        },
                        color,
                    });
                }
            }
            for row in 0..rows {
                for col in 0..cols {
                    let a = row * (cols + 1) + col;
                    let b = a + cols + 1;
                    if facing[a] || facing[a + 1] || facing[b] {
                        mesh.add_triangle(a as u32, b as u32, a as u32 + 1);
                    }
                    if facing[a + 1] || facing[b] || facing[b + 1] {
                        mesh.add_triangle(a as u32 + 1, b as u32, b as u32 + 1);
                    }
                }
            }
            painter.add(egui::Shape::mesh(mesh));
        }
        if p.name == "Saturn" {
            rings(
                painter,
                rect,
                world,
                orientation,
                axes,
                light,
                camera,
                alpha,
                false,
                project,
            );
        }
    }
    serde_json::json!({"visible":visible,"radius_mpc":radius,"radius_earth":p.radius_earth.as_ref().map(|q|q.value),"radius_origin":p.radius_earth.as_ref().map(|q|&q.origin),"radius_logical_pixels":pixels,"bounding_radius_logical_pixels":extent,"irregular_model_loaded":irregular.is_some(),"model_kind":p.surface_model.as_ref().map(|m|&m.kind),"model_vertices":irregular.as_ref().map(|m|m.positions.len()),"model_triangles":irregular.as_ref().map(|m|m.faces.len()),"model_source":p.surface_model.as_ref().map(|m|&m.source_page),"photo_vertex_fraction":p.surface_model.as_ref().map(|m|m.photo_vertex_fraction),"physical_scale":true,"textured":textured,"texture_source":p.texture.as_ref().map(|t|&t.credit),"shape_axes_km":p.shape_axes_km,"body_basis_icrf":basis(p,days),"rings":p.name=="Saturn"&&visible,"appearance":if let Some(m)=&p.surface_model{m.note.as_str()}else if p.texture.is_some(){"Spacecraft-derived map on a published ellipsoid; surface registration/spin approximate; no invented terrain relief"}else{"Unresolved surface; neutral ellipsoid, inferred shape/orientation and illustrative lighting"}})
}
/// Painter meshes have no depth buffer: sort outward-facing triangles back to
/// front so concave limbs and craters remain solid when the camera rotates.
fn paint_irregular(
    painter: &egui::Painter,
    rect: Rect,
    data: &starmaps_app::extragalactic_surface::SurfaceData,
    world: [f64; 3],
    orientation: [[f64; 3]; 3],
    light: [f64; 3],
    camera: &Camera,
    alpha: f32,
    project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
) {
    let rotate = |v: [f32; 3]| {
        std::array::from_fn::<_, 3, _>(|i| {
            (0..3).map(|j| orientation[j][i] * v[j] as f64).sum::<f64>()
        })
    };
    let offsets: Vec<_> = data.positions.iter().map(|&v| rotate(v)).collect();
    let mut mesh = egui::Mesh::default();
    for (i, &offset) in offsets.iter().enumerate() {
        let point = std::array::from_fn(|j| world[j] + offset[j] * KM_MPC);
        let Some(at) = project(point) else {
            return;
        };
        let normal = rotate(data.normals[i]);
        let shade = (0.22 + 0.78 * dot(normal, light).max(0.)) as f32;
        let rgb = data.colours[i];
        mesh.vertices.push(egui::epaint::Vertex {
            pos: rect.min + Vec2::new(at[0] as f32, at[1] as f32),
            uv: egui::epaint::WHITE_UV,
            color: Color32::from_rgba_unmultiplied(
                (rgb[0] as f32 * shade) as u8,
                (rgb[1] as f32 * shade) as u8,
                (rgb[2] as f32 * shade) as u8,
                (255. * alpha) as u8,
            ),
        });
    }
    let mut faces: Vec<_> = data
        .faces
        .iter()
        .filter_map(|&f| {
            let [a, b, c] = f.map(|j| offsets[j as usize]);
            let normal = cross(
                std::array::from_fn(|j| b[j] - a[j]),
                std::array::from_fn(|j| c[j] - a[j]),
            );
            if dot(normal, camera.rows[2]) >= 0. {
                return None;
            }
            let centre = std::array::from_fn(|j| (a[j] + b[j] + c[j]) / 3.);
            Some((dot(centre, camera.rows[2]), f))
        })
        .collect();
    faces.sort_by(|a, b| b.0.total_cmp(&a.0));
    for (_, f) in faces {
        mesh.add_triangle(f[0], f[1], f[2]);
    }
    painter.add(egui::Shape::mesh(mesh));
}

fn rings(
    painter: &egui::Painter,
    rect: Rect,
    world: [f64; 3],
    basis: [[f64; 3]; 3],
    axes: [f64; 3],
    light: [f64; 3],
    camera: &Camera,
    alpha: f32,
    back: bool,
    project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
) {
    let Some(rings) = &solar::data().rings else {
        return;
    };
    let mut mesh = egui::Mesh::default();
    for band in &rings.bands_km {
        for strip in 0..24 {
            let r0 = (band[0] + (band[1] - band[0]) * strip as f64 / 24.) * KM_MPC;
            let r1 = (band[0] + (band[1] - band[0]) * (strip + 1) as f64 / 24.) * KM_MPC;
            for segment in 0..192 {
                let a = std::f64::consts::TAU * segment as f64 / 192.;
                let b = std::f64::consts::TAU * (segment + 1) as f64 / 192.;
                let mid = std::array::from_fn(|i| {
                    (basis[0][i] * ((a + b) * 0.5).cos() + basis[1][i] * ((a + b) * 0.5).sin())
                        * (r0 + r1)
                        * 0.5
                });
                if (dot(mid, camera.rows[2]) >= 0.) != back {
                    continue;
                }
                let local_light =
                    std::array::from_fn::<_, 3, _>(|i| dot(light, basis[i]) / axes[i]);
                let local_mid = std::array::from_fn::<_, 3, _>(|i| dot(mid, basis[i]) / axes[i]);
                let aa = dot(local_light, local_light);
                let bb = 2. * dot(local_light, local_mid);
                let cc = dot(local_mid, local_mid) - 1.;
                let discr = bb * bb - 4. * aa * cc;
                let shadow = discr > 0. && (-bb - discr.sqrt()) / (2. * aa) > 0.;
                let brightness = (0.45 + 0.55 * dot(basis[2], light).abs())
                    * (if shadow { 0.18 } else { 1. })
                    * (0.9 + 0.1 * (strip as f64 * 2.7).sin());
                let color = Color32::from_rgba_unmultiplied(
                    (206. * brightness) as u8,
                    (192. * brightness) as u8,
                    (158. * brightness) as u8,
                    (alpha * band[2] as f32 * 255.) as u8,
                );
                let start = mesh.vertices.len() as u32;
                for (r, angle) in [(r0, a), (r1, a), (r1, b), (r0, b)] {
                    let point = std::array::from_fn(|i| {
                        world[i] + r * (basis[0][i] * angle.cos() + basis[1][i] * angle.sin())
                    });
                    let Some(xy) = project(point) else {
                        continue;
                    };
                    mesh.colored_vertex(
                        Pos2::new(xy[0] as f32, xy[1] as f32) + rect.min.to_vec2(),
                        color,
                    );
                }
                if mesh.vertices.len() == start as usize + 4 {
                    mesh.add_triangle(start, start + 1, start + 2);
                    mesh.add_triangle(start, start + 2, start + 3);
                }
            }
        }
    }
    painter.add(egui::Shape::mesh(mesh));
}
pub fn belt_points() -> &'static Vec<([f64; 3], [u8; 3])> {
    static POINTS: std::sync::OnceLock<Vec<([f64; 3], [u8; 3])>> = std::sync::OnceLock::new();
    POINTS.get_or_init(|| {
        let mut all = Vec::new();
        let mut seed = 0x5a17_u32;
        let mut random = || {
            seed ^= seed << 13;
            seed ^= seed >> 17;
            seed ^= seed << 5;
            seed as f64 / u32::MAX as f64
        };
        for belt in &solar::data().belts {
            for _ in 0..belt.count {
                let r = (belt.inner_au.powi(2)
                    + (belt.outer_au.powi(2) - belt.inner_au.powi(2)) * random())
                .sqrt();
                let angle = std::f64::consts::TAU * random();
                let z = belt.half_thickness_au * (random() + random() - 1.);
                let y = r * angle.sin();
                let eps = 23.43928_f64.to_radians();
                all.push((
                    [
                        r * angle.cos() * AU_MPC,
                        (y * eps.cos() - z * eps.sin()) * AU_MPC,
                        (y * eps.sin() + z * eps.cos()) * AU_MPC,
                    ],
                    belt.rgb,
                ));
            }
        }
        all
    })
}

#[cfg(test)]
mod measured_moon_tests {
    use super::*;
    #[test]
    fn measured_body_frames_remain_parent_locked_as_they_orbit() {
        let d = solar::data();
        for name in [
            "Phobos",
            "Deimos",
            "Pan",
            "Atlas",
            "Janus",
            "Epimetheus",
            "Prometheus",
            "Pandora",
            "Helene",
            "Telesto",
            "Calypso",
        ] {
            let moon = d
                .star
                .planetary_system
                .iter()
                .flat_map(|p| &p.moons)
                .find(|m| m.name == name)
                .unwrap();
            assert_eq!(
                moon.surface_model.as_ref().unwrap().orientation,
                "parent_locked"
            );
            for i in [0, moon.states.len() / 2, moon.states.len() - 1] {
                let state = moon.states[i];
                let axes = basis(moon, state[0]);
                let parent = norm([-state[1], -state[2], -state[3]]);
                assert!(
                    dot(parent, axes[0]) > 1. - 1e-12,
                    "{name} long axis should point toward the parent"
                );
                for j in 0..3 {
                    assert!((dot(axes[j], axes[j]) - 1.).abs() < 1e-12);
                }
                assert!(dot(cross(axes[0], axes[1]), axes[2]) > 1. - 1e-12);
            }
        }
        let old = d
            .star
            .planetary_system
            .iter()
            .flat_map(|p| &p.moons)
            .find(|m| m.name == "Hyperion")
            .unwrap();
        assert_eq!(
            basis(old, d.epoch_days),
            old.surface_model.as_ref().unwrap().basis_icrf
        );
    }
}
