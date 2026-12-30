//! Compact controls: navigation first; data and display options are disclosed.
use super::*;
impl State {
    pub(super) fn controls(&mut self, ctx: &egui::Context) -> Action {
        let mut action = Action::None;
        let typing=ctx.wants_keyboard_input();
        if ctx.input(|i|(i.modifiers.command && i.key_pressed(egui::Key::F))
            || (!typing && i.key_pressed(egui::Key::Slash))) {
            self.search_open=true; self.search_focus=true;
        }
        egui::TopBottomPanel::top("galaxy-navigation-bar").show(ctx,|ui|{
            ui.horizontal_wrapped(|ui|{
                if ui.add_enabled(!self.history.is_empty(),egui::Button::new(self.back_label())).clicked(){self.back();}
                if ui.button("Milky Way & Clouds").clicked(){self.landmark(0);}
                if ui.button("Local Group / Andromeda").clicked(){self.compare_galaxies();}
                if ui.button("Nearby galaxies").clicked(){self.landmark(2);self.comparison.catalogue=true;}
                if ui.button("Find a galaxy…").clicked(){self.search_open=true;self.search_focus=true;}
                if self.selected.is_some() && ui.selectable_label(self.inspector_open,"Information").clicked(){self.inspector_open=!self.inspector_open;}
                ui.menu_button("Layers",|ui|{
                    ui.strong("Add information");
                    ui.checkbox(&mut self.labels,"Galaxy names");
                    ui.checkbox(&mut self.comparison.distances,"Distances from Milky Way centre");
                    ui.checkbox(&mut self.comparison.sizes,"Galaxy size guides");
                    ui.checkbox(&mut self.comparison.plane_guides,"Heights above / below the grid plane").on_hover_text("Overview stems project galaxy centres onto the Milky Way-centred reference plane. Solid above; dashed below. Prioritises the nearest 32 visible galaxies. Select any galaxy for its height in Information.");
                    ui.add_enabled(self.comparison.plane_guides,egui::Checkbox::new(&mut self.comparison.plane_labels,"Height distance labels"));
                    ui.checkbox(&mut self.grid,"Reference grid").on_hover_text("Physical spacing through the orbit centre; labels refine as you zoom. Your visibility choice stays the same through galaxy approaches and Back.");
                    if ui.checkbox(&mut self.comparison.catalogue,"Show the full galaxy catalogue").changed(){self.changed();}
                    ui.small("Galaxy centres and sizes stay at adopted catalogue values. Nearby galaxies receive detailed light models first.");
                    ui.separator();
                ui.menu_button("More places",|ui|{
                    ui.strong("Galaxies");
                    if ui.button("Milky Way neighbourhood · Home").clicked(){self.landmark(0);ui.close();}
                    for (pgc,label) in navigation::GALAXY_PLACES {
                        let named=self.place_galaxy(pgc);
                        let hint=named.as_ref().and_then(|n|n.variants.iter().find(|v|v.masks&(1<<(self.mask&7))!=0))
                            .map(|v|format!("{} from the Sun · adopted catalogue position. Back returns here.",navigation::distance_label(v.xyz.iter().map(|x|x*x).sum::<f64>().sqrt())))
                            .unwrap_or_else(||"No 3D position in the enabled sources. Enable a distance catalogue in Data.".into());
                        if ui.add_enabled(named.is_some(),egui::Button::new(label)).on_hover_text(hint).clicked(){self.focus_named(named.unwrap());ui.close();}
                    }
                    ui.separator();
                    ui.menu_button("Groups & clusters",|ui|{
                        if ui.button("Local Group · 3 Mpc across").clicked(){self.comparison.catalogue=true;self.landmark(1);ui.close();}
                        for r in map::REGIONS.into_iter().skip(1){if ui.button(r.label).clicked(){self.place_region(r);ui.close();}}
                        ui.small("Region centres are navigation guides, not membership selections.");
                    });
                    ui.menu_button("Zoom levels",|ui|{
                        for(i,(label,width))in navigation::LANDMARKS.iter().enumerate().skip(1){
                            let label=if *width>0.{format!("{label} · {} across",navigation::distance_label(*width))}else{label.to_string()};
                            if ui.button(label).clicked(){self.landmark(i);ui.close();}
                        }
                    });
                    ui.menu_button("Search all named galaxies",|ui|{
                        ui.add(egui::TextEdit::singleline(&mut self.query).hint_text("Galaxy name / PGC / alias").desired_width(260.));
                        let query=self.query.trim().to_ascii_lowercase();let named=self.named.clone();let mut chosen=None;
                        egui::ScrollArea::vertical().max_height(240.).show(ui,|ui|{
                            for n in named.iter().filter(|n|query.is_empty()||n.label.to_ascii_lowercase().contains(&query)||n.pgc.to_string()==query||n.aliases.iter().any(|a|a.to_ascii_lowercase().contains(&query))).take(60){
                                if ui.button(&n.label).clicked(){chosen=Some(n.clone());}
                            }
                        });
                        if let Some(n)=chosen{self.focus_named(n);ui.close();}
                    });
                });
                ui.toggle_value(&mut self.guide.enabled,"Guide").on_hover_text("Transparent explanations of galaxy groups, clusters, cosmic flows and the cosmic web. Region bubbles are illustrative orientation areas.");
                if ui.checkbox(&mut self.evidence_settings.scientific,"Accuracy & estimates").changed(){self.changed();}
                ui.separator();
                ui.menu_button("Advanced data",|ui|{
                    ui.strong(self.data_label());
                    ui.menu_button("Scientific motion overlay",|ui|self.motion_controls(ui));
                    if !self.error.is_empty() && ui.button("Retry loading data").clicked(){self.worker=None;self.inflight=false;self.changed();ui.close();}

                    if ui.button("All datasets · integrated").clicked(){self.set_sources(15);self.nearest=false;self.changed();ui.close();}
                    ui.separator();ui.label("Include measurements / images");
                    let mut next_mask=self.mask;
                    for(i,label)in map::SOURCE_LABELS.iter().enumerate(){ui.horizontal(|ui|{
                        let bit=1<<i;let mut on=next_mask&bit!=0;if ui.checkbox(&mut on,*label).changed(){if on{next_mask|=bit;}else{next_mask&=!bit;}}
                        if i<3&&ui.small_button("Only").clicked(){next_mask=bit;self.nearest=false;}
                    });}
                    self.set_sources(next_mask);
                    let old_quality=self.nearby_quality;
                    ui.checkbox(&mut self.nearby_quality,"Use reliable nearby placements").on_hover_text("Inside 2 Mpc require the existing nearest-distance eligibility policy. Uncertain near-zero redshift/photometric rows remain in the original dataset views; distant rows are unaffected.");
                    if old_quality!=self.nearby_quality{self.changed();}
                    ui.small("SGA adds images/shapes to linked positions; it has no independent radial distances.");
                    ui.separator();ui.label("Original dataset views");
                    for(source,label)in [("hecate","HECATE"),("ned","NED-LVS"),("glade","GLADE+"),("sga","SGA · sky / images")]{
                        if ui.button(label).clicked(){action=Action::Native(source);ui.close();}
                    }
                    if ui.button("Photograph browser").clicked(){action=Action::Photos;ui.close();}
                    if ui.button("Closest 1,000 eligible galaxies").clicked(){self.nearest_view();ui.close();}
                    ui.collapsing("Positions, quality and performance",|ui|{
                        ui.small("Colour encodes distance method, not redshift or intrinsic colour. Photo-model RGB stays unchanged.");
                        ui.small("Native catalogue-distance coordinates; not common comoving separations. Photographic depth remains unknown.");
                        ui.small("Explicit unique identities are linked; unresolved catalogue overlaps can remain. Dataset changes may change the adopted distance.");
                        if let Some(s)=&self.scene{ui.small(format!("{} linked entries · {} drawing instances · query {:.1} ms",s.total,s.bytes.len()/16,s.elapsed_ms));}
                        if let Some(m)=&self.manifest{ui.small(&m.coordinate_policy);ui.small(&m.nearest_policy);}
                    });
                    ui.collapsing("Internal 3D tracers", |ui| {
                        ui.small("Displayed when Accuracy & estimates is enabled; source selections are remembered.");
                        ui.checkbox(&mut self.evidence_settings.photo_tracers,"Photo-coloured tracer samples (diagnostic)").on_hover_text("Selected Cepheid population at its native distances. Its spread is not the size or luminous outline of the whole galaxy; source-photo models remain visible.");
                        for (bit,label) in [(1,"MW radio parallaxes"),(2,"MW Cepheid distances"),
                            (4,"LMC / SMC / Bridge Cepheid distances"),(8,"Cloud RR Lyrae distances (older population)")] {
                            let mut on=self.evidence_settings.mask&bit!=0;
                            if ui.checkbox(&mut on,label).changed(){if on{self.evidence_settings.mask|=bit;}else{self.evidence_settings.mask&=!bit;}}
                        }
                        ui.small("Geometric and calibrated distances are distinct. These populations are incomplete and do not determine every star or the entire galaxy shape.");
                        ui.small("RR Lyrae: blending/crowding may create false central structure. All plotted depths include distance uncertainty; no extra scatter is added.");
                        if let Some(data)=&self.structure_data{for (source,count) in &data.counts{ui.small(format!("{source}: {count} qualifying entries"));}}
                        if !self.structure_error.is_empty(){ui.colored_label(Color32::YELLOW,&self.structure_error);}
                    });
                });
                ui.menu_button("View & scientific options",|ui|{
                    ui.checkbox(&mut self.guide.regions,"Transparent region bubbles");
                    ui.checkbox(&mut self.evidence_settings.readable_images,"Keep galaxy images recognisable").on_hover_text("Show readable galaxy portraits: small images are enlarged by up to ×8 (at most 104 extra pixels), with true catalogue centres and separations. The allowance fades smoothly as you approach. Switch off for physical image sizes.");
                    ui.checkbox(&mut self.evidence_settings.illustration,"Estimated Milky Way light volume").on_hover_text("Optional schematic disc, bar and arms; separate from actual distance tracers.");
                    ui.checkbox(&mut self.evidence_settings.errors,"Tracer distance-error bars").on_hover_text("Up to 128 visible formal one-sigma/linear propagated errors during galaxy focus. Shared/systematic errors are not included.");

                    ui.hyperlink_to("Observable-universe scale reference",starmaps_app::extragalactic_structure::UNIVERSE_SOURCE);
                    ui.label("Display");
                    for d in [Display::Galaxies,Display::Structure,Display::Both]{ui.selectable_value(&mut self.display,d,d.label());}
                    ui.checkbox(&mut self.labels,"Object labels");ui.checkbox(&mut self.legend,"Scientific legend");ui.separator();
                    ui.checkbox(&mut self.grid,"Reference grid");
                    ui.horizontal(|ui|{ui.label("Grid plane");for p in [Plane::Galactic,Plane::Supergalactic]{ui.selectable_value(&mut self.grid_plane,p,p.label());}});
                    if ui.button("Face reference plane").clicked(){let rows=self.grid_plane.axes(&self.camera);self.animate(starmaps_app::extragalactic_camera::Pose{camera:Camera{rows},..self.pose()});}
                    ui.separator();
                    let previous=(self.depth,self.depth_auto,self.thickness,self.slice_offset,self.slice_plane);
                    ui.checkbox(&mut self.depth,"Depth / structure slice").on_hover_text("Optional data filter: hides galaxy centres outside a slab. The View plane rotates this filter with the camera. Off for normal galaxy navigation.");
                    if self.depth {
                        ui.checkbox(&mut self.depth_auto,"Depth follows zoom");
                        ui.horizontal(|ui|{ui.label("Slice plane");for p in [Plane::View,Plane::Galactic,Plane::Supergalactic]{ui.selectable_value(&mut self.slice_plane,p,p.label());}});
                        if !self.depth_auto{
                            ui.add(egui::Slider::new(&mut self.thickness,0.0001..=100_000.).logarithmic(true).custom_formatter(|v,_|navigation::distance_label(v)).text("Thickness"));
                        }
                        let span=self.view_width().max(self.thickness);
                        ui.add(egui::Slider::new(&mut self.slice_offset,-span..=span).custom_formatter(|v,_|navigation::distance_label(v)).text("Offset"));
                        if ui.small_button("Centre slice on focus").clicked(){self.slice_offset=0.;}
                        ui.small("This selects galaxy centres; it does not flatten positions or cut the interior of a galaxy model.");
                    }
                    if previous!=(self.depth,self.depth_auto,self.thickness,self.slice_offset,self.slice_plane){self.changed();}
                });
                });
            });
        });
        egui::TopBottomPanel::bottom("integrated-galaxy-status")
            .frame(egui::Frame::NONE.inner_margin(egui::Margin::symmetric(10,4)))
            .exact_height(28.).show(ctx,|ui|{
            ui.horizontal(|ui|{
                ui.set_min_height(20.);
                ui.small(format!("Across view: {}",comparison::light_distance(self.view_width())))
                    .on_hover_text("Physical width at the focus plane; galaxy positions and physical sizes are unchanged.");
                ui.separator();
                ui.small("Drag to orbit · scroll to zoom · click a galaxy");
                if self.depth {ui.colored_label(Color32::YELLOW,"Depth slice active · galaxies outside slab hidden");}
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center),|ui|{
                    ui.allocate_ui(Vec2::new(95.,20.),|ui|{ui.small(if self.flight.is_some(){"Travelling…"}else if self.inflight||self.dirty{"Refining…"}else if !self.photos.foreground_ready(){"Loading image…"}else{"Map ready"});});
                    if self.quiet_comparison() {ui.small("Four-galaxy comparison · native sizes");}
                    else if self.comparison.enabled {ui.small("Full galaxy catalogue · native sizes · nearby detail first");}
                    else if self.evidence_settings.universe {ui.small("Radius approx. 46.5 Gly");}
                    else if self.evidence_settings.scientific {ui.small(format!("{} tracers shown",self.tracers_drawn));}
                    else if self.scene.as_ref().is_some_and(|s|s.sampled_positions && s.represented>s.items.len() as u64){
                        let s=self.scene.as_ref().unwrap();
                        ui.small(format!("{} catalogue samples · {} represented",s.items.len(),s.represented)).on_hover_text("Population-balanced sample at original catalogue positions. No synthetic cell-centre galaxies. Survey coverage and selection gaps remain.");
                    }
                    else if self.natural_clouds_drawn>0{ui.small("Cloud colours: ESO/VMC Survey");}
                });
            });
            if !self.error.is_empty(){ui.colored_label(Color32::YELLOW,&self.error);}
        });
        action
    }
}
