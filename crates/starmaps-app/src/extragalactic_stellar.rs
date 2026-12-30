//! Emissive, limb-darkened stellar photosphere. Granulation is illustrative.
use eframe::egui::{self, Color32, Pos2, Rect, Vec2};
use starmaps_app::extragalactic_nearby::NearbyStar;
use starmaps_core::Camera;

fn noise(p: [f64; 3]) -> f64 {
    let cell = p.map(|v| v.floor() as i64);
    let t = std::array::from_fn::<_, 3, _>(|i| {
        let f = p[i] - p[i].floor();
        f * f * (3. - 2. * f)
    });
    let mut value = 0.;
    for bits in 0..8 {
        let c = std::array::from_fn::<_, 3, _>(|i| cell[i] + ((bits >> i) & 1));
        let mut h = (c[0] as u64).wrapping_mul(0x9e3779b1)
            ^ (c[1] as u64).wrapping_mul(0x85ebca77)
            ^ (c[2] as u64).wrapping_mul(0xc2b2ae3d);
        h = (h ^ (h >> 16)).wrapping_mul(0x7feb352d);
        h ^= h >> 15;
        let weight = (0..3)
            .map(|i| {
                if bits & (1 << i) != 0 {
                    t[i]
                } else {
                    1. - t[i]
                }
            })
            .product::<f64>();
        value += weight * (h & 65535) as f64 / 65535.;
    }
    value
}
fn colour(rgb: [u8; 3], intensity: f64, alpha: f32) -> Color32 {
    let channel = |v: u8| {
        let s = v as f64 / 255.;
        let linear = if s <= 0.04045 {
            s / 12.92
        } else {
            ((s + 0.055) / 1.055).powf(2.4)
        };
        let v = (linear * intensity).clamp(0., 1.);
        (255.
            * if v <= 0.0031308 {
                12.92 * v
            } else {
                1.055 * v.powf(1. / 2.4) - 0.055
            }) as u8
    };
    Color32::from_rgba_unmultiplied(
        channel(rgb[0]),
        channel(rgb[1]),
        channel(rgb[2]),
        (alpha * 255.) as u8,
    )
}
pub fn paint(
    painter: &egui::Painter,
    rect: Rect,
    star: &NearbyStar,
    camera: &Camera,
    project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
) -> serde_json::Value {
    let Some(radius) = star.radius_mpc() else {
        return serde_json::json!({"visible":false,"reason":"No published radius; unresolved point"});
    };
    let world = star.position_mpc();
    let Some(xy) = project(world) else {
        return serde_json::Value::Null;
    };
    let edge = std::array::from_fn(|i| world[i] + camera.rows[0][i] * radius);
    let Some(edge) = project(edge) else {
        return serde_json::Value::Null;
    };
    let pixels = (edge[0] - xy[0]).hypot(edge[1] - xy[1]) as f32;
    let t = ((pixels - 1.5) / 2.5).clamp(0., 1.);
    let alpha = t * t * (3. - 2. * t);
    let centre = rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
    let visible =
        alpha > 0. && rect.intersects(Rect::from_center_size(centre, Vec2::splat(pixels * 2.)));
    if visible {
        // Faint display bloom, separate from the catalogue radius.
        for layer in (1..=16).rev() {
            let f = layer as f32 / 16.;
            painter.circle_filled(
                centre,
                pixels * (1. + f * 1.8),
                colour(star.rgb, 1., alpha * (1. - f).powi(3) * 0.012),
            );
        }
        let rings = 64;
        let segments = 128;
        let mut mesh = egui::Mesh::default();
        let seed = star.source_id.parse::<u64>().unwrap_or(0) % 1000;
        for ring in 0..=rings {
            let r = ring as f64 / rings as f64;
            for segment in 0..=segments {
                let angle = std::f64::consts::TAU * segment as f64 / segments as f64;
                let x = r * angle.cos();
                let y = r * angle.sin();
                let mu = (1. - r * r).max(0.).sqrt();
                let local = std::array::from_fn::<_, 3, _>(|i| {
                    camera.rows[0][i] * x + camera.rows[1][i] * y - camera.rows[2][i] * mu
                });
                let p = local.map(|v| v * 38. + seed as f64);
                let grain = noise(p) * 0.7 + noise(p.map(|v| v * 2.7)) * 0.3;
                let intensity = (0.4 + 0.6 * mu) * (0.86 + 0.25 * grain);
                mesh.colored_vertex(
                    Pos2::new(centre.x + x as f32 * pixels, centre.y + y as f32 * pixels),
                    colour(star.rgb, intensity, alpha),
                );
            }
        }
        for r in 0..rings {
            for s in 0..segments {
                let a = (r * (segments + 1) + s) as u32;
                let b = a + (segments + 1) as u32;
                mesh.add_triangle(a, b, a + 1);
                mesh.add_triangle(a + 1, b, b + 1);
            }
        }
        painter.add(egui::Shape::mesh(mesh));
    }
    serde_json::json!({"visible":visible,"lod":if pixels<1.5{"point"}else if pixels<4.{"transition"}else{"photosphere"},"radius_mpc":radius,"radius_solar":radius/starmaps_app::extragalactic_nearby::SOLAR_RADIUS_MPC,"radius_logical_pixels":pixels,"opacity":alpha,"granulation":"illustrative; fixed to model while orbiting","colour_source":star.colour_source,"physical_scale":true})
}

pub fn paint_planet(
    painter: &egui::Painter,
    rect: Rect,
    planet: &starmaps_app::extragalactic_planets::Planet,
    world: [f64; 3],
    host: [f64; 3],
    camera: &Camera,
    project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
    days: f64,
) -> serde_json::Value {
    if planet.texture.is_some()||planet.shape_axes_km.is_some(){return super::solar_render::paint(painter,rect,planet,world,host,camera,days,project);}
    let Some(radius) = planet.radius_mpc() else {
        return serde_json::json!({"visible":false,"reason":"Radius unavailable; marker only"});
    };
    let Some(xy) = project(world) else {
        return serde_json::Value::Null;
    };
    let Some(edge) = project(std::array::from_fn(|i| {
        world[i] + camera.rows[0][i] * radius
    })) else {
        return serde_json::Value::Null;
    };
    let pixels = (edge[0] - xy[0]).hypot(edge[1] - xy[1]) as f32;
    let centre = rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
    let t = ((pixels - 1.5) / 2.5).clamp(0., 1.);
    let alpha = t * t * (3. - 2. * t);
    let visible =
        alpha > 0. && rect.intersects(Rect::from_center_size(centre, Vec2::splat(pixels * 2.)));
    if visible {
        let mut light = std::array::from_fn::<_, 3, _>(|i| host[i] - world[i]);
        let length = light.iter().map(|v| v * v).sum::<f64>().sqrt();
        light = light.map(|v| v / length.max(1e-30));
        let mut mesh = egui::Mesh::default();
        let rings = 64;
        let segments = 128;
        for ring in 0..=rings {
            let r = ring as f64 / rings as f64;
            for segment in 0..=segments {
                let angle = std::f64::consts::TAU * segment as f64 / segments as f64;
                let (x, y) = (r * angle.cos(), r * angle.sin());
                let mu = (1. - r * r).max(0.).sqrt();
                let normal = std::array::from_fn::<_, 3, _>(|i| {
                    camera.rows[0][i] * x + camera.rows[1][i] * y - camera.rows[2][i] * mu
                });
                let diffuse = normal
                    .iter()
                    .zip(light)
                    .map(|(a, b)| a * b)
                    .sum::<f64>()
                    .max(0.);
                let grain = noise(normal.map(|v| v * 25.));
                let intensity = (0.035 + 0.965 * diffuse) * (0.94 + 0.08 * grain);
                mesh.colored_vertex(
                    centre + Vec2::new(x as f32, y as f32) * pixels,
                    colour(planet.display_rgb.unwrap_or([185, 182, 175]), intensity, alpha),
                );
            }
        }
        for r in 0..rings {
            for s in 0..segments {
                let a = (r * (segments + 1) + s) as u32;
                let b = a + (segments + 1) as u32;
                mesh.add_triangle(a, b, a + 1);
                mesh.add_triangle(a + 1, b, b + 1);
            }
        }
        painter.add(egui::Shape::mesh(mesh));
    }
    serde_json::json!({"visible":visible,"radius_mpc":radius,"radius_earth":planet.radius_earth.as_ref().map(|q|q.value),"radius_origin":planet.radius_earth.as_ref().map(|q|&q.origin),"radius_logical_pixels":pixels,"physical_scale":true,"appearance":"Neutral illustrative surface, illuminated by the host; not a photograph"})
}
