//! One view menu shared by the stellar, catalogue and illustrated renderers.
use eframe::egui;

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum View {
    ScienceFiction,
    MarsDriving,
    MarsJourneys,
    EarthSky,
    Stars3d,
    MilkyWay,
    GaiaDiagnostics,
    GalaxyCatalogues,
    GalaxyAtlas,
    GalaxyIllustrated,
    SpaceExploration,
    GalaxyPhotos,
}
impl View {
    pub const ALL: [Self; 12] = [
        Self::GalaxyAtlas,
        Self::EarthSky,
        Self::Stars3d,
        Self::MilkyWay,
        Self::GaiaDiagnostics,
        Self::GalaxyCatalogues,
        Self::GalaxyIllustrated,
        Self::GalaxyPhotos,
        Self::SpaceExploration,
        Self::MarsJourneys,
        Self::MarsDriving,
        Self::ScienceFiction,
    ];
    pub fn label(self) -> &'static str {
        match self {
            Self::ScienceFiction=>"Science-fiction books / universes",
            Self::MarsDriving=>"Mars · landing-site driving lab (50 m)",
            Self::MarsJourneys=>"Mars · full rover journeys & driving sites",
            Self::EarthSky => "Earth sky",
            Self::Stars3d => "3D star map",
            Self::MilkyWay => "Milky Way · Gaia",
            Self::GaiaDiagnostics => "Gaia · all-source diagnostics",
            Self::GalaxyCatalogues => "Galaxy catalogues",
            Self::GalaxyAtlas => "Milky Way Home · galaxies",
            Self::GalaxyIllustrated => "Illustrated galaxy atlas / Solar System",
            Self::SpaceExploration => "Spacecraft & landers",
            Self::GalaxyPhotos => "Galaxy photographs",
        }
    }
    pub fn route(self) -> &'static str {
        match self {
            Self::ScienceFiction=>"view:science-fiction",
            Self::MarsDriving=>"view:mars-driving",
            Self::MarsJourneys=>"view:mars-journeys",
            Self::EarthSky => "view:earth-sky",
            Self::Stars3d => "view:stars-3d",
            Self::MilkyWay => "view:milky-way",
            Self::GaiaDiagnostics => "view:gaia-diagnostics",
            Self::GalaxyCatalogues => "view:galaxy-catalogues",
            Self::GalaxyAtlas => "view:galaxy-atlas",
            Self::GalaxyIllustrated => "view:galaxy-illustrated",
            Self::SpaceExploration => "view:spacecraft",
            Self::GalaxyPhotos => "view:galaxy-photos",
        }
    }
    pub fn from_route(route: &str) -> Option<Self> {
        Self::ALL.into_iter().find(|view| view.route() == route)
    }
}
pub fn menu(ui: &mut egui::Ui, current: View) -> Option<View> {
    let mut selected = None;
    ui.menu_button("Views", |ui| {
        for view in View::ALL {
            if matches!(view,View::EarthSky|View::GalaxyCatalogues|View::SpaceExploration){ui.separator();}
            if ui.selectable_label(current == view, view.label()).clicked() {
                selected = Some(view);
                ui.close();
            }
        }
    });
    selected
}

impl super::App {
    pub fn open_view(&mut self, view: View) {
        self.ready_frames = 0;
        if view != View::GaiaDiagnostics {self.gaia_diagnostics.open=false;}
        match view {
            View::SpaceExploration=>{self.galaxies.active=true;self.galaxies.open_spacecraft_catalogue();}
            View::ScienceFiction=>{self.galaxies.active=true;self.galaxies.open_fiction_catalogue();}
            View::MarsDriving=>{self.mars.active=true;self.ready_frames=0;self.requested=false;}
            View::MarsJourneys=>{self.mars_journeys.open();}
            View::GaiaDiagnostics => {
                self.galaxies.catalogue.cancel_work();
                self.galaxies.active=false;
                self.gaia_diagnostics.open=true;
            }
            View::EarthSky | View::Stars3d => {
                self.galaxies.catalogue.cancel_work();
                self.galaxies.active = false;
                if self
                    .pending
                    .as_ref()
                    .is_some_and(|(source, _)| source == "galaxy-preview")
                {
                    self.pending = None;
                }
                if self.active == "galaxy-preview" {
                    self.request("legacy");
                }
                let was_sky = self.options.sky;
                self.options.sky = view == View::EarthSky;
                if self.options.sky {
                    self.options.inertial_sky = false;
                    if !was_sky {
                        self.fov = 90.;
                    }
                }
                self.dirty = true;
            }
            View::MilkyWay => {
                self.galaxies.catalogue.cancel_work();
                self.galaxies.active = false;
                if self
                    .pending
                    .as_ref()
                    .is_some_and(|(source, _)| source != "galaxy-preview")
                {
                    self.pending = None;
                }
                self.options.sky = false;
                self.request("galaxy-preview");
            }
            View::GalaxyCatalogues | View::GalaxyAtlas | View::GalaxyIllustrated | View::GalaxyPhotos => {
                self.galaxies.active = true;
                self.galaxies.open_view(view);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn home_and_all_existing_main_views_have_unique_round_trip_routes() {
        let routes=View::ALL.map(View::route);
        assert_eq!(View::ALL[0],View::GalaxyAtlas);
        for view in View::ALL {
            assert_eq!(View::from_route(view.route()),Some(view));
            assert_eq!(routes.iter().filter(|&&r|r==view.route()).count(),1);
        }
        assert!(View::ALL.contains(&View::GalaxyIllustrated));
        assert!(View::ALL.contains(&View::SpaceExploration));
    }
}
