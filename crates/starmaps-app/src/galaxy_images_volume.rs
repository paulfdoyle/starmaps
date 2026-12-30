//! Preserves verified TAN image footprints without inferring unseen depth.
//! All geometry is prepared on image workers. No source assets are generated.
use super::*;
use starmaps_app::extragalactic_model;
#[path = "galaxy_image_shape.rs"]
mod image_shape;
pub(super) use image_shape::build as sample_with_proxy;

pub(super) const MINI_POINTS: usize = 32;
pub(super) const PREVIEW_POINTS: usize = 1_536;
pub(super) const DETAIL_POINTS: usize = 65_536;
pub(super) const FRAME_POINTS: usize = 240_000;

/// Sixteen bytes per cached overview light sample, independent of world units.
#[derive(Clone, Debug, PartialEq)]
pub(super) struct Point {
    pub(super) offset: [f32; 3],
    pub(super) rgb: [u8; 3],
    pub(super) light: u8,
}
pub(super) fn angular_radius(c: &Candidate) -> f64 {
    (c.semi_major_arcmin / 60.).to_radians().tan()
}
/// Adapter used only by the synthetic stress fixture, never observed photos.
pub(super) fn shape(c: &Candidate, row: &Value) -> starmaps_app::extragalactic::Galaxy {
    use starmaps_app::extragalactic::{Details, Galaxy};
    let number = |key: &str| {
        row[key]
            .as_f64()
            .or_else(|| row[key].as_str()?.parse().ok())
            .filter(|v| v.is_finite())
    };
    let t = number("T");
    let ratio = number("R2")
        .zip(number("R1"))
        .and_then(|(b, a)| (a > 0. && b > 0.).then_some((b / a).clamp(0.1, 1.)))
        .or_else(|| number("BA").filter(|v| *v > 0. && *v <= 1.));
    let morphology = match t {
        Some(v) if v < -3. => "Elliptical",
        Some(v) if v < 0. => "Lenticular",
        Some(v) if v >= 9. => "Irregular",
        Some(_) => "Spiral",
        None if ratio.is_some() => "Lenticular",
        None => "Elliptical",
    };
    let mut details = Details::default();
    details.classification.hecate_t = t;
    details.orientation.position_angle_deg = number("PA");
    details.orientation.inclination_deg = ratio.map(|q| q.acos().to_degrees());
    let [x, y, z] = c.centre(true).unwrap();
    Galaxy {
        pgc: c.pgc,
        name: String::new(),
        display_name: String::new(),
        ra_deg: c.ra,
        dec_deg: c.dec,
        distance_mpc: 1.,
        distance_lo68_mpc: None,
        distance_hi68_mpc: None,
        distance_method: String::new(),
        distance_measurements: 0,
        semi_major_arcmin: c.semi_major_arcmin,
        physical_diameter_kpc: 0.,
        morphology: morphology.into(),
        b_mag: 0.,
        x_mpc: x,
        y_mpc: y,
        z_mpc: z,
        native_json: String::new(),
        image_path: String::new(),
        image_sha256: String::new(),
        image_url: String::new(),
        fov_deg: 0.,
        credit: String::new(),
        policy_url: String::new(),
        details,
    }
}
/// Start at the registered north-up/east-left photographic viewing angle.
pub(crate) fn inspection_camera(c: &Candidate, _row: &Value) -> starmaps_core::Camera {
    starmaps_core::Camera::north_up(c.ra, c.dec)
}
#[cfg(test)]
pub(super) fn sample(
    c: &Candidate,
    r: &Receipt,
    rgba: &[u8],
    size: [usize; 2],
    count: usize,
) -> Vec<Point> {
    sample_with_proxy(c, r, rgba, size, count).0
}
fn nearby_image(c:&Candidate)->bool {
    c.distance.is_some_and(|d| d.is_finite() && d>0. && d/if c.units=="pc"{1e6}else{1.}<=5.)
}
fn frame_baseline(frame_budget:usize,visible:usize,points_only:bool)->usize {
    (frame_budget/visible.max(1)).min(if points_only{32}else{PREVIEW_POINTS})
}
/// A continuous screen-area LOD: no world-size enlargement or discrete model swap.
fn comparison_detail(diameter:f64)->usize {
    let stops=[(0.,32.),(2.,256.),(6.,1536.),(16.,4096.),(48.,16384.),(128.,49152.),(240.,65536.)];
    for pair in stops.windows(2) {
        let [(a,lo),(b,hi)]=[pair[0],pair[1]];
        if diameter<=b {
            let t=surface::smooth(a,b,diameter);
            return (lo+(hi-lo)*t).round() as usize;
        }
    }
    DETAIL_POINTS
}
fn requested_points(diameter: f64, selected: bool) -> usize {
    if selected {
        DETAIL_POINTS
    } else if diameter < 14. {
        8
    } else if diameter < 32. {
        32
    } else {
        extragalactic_model::overview_points(diameter).min(PREVIEW_POINTS)
    }
}
impl State {
    pub(super) fn draw_volumes(
        &mut self,
        painter: &egui::Painter,
        rect: Rect,
        camera: &starmaps_core::Camera,
        candidates: &[Candidate],
        represented: &HashSet<u64>,
        project: &dyn Fn([f64; 3]) -> Option<[f64; 2]>,
        selected: Option<u64>,
    ) -> HashSet<u64> {
        let started = Instant::now();
        self.detail_pgc = selected;
        self.dense_requests.clear();
        self.clear_frame();
        self.thumbnail_pgcs.clear();
        for (&pgc, a) in &mut self.cached {
            if Some(pgc) != selected { a.thumbnail = None; }
            let retain=if self.integrated_dense {100_000}else{PREVIEW_POINTS};
            if Some(pgc) != selected && a.model.len() > retain {
                a.model.truncate(retain);
                a.model.shrink_to_fit();
                a.model_limit = retain;
            }
        }
        if !self.enabled {
            self.lod.pause(painter.ctx());
            return HashSet::new();
        }
        self.tick += 1;
        self.pump_overview(painter.ctx(), candidates);
        let use_lod = self.all_images && candidates.len() >= 256;
        if use_lod {
            self.lod.sync(
                painter.ctx(),
                candidates,
                represented,
                &self.known_pgcs,
                &self.cached,
                &self.overview,
                self.cache_revision,
            );
        } else {
            self.lod.pause(painter.ctx());
        }
        // A complete published snapshot owns its matching candidate order.
        // Never index old geometry with a newly filtered/reordered catalogue.
        let current_candidates = candidates;
        let scene_candidates = if use_lod && self.lod.token != 0 {
            Some(self.lod.snapshot_candidates())
        } else {
            None
        };
        let candidates = scene_candidates
            .as_ref()
            .map_or(candidates, |c| c.as_slice());
        let selected_current =
            selected.and_then(|id| current_candidates.iter().find(|c| c.pgc == id));
        let extra_selected =
            selected_current.filter(|c| !candidates.iter().any(|old| old.pgc == c.pgc));
        let size = [rect.width() as f64, rect.height() as f64];
        let projection = if use_lod {
            self.lod
                .records
                .iter()
                .find_map(|r| lod::Projection::new(camera, size, r.centre, project))
        } else {
            None
        };
        let mut drawn = HashSet::with_capacity(if projection.is_some() {
            self.lod.records.len()
        } else {
            0
        });
        let mut visible = vec![];
        let sga_replaces = candidates
            .iter()
            .filter(|c| {
                projection.is_none()
                    && c.pgc >= (1_u64 << 62)
                    && (self.cached.contains_key(&c.pgc)
                        || self.overview.entries.contains_key(&c.pgc))
            })
            .filter_map(|c| c.native_pgc)
            .collect::<HashSet<_>>();
        for (index, old) in candidates
            .iter()
            .enumerate()
            .chain(extra_selected.map(|c| (usize::MAX, c)))
        {
            let c = if selected == Some(old.pgc) {
                selected_current.unwrap_or(old)
            } else {
                old
            };
            if use_lod && self.lod.records.is_empty() && selected != Some(c.pgc) {
                continue;
            }

            if let Some(frame) = &projection {
                if self
                    .lod
                    .by_candidate
                    .get(index)
                    .copied()
                    .flatten()
                    .is_none()
                    && selected != Some(c.pgc)
                {
                    continue;
                }
                if let Some(record_index) = self.lod.by_candidate.get(index).copied().flatten() {
                    let r = &self.lod.records[record_index];
                    if selected != Some(c.pgc) {
                        if let Some((xy, diameter)) = frame.project(r.centre, r.radius) {
                            let displayed = if self.integrated_dense {
                                diameter*extragalactic_model::recognition_boost(diameter*0.5,self.integrated_readable)
                            } else if self.enlarge_unresolved {
                                diameter.max(6.)
                            } else {
                                diameter
                            };
                            if displayed < lod::TINY_DIAMETER {
                                if displayed >= 2. {
                                    let at = rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
                                    let bounds = Rect::from_center_size(
                                        at,
                                        Vec2::splat(displayed as f32 + 4.),
                                    );
                                    if rect.intersects(bounds) {
                                        drawn.insert(c.pgc);
                                        self.drawn_proxies += 1;
                                        self.hits.push(Hit {
                                            pgc: c.pgc,
                                            points: [
                                                bounds.left_top(),
                                                bounds.right_top(),
                                                bounds.right_bottom(),
                                                bounds.left_bottom(),
                                            ],
                                            area: bounds.area(),
                                        });
                                        if self.checks.len() < 64 {
                                            let source = &self.lod.sources[record_index];
                                            let (provider, hash) = (&source.provider, &source.hash);
                                            self.checks.push(json!({"provider":provider,"image_sha256":hash,"native_ra_deg":c.ra,"native_dec_deg":c.dec,"native_distance":c.distance,"world_units":c.units,"pgc":c.pgc,"render_key":c.pgc,"representation":"observed_footprint_proxy","generated_depth":starmaps_app::extragalactic_structure::disc(c.native_pgc.unwrap_or(c.pgc)).is_some(),"depth":if starmaps_app::extragalactic_structure::disc(c.native_pgc.unwrap_or(c.pgc)).is_some(){"inferred constrained disc; thickness illustrative"}else{"unresolved; photo only"},"model_points":0,"model_triangles":8,"centre_world":r.centre,"model_radius":r.radius,"axes_world":r.axes.map(|a|a.map(|v|v as f64*r.radius)),"rgb":r.rgb,"diameter_pixels":diameter,"visibility_padding_pixels":0.8,"display_size_boost":displayed/diameter,"photo_surfaces_in_scene":0}));
                                        }
                                    }
                                }
                                continue;
                            }
                        } else {
                            continue;
                        }
                    }
                }
            }

            if represented.contains(&c.pgc)
                || c.native_pgc.is_some_and(|p| represented.contains(&p))
                || (c.pgc < (1_u64 << 62)
                    && (sga_replaces.contains(&c.pgc)
                        || (projection.is_some() && self.lod.replacements.contains(&c.pgc))))
            {
                continue;
            }
            if selected != Some(c.pgc) && !self.available(c.pgc) {
                continue;
            }
            let Some(centre) = self.volume_centres.get(&c.pgc).copied().or_else(||c.centre(false)) else {
                continue;
            };
            let radius = c.distance.unwrap() * angular_radius(c);
            if !radius.is_finite() || radius <= 0. {
                continue;
            }
            let Some(xy) = project(centre) else {
                continue;
            };
            // Project the sphere's lateral rim on both depth extrema. This
            // conservatively bounds a radius-2 volume, without projecting eight
            // cube corners for every unresolved catalogue object.
            let mut extent = 0_f64;
            for depth in [-2., 2.] {
                let rim = std::array::from_fn(|k| {
                    centre[k] + radius * (2. * camera.rows[0][k] + depth * camera.rows[2][k])
                });
                if let Some(p) = project(rim) {
                    extent = extent.max((p[0] - xy[0]).abs());
                }
            }
            if !extent.is_finite() || extent <= 0. {
                continue;
            }
            let diameter = extent * 2.;
            let boost = if self.integrated_dense {
                // Extent bounds a radius-2 volume; use the catalogue diameter
                // for the same recognition allowance as culling and picking.
                extragalactic_model::recognition_boost(diameter*0.5,self.integrated_readable)
            }
                else if self.enlarge_unresolved {(6. / diameter).max(1.)} else {1.};
            let at = rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
            let bounds = Rect::from_center_size(at, Vec2::splat((diameter * boost) as f32));
            if !rect.intersects(bounds) || diameter * boost <= 1. {
                continue;
            }
            visible.push((
                selected == Some(c.pgc),
                diameter,
                c,
                centre,
                radius,
                xy,
                boost,
                bounds,
            ));
        }
        // Unresolved objects all request the same cheap LOD; sorting their
        // subpixel diameters would add O(n log n) work without useful detail.
        visible.sort_unstable_by(|a, b| {
            b.0.cmp(&a.0).then_with(|| {
                if self.comparison_points {
                    nearby_image(b.2).cmp(&nearby_image(a.2)).then_with(|| {
                        if nearby_image(a.2)&&nearby_image(b.2) {
                            let named=|c:&Candidate|self.atlas_pgcs.contains(&c.pgc)||c.native_pgc.is_some_and(|id|self.atlas_pgcs.contains(&id));
                            named(b.2).cmp(&named(a.2))
                        }else{std::cmp::Ordering::Equal}
                    }).then_with(|| {
                        if nearby_image(a.2)&&nearby_image(b.2) {a.2.distance.unwrap().total_cmp(&b.2.distance.unwrap())}else{std::cmp::Ordering::Equal}
                    })
                }else{std::cmp::Ordering::Equal}
            }).then_with(|| {
                if a.1 * a.6 < 14. && b.1 * b.6 < 14. {
                    std::cmp::Ordering::Equal
                } else {
                    b.1.total_cmp(&a.1)
                }
            })
        });
        if !self.all_images && !self.integrated_dense {
            visible.truncate(96);
        }
        let frame_budget = self.point_budget.min(FRAME_POINTS);
        let mut remaining = frame_budget;
        let base_each=if self.integrated_dense {frame_baseline(frame_budget,visible.len(),self.comparison_points)}else{1};
        let baseline = (visible.len()*base_each).min(frame_budget);
        let mut extra = frame_budget - baseline;
        let now=Instant::now();
        self.protected_images.retain(|_, seen| now.duration_since(*seen)<Duration::from_secs(3));
        for (selected,diameter,c,_,_,_,boost,_) in &visible {
            // Subpixel background entries keep catalogue markers until they
            // can resolve a photograph. Do not make a local view wait for
            // thousands of full image reads along its distant sightline.
            if (self.comparison_points && nearby_image(c)) || !self.integrated_dense || *selected || diameter*boost>=12. || self.cached.contains_key(&c.pgc) {
                self.protected_images.insert(c.pgc,now);
            }
        }
        let mut wanted = vec![];
        let mut mesh = egui::Mesh::default();
        let mut order = Vec::new();
        let mut depths = Vec::new();
        let mut dense_slots=0;

        let mut credits = if self.drawn_proxies > 0 {
            self.lod.credits.clone()
        } else {
            std::collections::BTreeSet::new()
        };
        for (is_selected, diameter, c, centre, radius, xy, boost, bounds) in visible {
            if remaining == 0 {
                break;
            }
            let detail = self.cached.get(&c.pgc);
            let mini = self.overview.entries.get(&c.pgc);
            let points = detail
                .map(|a| a.model.as_slice())
                .or_else(|| mini.map(|a| a.model.as_slice()));
            let request=if self.integrated_dense {
                let requested=if is_selected{DETAIL_POINTS}else if self.comparison_points{comparison_detail(diameter*boost)}else{extragalactic_model::overview_points(diameter*boost).min(DETAIL_POINTS)};
                if requested>PREVIEW_POINTS && dense_slots<if self.comparison_points{8}else{4} {dense_slots+=1;self.dense_requests.insert(c.pgc,DETAIL_POINTS);requested}
                else{requested.min(PREVIEW_POINTS)}
            }else{requested_points(diameter*boost,is_selected)};
            let photo_wanted=(self.comparison_points && nearby_image(c) && diameter*boost>=1.5) || !self.integrated_dense || is_selected || diameter*boost>=12.;
            if photo_wanted && ((self.integrated_dense && detail.is_none_or(|a|a.model_limit<request))
                || (is_selected && detail.is_none_or(|a| a.model_limit < DETAIL_POINTS))
                || (diameter >= 24. && detail.is_none())
                || (!self.all_images && detail.is_none()))
            {
                if self.retry.get(&c.pgc).is_none_or(|t| Instant::now() >= *t) {
                    wanted.push(c.clone());
                }
            }
            let Some(points) = points.filter(|p| !p.is_empty()) else {
                continue;
            };
            let visibility=surface::smooth(1.,5.,diameter*boost);
            let arrival=self.image_arrivals.get(&c.pgc).map_or(1.,|t| surface::smooth(0.,0.3,t.elapsed().as_secs_f64()));
            if arrival<1. {painter.ctx().request_repaint();}
            let detail_mix=0.03+surface::smooth(48.,240.,diameter*boost)*0.19;
            let mut photo_surface=false;
            let mut photo_coverage=0.;
            if let Some(asset)=detail.filter(|_|!self.comparison_points) {
                if let Some(mut photo)=surface::mesh(c,&asset.receipt,asset.texture.id(),centre,radius,
                    rect,boost,visibility*arrival*(1.-detail_mix),project) {
                    photo_coverage=surface::coverage(&photo);
                    for v in &mut photo.vertices {v.color=v.color.gamma_multiply(photo_coverage);}
                    painter.add(egui::Shape::mesh(photo));
                    self.drawn_surfaces+=1;
                    photo_surface=true;
                }
            }
            let particle_opacity=visibility*arrival*(1.-photo_coverage*(1.-detail_mix));
            let display_request=if self.comparison_points {
                comparison_detail(diameter*boost)
            }else if self.integrated_dense {surface::detail_points(diameter*boost)}else{request};
            let count = points.len().min(display_request).min(base_each + extra).min(remaining);
            extra = extra.saturating_sub(count.saturating_sub(base_each));
            remaining -= count;
            order.clear();
            order.extend(0..count);
            depths.clear();
            // Sorting the displayed prefix retains deterministic LOD density.
            if count > 32 {
                depths.extend(
                    points[..count]
                        .iter()
                        .map(|p| camera.rotate(p.offset.map(f64::from))[2]),
                );
                order.sort_unstable_by(|a, b| depths[*b].total_cmp(&depths[*a]));
            }
            let audit = self.checks.len() < 64 || is_selected;
            let mut sample_checks = vec![];
            for &i in &order {
                let p = &points[i];
                let mut offset=p.offset.map(f64::from);
                // Explicit illustrative thickness for the two irregular Clouds.
                // Source RGB and projected footprint remain photo-constrained;
                // these are light samples, never claimed member-star distances.
                if self.comparison_points && matches!(c.native_pgc.unwrap_or(c.pgc),17223|3085) {
                    let seed=(i as u64).wrapping_mul(0x9e3779b97f4a7c15).rotate_left(21);
                    let a=((seed&0xffff)as f64+0.5)/65536.;
                    let b=(((seed>>16)&0xffff)as f64+0.5)/65536.;
                    let normal=((-2.*a.ln()).sqrt()*(b*std::f64::consts::TAU).cos()).clamp(-2.5,2.5);
                    let sigma=if c.native_pgc.unwrap_or(c.pgc)==3085 {0.14}else{0.07};
                    let line=c.centre(true).unwrap();
                    for k in 0..3 {offset[k]+=line[k]*normal*sigma;}
                }
                let world = std::array::from_fn(|k| centre[k] + offset[k] * radius);
                let Some(native) = project(world) else {
                    continue;
                };
                let pos = rect.min
                    + Vec2::new(
                        (xy[0] + (native[0] - xy[0]) * boost) as f32,
                        (xy[1] + (native[1] - xy[1]) * boost) as f32,
                    );
                if !rect.contains(pos) {
                    continue;
                }
                mesh.add_colored_rect(
                    Rect::from_center_size(pos, Vec2::splat(if self.comparison_points {1.25}else if self.integrated_dense {0.8+0.45*(1.-photo_coverage)}else if count < 32 {1.6}else{1.25})),
                    Color32::from_rgba_unmultiplied(p.rgb[0], p.rgb[1], p.rgb[2], (p.light as f32*particle_opacity)as u8),
                );
                self.drawn_points += 1;
                if audit && sample_checks.len() < 8 {
                    sample_checks.push(json!({"offset_unit":offset,"source_offset_unit":p.offset,"world_position":world,"logical_xy":[pos.x,pos.y],"rgb":p.rgb}));
                }
            }
            drawn.insert(c.pgc);
            let (provider, hash, credit) = if let Some(a) = detail {
                (
                    &a.receipt.provider,
                    &a.receipt.image_sha256,
                    &a.receipt.credit,
                )
            } else {
                let a = mini.unwrap();
                (&a.provider, &a.sha256, &a.credit)
            };
            if !credits.contains(credit) {
                credits.insert(credit.clone());
            }
            self.hits.push(Hit {
                pgc: c.pgc,
                points: [
                    bounds.left_top(),
                    bounds.right_top(),
                    bounds.right_bottom(),
                    bounds.left_bottom(),
                ],
                area: bounds.area(),
            });
            if audit {
                self.checks.push(json!({"pgc":c.pgc,"render_key":c.pgc,"catalogue_id":if c.pgc>=(1_u64<<62){"sga-2020"}else{"hecate-v1.1"},"native_source_id":if c.pgc>=(1_u64<<62){c.pgc-(1_u64<<62)}else{c.pgc},"reviewed_pgc_link":c.native_pgc,"native_ra_deg":c.ra,"native_dec_deg":c.dec,"native_distance":c.distance,"world_units":c.units,"centre_world":centre,"model_radius":radius,"display_size_boost":boost,"provider":provider,"image_sha256":hash,"representation":if self.comparison_points{"photo_coloured_point_estimate"}else{"photo_light_plane"},"illustrative_cloud_depth":self.comparison_points && matches!(c.native_pgc.unwrap_or(c.pgc),17223|3085),"generated_depth":starmaps_app::extragalactic_structure::disc(c.native_pgc.unwrap_or(c.pgc)).is_some() || (self.comparison_points && matches!(c.native_pgc.unwrap_or(c.pgc),17223|3085)),"depth":if self.comparison_points && matches!(c.native_pgc.unwrap_or(c.pgc),17223|3085){"illustrative Cloud thickness; no measured stellar depths"}else if starmaps_app::extragalactic_structure::disc(c.native_pgc.unwrap_or(c.pgc)).is_some(){"inferred constrained disc; thickness illustrative"}else{"unresolved; photo only"},"model_points":count,"point_checks":sample_checks,"photo_surfaces_in_scene":usize::from(photo_surface),"photo_opacity":visibility*arrival*(1.-detail_mix)*photo_coverage,"photo_coverage":photo_coverage,"detail_opacity":particle_opacity,"diameter_pixels":diameter*boost}));
            }
        }
        if self.drawn_proxies > 0 {
            if let Some(frame) = &projection {
                let selected_index = selected.and_then(|id| self.lod.by_pgc.get(&id).copied());
                let format = painter
                    .ctx()
                    .data(|d| {
                        d.get_temp::<eframe::wgpu::TextureFormat>(egui::Id::new(
                            "galaxy-volume-target-format",
                        ))
                    })
                    .unwrap_or(eframe::wgpu::TextureFormat::Bgra8UnormSrgb);
                painter.add(eframe::egui_wgpu::Callback::new_paint_callback(
                    rect,
                    lod::gpu::Draw {
                        bytes: self.lod.bytes.clone(),
                        token: self.lod.token,
                        uniforms: frame.uniforms(self.enlarge_unresolved&&!self.integrated_dense, selected_index,self.integrated_dense&&self.integrated_readable),
                        format,
                        ctx: painter.ctx().clone(),
                    },
                ));
            }
        }
        if use_lod && self.lod.pending() {
            painter.text(
                rect.left_top() + Vec2::new(8., 8.),
                egui::Align2::LEFT_TOP,
                "Updating 3D shapes…",
                egui::FontId::proportional(11.),
                Color32::LIGHT_GRAY,
            );
        }
        painter.add(egui::Shape::mesh(mesh));
        for c in &drawn {
            if let Some(a) = self.cached.get_mut(c) {
                a.used = self.tick;
            }
        }
        wanted.truncate(24);
        self.load_requested(wanted, true);
        if !drawn.is_empty() && self.comparison_points {
            let credits=credits.into_iter().collect::<Vec<_>>().join(" · ");
            painter.text(rect.left_bottom()+Vec2::new(12.,-8.),egui::Align2::LEFT_BOTTOM,
                format!("Photo light estimates · {credits}"),egui::FontId::proportional(9.),Color32::from_rgb(115,127,138));
        } else if !drawn.is_empty() {
            painter.text(
                rect.left_bottom() + Vec2::new(8., -8.),
                egui::Align2::LEFT_BOTTOM,
                "Photo light · constrained 3D where documented; otherwise depth unresolved · source photo in inspector",
                egui::FontId::proportional(11.),
                Color32::LIGHT_GRAY,
            );
            let galley = painter.layout(
                credits.into_iter().collect::<Vec<_>>().join("\n"),
                egui::FontId::proportional(10.),
                Color32::LIGHT_GRAY,
                (rect.width() - 16.).max(40.),
            );
            painter.galley(
                rect.left_bottom() + Vec2::new(8., -24. - galley.size().y),
                galley,
                Color32::LIGHT_GRAY,
            );
        }
        self.drawn_images = drawn.len();
        self.render_ms = started.elapsed().as_secs_f64() * 1000.;
        drawn
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn full_catalogue_baselines_leave_room_for_selected_high_detail() {
        let baseline=frame_baseline(FRAME_POINTS,2048,true);
        assert_eq!(baseline,32);
        assert!(FRAME_POINTS-2048*baseline>=DETAIL_POINTS*2);
        let mut c=Candidate{pgc:1,native_pgc:Some(1),ra:0.,dec:0.,distance:Some(4.),units:"Mpc",semi_major_arcmin:1.};
        assert!(nearby_image(&c));c.distance=Some(40.);assert!(!nearby_image(&c));
        c.distance=Some(4e6);c.units="pc";assert!(nearby_image(&c));
    }

    #[test]
    fn comparison_lod_refines_continuously_with_projected_footprint() {
        let mut previous=0;
        for i in 0..=3000 {
            let next=comparison_detail(i as f64/10.);
            assert!(next>=previous && next<=DETAIL_POINTS);
            assert!(next.saturating_sub(previous)<100,"LOD must not swap thousands of points at a threshold");
            previous=next;
        }
        assert_eq!(comparison_detail(240.),DETAIL_POINTS);
        assert!(comparison_detail(48.)>=16_384);
        assert!(comparison_detail(16.)>PREVIEW_POINTS*2);
    }

    fn fixture() -> (Candidate, Receipt, Vec<u8>) {
        let c = Candidate {
            pgc: 14563,
            native_pgc: Some(14563),
            ra: 62.286757,
            dec: 17.111736,
            distance: Some(101.859),
            units: "Mpc",
            semi_major_arcmin: 1.,
        };
        let r:Receipt=serde_json::from_value(json!({"format":"starmaps.galaxy-observation.v1","pgc":c.pgc,"catalogue_id":"hecate-v1.1","ra_deg":c.ra,"dec_deg":c.dec,"distance_mpc":c.distance,"fov_deg":0.0466666667,"projection":"TAN","north_up_east_left":true,"image_path":"images/test.jpg","image_sha256":"fixture","bytes":0,"credit":"Test colours","policy_url":"https://example.test/","license_url":"https://example.test/","url":"https://example.test/","band":"optical","processing":"fixture","qa":{"width":64},"native_catalogue_sha256":"fixture","provider":"legacy","native_row":{"T":"4","R1":"1","R2":"0.35","PA":"37"}})).unwrap();
        let rgba = (0..64 * 64)
            .flat_map(|i| {
                let x = (i % 64) as f64 / 32. - 1.;
                let y = (i / 64) as f64 / 32. - 1.;
                let a = if x * x + y * y < 0.7 { 255 } else { 0 };
                [195, 141, 83, a]
            })
            .collect();
        (c, r, rgba)
    }
    fn state(ctx: &egui::Context, c: &Candidate, r: &Receipt, points: Vec<Point>) -> State {
        let mut s = State::default();
        s.last_probe = Instant::now();
        s.known_pgcs = Some(HashSet::from([c.pgc]));
        s.cached.insert(
            c.pgc,
            Cached {
                source: lod::Source::from_model(&points, r),
                receipt: r.clone(),
                texture: ctx.load_texture(
                    "test",
                    egui::ColorImage::filled([1; 2], Color32::WHITE),
                    Default::default(),
                ),
                thumbnail: None,
                used: 0,
                model: points,
                model_limit: DETAIL_POINTS,
            },
        );
        s
    }
    fn draw(
        ctx: &egui::Context,
        s: &mut State,
        candidates: &[Candidate],
        camera: &starmaps_core::Camera,
        selected: Option<u64>,
        scale: f64,
    ) -> usize {
        s.last_probe = Instant::now();
        let pose = starmaps_app::extragalactic_camera::Pose {
            camera: camera.clone(),
            target: candidates[0].centre(false).unwrap_or([0.; 3]),
            scale,
            perspective: 0.,
        };
        let _ = ctx.run(Default::default(), |ctx| {
            let painter = ctx.layer_painter(egui::LayerId::background());
            s.draw(
                &painter,
                Rect::from_min_size(Pos2::ZERO, Vec2::new(1200., 800.)),
                false,
                camera,
                candidates,
                &Default::default(),
                &|p| pose.project(p, [1200., 800.]),
                selected,
            );
        });
        s.drawn_points
    }
    fn settle(
        ctx: &egui::Context,
        s: &mut State,
        candidates: &[Candidate],
        camera: &starmaps_core::Camera,
        selected: Option<u64>,
        scale: f64,
    ) {
        let deadline = Instant::now() + Duration::from_secs(10);
        loop {
            draw(ctx, s, candidates, camera, selected, scale);
            if !s.lod.pending() {
                break;
            }
            assert!(
                Instant::now() < deadline,
                "Background geometry did not settle"
            );
            std::thread::sleep(Duration::from_millis(1));
        }
    }
    #[test]
    fn image_cache_pressure_keeps_visible_images_and_defers_new_admission() {
        let(c,r,_)=fixture();let ctx=egui::Context::default();
        let mut s=state(&ctx,&c,&r,vec![]);
        let texture=s.cached[&c.pgc].texture.clone();
        for id in c.pgc..c.pgc+192 {
            s.cached.insert(id,Cached {receipt:r.clone(),texture:texture.clone(),thumbnail:None,
                used:0,model:vec![],source:lod::Source::from_model(&[],&r),model_limit:PREVIEW_POINTS});
            s.protected_images.insert(id,Instant::now());
        }
        let mut next=c.clone();next.pgc+=1000;
        let loaded=Loaded {candidate:next.clone(),receipt:r.clone(),rgba:vec![255;16],size:[2;2],
            model:vec![],source:lod::Source::from_model(&[],&r),model_limit:PREVIEW_POINTS};
        let(send,receive)=mpsc::channel();s.pending=Some(receive);
        send.send(vec![(next.clone(),Ok(loaded))]).ok().unwrap();s.poll(&ctx);
        assert_eq!(s.cached.len(),192);
        assert!((c.pgc..c.pgc+192).all(|id|s.cached.contains_key(&id)));
        assert!(!s.cached.contains_key(&next.pgc));
        assert!(s.retry.contains_key(&next.pgc));
    }
    #[test]
    fn near_plane_clips_crossing_photo_triangles_without_erasing_the_galaxy() {
        let(c,r,_)=fixture();let centre=c.centre(false).unwrap();
        let mut camera=inspection_camera(&c,&r.native_row);camera.turn(0.9,0.2);
        let pose=starmaps_app::extragalactic_camera::Pose {camera,target:centre,scale:0.0005,perspective:1.};
        let corners=observed_corners(&c,r.fov_deg,&r.provider,64.,false).unwrap();
        assert!(corners.iter().any(|p|pose.project(*p,[1200.,800.]).is_none()));
        let mesh=surface::mesh(&c,&r,egui::TextureId::Managed(0),centre,
            c.distance.unwrap()*angular_radius(&c),Rect::from_min_size(Pos2::ZERO,Vec2::new(1200.,800.)),
            1.,1.,&|p|pose.project(p,[1200.,800.])).expect("Visible central image must remain");
        assert!(!mesh.indices.is_empty());
        assert!(mesh.vertices.iter().all(|v|v.pos.is_finite() && v.uv.is_finite()));
        assert!(mesh.indices.iter().all(|i|(*i as usize)<mesh.vertices.len()));
    }
    #[test]
    fn late_unselected_preview_cannot_replace_a_complete_dense_image() {
        let(c,r,rgba)=fixture();let ctx=egui::Context::default();
        let mut s=state(&ctx,&c,&r,sample(&c,&r,&rgba,[64;2],DETAIL_POINTS));
        let texture=s.cached[&c.pgc].texture.id();
        let preview=sample(&c,&r,&rgba,[64;2],PREVIEW_POINTS);
        let loaded=Loaded {candidate:c.clone(),receipt:r.clone(),rgba,size:[64;2],
            source:lod::Source::from_model(&preview,&r),model:preview,model_limit:PREVIEW_POINTS};
        let(send,receive)=mpsc::channel();s.pending=Some(receive);
        send.send(vec![(c.clone(),Ok(loaded))]).ok().unwrap();s.poll(&ctx);
        assert_eq!(s.cached[&c.pgc].texture.id(),texture);
        assert_eq!(s.cached[&c.pgc].model_limit,DETAIL_POINTS);
    }
    #[test]
    fn a_held_background_image_batch_does_not_block_foreground_navigation() {
        let(c,r,rgba)=fixture();let ctx=egui::Context::default();
        let mut s=state(&ctx,&c,&r,sample(&c,&r,&rgba,[64;2],PREVIEW_POINTS));
        let(_held,receive)=mpsc::channel();s.pending=Some(receive);
        assert!(!s.visual_ready());assert!(s.foreground_ready());
        s.detail_pgc=Some(c.pgc);assert!(s.foreground_ready());
        s.detail_pgc=Some(c.pgc+1);assert!(!s.foreground_ready());
    }
    #[test]
    fn edge_on_photos_crossfade_to_visible_source_light_through_a_full_turn() {
        let(c,r,rgba)=fixture();let ctx=egui::Context::default();
        let mut s=state(&ctx,&c,&r,sample(&c,&r,&rgba,[64;2],DETAIL_POINTS));
        let centre=c.centre(false).unwrap();let radius=c.distance.unwrap()*angular_radius(&c);
        let mut lowest_coverage=1_f64;let mut edge_light=0_f64;
        for i in 0..=72 {
            let mut camera=inspection_camera(&c,&r.native_row);
            camera.turn(i as f64*std::f64::consts::TAU/72.,0.);
            let pose=starmaps_app::extragalactic_camera::Pose {camera:camera.clone(),target:centre,scale:radius*3.,perspective:0.};
            let output=ctx.run(Default::default(),|ctx|{
                s.draw_integrated(&ctx.layer_painter(egui::LayerId::background()),
                    Rect::from_min_size(Pos2::ZERO,Vec2::new(1200.,800.)),&camera,
                    std::slice::from_ref(&c),HashMap::from([(c.pgc,centre)]),
                    &|p|pose.project(p,[1200.,800.]),Some(c.pgc),false);
            });
            assert!(s.drawn_points>100,"Light samples lost at rotation {i}");
            let audit=s.audit();let check=&audit["checks"][0];
            assert_eq!(check["centre_world"],json!(centre));
            let coverage=check["photo_coverage"].as_f64().unwrap();
            if coverage<lowest_coverage {lowest_coverage=coverage;edge_light=check["detail_opacity"].as_f64().unwrap();}
            assert!(output.shapes.iter().any(|v|match &v.shape {
                egui::Shape::Mesh(m)=>m.vertices.iter().any(|p|p.color.a()>100),_=>false,
            }),"Rotation must retain rasterizable light, not only a draw call");
        }
        assert!(lowest_coverage<0.01,"Test must include the exact edge-on case");
        assert!(edge_light>0.95,"Edge-on photo must restore full light-sample opacity");
    }
    #[test]
    fn integrated_photo_survives_zoom_reversals_without_dense_cache_demotion() {
        let(c,r,rgba)=fixture();let ctx=egui::Context::default();
        let mut s=state(&ctx,&c,&r,sample(&c,&r,&rgba,[64;2],DETAIL_POINTS));
        let camera=inspection_camera(&c,&r.native_row);
        let texture=s.cached[&c.pgc].texture.id();
        let centre=c.centre(false).unwrap();
        for i in 0..180 {
            let t=i as f64/180.*std::f64::consts::TAU*3.;
            let mut camera=camera.clone();camera.turn(t.sin()*0.6,t.cos()*0.25);
            let pose=starmaps_app::extragalactic_camera::Pose {camera:camera.clone(),
                target:centre,scale:0.065*(1.+0.7*t.sin()),perspective:0.};
            let _=ctx.run(Default::default(),|ctx| {
                s.draw_integrated(&ctx.layer_painter(egui::LayerId::background()),
                    Rect::from_min_size(Pos2::ZERO,Vec2::new(1200.,800.)),&camera,
                    std::slice::from_ref(&c),HashMap::from([(c.pgc,centre)]),
                    &|p|pose.project(p,[1200.,800.]),None,false);
            });
            assert_eq!(s.drawn_surfaces,1,"Lost image on moving frame {i}");
            assert_eq!(s.cached[&c.pgc].texture.id(),texture);
            assert_eq!(s.cached[&c.pgc].model_limit,DETAIL_POINTS);
            assert!(s.protected_images.contains_key(&c.pgc));
        }
    }
    #[test]
    fn reconnect_reloads_selected_photo_and_model_and_ignores_the_old_failure() {
        let (c, mut r, _) = fixture();
        let ctx = egui::Context::default();
        let temp = tempfile::tempdir_in(starmaps_app::repository().join("datasets")).unwrap();
        let store = temp.path().join("observations");
        std::fs::create_dir_all(store.join("images")).unwrap();
        let mut bytes = vec![];
        image::codecs::jpeg::JpegEncoder::new(&mut bytes)
            .encode_image(&image::RgbImage::from_pixel(512, 512, image::Rgb([195, 141, 83])))
            .unwrap();
        r.bytes = bytes.len() as u64;
        r.image_sha256 = starmaps_app::extragalactic::hash(&bytes);
        r.native_catalogue_sha256 = "5fdac28e04939c815ce3ddca2307ab26546255dd7526ec34a902908e9556fa7f".into();
        r.qa = json!({"width":512,"alpha_background":10.,"alpha_noise":2.});
        std::fs::write(store.join(&r.image_path), bytes).unwrap();
        let receipt = store.join("verified").join((c.pgc/1024).to_string());
        std::fs::create_dir_all(&receipt).unwrap();
        std::fs::write(receipt.join(format!("{}.json",c.pgc)), serde_json::to_vec(&r).unwrap()).unwrap();
        let mut s = State::default();
        s.store = Some(store.clone());
        s.last_probe = Instant::now();
        s.detail_pgc = Some(c.pgc);
        s.known_pgcs = Some(HashSet::from([c.pgc]));
        s.retry.insert(c.pgc, Instant::now()+Duration::from_secs(30));
        s.error = "Drive unavailable".into();
        // Simulate an OS read still held open across removal. Its completion
        // must not delay the replacement read or restore an obsolete failure.
        let (old_send, receive) = mpsc::channel();
        s.priority_pending = Some((c.pgc, receive));
        std::fs::rename(&store, temp.path().join("unplugged")).unwrap();
        s.volumes.accept(reconnect::Snapshot::from([(store.clone(),None)]));
        s.volume_changed();
        s.load_requested(vec![c.clone()], false);
        assert!(s.priority_pending.is_none());
        assert_eq!(s.retired_loads.len(), 1);
        std::fs::rename(temp.path().join("unplugged"), &store).unwrap();
        assert!(s.volumes.accept(reconnect::read(vec![store])));
        s.volume_changed();
        assert!(!s.retry.contains_key(&c.pgc));
        s.load_requested(vec![c.clone()], false);
        let deadline = Instant::now()+Duration::from_secs(10);
        while !s.ready_for(c.pgc) {
            s.last_probe=Instant::now(); s.poll(&ctx);
            assert!(Instant::now()<deadline,"Selected observation did not recover");
            std::thread::sleep(Duration::from_millis(2));
        }
        assert_eq!(s.cached[&c.pgc].receipt, r);
        assert_eq!(s.cached[&c.pgc].texture.size(), [512,512]);
        assert_eq!(s.cached[&c.pgc].model.len(), DETAIL_POINTS);
        old_send.send(vec![(c.clone(),Err("old unplug failure".into()))]).ok().unwrap();
        s.poll(&ctx);
        assert!(s.ready_for(c.pgc));
        assert!(s.error.is_empty());
        assert!(!s.retry.contains_key(&c.pgc));
        assert!(s.retired_loads.is_empty());
    }
    #[test]
    fn reconnect_keeps_cached_detail_and_bounds_workers_across_repeated_removal() {
        let (c,r,rgba)=fixture(); let ctx=egui::Context::default();
        let mut s=state(&ctx,&c,&r,sample(&c,&r,&rgba,[64;2],DETAIL_POINTS));
        s.detail_pgc=Some(c.pgc);
        let original_texture=s.cached[&c.pgc].texture.id();
        s.known_pgcs=None;
        assert!(s.available(c.pgc),"Resident verified light survives an unavailable inventory");
        let mut holds=vec![];
        for _ in 0..20 {
            if s.priority_pending.is_none() {
                let(send,receive)=mpsc::channel();holds.push(send);
                s.priority_pending=Some((c.pgc,receive));
            }
            if s.pending.is_none() {
                let(send,receive)=mpsc::channel();holds.push(send);s.pending=Some(receive);
            }
            s.volume_changed();
            assert!(s.retired_loads.len()<=2);
            assert!(holds.len()<=4,"Repeated reconnects must not grow blocked read workers");
            assert_eq!(s.cached[&c.pgc].texture.id(), original_texture);
            assert_eq!(s.cached[&c.pgc].model.len(), DETAIL_POINTS);
        }
        drop(holds);
        s.poll(&ctx);
        assert!(s.priority_pending.is_none());assert!(s.pending.is_none());
        assert!(s.ready_for(c.pgc));
    }
    #[test]
    fn disconnected_worker_channels_release_loading_slots() {
        let (c,_,_)=fixture();let ctx=egui::Context::default();let mut s=State::default();
        s.last_probe=Instant::now();
        let(send,receive)=mpsc::channel();s.pending=Some(receive);drop(send);
        let(send,receive)=mpsc::channel();s.priority_pending=Some((c.pgc,receive));drop(send);
        s.poll(&ctx);
        assert!(s.pending.is_none());assert!(s.priority_pending.is_none());
    }
    #[test]
    fn selected_request_has_a_bounded_slot_and_bypasses_a_held_preview_batch() {
        let (c,_,_) = fixture();
        let ctx=egui::Context::default();
        let mut s=State::default();s.last_probe=Instant::now();
        let (_hold,receive)=mpsc::channel();s.pending=Some(receive);
        s.detail_pgc=Some(c.pgc);
        s.load_requested(vec![c.clone()],false);
        assert_eq!(s.priority_pending.as_ref().map(|(id,_)|*id),Some(c.pgc));
        assert!(s.pending.is_some());
        // A second selection cannot allocate another simultaneous priority job.
        s.detail_pgc=Some(c.pgc+1);
        let mut next=c.clone();next.pgc+=1;
        s.load_requested(vec![next],false);
        assert_eq!(s.priority_pending.as_ref().map(|(id,_)|*id),Some(c.pgc));
        let deadline=Instant::now()+Duration::from_secs(5);
        while s.priority_pending.is_some() {
            s.poll(&ctx);assert!(Instant::now()<deadline);
            std::thread::sleep(Duration::from_millis(1));
        }
        assert!(s.pending.is_some(),"The held preview batch is independent");
        assert!(s.retry.contains_key(&c.pgc),"No backing store was supplied in this fixture");
    }
    #[test]
    fn a_late_preview_cannot_demote_selected_detail_or_hold_its_readiness() {
        let(c,r,rgba)=fixture();let ctx=egui::Context::default();
        let mut s=state(&ctx,&c,&r,sample(&c,&r,&rgba,[64;2],DETAIL_POINTS));
        s.detail_pgc=Some(c.pgc);
        let preview=sample(&c,&r,&rgba,[64;2],PREVIEW_POINTS);
        let loaded=Loaded {candidate:c.clone(),receipt:r.clone(),rgba,size:[64;2],
            source:lod::Source::from_model(&preview,&r),model:preview,model_limit:PREVIEW_POINTS};
        let(send,receive)=mpsc::channel();s.pending=Some(receive);
        assert!(s.ready_for(c.pgc));assert!(!s.ready());
        send.send(vec![(c.clone(),Ok(loaded))]).ok().unwrap();
        s.poll(&ctx);
        assert_eq!(s.cached[&c.pgc].model_limit,DETAIL_POINTS);
        assert_eq!(s.cached[&c.pgc].model.len(),DETAIL_POINTS);
        assert!(s.ready_for(c.pgc));
        // A genuinely changed receipt must still refresh source attribution.
        let mut refreshed=r.clone();refreshed.credit="Refreshed source attribution".into();
        let preview=sample(&c,&refreshed,&[255;64*64*4],[64;2],PREVIEW_POINTS);
        let loaded=Loaded {candidate:c.clone(),receipt:refreshed.clone(),rgba:vec![255;64*64*4],size:[64;2],
            source:lod::Source::from_model(&preview,&refreshed),model:preview,model_limit:PREVIEW_POINTS};
        let(send,receive)=mpsc::channel();s.pending=Some(receive);
        send.send(vec![(c.clone(),Ok(loaded))]).ok().unwrap();s.poll(&ctx);
        assert_eq!(s.cached[&c.pgc].receipt,refreshed);
    }
    #[test]
    fn selected_inspector_keeps_unmasked_source_rgb_and_does_not_reload_each_frame() {
        let (c, r, mut rgba) = fixture();
        rgba[3] = 0; // sky suppressed in map, still present in comparison photo
        let ctx = egui::Context::default();
        let mut s = State::default(); s.last_probe = Instant::now();
        s.detail_pgc = Some(c.pgc);
        let model = sample(&c, &r, &rgba, [64; 2], DETAIL_POINTS);
        let source = lod::Source::from_model(&model, &r);
        let loaded = Loaded { candidate: c.clone(), receipt: r, rgba, size: [64; 2],
            model, source, model_limit: DETAIL_POINTS };
        let (send, receive) = mpsc::channel(); s.priority_pending = Some((c.pgc, receive));
        send.send(vec![(c.clone(), Ok(loaded))]).ok().unwrap();
        let output = ctx.run(Default::default(), |ctx| s.poll(ctx));
        let id = s.cached[&c.pgc].thumbnail.as_ref().unwrap().id();
        let image = &output.textures_delta.set.iter().find(|(key, _)| *key == id).unwrap().1.image;
        let egui::ImageData::Color(image) = image;
        assert_eq!(image.pixels[0], Color32::from_rgb(195, 141, 83));
        assert!(image.pixels.iter().all(|p| p.a() == 255));
        let camera = inspection_camera(&c, &serde_json::json!({}));
        draw(&ctx, &mut s, std::slice::from_ref(&c), &camera, Some(c.pgc), 0.065);
        assert_eq!(s.cached[&c.pgc].thumbnail.as_ref().unwrap().id(), id);
        s.request_inspection(&c, &ctx);
        assert!(s.priority_pending.is_none(), "Ready source photo should not reload");
        let sky = starmaps_app::extragalactic_camera::Pose {
            camera: camera.clone(), target: c.centre(true).unwrap(),
            scale: angular_radius(&c) * 2., perspective: 0.,
        };
        let _ = ctx.run(Default::default(), |ctx| {
            let painter = ctx.layer_painter(egui::LayerId::background());
            s.draw(&painter, Rect::from_min_size(Pos2::ZERO, Vec2::new(1200., 800.)),
                true, &camera, std::slice::from_ref(&c), &Default::default(),
                &|v| sky.project(v, [1200., 800.]), Some(c.pgc));
        });
        assert_eq!(s.detail_pgc, Some(c.pgc), "Sky inspection must retain its photo selection");
        s.request_inspection(&c, &ctx);
        assert!(s.priority_pending.is_none());
    }
    #[test]
    fn registered_light_stays_on_observed_plane_through_orbit() {
        let (c, r, rgba) = fixture();
        let before = c.centre(false);
        let points = sample(&c, &r, &rgba, [64; 2], DETAIL_POINTS);
        assert_eq!(points.len(), DETAIL_POINTS);
        assert_eq!(points, sample(&c, &r, &rgba, [64; 2], DETAIL_POINTS));
        assert_eq!(std::mem::size_of::<Point>(), 16);
        assert!(
            points
                .iter()
                .all(|p| p.rgb == [195, 141, 83] && p.offset.iter().all(|v| v.is_finite()))
        );
        let normal = c.centre(true).unwrap();
        let depths = points
            .iter()
            .map(|p| (0..3).map(|k| normal[k] * p.offset[k] as f64).sum::<f64>())
            .collect::<Vec<_>>();
        assert!(depths.iter().all(|d| d.abs() < 1e-6));
        let ctx = egui::Context::default();
        let mut s = state(&ctx, &c, &r, points);
        let mut camera = inspection_camera(&c, &r.native_row);
        for _ in 0..4 {
            assert!(
                draw(
                    &ctx,
                    &mut s,
                    std::slice::from_ref(&c),
                    &camera,
                    Some(c.pgc),
                    0.065
                ) > 1000
            );
            assert_eq!(s.checks[0]["representation"], "photo_light_plane");
            assert_eq!(s.checks[0]["photo_surfaces_in_scene"], 1);
            assert_eq!(s.pick(Pos2::new(600., 400.)), Some(c.pgc));
            camera.turn(std::f64::consts::FRAC_PI_2, 0.);
        }
        assert_eq!(c.centre(false), before);
        let sky_only = Candidate {
            distance: None,
            ..c.clone()
        };
        assert_eq!(draw(&ctx, &mut s, &[sky_only], &camera, None, 0.065), 0);
    }
    #[test]
    fn population_budget_and_detail_cache_are_bounded() {
        let (c, r, rgba) = fixture();
        let ctx = egui::Context::default();
        let mut s = state(&ctx, &c, &r, sample(&c, &r, &rgba, [64; 2], DETAIL_POINTS));
        s.all_images = true;
        let mut candidates = vec![c.clone()];
        let model = sample(&c, &r, &rgba, [64; 2], PREVIEW_POINTS);
        for i in 1..300 {
            let mut next = c.clone();
            next.pgc += i;
            next.native_pgc = Some(next.pgc);
            s.known_pgcs.as_mut().unwrap().insert(next.pgc);
            let mut receipt = r.clone();
            receipt.pgc = next.pgc;
            s.cached.insert(
                next.pgc,
                Cached {
                    source: lod::Source::from_model(&model, &receipt),
                    receipt,
                    texture: s.cached[&c.pgc].texture.clone(),
                    thumbnail: None,
                    used: 0,
                    model: model.clone(),
                    model_limit: PREVIEW_POINTS,
                },
            );
            candidates.push(next);
        }
        settle(
            &ctx,
            &mut s,
            &candidates,
            &inspection_camera(&c, &r.native_row),
            Some(c.pgc),
            0.065,
        );
        assert!(s.drawn_points <= FRAME_POINTS);
        assert!(s.drawn_points > 200_000);
        assert_eq!(s.checks[0]["model_points"], DETAIL_POINTS);
        draw(
            &ctx,
            &mut s,
            &candidates,
            &inspection_camera(&c, &r.native_row),
            None,
            0.065,
        );
        assert!(s.cached.values().all(|a| a.model.len() <= PREVIEW_POINTS));
        assert!(
            s.cached
                .values()
                .all(|a| a.model.capacity() <= PREVIEW_POINTS)
        );
    }
    #[test]
    fn tiny_volumes_refine_on_zoom_keep_picking_and_reuse_camera_independent_cache() {
        let (c, r, rgba) = fixture();
        let ctx = egui::Context::default();
        let mut s = state(&ctx, &c, &r, sample(&c, &r, &rgba, [64; 2], DETAIL_POINTS));
        s.all_images = true;
        let mini = sample(&c, &r, &rgba, [64; 2], MINI_POINTS);
        let mut candidates = vec![c.clone()];
        for i in 1..300 {
            let mut next = c.clone();
            next.pgc += i;
            next.native_pgc = Some(next.pgc);
            s.known_pgcs.as_mut().unwrap().insert(next.pgc);
            let mut receipt = r.clone();
            receipt.pgc = next.pgc;
            s.cached.insert(
                next.pgc,
                Cached {
                    source: lod::Source::from_model(&mini, &receipt),
                    receipt,
                    texture: s.cached[&c.pgc].texture.clone(),
                    thumbnail: None,
                    used: 0,
                    model: mini.clone(),
                    model_limit: DETAIL_POINTS,
                },
            );
            candidates.push(next);
        }
        let mut camera = inspection_camera(&c, &r.native_row);
        settle(&ctx, &mut s, &candidates, &camera, Some(c.pgc), 200.);
        assert_eq!(s.drawn_images, 300);
        assert_eq!(s.drawn_proxies, 299);
        assert_eq!(s.drawn_points, DETAIL_POINTS);
        assert!(s.pick(Pos2::new(600., 400.)).is_some());
        let token = s.lod.token;
        let builds = s.lod.builds;
        camera.turn(0.13, -0.05);
        draw(&ctx, &mut s, &candidates, &camera, Some(c.pgc), 200.);
        assert_eq!(s.lod.token, token);
        assert_eq!(s.lod.builds, builds);
        assert_eq!(s.drawn_proxies, 299);
        draw(&ctx, &mut s, &candidates, &camera, Some(c.pgc), 0.065);
        assert_eq!(s.drawn_proxies, 0);
        assert!(s.drawn_points > DETAIL_POINTS);
        assert!(s.drawn_points <= FRAME_POINTS);
        assert_eq!(
            s.lod.token, token,
            "Zoom changes LOD without rebuilding or uploading geometry"
        );
        assert!(
            s.checks
                .iter()
                .all(|v| v["representation"] == "photo_light_plane")
        );
        // A newly filtered order must not index the previous geometry with
        // current row numbers while the asynchronous replacement is pending.
        let filtered = candidates
            .iter()
            .rev()
            .take(260)
            .cloned()
            .collect::<Vec<_>>();
        let previous = s.lod.token;
        draw(&ctx, &mut s, &filtered, &camera, None, 200.);
        assert_eq!(s.lod.token, previous);
        assert_eq!(s.drawn_images, 300);
        assert_eq!(s.checks[0]["pgc"], c.pgc);
        settle(&ctx, &mut s, &filtered, &camera, None, 200.);
        assert_eq!(s.drawn_images, 260);
        assert_eq!(s.checks[0]["pgc"], filtered[0].pgc);
        settle(&ctx, &mut s, &candidates, &camera, Some(c.pgc), 200.);
        let represented = HashSet::from([c.pgc]);
        s.lod.sync(
            &ctx,
            &candidates,
            &represented,
            &s.known_pgcs,
            &s.cached,
            &s.overview,
            s.cache_revision,
        );
        let deadline = Instant::now() + Duration::from_secs(5);
        while s.lod.pending() {
            s.lod.sync(
                &ctx,
                &candidates,
                &represented,
                &s.known_pgcs,
                &s.cached,
                &s.overview,
                s.cache_revision,
            );
            assert!(Instant::now() < deadline);
            std::thread::sleep(Duration::from_millis(1));
        }
        assert!(!s.lod.by_pgc.contains_key(&c.pgc));
        assert_eq!(s.lod.records.len(), 299);
        draw(&ctx, &mut s, &filtered, &camera, None, 200.);
        assert!(s.lod.pending());
        let _ = ctx.run(Default::default(), |ctx| {
            let painter = ctx.layer_painter(egui::LayerId::background());
            s.draw(
                &painter,
                Rect::from_min_size(Pos2::ZERO, Vec2::new(1200., 800.)),
                true,
                &camera,
                &filtered,
                &Default::default(),
                &|v| camera.sky(v, [1200., 800.], 60.),
                None,
            );
        });
        assert!(
            !s.lod.pending(),
            "A sky view must not wait on abandoned 3D preparation"
        );
    }
    #[test]
    #[ignore = "Release-mode CPU projection/mesh benchmark; no disk or network"]
    fn benchmark_volume_projection() {
        let (c, r, rgba) = fixture();
        let ctx = egui::Context::default();
        let mut s = state(&ctx, &c, &r, sample(&c, &r, &rgba, [64; 2], DETAIL_POINTS));
        let camera = inspection_camera(&c, &r.native_row);
        let mut report = json!({});
        s.overview.pages.push(s.cached[&c.pgc].texture.clone());
        for (name, population, scale) in [
            ("selected", 1, 0.065),
            ("overview_8000", 8000, 200.),
            ("overview_200000", 200000, 200.),
        ] {
            s.all_images = true;
            let mut candidates = vec![c.clone()];
            let mini = sample(&c, &r, &rgba, [64; 2], MINI_POINTS);
            for i in 1..population {
                let mut next = c.clone();
                next.pgc += i as u64;
                next.native_pgc = Some(next.pgc);
                next.ra = (i as f64 * 2.39996323).to_degrees() % 360.;
                next.dec = ((i % 1000) as f64 / 999. * 160.) - 80.;
                s.known_pgcs.as_mut().unwrap().insert(next.pgc);
                let source = lod::Source::from_model(&mini, &r);
                s.overview.entries.insert(
                    next.pgc,
                    overview::Entry {
                        page: 0,
                        uv: Rect::from_min_max(Pos2::ZERO, Pos2::new(1., 1.)),
                        fov: r.fov_deg,
                        provider: r.provider.clone(),
                        pixels: 64,
                        credit: r.credit.clone(),
                        sha256: r.image_sha256.clone(),
                        model: source.points.clone(),
                        source,
                    },
                );
                candidates.push(next);
            }
            settle(&ctx, &mut s, &candidates, &camera, Some(c.pgc), scale);
            let mut timings = vec![];
            for _ in 0..12 {
                draw(&ctx, &mut s, &candidates, &camera, Some(c.pgc), scale);
                timings.push(s.render_ms);
            }
            timings.sort_by(f64::total_cmp);
            let points = s.drawn_points;
            let objects = s.drawn_images;
            let proxies = s.drawn_proxies;
            let cache_builds = s.lod.builds;
            let cache_build_ms = s.lod.build_ms;
            assert!(points <= FRAME_POINTS);
            let pose = starmaps_app::extragalactic_camera::Pose {
                camera: camera.clone(),
                target: c.centre(false).unwrap(),
                scale,
                perspective: 0.,
            };
            let mut plane_timings = vec![];
            for _ in 0..12 {
                let _ = ctx.run(Default::default(), |ctx| {
                    let painter = ctx.layer_painter(egui::LayerId::background());
                    let started = Instant::now();
                    // Historical renderer benchmark only. Product 3D views
                    // exclusively enter draw_volumes through State::draw.
                    s.draw_observed_planes(
                        &painter,
                        Rect::from_min_size(Pos2::ZERO, Vec2::new(1200., 800.)),
                        false,
                        &candidates,
                        &Default::default(),
                        &|p| pose.project(p, [1200., 800.]),
                        Some(c.pgc),
                    );
                    plane_timings.push(started.elapsed().as_secs_f64() * 1000.);
                });
            }
            plane_timings.sort_by(f64::total_cmp);
            report[name] = json!({"median_projection_mesh_ms":timings[timings.len()/2],"historical_plane_median_ms":plane_timings[plane_timings.len()/2],"drawn_points":points,"drawn_objects":objects,"drawn_low_poly_volumes":proxies,"low_poly_cache_builds":cache_builds,"low_poly_cache_build_ms":cache_build_ms,"low_poly_cached_bytes":s.lod.bytes.len(),"point_budget":FRAME_POINTS});
        }
        println!("{report}");
        let root = starmaps_app::repository().join("datasets/galaxy-images/volume-review");
        std::fs::create_dir_all(&root).unwrap();
        std::fs::write(
            root.join("performance-lod-async.json"),
            serde_json::to_vec_pretty(&report).unwrap(),
        )
        .unwrap();
    }
}

#[cfg(test)]
#[path = "galaxy_image_shape_tests.rs"]
mod shape_tests;
