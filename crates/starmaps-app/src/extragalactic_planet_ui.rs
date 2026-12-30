//! Physical orbits, textured bodies, satellites and dated spacecraft markers.
use super::{solar_render, stellar};
use eframe::egui::{self, Color32, Pos2, Rect, Vec2};
use starmaps_app::{
    extragalactic_nearby::NearbyStar, extragalactic_planets::AU_MPC, extragalactic_solar as solar,
};
use starmaps_core::Camera;
/// Keep nameplates near their physical anchors, with room for each click target.
fn place_label(point: Pos2, marker: f32, size: Vec2, viewport: Rect, occupied: &[Rect]) -> Option<Rect> {
    let area=viewport.shrink(8.);
    if size.x>area.width() || size.y>area.height(){return None;}
    let right=point.x>=area.center().x;
    for step in 0..49 {
        let dy=if step==0{0.}else{((step+1)/2)as f32*(size.y+5.)*if step%2==1{-1.}else{1.}};
        for side in [right,!right] {
            let x=if side{point.x+marker+10.}else{point.x-marker-10.-size.x};
            let pos=Pos2::new(x.clamp(area.left(),area.right()-size.x),(point.y-size.y/2.+dy).clamp(area.top(),area.bottom()-size.y));
            let candidate=Rect::from_min_size(pos,size);
            if occupied.iter().all(|r|!r.expand(3.).intersects(candidate)){return Some(candidate);}
        }
    }
    None
}
/// A rendered nameplate wins over nearby point markers; hidden text is not clickable.
pub fn pick(checks: &serde_json::Value, click: Pos2, index_key: &str) -> Option<usize> {
    let rows=checks.as_array()?;
    for row in rows {
        if let Some(b)=row["label_rect"].as_array(){
            let rect=Rect::from_min_size(Pos2::new(b[0].as_f64()?as f32,b[1].as_f64()?as f32),Vec2::new(b[2].as_f64()?as f32,b[3].as_f64()?as f32));
            if rect.contains(click){return row[index_key].as_u64().map(|n|n as usize);}
        }
    }
    rows.iter().filter_map(|row|{let xy=row["logical_xy"].as_array()?;let distance=click.distance(Pos2::new(xy[0].as_f64()?as f32,xy[1].as_f64()?as f32));(distance<12.).then_some((distance,row[index_key].as_u64()?as usize))}).min_by(|a,b|a.0.total_cmp(&b.0)).map(|(_,i)|i)
}
pub fn paint(
    painter: &egui::Painter,
    rect: Rect,
    star: &NearbyStar,
    days: f64,
    selected: Option<usize>,
    selected_moon: Option<usize>,
    camera: &Camera,
    scale: f64,
    project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
) -> serde_json::Value {
    let origin = star.position_mpc();
    let inspection_target = selected.zip(selected_moon).and_then(|(i,j)|star.planetary_system[i].moon_position_mpc(star,i,j,days));
    // Match a close-up camera's near plane: an off-screen parent behind the
    // observer must not paint across a moon when its model is freely rotated.
    let behind_camera = |world:[f64;3],radius:f64| inspection_target.is_some_and(|target| {
        let relative=std::array::from_fn(|i|world[i]-target[i]);
        camera.rotate(relative)[2]+radius < -3.*scale
    });
    let mut checks = Vec::new();
    let mut moons = Vec::new();
    let mut probes = Vec::new();
    let mut belts_drawn = 0;
    if star.source_id == "Sun" && selected.is_none() && scale > 0.5 * AU_MPC {
        for (world, rgb) in solar_render::belt_points() {
            if let Some(xy) = project(*world) {
                let p = rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
                if rect.contains(p) {
                    painter.circle_filled(
                        p,
                        0.65,
                        Color32::from_rgba_unmultiplied(rgb[0], rgb[1], rgb[2], 120),
                    );
                    belts_drawn += 1;
                }
            }
        }
    }
    let mut bodies = vec![(camera.rotate(origin)[2], None, None, origin)];
    let opacity = (scale / star.system_radius_mpc().unwrap_or(scale) * 5.).clamp(0., 1.) as f32;
    let path =
        |planet: &starmaps_app::extragalactic_planets::Planet, centre: [f64; 3], alpha: f32| {
            let points = (0..=192)
                .filter_map(|j| {
                    let offset = planet.orbit_point_at_au(
                        star,
                        j as f64 * std::f64::consts::TAU / 192.,
                        days,
                    )?;
                    let xy = project(std::array::from_fn(|i| centre[i] + offset[i] * AU_MPC))?;
                    Some(rect.min + Vec2::new(xy[0] as f32, xy[1] as f32))
                })
                .collect::<Vec<_>>();
            if points.len() > 1 {
                painter.add(egui::Shape::line(
                    points,
                    egui::Stroke::new(
                        0.75,
                        Color32::from_rgba_unmultiplied(105, 144, 167, (120. * alpha) as u8),
                    ),
                ));
            }
        };
    for (i, p) in star.planetary_system.iter().enumerate() {
        if let Some(world) = p.position_mpc(star, i, days) {
            if opacity > 0.03 {
                path(p, origin, opacity);
            }
            bodies.push((camera.rotate(world)[2], Some(i), None, world));
            if selected == Some(i) {
                for (j, m) in p.moons.iter().enumerate() {
                    if let Some(at) = p.moon_position_mpc(star, i, j, days) {
                        if scale
                            > m.semi_major_au
                                .as_ref()
                                .map(|q| q.value * AU_MPC * 0.005)
                                .unwrap_or(0.)
                        {
                            path(m, world, 0.7);
                        }
                        bodies.push((camera.rotate(at)[2], Some(i), Some(j), at));
                    }
                }
            }
        }
    }
    bodies.sort_by(|a, b| b.0.total_cmp(&a.0));
    let mut host_surface = serde_json::Value::Null;
    for (_, index, moon, world) in bodies {
        if let Some(i) = index {
            let p = if let Some(j) = moon {
                &star.planetary_system[i].moons[j]
            } else {
                &star.planetary_system[i]
            };
            let radius=p.surface_model.as_ref().map(|m|m.max_radius_km*1000./3.0856775814913673e22)
                .unwrap_or_else(||p.shape_axes_km.map(|a|a.into_iter().reduce(f64::max).unwrap()*1000./3.0856775814913673e22).unwrap_or(p.radius_mpc().unwrap_or(0.)))
                *if p.name=="Saturn"{2.5}else{1.};
            let clipped=behind_camera(world,radius);
            let surface = if clipped {serde_json::json!({"visible":false,"clipped_behind_inspection_camera":true})}else{
                stellar::paint_planet(painter, rect, p, world, origin, camera, project, days)};
            let xy = project(world).filter(|_|!clipped).map(|p| [p[0] + rect.left() as f64, p[1] + rect.top() as f64]);
            let check = serde_json::json!({"index":i,"moon_index":moon,"name":p.name,"world_position_mpc":world,"offset_au":p.offset_au(star,moon.unwrap_or(i),days),"logical_xy":xy,"surface":surface});
            if moon.is_some() {
                moons.push(check);
            } else {
                checks.push(check);
            }
        } else {
            if let Some(xy) = project(origin) {
                let pos = rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
                if rect.contains(pos) {
                    painter.circle_filled(
                        pos,
                        1.8,
                        Color32::from_rgb(star.rgb[0], star.rgb[1], star.rgb[2]),
                    );
                }
            }
            host_surface = if behind_camera(origin,star.radius_mpc().unwrap_or(0.)) {serde_json::json!({"visible":false,"clipped_behind_inspection_camera":true})}else{stellar::paint(painter, rect, star, camera, project)};
        }
    }
    // Reserve the markers too: a nameplate must not hide another moon's point.
    let mut occupied_labels: Vec<Rect> = checks.iter().chain(moons.iter()).filter_map(|c|{
        let xy=c["logical_xy"].as_array()?;
        let point=Pos2::new(xy[0].as_f64()?as f32,xy[1].as_f64()?as f32);
        rect.contains(point).then_some(Rect::from_center_size(point,Vec2::splat(16.)))
    }).collect();
    let host_xy = project(origin).map(|p| rect.min + Vec2::new(p[0] as f32, p[1] as f32));
    for (group, is_moon) in [(&mut checks, false), (&mut moons, true)] {
        // A stable catalogue order prevents label order from swapping with draw depth.
        group.sort_by_key(|c|c[if is_moon{"moon_index"}else{"index"}].as_u64().unwrap_or(0));
        for check in group {
            check["label_visible"]=false.into();
            let Some(xy)=check["logical_xy"].as_array()else{continue;};
            let pos=Pos2::new(xy[0].as_f64().unwrap()as f32,xy[1].as_f64().unwrap()as f32);
            if !rect.contains(pos){continue;}
            let index=check["index"].as_u64().unwrap()as usize;
            let radius=check["surface"]["bounding_radius_logical_pixels"].as_f64().or_else(||check["surface"]["radius_logical_pixels"].as_f64()).unwrap_or(0.)as f32;
            let chosen=if is_moon{selected_moon==check["moon_index"].as_u64().map(|v|v as usize)}else{selected==Some(index)&&selected_moon.is_none()};
            let marker=if chosen{radius.max(1.)+6.}else{5.};
            painter.circle_stroke(pos,marker,egui::Stroke::new(1.,Color32::from_rgb(151,187,207)));
            if radius<1.5{painter.circle_filled(pos,1.5,Color32::from_rgb(177,191,202));}
            let name=check["name"].as_str().unwrap().to_owned();
            let separated=star.source_id!="Sun"||is_moon||host_xy.is_none_or(|sun|sun.distance(pos)>28.);
            if !chosen&&!separated{continue;}
            let font=egui::FontId::proportional(12.);
            let galley=painter.layout_no_wrap(name,font,Color32::from_rgb(210,227,237));
            let size=Vec2::new((galley.size().x+18.).max(52.),24.);
            if let Some(bounds)=place_label(pos,marker,size,rect,&occupied_labels){
                let connector=Pos2::new(pos.x.clamp(bounds.left(),bounds.right()),pos.y.clamp(bounds.top(),bounds.bottom()));
                painter.line_segment([pos,connector],egui::Stroke::new(0.7,Color32::from_rgb(92,126,148)));
                let hover=painter.ctx().input(|i|i.pointer.hover_pos()).is_some_and(|p|bounds.contains(p));
                if hover{painter.ctx().set_cursor_icon(egui::CursorIcon::PointingHand);}
                painter.rect_filled(bounds,4.,if hover{Color32::from_rgb(34,58,74)}else{Color32::from_rgb(12,24,34)});
                painter.rect_stroke(bounds,4.,egui::Stroke::new(0.7,if chosen||hover{Color32::LIGHT_YELLOW}else{Color32::from_rgb(69,99,119)}),egui::StrokeKind::Inside);
                painter.galley(bounds.center()-galley.size()/2.,galley,Color32::from_rgb(210,227,237));
                occupied_labels.push(bounds);
                check["label_visible"]=true.into();
                check["label_rect"]=serde_json::json!([bounds.left(),bounds.top(),bounds.width(),bounds.height()]);
            }
        }
    }
    if star.source_id == "Sun" {
        for (index, craft) in solar::data().spacecraft.iter().enumerate() {
            if let Some(world) = craft.position_mpc(days) {
                let xy =
                    project(world).map(|p| [p[0] + rect.left() as f64, p[1] + rect.top() as f64]);
                if let Some(xy) = xy {
                    let pos = Pos2::new(xy[0] as f32, xy[1] as f32);
                    if rect.contains(pos) {
                        painter.rect_stroke(
                            Rect::from_center_size(pos, Vec2::splat(7.)),
                            0.,
                            egui::Stroke::new(1., Color32::GOLD),
                            egui::StrokeKind::Middle,
                        );
                        let distance_au = world.iter().map(|v| v * v).sum::<f64>().sqrt() / AU_MPC;
                        let bounds = Rect::from_min_size(
                            pos + Vec2::new(8., 8.),
                            Vec2::new(craft.name.len() as f32 * 5.5, 15.),
                        );
                        if (distance_au > 40. || scale < 1. * AU_MPC)
                            && occupied_labels
                                .iter()
                                .all(|r| !r.expand(3.).intersects(bounds))
                        {
                            occupied_labels.push(bounds);
                            painter.text(
                                pos + Vec2::new(8., 8.),
                                egui::Align2::LEFT_TOP,
                                &craft.name,
                                egui::FontId::proportional(10.),
                                Color32::GOLD,
                            );
                        }
                    }
                }
                probes.push(serde_json::json!({"index":index,"name":craft.name,"world_position_mpc":world,"logical_xy":xy,"symbolic_marker":true}));
            }
        }
    }
    serde_json::json!({"planets":checks,"moons":moons,"spacecraft":probes,"belt_points_drawn":belts_drawn,"host_surface":host_surface,"simulation_days":days,"phase_and_node":if star.source_id=="Sun"{"Dated JPL Horizons geometric ICRF states; bounded cubic Hermite interpolation"}else{"Illustrative; not an observed ephemeris"},"physical_orbit_scale":true,"markers":"Minimum 5-pixel locators; body radii and distances are not enlarged"})
}

#[cfg(test)]
mod label_tests {
    use super::*;
    #[test]
    fn clustered_moons_have_separate_nameplates_inside_the_canvas() {
        let viewport=Rect::from_min_size(Pos2::new(230.,170.),Vec2::new(800.,620.));
        for point in [viewport.center(),viewport.left_top()+Vec2::splat(10.),viewport.right_bottom()-Vec2::splat(10.)]{
            let mut occupied=vec![Rect::from_center_size(point,Vec2::splat(16.))];
            for i in 0..9 {
                let label=place_label(point,5.,Vec2::new(65.+i as f32,24.),viewport,&occupied).expect("Each of eight moons plus parent is labelled");
                assert!(viewport.contains_rect(label));
                assert!(occupied.iter().all(|r|!r.expand(3.).intersects(label)));
                occupied.push(label);
            }
        }
    }
    #[test]
    fn displaced_labels_pick_the_named_moon_instead_of_a_neighbour() {
        let rows=serde_json::json!([
            {"moon_index":0,"logical_xy":[300.,300.],"label_rect":[350.,290.,70.,24.]},
            {"moon_index":1,"logical_xy":[385.,302.],"label_rect":[350.,330.,70.,24.]}
        ]);
        assert_eq!(pick(&rows,Pos2::new(385.,302.),"moon_index"),Some(0));
        assert_eq!(pick(&rows,Pos2::new(385.,340.),"moon_index"),Some(1));
        assert_eq!(pick(&rows,Pos2::new(302.,302.),"moon_index"),Some(0));
        assert_eq!(pick(&rows,Pos2::new(600.,600.),"moon_index"),None);
    }
}
