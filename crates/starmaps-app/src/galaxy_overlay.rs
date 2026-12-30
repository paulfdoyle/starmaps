//! Relative weighted context in exactly the star camera's perspective.
//! This is not a physical surface-density measurement or a coverage estimate.
use crate::{density_display, galaxy_density::MapView, galaxy_view};
use serde::Serialize;
use starmaps_catalog::structure::Preview;

pub const DEFAULT_OPACITY: f64 = 0.12;
pub const MAX_OPACITY: f64 = 0.25;

#[derive(Serialize)]
pub struct Overlay {
    pub fingerprint: String,
    pub view: MapView,
    pub projection: &'static str,
    pub units: &'static str,
    pub width: usize,
    pub height: usize,
    pub input_records: usize,
    pub held_records: usize,
    pub input_weight: f64,
    pub visible_weight: f64,
    pub held_weight: f64,
    pub median_weight: Vec<f64>,
    pub spread_weight: Vec<f64>,
}
pub fn bin(view: &MapView, width: usize, height: usize, point: [f64; 3]) -> Option<usize> {
    let xy = galaxy_view::project(
        &view.camera(),
        point,
        view.target_icrs_pc,
        view.size,
        view.scale_pc,
    )?;
    let (x, y) = (
        xy[0] / view.size[0] * width as f64,
        xy[1] / view.size[1] * height as f64,
    );
    (x >= 0. && y >= 0. && x < width as f64 && y < height as f64)
        .then(|| y as usize * width + x as usize)
}
pub fn build(preview: &Preview, view: MapView) -> Overlay {
    let width = 192;
    let height = (width as f64 * view.size[1] / view.size[0])
        .round()
        .clamp(48., 256.) as usize;
    let mut map = Overlay {
        fingerprint: preview.summary.input_sha256.clone(),
        view,
        projection: "star_camera_perspective",
        units: "relative_projected_N_over_k",
        width,
        height,
        input_records: preview.records.len(),
        held_records: 0,
        input_weight: 0.,
        visible_weight: 0.,
        held_weight: 0.,
        median_weight: vec![0.; width * height],
        spread_weight: vec![0.; width * height],
    };
    for r in &preview.records {
        let w = r.population_weight;
        map.input_weight += w;
        let (Some(position), Some(lo), Some(hi)) = (r.position, r.lower_pc, r.upper_pc) else {
            map.held_records += 1;
            map.held_weight += w;
            continue;
        };
        if let Some(i) = bin(&map.view, width, height, position) {
            map.median_weight[i] += w;
        }
        for j in 0..crate::galaxy_density::INTERVAL_SAMPLES {
            let d = crate::galaxy_density::interval_distance(
                lo,
                r.distance_pc,
                hi,
                (j as f64 + 0.5) / crate::galaxy_density::INTERVAL_SAMPLES as f64,
            );
            if let Some(i) = bin(&map.view, width, height, r.direction.map(|v| v * d)) {
                map.spread_weight[i] += w / crate::galaxy_density::INTERVAL_SAMPLES as f64;
            }
        }
    }
    map.visible_weight = map.median_weight.iter().sum();
    map
}
pub fn display(map: &Overlay, spread: bool) -> (Vec<f64>, f64) {
    let values = if spread {
        &map.spread_weight
    } else {
        &map.median_weight
    };
    let result = density_display::soften(values, &vec![true; values.len()], map.width, map.height);
    let mut positive = result
        .iter()
        .copied()
        .filter(|v| *v > 0.)
        .collect::<Vec<_>>();
    positive.sort_by(f64::total_cmp);
    let cap = if positive.is_empty() {
        0.
    } else {
        positive[((positive.len() - 1) as f64 * 0.999) as usize]
    };
    (result, cap)
}

#[cfg(test)]
mod tests {
    use super::*;
    use starmaps_core::Camera;
    #[test]
    fn perspective_overlay_follows_star_positions_at_different_depths_and_zoom() {
        let mut view = MapView {
            camera_rows: Camera::galaxy_face_on().rows,
            target_icrs_pc: galaxy_view::target(false),
            scale_pc: 30000.,
            size: [1000., 700.],
            half_depth_pc: 30000.,
        };
        for scale in [30000., 8200., 100., 1., 0.01] {
            view.scale_pc = scale;
            for d in [-2.9, -1., 0., 1., 20.] {
                let local = [0.1 * scale, 0.2 * scale, d * scale];
                let point = std::array::from_fn(|i| {
                    view.target_icrs_pc[i]
                        + (0..3)
                            .map(|j| view.camera_rows[j][i] * local[j])
                            .sum::<f64>()
                });
                let p = [
                    500. + 700. * 1.32 * 0.1 / (3. + d),
                    350. + 700. * 1.32 * 0.2 / (3. + d),
                ];
                let expected = (p[1] / 700. * 128.).floor() as usize * 192
                    + (p[0] / 1000. * 192.).floor() as usize;
                if p[0] >= 0. && p[0] < 1000. && p[1] >= 0. && p[1] < 700. {
                    assert_eq!(bin(&view, 192, 128, point), Some(expected));
                }
            }
        }
        assert!(DEFAULT_OPACITY < MAX_OPACITY && MAX_OPACITY <= 0.25);
    }
}
