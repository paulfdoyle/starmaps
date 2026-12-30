//! Local stereo driving site, with an independent return to the parent Starmaps view.
use eframe::egui::{self, Color32, Pos2, Rect, Vec2};
use starmaps_app::{
    mars_drive::{Drive, Mode, Terrain},
    mars_mobility::{ContactPose, ROCK_DRIVE_LENGTH, rock_pose},
};
use std::{sync::Arc, time::Instant};
pub struct State {
    pub active: bool,
    pub journeys_requested: bool,
    pub initial_distance_m: f64,
    pub initial_rock_m: Option<f64>,
    pub sun_shadows: bool,
    effects: starmaps_app::mars_effects::Effects,
    tracks: bool,
    dust: bool,
    rock_demo: bool,
    rock_view: bool,
    pub format: eframe::wgpu::TextureFormat,
    terrain: Option<Arc<Terrain>>,
    texture: Option<egui::TextureHandle>,
    reference: Option<egui::TextureHandle>,
    scene: Option<Arc<super::mars_gpu::Scene>>,
    model_triangles: usize,
    ground_triangles: usize,
    drive: Drive,
    last: Instant,
    distance: f64,
    pitch: f64,
    yaw: f64,
    error: String,
    audit: serde_json::Value,
    local: bool,
    time_rate: f64,
    show_contacts: bool,
    camera: u8,
    mouse_drive: f64,
    mouse_steer: f64,
}
impl Default for State {
    fn default() -> Self {
        Self {
            active: false,
            journeys_requested: false,
            initial_distance_m: 0.,
            initial_rock_m: None,
            sun_shadows: true,
            effects: Default::default(),
            tracks: true,
            dust: true,
            rock_demo: false,
            rock_view: false,
            format: eframe::wgpu::TextureFormat::Bgra8UnormSrgb,
            terrain: None,
            texture: None,
            reference: None,
            scene: None,
            model_triangles: 0,
            ground_triangles: 0,
            drive: Default::default(),
            last: Instant::now(),
            distance: 8.5,
            pitch: 0.3,
            yaw: 0.5,
            error: String::new(),
            audit: serde_json::Value::Null,
            local: true,
            time_rate: 10.,
            show_contacts: false,
            camera: 0,
            mouse_drive: 0.,
            mouse_steer: 0.,
        }
    }
}
fn mesh(bytes: &[u8], max_v: usize, max_f: usize) -> anyhow::Result<(Vec<u8>, Vec<u8>, usize)> {
    anyhow::ensure!(
        bytes.len() >= 16 && bytes.len() < 150_000_000 && bytes.get(..8) == Some(b"MARSMSH1"),
        "Invalid measured mesh header"
    );
    let nv = u32::from_le_bytes(bytes[8..12].try_into().unwrap()) as usize;
    let nf = u32::from_le_bytes(bytes[12..16].try_into().unwrap()) as usize;
    anyhow::ensure!(
        nv > 3 && nf > 1 && nv < max_v && nf < max_f && bytes.len() == 16 + nv * 48 + nf * 12,
        "Invalid measured mesh size"
    );
    anyhow::ensure!(
        bytes[16..16 + nv * 48]
            .chunks_exact(4)
            .all(|c| f32::from_le_bytes(c.try_into().unwrap()).is_finite())
            && bytes[16 + nv * 48..]
                .chunks_exact(4)
                .all(|c| (u32::from_le_bytes(c.try_into().unwrap()) as usize) < nv),
        "Invalid measured mesh coordinates/indices"
    );
    Ok((
        bytes[16..16 + nv * 48].to_vec(),
        bytes[16 + nv * 48..].to_vec(),
        nf,
    ))
}
impl State {
    fn rock_drive(&mut self, t: &Terrain, distance: f64, playing: bool) {
        let d = distance.clamp(0., ROCK_DRIVE_LENGTH);
        t.reset_soil();
        self.drive.reset(t);
        self.effects.clear();
        self.drive.mode = Mode::Free;
        self.drive.pose = rock_pose(t, d);
        self.drive.distance_m = d;
        self.drive.wheel_travel = [d; 6];
        self.drive.contact = ContactPose::solve(t, self.drive.pose, 0., self.drive.wheel_travel);
        self.rock_demo = playing;
        self.rock_view = true;
        self.time_rate = 5.;
        self.drive.speed_m_s = 0.042 * self.time_rate;
        self.camera = 0;
        self.distance = 5.5;
        self.pitch = 0.16;
        self.yaw = t
            .manifest
            .rock_drive_demo
            .as_ref()
            .map(|c| c.camera_yaw_rad)
            .unwrap_or(1.35);
    }
    fn load(&mut self, ctx: &egui::Context) {
        if self.terrain.is_some() || !self.error.is_empty() {
            return;
        }
        let result = (|| -> anyhow::Result<()> {
            if self.initial_distance_m > 0. {
                self.local = false;
            }
            let base = starmaps_app::repository().join("datasets/mars_demo");
            let data = if self.local {
                base.join("stereo")
            } else {
                base.clone()
            };
            let terrain = Terrain::load(&data)?;
            let bytes = std::fs::read(data.join(&terrain.manifest.texture.path))?;
            anyhow::ensure!(
                starmaps_app::extragalactic::hash(&bytes) == terrain.manifest.texture.sha256,
                "Terrain image checksum mismatch"
            );
            let map = image::load_from_memory(&bytes)?.to_rgba8();
            self.texture = Some(ctx.load_texture(
                "mars-site-map",
                egui::ColorImage::from_rgba_unmultiplied(
                    [map.width() as usize, map.height() as usize],
                    map.as_raw(),
                ),
                egui::TextureOptions::LINEAR,
            ));
            let spec: serde_json::Value =
                serde_json::from_slice(&std::fs::read(base.join("rover-rig.json"))?)?;
            let bytes = std::fs::read(base.join("rover-rig.mesh"))?;
            anyhow::ensure!(
                Some(starmaps_app::extragalactic::hash(&bytes).as_str()) == spec["sha256"].as_str(),
                "Rover checksum mismatch"
            );
            let (rv, ri, nf) = mesh(&bytes, 300000, 250000)?;
            self.model_triangles = nf;
            let atlas_bytes = std::fs::read(base.join("rover-albedo.png"))?;
            anyhow::ensure!(
                Some(starmaps_app::extragalactic::hash(&atlas_bytes).as_str())
                    == spec["albedo"]["sha256"].as_str(),
                "Rover texture checksum mismatch"
            );
            let atlas = image::load_from_memory(&atlas_bytes)?.to_rgba8();
            let (mut gv, gi, ng) = if let Some(asset) = terrain
                .manifest
                .render_mesh
                .as_ref()
                .or(terrain.manifest.mesh.as_ref())
            {
                anyhow::ensure!(
                    matches!(asset.path.as_str(), "terrain.mesh" | "terrain-render.mesh"),
                    "Invalid terrain mesh path"
                );
                let bytes = std::fs::read(data.join(&asset.path))?;
                anyhow::ensure!(
                    starmaps_app::extragalactic::hash(&bytes) == asset.sha256,
                    "Stereo mesh checksum mismatch"
                );
                mesh(&bytes, 2_000_000, 3_000_000)?
            } else {
                let (v, i) = ground_geometry(&terrain);
                let nf = i.len() / 12;
                (v, i, nf)
            };
            self.ground_triangles = ng;
            if terrain.manifest.mesh.is_some() {
                for vertex in gv.chunks_exact_mut(48) {
                    let z = f32::from_le_bytes(vertex[8..12].try_into().unwrap())
                        - terrain.zero_m as f32;
                    vertex[8..12].copy_from_slice(&z.to_le_bytes());
                }
            }
            let surface = if let Some(asset) = &terrain.manifest.surface {
                anyhow::ensure!(asset.path == "surface.jpg", "Invalid stereo skin path");
                let bytes = std::fs::read(data.join(&asset.path))?;
                anyhow::ensure!(
                    starmaps_app::extragalactic::hash(&bytes) == asset.sha256,
                    "Stereo image checksum mismatch"
                );
                image::load_from_memory(&bytes)?.to_rgba8()
            } else {
                map
            };
            let sky = if self.local {
                let asset = terrain
                    .manifest
                    .sky
                    .as_ref()
                    .ok_or_else(|| anyhow::anyhow!("Missing sky provenance"))?;
                anyhow::ensure!(asset.path == "sky.jpg", "Invalid sky path");
                let bytes = std::fs::read(data.join(&asset.path))?;
                anyhow::ensure!(
                    starmaps_app::extragalactic::hash(&bytes) == asset.sha256,
                    "Sky image checksum mismatch"
                );
                image::load_from_memory(&bytes)?.to_rgba8()
            } else {
                image::RgbaImage::from_pixel(1, 1, image::Rgba([175, 144, 116, 255]))
            };
            if self.local {
                let asset = terrain
                    .manifest
                    .natural_reference
                    .as_ref()
                    .ok_or_else(|| anyhow::anyhow!("Missing natural-colour provenance"))?;
                anyhow::ensure!(
                    asset.path == "natural-reference.jpg",
                    "Invalid natural image path"
                );
                let bytes = std::fs::read(data.join(&asset.path))?;
                anyhow::ensure!(
                    starmaps_app::extragalactic::hash(&bytes) == asset.sha256,
                    "Natural image checksum mismatch"
                );
                let im = image::load_from_memory(&bytes)?.to_rgba8();
                self.reference = Some(ctx.load_texture(
                    "mars-natural-reference",
                    egui::ColorImage::from_rgba_unmultiplied(
                        [im.width() as usize, im.height() as usize],
                        im.as_raw(),
                    ),
                    egui::TextureOptions::LINEAR,
                ));
            }
            self.scene = Some(Arc::new(super::mars_gpu::Scene {
                generation: super::mars_gpu::scene_generation(),
                ground_vertices: gv,
                ground_indices: gi,
                rover_vertices: rv,
                rover_indices: ri,
                ground_rgba: surface.as_raw().to_vec(),
                ground_size: [surface.width(), surface.height()],
                rover_rgba: atlas.as_raw().to_vec(),
                rover_size: [atlas.width(), atlas.height()],
                sky_rgba: sky.as_raw().to_vec(),
                sky_size: [sky.width(), sky.height()],
            }));
            self.drive.soil = self.local.then_some(starmaps_app::mars_soil::Soil::Mixed);
            self.effects.clear();
            self.drive.reset(&terrain);
            self.drive.mode = if self.local { Mode::Free } else { Mode::Route };
            if self.local {
                self.drive.speed_m_s = 0.042 * self.time_rate;
                anyhow::ensure!(
                    ContactPose::solve(&terrain, self.drive.pose, 0., [0.; 6]).is_some(),
                    "Stereo site start has incomplete wheel contact"
                );
            }
            self.drive.distance_m = self.initial_distance_m.clamp(0., terrain.length());
            self.drive.pose = terrain.at(self.drive.distance_m);
            self.drive.contact = ContactPose::solve(
                &terrain,
                self.drive.pose,
                self.drive.steering,
                self.drive.wheel_travel,
            );
            if let Some(d) = self.initial_rock_m {
                self.rock_drive(&terrain, d, false);
            }
            self.terrain = Some(Arc::new(terrain));
            self.last = Instant::now();
            Ok(())
        })();
        if let Err(e) = result {
            self.error = format!("{e:#}");
        }
    }
    pub fn ready(&self) -> bool {
        self.terrain.is_some() && self.scene.is_some()
    }
    pub fn audit(&self) -> serde_json::Value {
        let mut audit = self.audit.clone();
        if let Some(t) = &self.terrain {
            audit["soil_field"] = serde_json::json!({"origin":starmaps_app::mars_regolith::ORIGIN,"step":starmaps_app::mars_regolith::STEP,"side":starmaps_app::mars_regolith::SIDE,"cells":t.ruts.read().unwrap().snapshot()});
        }
        audit
    }
    pub fn show(&mut self, ctx: &egui::Context) {
        self.load(ctx);
        let dt = self.last.elapsed().as_secs_f64();
        self.last = Instant::now();
        if ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
            self.active = false;
            self.mouse_drive = 0.;
            self.mouse_steer = 0.;
            self.rock_demo = false;
        }
        let mut switch = false;
        egui::TopBottomPanel::top("mars-drive-nav").show(ctx, |ui| {
            ui.horizontal_wrapped(|ui| {
                if ui.button("‹ Back to Starmaps").clicked() {
                    self.active = false;
                    self.mouse_drive = 0.;
                    self.mouse_steer = 0.;
                    self.rock_demo = false;
                }
                ui.separator();
                ui.strong("Drive on Mars");
                if ui.button("Full rover journeys & driving sites").clicked(){self.journeys_requested=true;self.active=false;self.mouse_drive=0.;self.mouse_steer=0.;self.rock_demo=false;}
                let old = self.local;
                ui.selectable_value(&mut self.local, true, "Local stereo site · 50 m");
                ui.selectable_value(&mut self.local, false, "Regional orbital terrain · 768 m");
                switch = old != self.local;
            });
        });
        if switch {
            self.mouse_drive = 0.;
            self.mouse_steer = 0.;
            self.terrain = None;
            self.scene = None;
            self.texture = None;
            self.reference = None;
            self.error.clear();
            self.initial_distance_m = 0.;
            self.initial_rock_m = None;
            self.rock_demo = false;
            self.rock_view = false;
            self.camera = 0;
            self.distance = 8.5;
            self.pitch = 0.3;
            return;
        }
        let Some(t) = self.terrain.clone() else {
            egui::CentralPanel::default().show(ctx, |ui| {
                ui.colored_label(Color32::LIGHT_RED, &self.error);
            });
            return;
        };
        if !self.active || !ctx.input(|i| i.focused) {
            self.mouse_drive = 0.;
            self.mouse_steer = 0.;
            self.rock_demo = false;
        }
        egui::SidePanel::right("mars-drive-info").default_width(300.).width_range(270. ..=390.).show(ctx,|ui|{egui::ScrollArea::vertical().show(ui,|ui|{
   ui.heading(if self.local{"Octavia E. Butler site"}else{"Jezero crater"});ui.label(if self.local{"Perseverance · Mastcam-Z · sol 11"}else{"Perseverance · early recorded drives"});
   if self.local{ui.small("50 m site · detailed stereo mesh ≈40 m across");ui.small("True-scale relief · original RGB camera mosaic");}else{let old=self.drive.mode;ui.horizontal(|ui|{ui.selectable_value(&mut self.drive.mode,Mode::Route,"Recorded route");ui.selectable_value(&mut self.drive.mode,Mode::Free,"Free drive");});if old!=self.drive.mode&&self.drive.mode==Mode::Route{self.drive.reset(&t);}}
   if self.local{ui.horizontal_wrapped(|ui|{let start=ui.button("Drive over a measured rock");if start.clicked(){start.surrender_focus();self.mouse_drive=0.;self.mouse_steer=0.;self.rock_drive(&t,0.,true);}if self.rock_view{let pause=ui.button(if self.rock_demo{"Pause"}else{"Resume"});if pause.clicked(){pause.surrender_focus();self.rock_demo=!self.rock_demo;}}});if self.rock_view{ui.small(format!("Measured rock drive {:.2} / {:.1} m · Space pauses · WASD takes control",self.drive.distance_m,ROCK_DRIVE_LENGTH));}}
   ui.separator();
   if self.drive.mode==Mode::Route{if ui.button(if self.drive.playing{"Pause route · Space"}else{"Follow route · Space"}).clicked(){self.drive.playing=!self.drive.playing;}let mut d=self.drive.distance_m;if ui.add(egui::Slider::new(&mut d,0. ..=t.length()).text("Route m")).changed(){self.drive.distance_m=d;self.drive.pose=t.at(d);self.drive.playing=false;}}
   else{ui.label("W / Up drive · S / Down reverse\nA / Left steer · D / Right steer");ui.small("Click Drive, then steer. Stop ends the command.");ui.horizontal_wrapped(|ui|{for (label,value) in [("Drive",1.),("Reverse",-1.)]{let r=ui.selectable_label(self.mouse_drive==value,label);if r.clicked(){r.surrender_focus();self.mouse_drive=value;}}for(label,value)in[("◀ Left",-1.),("Straight",0.),("Right ▶",1.)]{let r=ui.selectable_label(self.mouse_steer==value,label);if r.clicked(){r.surrender_focus();self.mouse_steer=value;}}let r=ui.button("Stop");if r.clicked(){r.surrender_focus();self.mouse_drive=0.;self.mouse_steer=0.;}});}
   if self.local{ui.add(egui::Slider::new(&mut self.time_rate,1. ..=40.).logarithmic(true).text("Time ×"));self.drive.speed_m_s=0.042*self.time_rate;ui.small(format!("Wheel command 4.2 cm/s × {:.1} = {:.2} m/s",self.time_rate,self.drive.speed_m_s));}else{ui.add(egui::Slider::new(&mut self.drive.speed_m_s,0.04..=8.).logarithmic(true).text("Demo m/s"));}
   ui.horizontal_wrapped(|ui|{if ui.button("Reset drive & soil").clicked(){self.mouse_drive=0.;self.mouse_steer=0.;t.reset_soil();self.drive.reset(&t);self.effects.clear();self.rock_demo=false;self.rock_view=false;}if ui.button("Chase").clicked(){self.camera=0;self.distance=8.5;self.pitch=0.3;self.yaw=0.5;}if ui.button("Mast view").clicked(){self.camera=1;self.yaw=0.;}if ui.button("Ruts view").clicked(){self.camera=2;self.distance=7.;self.pitch=0.8;self.yaw=0.65;}if ui.button("Overview").clicked(){self.camera=0;self.distance=if self.local{50.}else{270.};self.pitch=1.3;self.yaw=0.;}});
   if self.local{use starmaps_app::mars_soil::Soil;let soil=self.drive.soil.get_or_insert(Soil::Mixed);egui::ComboBox::from_label("Soil preset").selected_text(soil.label()).show_ui(ui,|ui|{for s in [Soil::Firm,Soil::Mixed,Soil::Sand]{ui.selectable_value(soil,s,s.label());}});ui.small("Assumed soil strength · not a measured soil map");ui.horizontal(|ui|{ui.checkbox(&mut self.tracks,"Tread detail");ui.checkbox(&mut self.dust,"Dust");});ui.label(format!("Wheel slip {:.0}% · slope {:.1}°",self.drive.slip*100.,self.drive.slope_rad.to_degrees()));ui.small(format!("Ground {:.2} m/s · wheels {:.2} m/s",self.drive.ground_speed_m_s,self.drive.wheel_speed_m_s));ui.small(format!("Simulated ruts up to {:.1} cm",t.rut_depth()*100.));}
   ui.horizontal_wrapped(|ui|{ui.checkbox(&mut self.sun_shadows,"Sun shadows");ui.checkbox(&mut self.show_contacts,"Wheel contacts");});ui.separator();ui.label(format!("Travel {:.2} m · heading {:.0}°",self.drive.distance_m,self.drive.pose.heading.to_degrees().rem_euclid(360.)));ui.label(format!("East {:.2} m · north {:.2} m",self.drive.pose.east,self.drive.pose.north));
   if self.local{if let Some(c)=self.drive.contact.as_ref(){ui.label(format!("Wheel contact 6 / 6 · residual {:.1} mm",c.max_residual_m*1000.));ui.small(format!("Rocker L/R {:.1}° / {:.1}° · bogie {:.1}° / {:.1}°",c.rocker[0].to_degrees(),c.rocker[1].to_degrees(),c.bogie[0].to_degrees(),c.bogie[1].to_degrees()));}ui.small(format!("Corner steering {:.1}°",self.drive.steering.to_degrees()));}
   if self.drive.blocked{ui.colored_label(Color32::LIGHT_YELLOW,"Stopped: unknown ground or suspension limit. Reverse or steer away.");}
   if let Some(texture)=&self.texture{let size=ui.available_width().min(280.);let(response,painter)=ui.allocate_painter(Vec2::splat(size),egui::Sense::hover());painter.image(texture.id(),response.rect,Rect::from_min_max(Pos2::ZERO,Pos2::new(1.,1.)),Color32::WHITE);let map=|e:f64,n:f64|response.rect.min+Vec2::new(((e/t.manifest.extent_m[0]+0.5)*size as f64)as f32,((0.5-n/t.manifest.extent_m[1])*size as f64)as f32);if !self.local{for pair in t.manifest.route.points.windows(2){painter.line_segment([map(pair[0].east_m,pair[0].north_m),map(pair[1].east_m,pair[1].north_m)],egui::Stroke::new(1.,Color32::from_rgb(70,220,210)));}}let at=map(self.drive.pose.east,self.drive.pose.north);painter.circle_filled(at,3.,Color32::YELLOW);painter.line_segment([at,at+Vec2::new(self.drive.pose.heading.sin()as f32,-self.drive.pose.heading.cos()as f32)*12.],egui::Stroke::new(2.,Color32::YELLOW));}
   if self.local{ui.small("Map: stereo coverage. Dark areas cannot be driven on.");egui::CollapsingHeader::new("Natural-colour reference photograph").default_open(false).show(ui,|ui|{if let Some(tex)=&self.reference{ui.image((tex.id(),Vec2::splat(ui.available_width())));}ui.small("Official Mastcam-Z natural-colour vertical projection · sols 3 & 11. Photograph for comparison; terrain uses registered source RGB imagery.");ui.hyperlink_to("Full-resolution natural-colour images","https://mastcamz.asu.edu/mastcam-zs-360-panorama-collection/");});}
   ui.hyperlink_to("Stereo / terrain source",&t.manifest.source_url);ui.hyperlink_to("NASA rover model","https://science.nasa.gov/resource/mars-perseverance-rover-3d-model/");ui.small(&t.manifest.credit);ui.small("Terrain contact plus illustrative soil traction, simulated soil compression, raised rut edges and dust; not calibrated soil or rover dynamics. Distant photographic horizon is fixed to the capture site.");egui::CollapsingHeader::new("Data and limitations").show(ui,|ui|{ui.label(&t.manifest.source_item);for note in &t.manifest.limits{ui.small(note);}});
  });});
        let allow_arrows = !ctx.wants_keyboard_input();
        let keys = ctx.input(|i| {
            let down = |a, b| (i.key_down(a) || (allow_arrows && i.key_down(b))) as u8 as f64;
            [
                down(egui::Key::W, egui::Key::ArrowUp) - down(egui::Key::S, egui::Key::ArrowDown),
                down(egui::Key::D, egui::Key::ArrowRight)
                    - down(egui::Key::A, egui::Key::ArrowLeft),
            ]
        });
        if keys[0] != 0. || keys[1] != 0. {
            self.mouse_drive = 0.;
            self.mouse_steer = 0.;
        }
        if keys[0] != 0. || keys[1] != 0. || self.mouse_drive != 0. || self.mouse_steer != 0. {
            self.rock_demo = false;
            self.rock_view = false;
        }
        if !ctx.wants_keyboard_input() && ctx.input(|i| i.key_pressed(egui::Key::Space)) {
            if self.rock_view {
                self.rock_demo = !self.rock_demo;
            } else if self.drive.mode == Mode::Route {
                self.drive.playing = !self.drive.playing;
            }
        }
        let throttle = if self.rock_demo {
            1.
        } else {
            (keys[0] + self.mouse_drive).clamp(-1., 1.)
        };
        self.drive.tick(
            &t,
            dt,
            throttle,
            (keys[1] + self.mouse_steer).clamp(-1., 1.),
        );
        if self.rock_demo && (self.drive.distance_m >= ROCK_DRIVE_LENGTH || self.drive.blocked) {
            self.rock_demo = false;
        }
        let contact = self.drive.contact.clone();
        if self.local {
            self.effects.update(
                |e, n| t.base_height(e, n),
                contact.as_ref(),
                self.drive.wheel_travel,
                self.drive.soil.unwrap_or_default(),
                self.drive.slip,
                dt,
                self.tracks || self.dust,
            );
        }
        egui::CentralPanel::default().show(ctx,|ui|{let rect=ui.available_rect_before_wrap();let response=ui.allocate_rect(rect,egui::Sense::click_and_drag());if response.dragged(){let delta=ctx.input(|i|i.pointer.delta());self.yaw-=delta.x as f64*0.006;self.pitch=(self.pitch+delta.y as f64*0.005).clamp(0.10,1.48);}if response.hovered(){let wheel=ctx.input(|i|i.raw_scroll_delta.y);self.distance=(self.distance*(-wheel as f64*0.002).exp()).clamp(3.5,600.);}
   let h=t.height(self.drive.pose.east,self.drive.pose.north).or_else(||contact.as_ref().map(|c|c.origin[2])).unwrap_or(0.);let target=if self.camera==2{[self.drive.pose.east-self.drive.pose.heading.sin()*1.5,self.drive.pose.north-self.drive.pose.heading.cos()*1.5,h+0.2]}else{[self.drive.pose.east,self.drive.pose.north,h+1.]};let yaw=self.drive.pose.heading+self.yaw;let mut eye=[target[0]-yaw.sin()*self.distance*self.pitch.cos(),target[1]-yaw.cos()*self.distance*self.pitch.cos(),target[2]+self.distance*self.pitch.sin()];if let Some(z)=t.height(eye[0],eye[1]){eye[2]=eye[2].max(z+0.6);}let mut forward=unit(sub(target,eye));if self.camera==1{eye=[target[0],target[1],h+2.];forward=unit([yaw.sin(),yaw.cos(),-0.18]);}let right=unit(cross(forward,[0.,0.,1.]));let up=cross(right,forward);
   let gradient=t.gradient(self.drive.pose);let rover_up=unit([-gradient[0],-gradient[1],1.]);let rover_forward=unit([self.drive.pose.heading.sin(),self.drive.pose.heading.cos(),gradient[0]*self.drive.pose.heading.sin()+gradient[1]*self.drive.pose.heading.cos()]);let rover_right=unit(cross(rover_forward,rover_up));
   let axes=contact.as_ref().map(|c|c.axes).unwrap_or([rover_right.map(|v|-v),rover_up,rover_forward]);let at=contact.as_ref().map(|c|c.origin).unwrap_or([self.drive.pose.east,self.drive.pose.north,h]);let mut uniforms=Vec::with_capacity(240);
   for(vector,w)in[(sub(eye,[0.,0.,t.zero_m]),(55_f64.to_radians()/2.).tan()),(right,rect.width()as f64/rect.height()as f64),(up,0.),(forward,0.),(axes[0],0.),(axes[1],0.),(axes[2],0.),(sub(at,[0.,0.,t.zero_m]),0.),([-0.5,-0.4,0.75],0.),([if self.local{1.}else{0.},if contact.is_some(){1.}else{0.},if self.sun_shadows{1.}else{0.}],if self.local{1.}else{0.})]{uniforms.extend(vector.map(|v|v as f32));uniforms.push(w as f32);}
   if let Some(c)=&contact{uniforms.extend(c.bones.iter().flatten().copied());}else{for _ in 0..11{uniforms.extend([1.,0.,0.,0.,0.,1.,0.,0.,0.,0.,1.,0.,0.,0.,0.,1.]);}}
   for i in 0..6{let p=contact.as_ref().map(|c|sub(c.contact[i],[0.,0.,t.zero_m])).unwrap_or([0.;3]);uniforms.extend(p.map(|v|v as f32));uniforms.push(0.);}
   let size=[(rect.width()*ctx.pixels_per_point()).round().clamp(1.,4096.)as u32,(rect.height()*ctx.pixels_per_point()).round().clamp(1.,4096.)as u32];let painter=ui.painter_at(rect);painter.add(eframe::egui_wgpu::Callback::new_paint_callback(rect,super::mars_gpu::Draw{scene:self.scene.as_ref().unwrap().clone(),uniforms,ruts:t.rut_upload(),effects:self.effects.vertices(t.zero_m,eye,self.local&&self.tracks,self.local&&self.dust),size,format:self.format}));
   if self.show_contacts{if let Some(c)=&contact{for point in c.contact{let q=sub(point,eye);let z=dot(q,forward);if z>0.08{let tan=(55_f64.to_radians()/2.).tan();let pt=rect.center()+Vec2::new((dot(q,right)/z/tan*rect.height()as f64/2.)as f32,(-dot(q,up)/z/tan*rect.height()as f64/2.)as f32);if rect.contains(pt){painter.circle_filled(pt,3.,Color32::from_rgb(80,240,170));}}}}}
   painter.rect_filled(Rect::from_min_size(rect.left_top()+Vec2::new(8.,6.),Vec2::new(440.,29.)),4.,Color32::from_black_alpha(170));
   painter.text(rect.left_top()+Vec2::new(16.,12.),egui::Align2::LEFT_TOP,if self.local{"Mastcam-Z stereo · original RGB imagery · relief 1×"}else{"Jezero · HiRISE · measured relief 1×"},egui::FontId::proportional(16.),Color32::WHITE);painter.text(rect.left_bottom()+Vec2::new(16.,-12.),egui::Align2::LEFT_BOTTOM,"WASD drive · drag orbit · scroll distance · Esc returns to Starmaps",egui::FontId::proportional(12.),Color32::WHITE);
   self.audit=serde_json::json!({"active":self.active,"site":if self.local{"mastcam_stereo"}else{"orbital"},"source_item":t.manifest.source_item,"real_height_data":true,"renderer":"perspective_correct_gpu_depth_buffer","texture_size":self.scene.as_ref().map(|s|s.ground_size),"colour_kind":t.manifest.texture.kind,"rover_textured":true,"full_rover_source_geometry":true,"real_orthophoto":!self.local,"height_exaggeration":1.,"grid_shape":t.manifest.grid_shape,"sample_spacing_m":t.manifest.sample_spacing_m,"extent_m":t.manifest.extent_m,"height_sha256":t.manifest.height.sha256,"model_triangles":self.model_triangles,"terrain_triangles":self.ground_triangles,"distance_m":self.drive.distance_m,"east_m":self.drive.pose.east,"north_m":self.drive.pose.north,"height_m":h,"heading_rad":self.drive.pose.heading,"route_sol":self.drive.pose.sol,"route_length_m":t.length(),"mode":if self.drive.mode==Mode::Route{"route"}else{"free"},"blocked":self.drive.blocked,"camera_eye_m":eye,"wheel_contact_count":contact.as_ref().map(|_|6),"wheel_centres_m":contact.as_ref().map(|c|c.centres),"contact_points_m":contact.as_ref().map(|c|c.contact),"shadow_method":"2048_depth_map_3x3_pcf","sun_shadows":self.sun_shadows,"rock_demo":self.rock_demo,"rock_view":self.rock_view,"rig_bones":contact.as_ref().map(|c|c.bones),"body_axes":contact.as_ref().map(|c|c.axes),"body_origin_m":contact.as_ref().map(|c|c.origin),"contact_surface":"upper_stereo_triangles","contact_residual_m":contact.as_ref().map(|c|c.max_residual_m),"rocker_angles_rad":contact.as_ref().map(|c|c.rocker),"bogie_angles_rad":contact.as_ref().map(|c|c.bogie),"wheel_steering_rad":contact.as_ref().map(|c|c.steering),"wheel_travel_m":self.drive.wheel_travel,"time_rate":self.time_rate,"plot_rect":[rect.left(),rect.top(),rect.width(),rect.height()],"soil_preset":self.drive.soil.map(|s|s.label()),"wheel_slip":self.drive.slip,"slope_degrees":self.drive.slope_rad.to_degrees(),"ground_speed_m_s":self.drive.ground_speed_m_s,"wheel_speed_m_s":self.drive.wheel_speed_m_s,"downhill_drift_m":self.drive.drift_m,"rut_depth_m":t.rut_depth(),"wheel_sinkage_m":contact.as_ref().map(|c|c.contact.map(|p|t.base_height(p[0],p[1]).map(|z|(z-p[2]).max(0.)))),"track_strips":self.effects.counts()[0],"dust_particles":self.effects.counts()[1],"physics":"quasi-static contact with illustrative soil compaction and shear-limited traction; unmeasured soil presets, geometric ruts with raised banks, settling dust; not validated rover dynamics"});
  });
        ctx.request_repaint_after(std::time::Duration::from_millis(16));
    }
}
fn sub(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    std::array::from_fn(|i| a[i] - b[i])
}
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
fn unit(a: [f64; 3]) -> [f64; 3] {
    let n = dot(a, a).sqrt().max(1e-20);
    a.map(|v| v / n)
}
fn ground_geometry(t: &Terrain) -> (Vec<u8>, Vec<u8>) {
    let [rows, cols] = t.manifest.grid_shape;
    let step = t.manifest.sample_spacing_m;
    let mut vertices = Vec::with_capacity(rows * cols * 48);
    let mut indices = Vec::with_capacity((rows - 1) * (cols - 1) * 24);
    for y in 0..rows {
        for x in 0..cols {
            let at = |xx: usize, yy: usize| t.heights[yy * cols + xx] as f64;
            let gx = (at((x + 1).min(cols - 1), y) - at(x.saturating_sub(1), y))
                / (step * (if x == 0 || x == cols - 1 { 1. } else { 2. }));
            let gn = (at(x, y.saturating_sub(1)) - at(x, (y + 1).min(rows - 1)))
                / (step * (if y == 0 || y == rows - 1 { 1. } else { 2. }));
            let n = unit([-gx, -gn, 1.]);
            let v = [
                (x as f64 + 0.5) * step - t.manifest.extent_m[0] / 2.,
                t.manifest.extent_m[1] / 2. - (y as f64 + 0.5) * step,
                at(x, y) - t.zero_m,
                n[0],
                n[1],
                n[2],
                (x as f64 + 0.5) / cols as f64,
                (y as f64 + 0.5) / rows as f64,
                1.,
                1.,
                1.,
                1.,
            ];
            vertices.extend(v.iter().flat_map(|v| (*v as f32).to_le_bytes()));
            if x + 1 < cols && y + 1 < rows {
                let a = (y * cols + x) as u32;
                for i in [
                    a,
                    a + cols as u32,
                    a + 1,
                    a + 1,
                    a + cols as u32,
                    a + cols as u32 + 1,
                ] {
                    indices.extend(i.to_le_bytes());
                }
            }
        }
    }
    (vertices, indices)
}
impl super::App {
    pub(super) fn capture_mars(&mut self, ctx: &egui::Context) {
        let Some(path) = &self.options.screenshot else {
            return;
        };
        if !self.mars.ready() {
            return;
        }
        self.ready_frames += 1;
        if self.ready_frames >= 5 && !self.requested {
            ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(egui::UserData::default()));
            self.requested = true;
        }
        let image = ctx.input(|i| {
            i.events.iter().find_map(|e| {
                if let egui::Event::Screenshot { image, .. } = e {
                    Some(image.clone())
                } else {
                    None
                }
            })
        });
        if let Some(image) = image {
            if let Some(parent) = path.parent() {
                std::fs::create_dir_all(parent).unwrap();
            }
            let bytes: Vec<_> = image.pixels.iter().flat_map(|p| p.to_array()).collect();
            image::save_buffer(
                path,
                &bytes,
                image.size[0] as u32,
                image.size[1] as u32,
                image::ColorType::Rgba8,
            )
            .unwrap();
            std::fs::write(path.with_extension("json"),serde_json::to_vec_pretty(&serde_json::json!({"status":"captured_native_rust_gpu_viewer","gpu":self.gpu,"pixels_per_point":ctx.pixels_per_point(),"mars_drive":self.mars.audit()})).unwrap()).unwrap();
            self.saved.store(true, std::sync::atomic::Ordering::Relaxed);
            ctx.send_viewport_cmd(egui::ViewportCommand::Close);
        }
    }
}
