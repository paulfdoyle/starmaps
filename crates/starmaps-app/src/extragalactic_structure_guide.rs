//! Educational annotations; these never classify, move or filter catalogue data.
use super::*;
const STRUCTURE: &str = "https://science.nasa.gov/universe/galaxies/large-scale-structures/";
const EXPANSION: &str = "https://science.nasa.gov/mission/webb/science-overview/science-explainers/spectroscopy-101-beyond-temperature-and-composition/";
const FLOWS: &str = "https://www.nature.com/articles/nature13674";
const RECENT_FLOWS: &str = "https://arxiv.org/abs/2601.08524";
const ANDROMEDA: &str = "https://science.nasa.gov/missions/hubble/apocalypse-when-hubble-casts-doubt-on-certainty-of-galactic-collision/";

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Topic {
    Neighbourhood,
    Galaxy,
    LocalGroup,
    Groups,
    Superclusters,
    Flows,
    Web,
    Horizon,
}
const TOPICS: [Topic; 8] = [
    Topic::Neighbourhood,
    Topic::Galaxy,
    Topic::LocalGroup,
    Topic::Groups,
    Topic::Superclusters,
    Topic::Flows,
    Topic::Web,
    Topic::Horizon,
];
pub(super) struct Lesson {
    pub title: &'static str,
    pub structure: &'static str,
    pub motion: &'static str,
    pub limit: &'static str,
    pub source: &'static str,
}
impl Topic {
    fn lesson(self) -> Lesson {
        match self {
            Self::Neighbourhood => Lesson {
                title: "Our galactic neighbourhood",
                structure: "The Milky Way and its satellite galaxies occupy a small part of the Local Group. The Magellanic Clouds are nearby galaxies, not star clusters inside our disc.",
                motion: "Gravity shapes encounters and satellite motion. This view does not simulate their orbits.",
                limit: "The Milky Way light volume is estimated structure. Measured stellar-distance tracers are a separate layer.",
                source: STRUCTURE,
            },
            Self::Galaxy => Lesson {
                title: "Inside a galaxy representation",
                structure: "A source photograph shows projected light. In this app, unseen depth remains unknown unless an explicitly constrained model is available.",
                motion: "Rotation, mass and dark matter cannot be recovered from a photograph alone.",
                limit: "Use Accuracy & estimates for the model assumptions; select a galaxy to compare its source photo.",
                source: STRUCTURE,
            },
            Self::LocalGroup => Lesson {
                title: "The Local Group",
                structure: "The Milky Way, Andromeda, Triangulum and many dwarf galaxies form our gravitationally bound neighbourhood.",
                motion: "Andromeda approaches us along the line of sight. Its future encounter with the Milky Way is uncertain; approach does not guarantee a merger.",
                limit: "A guide outline is not a membership boundary or an orbit prediction.",
                source: ANDROMEDA,
            },
            Self::Groups => Lesson {
                title: "Groups and galaxy clusters",
                structure: "Galaxies gather in groups and richer clusters, such as Virgo, Fornax and Coma. These concentrations reveal structure beyond individual galaxies.",
                motion: "Galaxies move within a cluster's gravitational potential. Redshift-based maps can stretch clusters along our line of sight.",
                limit: "The highlighted areas reuse approximate navigation centres. They do not assign galaxies to groups.",
                source: STRUCTURE,
            },
            Self::Superclusters => Lesson {
                title: "From the Local Sheet to superclusters",
                structure: "Nearby groups lie within larger sheets and concentrations. 'Supercluster' describes an extended environment; it need not be one gravitationally bound object.",
                motion: "Laniakea was defined using a reconstructed flow basin after subtracting average expansion and large-scale flows.",
                limit: "A flow basin depends on data and modelling. Its name does not imply a solid edge or a guaranteed common fate.",
                source: FLOWS,
            },
            Self::Flows => Lesson {
                title: "Attractors and cosmic flows",
                structure: "The Great Attractor names a broad overdense environment around Hydra-Centaurus/Norma, not a single object or the centre of the universe.",
                motion: "Peculiar motion is a departure from average expansion. Reconstructing a flow field requires velocities, independent distances and a model.",
                limit: "This overlay does not reconstruct Laniakea or predict which galaxies will converge. Data → Scientific motion overlay adds measured radial velocities and coarse reconstructed CF4gp flows.",
                source: FLOWS,
            },
            Self::Web => Lesson {
                title: "The cosmic web",
                structure: "On large scales, galaxy concentrations trace filaments and sheets around underdense voids. Galaxy clusters mark dense junctions in this network.",
                motion: "Gravity grows structure while cosmic expansion increases separations between unbound systems. Attraction and recession can occur together.",
                limit: "An empty patch can reflect incomplete survey coverage. We do not invent filaments or certify voids from missing points.",
                source: STRUCTURE,
            },
            Self::Horizon => Lesson {
                title: "Observable-universe scale",
                structure: "The horizon sphere is a scale reference, not the edge of all space. Today's distance differs from the time that light travelled to reach us.",
                motion: "Expansion is not an explosion away from a centre on this map. Observers elsewhere also see distant unbound systems receding on average.",
                limit: "Our galaxy catalogues do not fill this entire volume. The reference sphere is not an observed galaxy boundary.",
                source: starmaps_app::extragalactic_structure::UNIVERSE_SOURCE,
            },
        }
    }
}
#[derive(Clone)]
pub(super) struct Guide {
    pub enabled: bool,
    pub regions: bool,
    pub manual: Option<Topic>,
    drawn: usize,
}
impl Default for Guide {
    fn default() -> Self {
        Self {
            enabled: true,
            regions: true,
            manual: None,
            drawn: 0,
        }
    }
}
pub(super) fn automatic(width: f64, label: &str, key: Option<u64>, universe: bool) -> Topic {
    if universe {
        return Topic::Horizon;
    }
    if let Some(key) = key {
        return match key {
            0 | 17223 | 3085 => Topic::Neighbourhood,
            2557 | 5818 => Topic::LocalGroup,
            _ => Topic::Galaxy,
        };
    }
    if label.contains("Attractor") {
        return Topic::Flows;
    }
    if ["Virgo", "Fornax", "Coma", "Centaurus", "Perseus"]
        .iter()
        .any(|s| label.contains(s))
    {
        return Topic::Groups;
    }
    if width < 0.6 {
        Topic::Neighbourhood
    } else if width < 5. {
        Topic::LocalGroup
    } else if width < 40. {
        Topic::Groups
    } else if width < 160. {
        Topic::Superclusters
    } else {
        Topic::Web
    }
}
impl State {
    fn guide_topic(&self) -> Topic {
        self.guide.manual.unwrap_or_else(|| {
            if self.selected.is_some()
                && self.focus_key.is_none()
                && !self.evidence_settings.universe
            {
                return Topic::Galaxy;
            }
            automatic(
                self.view_width(),
                &self.focus_label,
                self.focus_key,
                self.evidence_settings.universe,
            )
        })
    }
    pub(super) fn guide_audit(&self) -> serde_json::Value {
        serde_json::json!({"enabled":self.guide.enabled,"topic":self.guide_topic().lesson().title,"automatic":self.guide.manual.is_none(),"region_guides_drawn":self.guide.drawn,"regions_are_membership_boundaries":false,"representation":"transparent sphere surfaces","independent_of_guide_window":true,"measured_velocity_arrows":0,"catalogue_mutations":0})
    }
    pub(super) fn draw_guide_regions(
        &mut self,
        painter: &egui::Painter,
        rect: egui::Rect,
        project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
    ) {
        self.guide.drawn = 0;
        if !self.guide.regions || self.evidence_settings.universe {
            return;
        }
        let width = self.view_width();
        let mut regions = vec![];
        if width < 0.6 {
            regions.push((
                starmaps_app::extragalactic_milky_way::centre(),
                0.085,
                "Milky Way neighbourhood",
            ));
        } else if width < 8. {
            regions.push((map::REGIONS[0].target(), 1.15, "Local Group region"));
        } else {
            for r in map::REGIONS.iter().skip(1) {
                regions.push((r.target(), r.scale * 0.25, r.label));
            }
        }
        let slice = self.active_slice();
        for (centre, radius, label) in regions {
            if slice.as_ref().is_some_and(|s| !s.contains(centre)) {
                continue;
            }
            let Some(p) = project(centre) else {
                continue;
            };
            let Some(rim) = project(std::array::from_fn(|k| {
                centre[k] + self.camera.rows[0][k] * radius
            })) else {
                continue;
            };
            let pixels = (rim[0] - p[0]).hypot(rim[1] - p[1]);
            if !(14. ..rect.width() as f64 * 1.5).contains(&pixels) {
                continue;
            }
            let at = rect.min + Vec2::new(p[0] as f32, p[1] as f32);
            if !rect.intersects(egui::Rect::from_center_size(
                at,
                Vec2::splat(pixels as f32 * 2.),
            )) {
                continue;
            }
            // The transparent surface describes a visual region, not membership.
            // Triangles are depth sorted; all geometry stays in native map space.
            draw_bubble(painter, rect, project, &self.camera, centre, radius);
            if self.guide.drawn < 6 {
                let label_at = at + Vec2::new(pixels as f32 * 0.7, -pixels as f32 * 0.7);
                let label_at = egui::pos2(
                    label_at.x.clamp(
                        rect.left() + 12.,
                        (rect.right() - 230.).max(rect.left() + 12.),
                    ),
                    label_at.y.clamp(
                        rect.top() + 90.,
                        (rect.bottom() - 55.).max(rect.top() + 90.),
                    ),
                );
                painter.text(
                    label_at,
                    egui::Align2::LEFT_BOTTOM,
                    format!("{label}\nillustrative extent"),
                    egui::FontId::proportional(11.),
                    Color32::from_rgb(170, 184, 184),
                );
            }
            self.guide.drawn += 1;
        }
    }
    pub(super) fn show_structure_guide(&mut self, ctx: &egui::Context) {
        if !self.guide.enabled {
            return;
        }
        let topic = self.guide_topic();
        let lesson = topic.lesson();
        let mut open = true;
        let mut destination = None;
        let origin = egui::pos2(self.plot_rect[0] + 12., self.plot_rect[1] + 78.);
        egui::Window::new("Structure guide").id(egui::Id::new("galaxy-structure-guide"))
            .open(&mut open).default_pos(origin).default_width(345.).resizable(false)
            .frame(egui::Frame::window(&ctx.style()).fill(Color32::from_rgba_unmultiplied(15,22,29,220)))
            .show(ctx,|ui| {
                ui.horizontal(|ui|{
                    let mut auto=self.guide.manual.is_none();
                    if ui.checkbox(&mut auto,"Follow view").changed(){self.guide.manual=if auto{None}else{Some(topic)};}
                    ui.checkbox(&mut self.guide.regions,"Region bubbles");
                });
                egui::ComboBox::from_id_salt("structure-lesson").selected_text(lesson.title).width(310.).show_ui(ui,|ui|{
                    for t in TOPICS {if ui.selectable_label(topic==t,t.lesson().title).clicked(){self.guide.manual=Some(t);}}
                });
                ui.small(format!("Width at focus: {} · {}",navigation::distance_label(self.view_width()),self.data_label()));
                if let Some(slice)=self.active_slice() {ui.small(format!("Depth slice: {} thick",navigation::distance_label(slice.half_width*2.)));}
                else {ui.small("All depths visible: distant galaxies can project behind this region.");}
                ui.separator();ui.label(lesson.structure);
                ui.add_space(5.);ui.strong("What is moving?");ui.label(lesson.motion);
                ui.add_space(5.);ui.small(lesson.limit);
                ui.collapsing("Attraction, expansion and redshift",|ui| {
                    ui.label("Attraction changes motion; it does not mean that two objects are already approaching. Galaxies can attract each other and still recede.");
                    ui.label("At low redshift: observed radial velocity ≈ expansion contribution + peculiar radial motion (in a consistent reference frame).");
                    ui.small("A redshift gives no sideways velocity. Estimating peculiar motion needs a distance independent of that redshift.");
                    motion_schematic(ui);
                    ui.hyperlink_to("NASA: understanding galaxy redshift",EXPANSION);
                    ui.hyperlink_to("2026 research: re-examining the Great Attractor",RECENT_FLOWS);
                });
                ui.collapsing("Reading this map",|ui| {
                    ui.small("Transparent bubbles are illustrative orientation areas, not measured boundaries, membership selections or gravitational flow basins.");
                    ui.small("Catalogue dots locate galaxies, not individual stars. Photo light and the estimated Milky Way volume are separate representations.");
                    ui.small("Display → Depth / structure slice can hide background galaxies; a depth cut is not group membership.");
                    ui.small("Positions use native catalogue distances. Sampling, incomplete coverage and uncertain redshift distances can create apparent gaps or streaks.");
                    ui.small("Galaxy portrait sizes may be enlarged; source colours are preserved. The grid and width readout describe the actual coordinate map.");
                    ui.hyperlink_to("Scientific background",lesson.source);
                    ui.hyperlink_to("Laniakea: the 2014 reconstructed-flow definition",FLOWS);
                });
                if self.guide.regions {ui.small("Region bubbles: illustrative extents · not membership boundaries");}
                ui.horizontal_wrapped(|ui|{
                    if ui.small_button("Local Group").clicked(){destination=Some(0);}
                    if ui.small_button("Virgo").clicked(){destination=Some(1);}
                    if ui.small_button("Great Attractor").clicked(){destination=Some(2);}
                    if ui.small_button("Cosmic web scale").clicked(){destination=Some(3);}
                });
            });
        self.guide.enabled = open;
        if let Some(where_to) = destination {
            self.guide.manual = None;
            match where_to {
                0 => self.landmark(1),
                1 => self.place_region(map::REGIONS[1]),
                2 => self.place_region(map::REGIONS[4]),
                _ => self.landmark(4),
            }
        }
    }
}
fn draw_bubble(
    painter: &egui::Painter,
    rect: egui::Rect,
    project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
    camera: &Camera,
    centre: [f64; 3],
    radius: f64,
) {
    let mut faces = Vec::with_capacity(28 * 14 * 2);
    for row in 0..14 {
        for col in 0..28 {
            let corners: [([f64; 3], u8); 4] = std::array::from_fn(|i| {
                let lat = ((row + usize::from(i >= 2)) as f64 / 14. - 0.5) * std::f64::consts::PI;
                let lon =
                    (col + usize::from(i == 1 || i == 2)) as f64 / 28. * std::f64::consts::TAU;
                let n = [lat.cos() * lon.cos(), lat.cos() * lon.sin(), lat.sin()];
                let world = std::array::from_fn(|k| {
                    centre[k] + radius * (0..3).map(|a| camera.rows[a][k] * n[a]).sum::<f64>()
                });
                // Low centre opacity and a stronger rim let galaxies stay clear.
                (world, (2. + 13. * (1. - n[2].abs()).powi(3)) as u8)
            });
            for triangle in [[0, 1, 2], [0, 2, 3]] {
                let points: Vec<_> = triangle
                    .iter()
                    .filter_map(|&i| {
                        project(corners[i].0)
                            .map(|p| (rect.min + Vec2::new(p[0] as f32, p[1] as f32), corners[i].1))
                    })
                    .collect();
                if points.len() != 3 {
                    continue;
                }
                let depth = triangle
                    .iter()
                    .map(|&i| camera.rotate(corners[i].0)[2])
                    .sum::<f64>();
                faces.push((depth, points));
            }
        }
    }
    faces.sort_by(|a, b| b.0.total_cmp(&a.0));
    let mut mesh = egui::Mesh::default();
    for (_, points) in faces {
        let start = mesh.vertices.len() as u32;
        for (pos, alpha) in points {
            mesh.colored_vertex(pos, Color32::from_rgba_unmultiplied(126, 179, 193, alpha));
        }
        mesh.add_triangle(start, start + 1, start + 2);
    }
    painter.with_clip_rect(rect).add(egui::Shape::mesh(mesh));
}
fn motion_schematic(ui: &mut egui::Ui) {
    ui.small("Concept diagram only · not galaxy velocities on this map");
    let (rect, _) = ui.allocate_exact_size(Vec2::new(300., 74.), egui::Sense::hover());
    let p = ui.painter();
    let c = Color32::from_rgb(181, 196, 200);
    for (row, inward, label) in [(0, true, "Local infall"), (1, false, "Expansion")] {
        let y = rect.top() + 17. + row as f32 * 34.;
        let x = rect.left() + 73.;
        p.text(
            egui::pos2(rect.left(), y),
            egui::Align2::LEFT_CENTER,
            label,
            egui::FontId::proportional(10.),
            c,
        );
        for side in [-1., 1.] {
            let start = egui::pos2(x + 120. + side * if inward { 59. } else { 13. }, y);
            p.arrow(
                start,
                Vec2::new(side * if inward { -38. } else { 38. }, 0.),
                (1., c),
            );
        }
        p.circle_filled(egui::pos2(x + 120., y), 3., c);
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn lessons_follow_context_not_just_zoom() {
        assert_eq!(automatic(0.24, "Home", None, false), Topic::Neighbourhood);
        assert_eq!(automatic(3., "Local Group", None, false), Topic::LocalGroup);
        assert_eq!(automatic(25., "Virgo region", None, false), Topic::Groups);
        assert_eq!(
            automatic(100., "Great Attractor", None, false),
            Topic::Flows
        );
        assert_eq!(automatic(400., "Large scale", None, false), Topic::Web);
        assert_eq!(automatic(0.1, "M31", Some(2557), false), Topic::LocalGroup);
        assert_eq!(automatic(0.1, "NGC 123", Some(123), false), Topic::Galaxy);
        assert_eq!(automatic(1e4, "Universe", None, true), Topic::Horizon);
    }
    #[test]
    fn guide_does_not_change_camera_sources_or_catalogue_selection() {
        let ctx = egui::Context::default();
        let mut s = State::default();
        s.plot_rect = [0., 0., 1200., 800.];
        let before = (
            s.target,
            s.scale,
            s.camera.rows,
            s.mask,
            s.selected,
            s.depth,
            s.depth_auto,
        );
        let _ = ctx.run(Default::default(), |ctx| s.show_structure_guide(ctx));
        assert_eq!(
            before,
            (
                s.target,
                s.scale,
                s.camera.rows,
                s.mask,
                s.selected,
                s.depth,
                s.depth_auto
            )
        );
        s.guide.manual = Some(Topic::Flows);
        assert_eq!(s.guide_topic(), Topic::Flows);
        assert_eq!(s.guide_audit()["measured_velocity_arrows"], 0);
        assert_eq!(s.guide_audit()["regions_are_membership_boundaries"], false);
    }
}
