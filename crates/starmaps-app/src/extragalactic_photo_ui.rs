//! Smooth atlas approach/return for bounded survey-coloured 3D volumes.
//! Observations remain flat only in the sky and information panel.
use super::*;
use crate::galaxy_images_ui::Candidate;
use starmaps_app::sky_layers::Object;

pub(super) struct Focus {
    pub object: Object,
    pub candidate: Candidate,
    previous_selected: Option<usize>,
    previous_view: View,
    previous_sky_camera: Camera,
    previous_fov: f64,
}
impl State {
    pub(super) fn activate_photo(&mut self, object: Object) {
        let Some(mut candidate) = Candidate::from_object(&object) else {
            return;
        };
        if !self.layers.photos.available(candidate.pgc) {
            return;
        }
        // Use the unmodified native Mpc value, rather than a pc round trip.
        candidate.distance = if object.catalogue_id == "sga-2020" {
            object.distance_pc.and_then(|_|object.measurements["_linked_distance"]["native_measurements"]["D"].as_str()?.parse::<f64>().ok())
        } else { object
            .distance_pc
            .and_then(|_| object.measurements["D"].as_str()?.parse::<f64>().ok())
        }.filter(|d| d.is_finite() && *d > 0.);
        candidate.units = "Mpc";
        let previous_selected = self
            .photo_focus
            .as_ref()
            .map_or(self.selected, |f| f.previous_selected);
        let previous_view = self
            .photo_focus
            .as_ref()
            .map_or(self.view, |f| f.previous_view);
        let previous_sky_camera = self.photo_focus.as_ref().map_or_else(
            || self.sky_camera.clone(),
            |f| f.previous_sky_camera.clone(),
        );
        let previous_fov = self
            .photo_focus
            .as_ref()
            .map_or(self.fov, |f| f.previous_fov);
        if !self.inspection {
            self.bookmark = Some(self.pose());
        }
        self.clear_body();
        self.star_selected = None;
        self.star_parent = None;
        self.nearby_active = false;
        self.nearby_parent = None;
        self.milky_way_selected = false;
        self.selected = None;
        self.layers.selected = None;
        self.layers.focus_requested = None;
        self.photo_focus = Some(Focus {
            object,
            candidate,
            previous_selected,
            previous_view,
            previous_sky_camera,
            previous_fov,
        });
        self.inspection = true;
        self.layers.photos.enabled = true;
        self.fit_photo();
    }
    pub(super) fn fit_photo(&mut self) {
        self.fit_photo_angle(false);
    }
    fn fit_photo_angle(&mut self, observed: bool) {
        let Some(f) = &self.photo_focus else {
            return;
        };
        let field = f.candidate.image_fov_deg();
        if let Some(target) = f.candidate.centre(false) {
            let distance = f.candidate.distance.unwrap();
            let end = Pose {
                camera: if observed {Camera::north_up(f.candidate.ra, f.candidate.dec)} else {crate::galaxy_images_ui::inspection_camera(&f.candidate, &f.object.measurements)},
                target,
                scale: (distance * (field.to_radians() / 2.).tan() * 1.7).max(1e-10),
                perspective: 0.,
            };
            self.view = View::Map;
            self.entry_scale = end.scale;
            self.start_flight(end, false);
        } else {
            // A supplied direction is enough for the sky, never for a 3D radius.
            self.flight = None;
            self.view = View::Sky;
            self.sky_camera = Camera::north_up(f.candidate.ra, f.candidate.dec);
            self.fov = (field * 1.7).clamp(0.01, 100.);
            self.entry_scale = self.fov;
        }
    }
    pub(super) fn finish_photo_return(&mut self) {
        if let Some(f) = self.photo_focus.take() {
            self.selected = f.previous_selected;
            self.view = f.previous_view;
            self.sky_camera = f.previous_sky_camera;
            self.fov = f.previous_fov;
        }
        self.inspection = false;
        self.bookmark = None;
        self.layers.selected = None;
    }
    pub(super) fn photo_audit(&self) -> serde_json::Value {
        self.photo_focus.as_ref().map_or(serde_json::Value::Null,|f|{
            let modelled=f.candidate.distance.is_some();
            serde_json::json!({"pgc":f.candidate.pgc,"catalogue_id":f.object.catalogue_id,"native_source_id":f.object.source_id,"name":f.object.name,"native_ra_deg":f.candidate.ra,"native_dec_deg":f.candidate.dec,"native_distance_mpc":f.candidate.distance,"distance_source":f.object.distance_method,"centre_mpc":f.candidate.centre(false),"sky_only":f.candidate.distance.is_none(),"depth":if modelled&&starmaps_app::extragalactic_structure::disc(f.candidate.native_pgc.unwrap_or(f.candidate.pgc)).is_some(){"inferred constrained disc"}else{"unknown"},"representation":"image_guided_geometry","generated_depth":modelled&&starmaps_app::extragalactic_structure::disc(f.candidate.native_pgc.unwrap_or(f.candidate.pgc)).is_some(),"shape_constraint":"registered_image_projection","depth_model":if modelled&&starmaps_app::extragalactic_structure::disc(f.candidate.native_pgc.unwrap_or(f.candidate.pgc)).is_some(){"literature-constrained orientation; bounded illustrative thickness"}else{"unresolved; projected image light only"},"default_view":"north_up_east_left_observed","native_measurements":f.object.measurements})})
    }
    pub(super) fn show_photo(&mut self, ctx: &egui::Context) {
        let Some(f) = &self.photo_focus else {
            return;
        };
        let object = f.object.clone();
        let candidate = f.candidate.clone();
        let modelled=candidate.distance.is_some();
        self.layers.clear_frame();
        let mut back = false;
        let mut fit = false;
        let mut browser = false;
        let mut observed = false;
        egui::SidePanel::right("observed-galaxy-inspector").default_width(290.).resizable(true).show(ctx,|ui|{
            egui::ScrollArea::vertical().show(ui,|ui|{
                ui.heading(&object.name);
                self.layers.photos.request_inspection(&candidate, ctx);
                self.layers.photos.inspect(ui, candidate.pgc);
                ui.separator();
                ui.label(format!("{} · native ID {}",object.catalogue_id,object.source_id));
                ui.colored_label(Color32::LIGHT_BLUE,"Geometry and uncertainty are explained beside the source photo above.");
                ui.small(if modelled{"The registered photograph fixes projected light and colours. Documented constrained models are labelled inferred; other photo-only objects have unresolved depth. Catalogue position and distance stay fixed."}else{"An observation supplies projected light. Its catalogue direction and any explicitly linked distance stay fixed. No three-dimensional shape or unseen detail is inferred."});
                ui.label(format!("RA {:.9}° · Dec {:.9}°",object.ra_deg,object.dec_deg));
                ui.label(candidate.distance.map_or("Distance unknown · sky only".into(),|d|format!("Catalogue distance: {d:.7} Mpc")));
                if object.catalogue_id == "sga-2020" {
                    ui.small("SGA supplies the direction and observed image. Any distance shown is a separately labelled HECATE measurement linked by exact PGC; it is not an SGA distance.");
                    if object.measurements["_linked_distance"].is_object() {
                        ui.collapsing("Linked distance and native uncertainties",|ui|{ui.code(serde_json::to_string_pretty(&object.measurements["_linked_distance"]).unwrap_or_default());});
                    }
                }
                if let Some(err)=object.measurements["E_D"].as_str().filter(|s|!s.is_empty()){ui.label(format!("Native distance error: {err} Mpc"));}
                for (lo,hi,label) in [("D_LO68","D_HI68","Native 68% interval"),("D_LO95","D_HI95","Native 95% interval")] {
                    if let(Some(lower),Some(upper))=(object.measurements[lo].as_str().filter(|s|!s.is_empty()),object.measurements[hi].as_str().filter(|s|!s.is_empty())){ui.label(format!("{label}: {lower}–{upper} Mpc"));}
                }
                ui.small(&object.distance_method);
                back=ui.button("Back to atlas · Esc").clicked();
                fit=ui.button(if candidate.distance.is_some(){"Reset view · R"}else{"Fit sky image · R"}).clicked();
                if candidate.distance.is_some(){observed=ui.button("Match photograph").clicked();}
                browser=ui.button("Browse all downloaded photographs").clicked();

                ui.collapsing("Unchanged native catalogue measurements",|ui|{ui.code(serde_json::to_string_pretty(&object.measurements).unwrap_or_default());});
            });
        });
        egui::TopBottomPanel::bottom("observed-galaxy-status").show(ctx,|ui|{
            ui.label("Drag to orbit · right/Shift-drag to pan · wheel zoom · scroll out to return to the same atlas view");
        });
        egui::CentralPanel::default()
            .frame(egui::Frame::NONE.fill(Color32::from_rgb(6, 10, 16)))
            .show(ctx, |ui| {
                ui.heading(format!("{} · {}", object.name, if modelled{"Image light in 3D map"}else{"verified observed image"}));
                ui.colored_label(
                    Color32::LIGHT_BLUE,
                    if candidate.distance.is_some() {
                        if object.catalogue_id=="sga-2020" {"Native SGA position · linked HECATE distance · see geometry evidence"} else {"Native catalogue position and distance · see geometry evidence"}
                    } else {
                        "Native sky direction only · distance and depth unknown"
                    },
                );
                let (response, painter) =
                    ui.allocate_painter(ui.available_size(), Sense::click_and_drag());
                let rect = response.rect;
                let size = [rect.width() as f64, rect.height() as f64];
                self.plot_rect = [rect.min.x, rect.min.y, rect.width(), rect.height()];
                let sky = candidate.distance.is_none();
                if self.flight.is_none() {
                    if response.dragged() {
                        let delta = ctx.input(|i| i.pointer.delta());
                        let pan = response.dragged_by(egui::PointerButton::Secondary)
                            || response.dragged_by(egui::PointerButton::Middle)
                            || ctx.input(|i| i.modifiers.shift);
                        if pan && !sky {
                            let per = self.scale / (size[0].min(size[1]) * 0.44);
                            for k in 0..3 {
                                self.target[k] -= per
                                    * (self.camera.rows[0][k] * delta.x as f64
                                        + self.camera.rows[1][k] * delta.y as f64);
                            }
                        } else {
                            let camera = if sky {
                                &mut self.sky_camera
                            } else {
                                &mut self.camera
                            };
                            camera.turn(delta.x as f64 * 0.004, -delta.y as f64 * 0.004);
                        }
                    }
                    if response.hovered() {
                        let wheel = ctx.input(|i| i.raw_scroll_delta.y) as f64;
                        if sky {
                            self.fov = (self.fov * (-wheel * 0.002).exp()).clamp(0.0001, 100.);
                            if wheel < 0. && self.fov > self.entry_scale * 1.6 {
                                back = true;
                            }
                        } else {
                            self.scale = (self.scale * (-wheel * 0.002).exp())
                                .clamp(self.entry_scale * 0.002, self.entry_scale * 10.);
                            if wheel < 0. && self.scale > self.entry_scale * 1.6 {
                                back = true;
                            }
                        }
                    }
                }
                let camera = if sky {
                    self.sky_camera.clone()
                } else {
                    self.camera.clone()
                };
                let target = self.target;
                let scale = self.scale;
                let perspective = self.perspective;
                let fov = self.fov;
                let pose = Pose {
                    camera: camera.clone(),
                    target,
                    scale,
                    perspective,
                };
                self.layers.photos.draw(
                    &painter,
                    rect,
                    sky,
                    &camera,
                    std::slice::from_ref(&candidate),
                    &Default::default(),
                    &|v| {
                        if sky {
                            camera.sky(v, size, fov)
                        } else {
                            pose.project(v, size)
                        }
                    },
                    Some(candidate.pgc),
                );
            });
        if fit {
            self.fit_photo();
        }
        if observed {self.fit_photo_angle(true);}
        if back {
            self.restore_overview(true);
        }
        if browser {
            self.catalogue.open_images();
        }
        ctx.request_repaint_after(Duration::from_millis(if self.flight.is_some() {
            16
        } else {
            100
        }));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn state() -> State {
        State::new(
            PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../datasets/galaxy_atlas"),
            true,
            "map",
        )
    }
    #[test]
    fn real_photo_approach_and_reversed_return_preserve_native_measurements_and_overview() {
        let native = starmaps_app::sky_layers::shared().unwrap();
        let object = native
            .objects
            .iter()
            .find(|o| o.catalogue_id == "hecate-v1.1" && o.source_id == "2429")
            .unwrap()
            .clone();
        let measurements = object.measurements.clone();
        let mut s = state();
        let ctx = egui::Context::default();
        // The image inventory is published by a worker; a single poll only
        // schedules it and is not evidence that the image is unavailable.
        let deadline = Instant::now() + Duration::from_secs(10);
        while !s.layers.photos.available(2429) {
            s.layers.photos.poll(&ctx);
            assert!(Instant::now() < deadline, "Verified image inventory did not arrive");
            std::thread::sleep(Duration::from_millis(1));
        }
        s.target = [1.25, -2.5, 0.75];
        s.scale = 38.125;
        s.camera.turn(0.37, -0.23);
        let overview = s.pose();
        s.activate_photo(object.clone());
        let focus = s.photo_focus.as_ref().unwrap();
        let distance = object.measurements["D"]
            .as_str()
            .unwrap()
            .parse::<f64>()
            .unwrap();
        assert_eq!(focus.candidate.distance, Some(distance));
        assert_eq!(focus.object.measurements, measurements);
        let centre = object.direction().map(|v| v * distance);
        assert_eq!(s.flight.as_ref().unwrap().to.target, centre);
        assert_eq!(s.flight.as_ref().unwrap().to.camera.rows, Camera::north_up(object.ra_deg,object.dec_deg).rows);
        assert_eq!(s.flight.as_ref().unwrap().anchor, centre);
        s.flight.as_mut().unwrap().started =
            Instant::now() - Duration::from_secs_f64(FLIGHT_SECONDS * 0.4);
        s.advance_flight();
        assert_eq!(
            s.photo_focus.as_ref().unwrap().candidate.centre(false),
            Some(centre)
        );
        s.restore_overview(true);
        assert!(s.flight.as_ref().unwrap().returning);
        let duration = s.flight.as_ref().unwrap().duration_seconds;
        s.flight.as_mut().unwrap().started =
            Instant::now() - Duration::from_secs_f64(duration + 1.);
        s.advance_flight();
        assert!(s.photo_focus.is_none() && !s.inspection && s.bookmark.is_none());
        assert_eq!(s.target, overview.target);
        assert_eq!(s.scale, overview.scale);
        for i in 0..3 {
            for k in 0..3 {
                assert!((s.camera.rows[i][k] - overview.camera.rows[i][k]).abs() < 1e-12);
            }
        }
        assert_eq!(object.measurements, measurements);
    }
    #[test]
    fn real_unknown_distance_record_stays_direction_only_during_photo_framing() {
        let native = starmaps_app::sky_layers::shared().unwrap();
        let object = native
            .objects
            .iter()
            .find(|o| o.catalogue_id == "hecate-v1.1" && o.distance_pc.is_none())
            .unwrap()
            .clone();
        let mut s = state();
        let previous = s.pose();
        let candidate = Candidate::from_object(&object).unwrap();
        // Exercise framing of an actual sky-only record, without fabricating
        // an observation receipt or granting it a measured distance.
        s.photo_focus = Some(Focus {
            object: object.clone(),
            candidate,
            previous_selected: None,
            previous_view: View::Map,
            previous_sky_camera: s.sky_camera.clone(),
            previous_fov: s.fov,
        });
        s.bookmark = Some(previous.clone());
        s.inspection = true;
        s.fit_photo();
        assert!(s.view == View::Sky && s.flight.is_none());
        assert_eq!(s.target, previous.target);
        assert!(
            s.photo_focus
                .as_ref()
                .unwrap()
                .candidate
                .centre(false)
                .is_none()
        );
        assert!(s.photo_audit()["native_distance_mpc"].is_null());
        assert_eq!(s.photo_audit()["depth"], "unknown");
        assert!(s.photo_audit()["centre_mpc"].is_null());
        s.restore_overview(false);
        assert!(s.photo_focus.is_none() && s.view == View::Map);
        assert_eq!(s.target, previous.target);
        assert_eq!(s.scale, previous.scale);
        assert!(object.distance_pc.is_none());
    }
}
