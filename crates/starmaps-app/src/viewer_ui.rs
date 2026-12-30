//! Shared navigation and mode-specific controls for the native viewer.
use super::{App, download_ui};
use eframe::egui::{self, Color32, RichText};
use starmaps_app::{SOURCES, galaxy_view};
use starmaps_core::Camera;

const ACCENT: Color32 = Color32::from_rgb(99, 202, 205);
const MUTED: Color32 = Color32::from_rgb(158, 173, 190);

pub fn configure(ctx: &egui::Context) {
    ctx.set_theme(egui::Theme::Dark);
    let mut style = (*ctx.style()).clone();
    style.visuals = egui::Visuals::dark();
    style.visuals.panel_fill = Color32::from_rgb(18, 25, 35);
    style.visuals.window_fill = Color32::from_rgb(22, 30, 42);
    style.visuals.extreme_bg_color = Color32::from_rgb(11, 17, 26);
    style.visuals.faint_bg_color = Color32::from_rgb(26, 36, 49);
    style.visuals.selection.bg_fill = Color32::from_rgb(30, 85, 95);
    style.visuals.selection.stroke = egui::Stroke::new(1., Color32::WHITE);
    style.visuals.widgets.inactive.bg_fill = Color32::from_rgb(33, 45, 59);
    style.visuals.widgets.hovered.bg_fill = Color32::from_rgb(43, 68, 84);
    style.visuals.widgets.active.bg_fill = Color32::from_rgb(38, 89, 103);
    style.visuals.hyperlink_color = ACCENT;
    style.spacing.item_spacing = egui::vec2(8., 7.);
    style.spacing.button_padding = egui::vec2(10., 6.);
    style.spacing.slider_width = 115.;
    ctx.set_style(style);
}

pub fn number(value: impl ToString) -> String {
    let raw = value.to_string();
    let mut result = String::new();
    for (i, c) in raw.chars().enumerate() {
        if i > 0 && (raw.len() - i).is_multiple_of(3) {
            result.push(',');
        }
        result.push(c);
    }
    result
}

fn section(ui: &mut egui::Ui, title: &str) {
    ui.add_space(5.);
    ui.label(RichText::new(title).color(ACCENT).strong());
}

impl App {
    fn galaxy_selection_controls(&mut self,ui:&mut egui::Ui) {
        if self.options.galaxy_mode!="stars" {
            ui.small("This diagnostic maps the full retained parent, independently of star selection.");
            if ui.button("Return to individual stars").clicked(){self.options.galaxy_mode="stars".into();self.dirty=true;}
        }
        section(ui,"Gaia star layer");
        let c=&self.loaded[&self.active];
        let young=c.young.is_some();
        let mut mode=if young {"young"} else if c.archive.is_some(){if c.archive_population(){"population"}else{"centre-detail"}}else{"sample"};
        let previous=mode;
        egui::ComboBox::from_id_salt("galaxy-selection-mode")
            .selected_text(match mode {"young"=>"Nearby young tracers","population"=>"Observed Gaia counts","centre-detail"=>"GC-centred spatial sample",_=>"Legacy sky-cell diagnostic"})
            .show_ui(ui,|ui| {
                ui.add_enabled_ui(self.pending.is_none(),|ui| {
                    ui.selectable_value(&mut mode,"young","Nearby young tracers · ap_hot");
                    ui.selectable_value(&mut mode,"centre-detail","GC-centred spatial sample");
                    ui.selectable_value(&mut mode,"population","Observed Gaia counts");
                });
            });
        ui.small(if previous=="young" {"Nearby hot-star candidates for local arm studies. No fitted arms or population weights."}else if previous=="population" {"Preserves observed relative counts. Gaia's observed sample is concentrated near the Sun."}else{"Samples GC-centred spatial cells, with finer central detail. Point density is a display choice, not stellar density."});
        if mode!=previous {
            self.options.include_core=false;self.options.galaxy_mode="stars".into();self.options.density_overlay=false;
            self.options.distance_quality=Default::default();self.options.gc_volume=Default::default();
            if mode=="young" {self.options.galaxy_data="young".into();self.options.galaxy_focus_sun=true;self.options.radius=6000.;self.galaxy_pan=[0.;3];}
            else {self.options.archive_sampling=mode.into();self.options.archive_cache=super::archive_cache_for(mode);self.options.galaxy_data="archive".into();self.options.galaxy_focus_sun=false;self.options.radius=30000.;self.galaxy_pan=[0.;3];}
            self.request("galaxy-preview");
        }
        if young {
            let before=self.options.young_profile.clone();
            let label=starmaps_app::young::PROFILES.iter().find(|(id,_)|*id==before).unwrap().1;
            egui::ComboBox::from_id_salt("young-profile").selected_text(label).show_ui(ui,|ui| {
                for (id,label) in starmaps_app::young::PROFILES {ui.selectable_value(&mut self.options.young_profile,id.to_owned(),label);}
            });
            if before!=self.options.young_profile {self.dirty=true;self.selected=None;}
            ui.small("Native model distance ≤5 kpc; |z|<300 pc; explicit astrometry, photometry and fit-quality cuts.");
            ui.small("Hotter is a youth proxy. Model ages and formal intervals have systematic uncertainty.");
            ui.hyperlink_to("Published Gaia arm maps · Figures 12–13","https://arxiv.org/html/2206.06207v3");
            if ui.button("Fit nearby tracers · Sun focus").clicked(){self.options.radius=6000.;self.options.galaxy_focus_sun=true;self.galaxy_pan=[0.;3];}
            return;
        }
        let before=self.options.gc_volume;
        let mut bounded=self.options.gc_volume.radius_pc.is_some();
        if ui.checkbox(&mut bounded,"Limit 3D radius from GC").changed() {self.options.gc_volume.radius_pc=bounded.then_some(30000.);}
        if let Some(radius)=&mut self.options.gc_volume.radius_pc {
            let mut kpc=*radius/1000.;
            if ui.add(egui::DragValue::new(&mut kpc).range(0.1..=200.).speed(0.5).suffix(" kpc from GC")).changed(){*radius=kpc*1000.;}
        }
        let mut height=self.options.gc_volume.half_height_pc.is_some();
        if ui.checkbox(&mut height,"Limit height above Galactic plane").changed(){self.options.gc_volume.half_height_pc=height.then_some(1000.);}
        if let Some(value)=&mut self.options.gc_volume.half_height_pc {
            let mut kpc=*value/1000.;
            if ui.add(egui::DragValue::new(&mut kpc).range(0.01..=100.).speed(0.1).suffix(" kpc |z| maximum")).changed(){*value=kpc*1000.;}
        }
        ui.small("Selection uses model positions relative to GC, before the draw limit. Zoom only changes the camera. Height is unrestricted by default.");
        if before!=self.options.gc_volume {self.options.galaxy_mode="stars".into();self.dirty=true;self.selected=None;}
        if self.loaded[&self.active].archive.is_some() {
            ui.small(if self.options.distance_quality.active(){"Distance-quality cuts: active"}else{"Distance-quality cuts: off (includes uncertain model distances)"});
            self.distance_quality_controls(ui);
        }
        egui::CollapsingHeader::new(format!("GC sector occupancy · {} / 12",self.gc_coverage.occupied_sectors())).show(ui,|ui| {
            ui.small(format!("{} selected retained stars before draw limit",number(self.gc_coverage.selected_rows)));
            let maximum=self.gc_coverage.sectors.iter().copied().max().unwrap_or(1).max(1) as f32;
            for (i,n) in self.gc_coverage.sectors.iter().enumerate() {
                ui.add(egui::ProgressBar::new(*n as f32/maximum).text(format!("{}–{}°: {}",i*30,(i+1)*30,number(n))));
            }
            ui.small("Azimuth around GC, +x toward l=0°, +y toward l=90°. Occupied does not mean complete.");
            for (i,n) in self.gc_coverage.radial_rows.iter().enumerate() {
                let edges=starmaps_app::gc_selection::RADIAL_EDGES_KPC;
                if *n>0 {ui.small(format!("{:.0}–{} kpc from GC: {}",edges[i],if edges[i+1].is_infinite(){"∞".into()}else{format!("{:.0}",edges[i+1])},number(n)));}
            }
        });
        egui::CollapsingHeader::new("Advanced sampling diagnostics").show(ui,|ui| {
            if ui.add_enabled(self.pending.is_none(),egui::Button::new("Load legacy Sun sky-cell sample")).clicked() {
                self.options.galaxy_data="sample".into();self.options.include_core=false;self.options.galaxy_mode="stars".into();self.request("galaxy-preview");
            }
            if self.loaded[&self.active].archive.is_none() {
                for (id,label) in [("coverage","Equal sky/distance quotas"),("population","Recover observed random prefix")] {
                    if ui.selectable_value(&mut self.options.galaxy_distribution,id.into(),label).changed(){self.dirty=true;}
                }
            }
            ui.small("Legacy sky cells are centred on the Sun. They measure acquisition coverage, not Galactic structure. GC selection still applies to individual stars.");
        });
    }
    fn distance_quality_controls(&mut self, ui:&mut egui::Ui) {
        egui::CollapsingHeader::new("Optional distance-quality cuts").show(ui,|ui| {
            let before=self.options.distance_quality;
            let filter=&mut self.options.distance_quality;
            let mut interval=filter.max_relative_half_interval.is_some();
            if ui.checkbox(&mut interval,"Limit model interval width").changed() {filter.max_relative_half_interval=interval.then_some(0.2);}
            if let Some(value)=&mut filter.max_relative_half_interval {
                let mut percent=*value*100.;
                if ui.add(egui::DragValue::new(&mut percent).range(0.1..=1000.).suffix("% half-width / distance")).changed(){*value=percent/100.;}
            }
            let mut parallax=filter.min_parallax_snr.is_some();
            if ui.checkbox(&mut parallax,"Require parallax signal-to-noise").changed() {filter.min_parallax_snr=parallax.then_some(10.);}
            if let Some(value)=&mut filter.min_parallax_snr {ui.add(egui::DragValue::new(value).range(0.1..=10000.).prefix("SNR ≥ "));}
            if ui.small_button("Clear distance cuts").clicked(){*filter=Default::default();}
            ui.small("Half-width = (p84 − p16) / 2. Parallax SNR uses native parallax / formal error; no zero-point correction or distance substitution.");
            ui.small("These cuts change the observed subset. A parallax cut favours nearby stars; a narrow model interval does not certify accuracy.");
            ui.small("Cuts and the GC volume apply before the draw limit. Structure analysis follows these selections; original survey weights stay unchanged.");
            if before!=self.options.distance_quality {self.options.galaxy_mode="stars".into();self.dirty=true;self.selected=None;}
        });
    }
    pub fn controls(&mut self, ctx: &egui::Context) {
        if !self.show_controls {self.selection_details(ctx);return;}
        let galaxy = self.active == "galaxy-preview";
        egui::TopBottomPanel::top("navigation").show(ctx, |ui| {
            ui.horizontal_wrapped(|ui| {
                ui.label(RichText::new("STARMAPS").strong().color(ACCENT).size(19.));
                ui.separator();
                let current=if self.gaia_diagnostics.open{crate::app_navigation::View::GaiaDiagnostics}else if self.active=="galaxy-preview"{crate::app_navigation::View::MilkyWay}else if self.options.sky{crate::app_navigation::View::EarthSky}else{crate::app_navigation::View::Stars3d};
                if let Some(view)=crate::app_navigation::menu(ui,current){self.open_view(view);}
                ui.separator();
                for (id, label) in SOURCES.into_iter().chain([("galaxy-preview", "Gaia · galaxy")]) {
                    if ui.add_enabled(self.pending.is_none(), egui::Button::new(label).selected(self.active == id))
                        .on_hover_text(if id == "legacy" {"Original merged bright-star catalogue with BSC recovery · startup default"} else if id == "galaxy-preview" {"Live verified Galaxy sample · model distances"} else {"Compare native catalogue measurements"}).clicked() {
                        self.request(id);
                    }
                }
                if ui.button("Galaxies · F5").on_hover_text("Other galaxies · real images · independent Mpc view").clicked() {self.galaxies.active=true;ctx.send_viewport_cmd(egui::ViewportCommand::Title("Starmaps — Galaxies".into()));}
                ui.separator();
                if ui.selectable_label(!self.options.sky, "3D map").clicked() {
                    self.options.sky = false; self.dirty = true;
                }
                if ui.add_enabled(!galaxy, egui::Button::new("Earth sky").selected(self.options.sky))
                    .on_disabled_hover_text("Galaxy preview shows 3D model distances. Choose Bright star catalogue, Hipparcos or Gaia bright / nearby for Earth sky.")
                    .clicked() { self.options.sky = true; self.dirty = true; }
                if ui.button("Downloads & coverage").clicked() { self.download_panel.open = true; }
                if ui.button("Full canvas").on_hover_text("Tab restores controls; F11 toggles fullscreen").clicked() {self.show_controls=false;}
                if ui.button("Structure analysis").clicked() {self.structure_panel.open=true;if !galaxy {self.request("galaxy-preview");}}
                if ui.button("Full-catalogue maps").on_hover_text("Every eligible Gaia model position · no display thinning · face-on/edge-on count images").clicked(){self.catalogue_maps_panel.open=true;}
                if ui.button("Gaia distance diagnostics").on_hover_text("All acquired sources · compare native distances, parallax inference and prior assumptions").clicked(){self.gaia_diagnostics.open=true;}
            });
        });
        let galaxy = self.active == "galaxy-preview";
        egui::TopBottomPanel::bottom("viewer-status").show(ctx, |ui| {
            ui.horizontal_wrapped(|ui| {
                if galaxy && self.options.galaxy_mode!="stars" {
                    ui.label("Diagnostic · full retained parent");
                } else {
                ui.label(RichText::new(format!("{} drawn", number(self.scene.len()))).strong())
                    .on_hover_text("Records within the draw limit. Some may be outside the camera field.");
                ui.label(format!("/ {} selected", number(self.eligible)));
                if !galaxy || self.options.galaxy_mode == "stars" {
                    ui.small(format!("· {} on screen", number(self.visible_glyphs)));
                }
                }
                ui.separator();
                ui.small(if self.options.sky {"Drag to look · scroll to zoom · Tab controls · F11 fullscreen"} else {"Drag orbit · right/Shift-drag pan · scroll zoom · Tab controls"});
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    ui.small(format!("{:.1} ms/frame", self.frame_time * 1000.)).on_hover_text(&self.gpu);
                });
            });
        });
        egui::SidePanel::left("controls").default_width(282.).width_range(250. ..=400.).resizable(true).show(ctx, |ui| {
            egui::ScrollArea::vertical().id_salt("view-controls").show(ui, |ui| {
                ui.add_space(5.);
                ui.heading(if galaxy && self.loaded[&self.active].young.is_some() {"Nearby young tracers"}else if galaxy {"Galaxy preview"} else if self.options.sky {"Earth sky"} else {"External view"});
                ui.label(RichText::new(if galaxy && self.options.galaxy_focus_sun {"Inspect the solar neighbourhood"}else if galaxy {"Orbit the Galactic centre"} else if self.options.sky {"Look out from Earth’s surface"} else {"Explore stars around the Sun"}).color(MUTED));
                self.fiction.controls(ui);
                if self.options.sky && !galaxy {
                    ui.small("Selectable bright stars · native magnitude ≤6.5");
                    self.gaia_sky.controls(ui);
                }
                if let Some((name, _)) = &self.pending {
                    ui.horizontal(|ui| {ui.spinner(); ui.small(format!("Verifying {name}…"));});
                }
                if !self.error.is_empty() {
                    ui.colored_label(Color32::LIGHT_RED, &self.error);
                    ui.small("Previous verified view retained.");
                }
                ui.separator();
                if self.options.sky&&!self.options.inertial_sky{let target=self.sky_tracking_target();self.earth.controls(ui,target);ui.separator();}
                if let Some(f)=self.sky_layers.controls(ui){self.apply_sky_focus(f);}
                if let Some(pgc)=self.sky_layers.detail_pgc.take(){self.galaxies.inspect_on_load(Some(format!("PGC {pgc}")));self.galaxies.active=true;}
                ui.separator();
                if galaxy {
                    self.galaxy_selection_controls(ui);
                    if let Some(scale)=self.masers.controls(ui){self.options.radius=scale;self.options.galaxy_focus_sun=false;self.galaxy_pan=[0.;3];self.camera=Camera::galaxy_face_on();}
                    ui.separator();
                }
                section(ui, "Camera");
                if galaxy { self.galaxy_controls(ui); }
                else {
                    if self.options.sky&&!self.options.inertial_sky {if ui.button("Face south · H").clicked(){self.earth.stop_tracking();self.earth.azimuth=180.;self.earth.altitude=20.;self.fov=90.;}}
                    else if ui.button("Centre Orion  ·  H").clicked() { self.camera = Camera::north_up(84., -2.); }
                    if self.options.sky {
                        ui.add(egui::Slider::new(&mut self.fov, 20. ..=160.).text("Field of view °"));
                        ui.small("Earth surface observer · local horizon · drag to look");
                    } else {
                        let max_scale=if self.sky_layers.galaxies || self.sky_layers.planets || self.sky_layers.tracers {1e9}else{galaxy_view::MAX_VIEW_SCALE_PC};
                        if ui.add(egui::Slider::new(&mut self.options.radius, galaxy_view::MIN_VIEW_SCALE_PC..=max_scale).logarithmic(true).text("Visible radius pc")).changed() { self.dirty = true; }
                        ui.horizontal(|ui| {
                            for radius in [10., 100., 1500.] {
                                if ui.small_button(format!("{radius:.0} pc")).clicked() { self.options.radius = radius;self.regular_pan=[0.;3]; self.dirty = true; }
                            }
                        });
                        ui.small("Only stars with approved distances");
                        ui.small("Scroll changes the visible distance range. The guide sphere stays the same size on screen.");
                        ui.checkbox(&mut self.show_guides,"Sun-distance guides (ICRS planes)");
                        if ui.button("Centre on Sun").clicked() {self.regular_pan=[0.;3];}
                    }
                }
                if !galaxy || self.options.galaxy_mode == "stars" {
                    section(ui, "Appearance");
                    ui.add(egui::Slider::new(&mut self.brightness, -2. ..=6.).text("Point size"))
                        .on_hover_text("Illustrative star size. Catalogue magnitudes and colour measurements are unchanged.");
                    ui.small("Catalogue colours · native photometry");
                    if self.active == "gaia-dr4" && self.options.sky && self.loaded[&self.active].supplement.is_some() {
                        if ui.checkbox(&mut self.options.include_vbs, "Include very bright stars").changed() { self.dirty = true; self.selected = None; }
                        if self.options.include_vbs { ui.small("Supplement: labelled Hipparcos V fallback"); }
                    }
                    if galaxy { self.galaxy_display_controls(ui); }
                    if !self.options.sky {
                        egui::CollapsingHeader::new("Display limits").show(ui, |ui| {
                            if ui.add(egui::DragValue::new(&mut self.options.budget).range(1..=1_000_000).prefix("Maximum stars to draw: ")).changed() { self.dirty = true; }
                            if galaxy && self.loaded[&self.active].archive.is_none() && self.loaded[&self.active].young.is_none() && self.options.galaxy_distribution=="coverage" {
                                if ui.add(egui::DragValue::new(&mut self.options.sample_per_stratum).range(1..=4096).prefix("Per cell / range: ")).changed() { self.dirty = true; }
                                ui.small("Balanced native random prefixes; acquired records stay on disk.");
                            }
                        });
                    }
                }
                ui.separator();
                if galaxy {
                    egui::CollapsingHeader::new("Verified data & refresh").show(ui,|ui| {
                    let c = &self.loaded[&self.active];
                    if let Some(y)=&c.young {
                        ui.label(format!("{} candidate records loaded across all profiles",number(y.summary.rows)));
                        ui.small(format!("{} full ap_hot rows · {} enriched parent rows",number(y.summary.full_ap_hot_rows),number(y.summary.enriched_parent_rows)));
                        ui.small(format!("{} parent rows without usable model positions remain on disk",number(y.summary.parent_sky_only_rows)));
                        ui.small("All native selected columns and uncertainties retained. Pinned verified publication; refresh manually after rebuilding.");
                    } else if let Some(a)=&c.archive {
                        ui.label(RichText::new(format!("{} sampled stars loaded",number(a.point_rows))).strong());
                        ui.small(format!("{} native source rows processed in this mode",number(a.source_rows)));
                        ui.small(format!("{} matched stars with valid distance intervals",number(a.valid_3d_rows)));
                        ui.small(format!("{} / {} ready regions imported ({} in archive)",a.processed_regions,a.ready_regions,a.inventory_regions));
                        if c.archive_population() {ui.small(format!("Global native random prefix: {} / {} candidates",number(a.point_rows),number(a.valid_3d_rows)));}
                        else {ui.small(format!("Base grid scale: {:.0} pc · ≤{} points / voxel",a.voxel_size_pc,a.per_voxel));}
                        ui.colored_label(Color32::from_rgb(211,183,130),if a.incomplete_footprint {"Partial archive footprint · model distances"} else {"Archive imported · model-distance subset"});
                        ui.small("Each mode scans verified files independently; archive download totals are separate.");
                        egui::CollapsingHeader::new("Parent archive GC distances").show(ui,|ui|{
                            let edges=starmaps_catalog::archive::RADII;
                            for i in 0..a.galactocentric_band_parent_rows.len(){let n=a.galactocentric_band_parent_rows[i];
                                if n>0 {let end=if edges[i+1].is_infinite(){"∞".into()}else{format!("{:.0}",edges[i+1]/1000.)};
                                    ui.small(format!("{:.0}–{end} kpc: {} eligible / {} sampled",edges[i]/1000.,number(n),number(a.galactocentric_band_point_rows[i])));
                                }
                            }
                        });
                        if !c.archive_population(){ui.small(format!("Cell spacing: {:.1} pc inside 2 kpc; {:.0} pc beyond 64 kpc",a.voxel_size_pc/16.,a.voxel_size_pc*4.));}
                        ui.small("Native positions unchanged. Unobserved regions remain missing.");
                        ui.small("GSP-Phot model range: 1 pc–100 kpc from Sun; outer boundary is not the Galaxy's edge.");
                        ui.small("Type/host filters apply to the retained spatial preview; the parent catalogue stays queryable separately.");
                        if let Ok(bytes) = std::fs::read(self.options.archive_cache.join("last-error.json")) {
                            if let Ok(error) = serde_json::from_slice::<serde_json::Value>(&bytes) {
                                ui.colored_label(Color32::LIGHT_RED, "Rust importer paused; previous verified points retained");
                                ui.small(error["error"].as_str().unwrap_or("Inspect importer log"));
                            }
                        }
                    } else if let Some(p) = &c.galaxy {
                        ui.label(RichText::new(format!("{} model stars loaded", number(p.summary.rows))).strong());
                        ui.small(format!("{} / 192 sky cells · {} / 9 distance ranges", p.summary.sky_cells, p.summary.distance_shells));
                        ui.small(format!("{} / 1,728 pairs with samples", number(p.summary.completed_strata)));
                        ui.colored_label(Color32::from_rgb(211, 183, 130), "Partial survey · model distances");
                    }
                    let pinned=self.options.galaxy_cache.is_some() || c.young.is_some();
                    let mut refresh_enabled=self.auto_refresh && !pinned;
                    ui.add_enabled(!pinned, egui::Checkbox::new(&mut refresh_enabled, "Auto-refresh verified stars"));
                    if !pinned {self.auto_refresh=refresh_enabled;}
                    ui.small(if self.options.galaxy_cache.is_some() || c.young.is_some() {"Pinned snapshot; automatic refresh is disabled."} else {"Checks every 5 s · keeps camera and selection"});
                    ui.horizontal(|ui| {
                        if ui.add_enabled(self.pending.is_none(), egui::Button::new("Refresh now")).clicked() { self.request("galaxy-preview"); }
                        if let Some(t) = self.last_refresh { ui.small(format!("Loaded {}s ago", t.elapsed().as_secs())); }
                    });
                    });
                }
                if self.catalogue_panel.controls(ui) {self.dirty=true;}
                if let Some(y)=&self.loaded[&self.active].young {
                    egui::CollapsingHeader::new("Native ap_hot acquisition · complete").show(ui,|ui| {
                        ui.small(format!("{} native ap_hot rows verified; {} enriched parent rows",number(y.summary.full_ap_hot_rows),number(y.summary.enriched_parent_rows)));
                        ui.small("Profile counts describe this quality-selected layer. Galaxy archive and old sky-cell sampling are separate products.");
                    });
                } else {egui::CollapsingHeader::new("Downloads & acquisition coverage").show(ui,|ui| {
                    self.catalogue_panel.downloads(ui);
                    download_ui::compact(ui, self.download.as_ref(), &self.progress_error);
                    download_ui::bulk_overview(ui, self.download.as_ref());
                    if galaxy && self.loaded[&self.active].archive.is_none() { download_ui::overview(ui, self.download.as_ref(), &self.progress_error, false); }
                });}
                ui.separator();
                self.catalogue_details(ui);
                egui::CollapsingHeader::new("Controls & shortcuts").show(ui, |ui| {
                    ui.small("F1 Bright star catalogue · F2 Hipparcos · F3 Gaia · F4 Galaxy");
                    ui.small(if galaxy {"H face-on · drag to orbit · scroll to zoom"} else {"N switch view · H Orion · arrows to turn"});
                    if !galaxy { ui.small("External: 0–9 radius presets · 4 = 100 pc"); }
                    ui.small("Click a star for measurements · Esc to close");
                });
            });
        });
        self.selection_details(ctx);
    }

    fn galaxy_controls(&mut self, ui: &mut egui::Ui) {
        ui.horizontal(|ui| {
            if ui.button("Face-on  ·  H").clicked() {
                self.camera = Camera::galaxy_face_on();
            }
            if ui.button("Edge-on").clicked() {
                self.camera = Camera::galaxy_edge_on();
            }
        });
        ui.add(
            egui::Slider::new(
                &mut self.options.radius,
                galaxy_view::MIN_VIEW_SCALE_PC..=galaxy_view::MAX_VIEW_SCALE_PC,
            )
            .logarithmic(true)
            .text("View scale pc"),
        );
        if ui.button("Reset to Galactic centre").clicked() {
            self.galaxy_pan=[0.;3];
            self.options.galaxy_focus_sun = false;
            self.options.radius = 30000.;
            self.camera = Camera::galaxy_face_on();
            self.dirty = true;
        }
        if self.loaded[&self.active].galaxy_layers.is_some() {
            if ui.button("Inspect nearby core · Sun focus").clicked() {
                self.options.galaxy_focus_sun = true;
                self.options.radius = 100.;
            }
            ui.checkbox(&mut self.highlight_core, "Highlight nearby core");
        }
        ui.small(if self.options.galaxy_focus_sun {
            "Orbit centre: Sun"
        } else {
            "Orbit centre: Galactic core · 8.2 kpc from Sun"
        });
        if self.options.galaxy_mode != "stars" {
            egui::CollapsingHeader::new("Map options").show(ui, |ui| {
                if self.options.galaxy_mode != "coverage" {
                    ui.checkbox(
                        &mut self.options.density_spread,
                        "Spread distance intervals",
                    );
                    ui.checkbox(&mut self.options.density_smooth, "Soft display");
                    ui.add(
                        egui::Slider::new(&mut self.options.density_exposure, 0.25..=4.)
                            .logarithmic(true)
                            .text("Exposure"),
                    );
                }
                ui.add(
                    egui::DragValue::new(&mut self.options.density_depth)
                        .range(1000. ..=100000.)
                        .speed(500.)
                        .prefix("Half-depth pc: "),
                );
                ui.small(
                    "Coverage is separate from star brightness. Unknown regions stay unknown.",
                );
            });
        }
    }

    fn galaxy_display_controls(&mut self, ui: &mut egui::Ui) {
        ui.checkbox(&mut self.show_intervals, "Distance uncertainty intervals");
        if self.loaded[&self.active].young.is_some(){self.options.density_overlay=false;ui.small("Individual measured sources; formal distance intervals on selection or by checkbox.");return;}
        let filtered=self.catalogue_panel.active() || self.options.gc_volume.active() || (self.loaded[&self.active].archive.is_some() && self.options.distance_quality.active());
        if filtered {self.options.density_overlay=false;}
        ui.add_enabled(!filtered,egui::Checkbox::new(&mut self.options.density_overlay, "Subtle density overlay")).on_disabled_hover_text("The overlay describes the full parent. Clear selection cuts to enable it; use Structure analysis for maps of the selected records.");
        if self.options.density_overlay {
            ui.add(
                egui::Slider::new(
                    &mut self.options.density_opacity,
                    0.02..=starmaps_app::galaxy_overlay::MAX_OPACITY,
                )
                .custom_formatter(|v, _| format!("{:.0}%", v * 100.))
                .text("Strength"),
            );
            egui::CollapsingHeader::new("Overlay options").show(ui, |ui| {
                ui.checkbox(
                    &mut self.options.overlay_spread,
                    "Spread distance intervals",
                );
                ui.small("Relative N/k context beneath individual stars; coverage stays separate.");
            });
        }
    }

    fn catalogue_details(&self, ui: &mut egui::Ui) {
        let c = &self.loaded[&self.active];
        egui::CollapsingHeader::new("Catalogue & measurements").show(ui, |ui| {
            ui.small(format!("{} · astrometry {}", self.active, c.epoch));
            ui.label(format!("{} source records", number(c.source_rows)));
            if let Some(y) = &c.young {
                ui.small(format!("{} selected-profile stars before draw limit",number(self.eligible)));
                ui.small(format!("{} native/derived columns retained in the publication",y.summary.columns_preserved));
                ui.small(&y.summary.catalogue);
                ui.small("Verified processing and measurements; youth and spiral-arm membership remain candidate interpretations.");
            } else if let Some(p) = &c.galaxy {
                ui.small(format!("{} usable · {} held", number(p.summary.renderable), number(p.summary.held_invalid_interval)));
                ui.small("GSP-Phot model medians and 16th/84th percentiles. Native weights and uncertainties retained.");
                ui.small("Sampled survey stars; dust and model selection remain. This is not a complete Galaxy census.");
                if let Some(l) = &c.galaxy_layers { ui.small(format!("{} nearby core / {} duplicate IDs drawn once", number(l.core.records.len()), number(l.overlaps))); }
            } else {
                ui.label(format!("{} approved 3D positions", number(c.external_eligible)));
                ui.small("Sky: ≤6.5 native magnitude, no star budget. Sky-only records stay out of External.");
            }
            ui.small(format!("Native photometry: {}", c.band));
            if let Some(s) = &c.supplement {
                ui.small(format!("Very bright product: {} rows / {} targets", s.native_rows, s.distinct_targets));
                ui.small(format!("{} sky-only additions · {} main matches · {} alias suppressed", s.added_sky_only, s.existing_main_rows_kept, s.alias_rows_suppressed));
                ui.small("Main Gaia G; supplementary Hipparcos Johnson V fallback. No supplement in External.");
            }
            ui.small("Illustrative colours and glyph sizes; measurements are unchanged.");
        });
    }

    fn selection_details(&mut self, ctx: &egui::Context) {
        if self.selected.is_none() {
            return;
        }
        let c = &self.loaded[&self.active];
        let mut open = true;
        egui::Window::new("Star measurements").id(egui::Id::new("star-inspector"))
            .open(&mut open).default_width(330.).vscroll(true)
            .max_height((ctx.content_rect().height()-140.).max(200.))
            .default_pos(egui::pos2((ctx.content_rect().right()-355.).max(300.),65.))
            .show(ctx, |ui| {
        if let Some(index) = self.selected {
            let s = &c.stars[index];
            ui.separator();
            ui.strong(if s.name.is_empty() {
                format!("{} {}", self.active, s.id)
            } else {
                s.name.clone()
            });
            ui.label(format!("ID: {}", s.id));
            if let Some(y)=&c.young {
                let m=&y.measurements[index];
                ui.colored_label(Color32::LIGHT_BLUE,"YOUNG-TRACER CANDIDATE · Gaia DR4 ap_hot");
                ui.label(format!("ESP-HS Teff {:.0} K; native uncertainty {:.0} K",m.temperature_k,m.temperature_uncertainty_k));
                ui.small(format!("Native spectral class {} · hot flag {}",m.native_type,m.hot_flag));
                let native=|value:Option<f64>|value.map(|v|format!("{v:.4}")).unwrap_or_else(||"unknown".into());
                ui.small(format!("log g {:.3}; native uncertainty {}",m.gravity,native(m.gravity_uncertainty)));
                ui.small(format!("ESP-HS AG {}; native uncertainty {} mag",native(m.extinction_g_mag),native(m.extinction_g_uncertainty_mag)));
                if let (Some(age),Some(lo),Some(hi))=(m.age_gyr,m.age_lower_gyr,m.age_upper_gyr) {
                    ui.small(format!("Native model age {:.1} Myr; 16–84% {:.1}–{:.1} Myr",age*1000.,lo*1000.,hi*1000.));
                } else {ui.small("Native model age: unknown or incomplete interval");}
                ui.small(format!("Tentative parallax bias {} mas; corrected S/N {}",native(m.tentative_parallax_bias_mas),native(m.corrected_parallax_snr)));
                ui.small("Temperature is a youth proxy; formal errors omit systematics. No spiral-arm assignment.");
            }
            if let Some(p)=c.archive_points.get(index){
                ui.label(format!("Native Gaia ESP-ELS type: {}",p.native_type.as_deref().unwrap_or("not available")));
                ui.small(format!("Native type flag / process mode: {} / {}",p.type_flag.as_deref().unwrap_or("unknown"),p.type_mode.as_deref().unwrap_or("unknown")));
                ui.small(format!("Verified native region {} · distance from centre guide {:.3} kpc",p.region,starmaps_catalog::archive::radius(p.position())/1000.));
                ui.small(format!("Native RA / Dec errors: {:?} / {:?} mas",p.ra_error,p.dec_error));
                ui.small("Distance bars show model percentiles only; they do not combine all astrometric/calibration errors.");
            }
            if let Some(tag)=self.catalogue_panel.data.as_ref().and_then(|p|p.get(&self.active,&s.id)) {
                if c.archive.is_none(){
                ui.label(format!("Published type: {}",tag.native_type.as_deref().unwrap_or("UNKNOWN")));
                if let Some(source)=&tag.type_source {ui.small(source);}
                if let Some(flag)=&tag.quality_flag {ui.small(format!("Native type quality flag: {flag}"));}
                }
                ui.label(format!("{} confirmed planet links (exact archive IDs)",tag.linked_planet_count));
            } else {ui.small("Type/planet annotation unknown or not yet enriched.");}
            if c.galaxy.is_some() {
                if let Some(r) = c.core_record(index) {
                    ui.colored_label(Color32::LIGHT_BLUE, "REVIEWED NEARBY CORE");
                    ui.label(format!(
                        "Distance {:.6} ± {:.6} pc (formal 1σ)",
                        r.distance_pc, r.formal_sigma_pc
                    ));
                    ui.small(format!(
                        "Native parallax {:.6} ± {:.6} mas",
                        r.parallax_mas, r.parallax_error_mas
                    ));
                    ui.small(format!(
                        "Tentative bias {:.6} mas; corrected inverse-parallax distance",
                        r.tentative_bias_mas
                    ));
                    ui.small("Formal linearized error; calibration/bias/model uncertainty omitted. Native covariance inputs retained.");
                    if c.model_record(index).is_some() {
                        ui.small("Also in the model sample; its original measurements follow. Drawn once at the core position.");
                    }
                }
                if let Some(r) = c.model_record(index) {
                    ui.colored_label(Color32::LIGHT_YELLOW, "MODEL DISTANCE ESTIMATE");
                    ui.label(format!("Median {:.3} kpc", r.distance_pc / 1000.));
                    if let (Some(lo), Some(hi)) = (r.lower_pc, r.upper_pc) {
                        ui.label(format!("16–84%: {:.3}–{:.3} kpc", lo / 1000., hi / 1000.));
                    }
                    if c.young.is_none() {ui.small(format!(
                        "Retained-prefix weight N/k = {:.3}",
                        r.population_weight
                    ));
                    ui.small(format!(
                        "Retained-prefix probability {:.7}",
                        r.inclusion_probability
                    ));
                    ui.small(format!(
                        "Stratum {}: {} of {} sources",
                        r.stratum, r.sample_rows, r.population
                    ));} else {ui.small("Complete declared candidate profile before the draw budget; no population expansion weights.");}
                    ui.small(format!(
                        "GSP-Phot library: {}",
                        r.model_library.as_deref().unwrap_or("unavailable")
                    ));
                    ui.small(
                        r.parallax_mas
                            .zip(r.parallax_error_mas)
                            .map(|(p, e)| format!("Native parallax: {p:.4} ± {e:.4} mas"))
                            .unwrap_or("Native parallax/error unavailable".into()),
                    );
                    ui.small(format!(
                        "Astrometric warning: {}; MCMC spread: {}",
                        r.unreliable_astrometry
                            .map(|v| v.to_string())
                            .unwrap_or("unknown".into()),
                        r.mcmc_spread
                            .map(|v| format!("{v:.2}"))
                            .unwrap_or("unavailable".into())
                    ));
                    ui.small(
                        r.g_mag
                            .map(|g| format!("Native G = {g:.4}"))
                            .unwrap_or("Native G unavailable".into()),
                    );
                }
            } else {
                ui.label(format!("{} = {:.4}", s.magnitude_band, s.magnitude));
            }
            ui.label(&s.magnitude_source);
            ui.small(format!("Photometry scope: {}", s.photometry_scope));
            ui.small(&s.astrometry_source);
            if s.sky_supplement {
                ui.colored_label(
                    Color32::LIGHT_YELLOW,
                    "V fallback; supplementary sky position only. No approved 3D distance.",
                );
            }
            ui.label(
                s.distance_pc
                    .map(|d| format!("{d:.3} pc"))
                    .unwrap_or("Distance held / unknown (sky only)".into()),
            );
            ui.label(&s.colour_source);
            if ui.button("Close info").clicked() {
                self.selected = None;
            }
        }
            });
        if !open {
            self.selected = None;
        }
    }
}
