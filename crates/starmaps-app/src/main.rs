#![recursion_limit = "256"]
mod app_navigation;
mod cache_budget;
mod download_ui;
mod density_ui;
mod overlay_ui;
mod viewer_ui;
mod viewer_motion;
mod structure_ui;
mod catalogue_maps_ui;
mod gaia_sky_ui;
mod gaia_diagnostics_ui;
mod maser_ui;
mod catalogue_ui;
mod extragalactic_ui;
mod extragalactic_gpu;
mod extragalactic_density_gpu;
mod sky_layers_ui;
mod earth_sky_ui;
mod galaxy_images_ui;
mod small_body_ui;
mod fiction_ui;
mod mars_drive_ui;
mod mars_journeys_ui;
mod mars_gpu;
use anyhow::{Context, Result, ensure};
use eframe::egui::{self, Color32, Pos2, Rect, Sense, Vec2};
use starmaps_app::galaxy_updates::{POLL_INTERVAL, RefreshGate};
use starmaps_app::galaxy_view;
use starmaps_app::{Catalogue, SOURCES, load, load_galaxy, load_galaxy_live, repository};
use starmaps_app::load_galaxy_archive;
use starmaps_catalog::structure::{DownloadProgress, download_progress};
use starmaps_core::{Camera, STAR_COLOURS, galactic_centre_icrs, galactic_to_icrs};
use std::{
    collections::HashMap,
    fs,
    path::PathBuf,
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
        mpsc,
    },
    time::Instant,
};

struct Options {
    fiction_work:Option<String>,fiction_universe:Option<String>,mars_demo:bool,mars_journeys:bool,mars_distance:f64,mars_rock_m:Option<f64>,mars_sun_shadows:bool,
    sky_latitude:f64,sky_longitude:f64,sky_utc:String,sky_rate:Option<f64>,sky_track:bool,sky_azimuth:f64,sky_altitude:f64,inertial_sky:bool,constellations:Option<String>,hide_constellation_names:bool,
    sky_pattern:Option<String>,exoplanets:bool,hecate:bool,structure_tracers:bool,object_query:Option<String>,
    extragalactic: bool,
    galaxies_dir: PathBuf,
    galaxies_view: String,
    galaxies_catalogue:String,
    galaxies_quality:u8,
    galaxies_kind:u8,
    source: String,
    requested_scale: Option<f64>,
    pan_pc: [f64;3],
    hide_controls: bool,
    structure_analysis: bool,
    catalogue_maps:bool,map_frame:String,map_cache:PathBuf,
    milky_way:bool,milky_way_exposure:f64,gaia_diagnostics:bool,diagnostic_method:String,diagnostic_axis:String,
    star_type:String,planet_hosts:bool,
    sky: bool,
    radius: f64,
    budget: usize,
    collection: PathBuf,
    audit: Option<PathBuf>,
    screenshot: Option<PathBuf>,
    include_vbs: bool,
    include_core: bool,
    sample_per_stratum: usize,
    galaxy_mode: String,
    galaxy_distribution: String,
    galaxy_data:String,
    young_cache:PathBuf,
    young_profile:String,
    maser_tracers:bool,maser_catalogue:String,maser_snr:f64,maser_evolved:bool,maser_cache:PathBuf,
    archive_cache:PathBuf,
    archive_sampling:String,
    gc_volume:starmaps_app::gc_selection::Volume,
    distance_quality:starmaps_app::distance_quality::Filter,
    density_spread: bool,
    density_depth: f64,
    density_smooth: bool,
    density_exposure: f64,
    density_overlay: bool,
    density_opacity: f64,
    overlay_spread: bool,
    galaxy_cache: Option<PathBuf>,
    galaxy_edge_on: bool,
    galaxy_focus_sun: bool,
    inspect_id: Option<String>,
    structure_work: PathBuf,
    download_progress: bool,
    smoke_wait_for_rows: usize,
}
fn archive_cache_for(sampling:&str)->PathBuf {
    repository().join("data/processed/candidates/galaxy-preview").join(if sampling=="population" {"archive-population-v1"} else {"archive-centre-v2"})
}
fn options() -> Result<Options> {
    options_from(std::env::args().skip(1))
}
fn options_from(args: impl IntoIterator<Item=String>) -> Result<Options> {
    let mut args = args.into_iter().peekable();
    // Finder/Dock/plain executable launches enter Home. Existing explicit CLI
    // commands keep their previous semantics, including implicit stellar tools.
    let plain_launch = args.peek().is_none();
    let mut o = Options {
        fiction_work:None,fiction_universe:None,mars_demo:false,mars_journeys:false,mars_distance:0.,mars_rock_m:None,mars_sun_shadows:true,
        sky_latitude:53.3498,sky_longitude:-6.2603,sky_utc:"now".into(),sky_rate:None,sky_track:false,sky_azimuth:180.,sky_altitude:20.,inertial_sky:false,constellations:Some("all".into()),hide_constellation_names:false,
        sky_pattern:None,exoplanets:false,hecate:false,structure_tracers:false,object_query:None,
        extragalactic: plain_launch,
        galaxies_dir: repository().join("datasets/galaxy_atlas"),
        galaxies_view: "map".into(),
        galaxies_catalogue:"combined".into(),galaxies_quality:0,galaxies_kind:0,
        source: "legacy".into(),
        requested_scale: None,pan_pc:[0.;3],hide_controls:false,structure_analysis:false,
        catalogue_maps:false,map_frame:"full_face".into(),map_cache:starmaps_app::catalogue_maps::default_cache(),
        milky_way:true,milky_way_exposure:0.65,gaia_diagnostics:false,diagnostic_method:"hybrid".into(),diagnostic_axis:"face".into(),
        star_type:"ALL".into(),planet_hosts:false,
        sky: false,
        radius: 2.0,
        budget: 200000,
        collection: repository().join("data/processed/catalogue_sources.json"),
        audit: None,
        screenshot: None,
        include_vbs: true,
        include_core: false,
        sample_per_stratum: galaxy_view::configured_sample_cap()?,
        galaxy_mode: "stars".into(),
        galaxy_distribution: "coverage".into(),
        galaxy_data:"archive".into(),archive_cache:archive_cache_for("centre-detail"),archive_sampling:"centre-detail".into(),
        young_cache:starmaps_app::young::default_cache(),young_profile:"younger_hot_candidates".into(),
        maser_tracers:false,maser_catalogue:"reid2019".into(),maser_snr:5.,maser_evolved:false,maser_cache:starmaps_app::maser::default_cache(),
        gc_volume:Default::default(),
        distance_quality:starmaps_app::distance_quality::Filter::default(),
        density_spread: true,
        density_depth: 30000.,
        density_smooth: true,
        density_exposure: 1.,
        density_overlay: false,
        density_opacity: starmaps_app::galaxy_overlay::DEFAULT_OPACITY,
        overlay_spread: false,
        galaxy_cache: None,
        galaxy_edge_on: false,
        galaxy_focus_sun: false,
        inspect_id: None,
        structure_work: repository().join("data/raw/in-progress/gaia-structure-v2"),
        download_progress: false,
        smoke_wait_for_rows: 0,
    };
    let mut galaxy_choice_explicit=false;
    let mut explicit_scale = false;
    let mut explicit_data=false;
    let mut explicit_focus=false;
    let mut explicit_archive_cache=false;
    while let Some(flag) = args.next() {
        if flag=="--mars-no-shadows"{o.mars_sun_shadows=false;continue;}
        if flag=="--mars-journeys"{o.mars_journeys=true;continue;}
        if flag=="--mars-demo"{o.mars_demo=true;continue;}
        if flag=="--no-constellation-names"{o.hide_constellation_names=true;continue;}
        if flag=="--sky-track"{o.sky_track=true;continue;}
        if flag=="--inertial-sky"{o.inertial_sky=true;continue;}
        if flag=="--exoplanets" {o.exoplanets=true;continue;}
        if flag=="--hecate" {o.hecate=true;continue;}
        if flag=="--structure-tracers" {o.structure_tracers=true;continue;}
        if flag=="--maser-tracers" {o.maser_tracers=true;continue;}
        if flag=="--maser-include-evolved" {o.maser_evolved=true;continue;}
        if flag=="--planet-hosts" {o.planet_hosts=true;continue;}
        if flag == "--structure-analysis" {o.structure_analysis=true;continue;}
        if flag == "--catalogue-maps" {o.catalogue_maps=true;continue;}
        if flag == "--gaia-diagnostics" {o.gaia_diagnostics=true;continue;}
        if flag == "--no-milky-way" {o.milky_way=false;continue;}
        if flag == "--hide-controls" {o.hide_controls=true;continue;}
        if flag == "--density-overlay" {o.density_overlay=true;continue;}
        if flag == "--overlay-distance-spread" {o.overlay_spread=true;continue;}
        if flag == "--density-raw" {o.density_smooth=false;continue;}
        if flag == "--density-median" {
            o.density_spread=false;continue;
        }
        if flag == "--download-progress" {
            o.download_progress = true;
            continue;
        }
        if flag == "--no-nearby-core" {
            o.include_core = false;
            continue;
        }
        if flag == "--include-nearby-core" {
            o.include_core = true;
            if !explicit_data{o.galaxy_data="sample".into();}
            continue;
        }
        if flag == "--no-vbs" {
            o.include_vbs = false;
            continue;
        }
        if flag == "--galaxy-edge-on" {
            o.galaxy_edge_on = true;
            continue;
        }
        if flag == "--help" {
            println!("Normal launch: Milky Way Home (integrated galaxies). All other views are available from Views. Explicit command-line options keep their existing behaviour.");
            println!("--no-milky-way (hide observed faint Gaia sky light; bright stars remain selectable)\n--milky-way-exposure NUMBER (0.05..4, default 0.65)\n--gaia-diagnostics (separate all-source distance-inference image view; hybrid by default)\n--diagnostic-method hybrid|best_broad|best_near|native|parallax5|supported|uncertain|fallback|stellar\n--diagnostic-axis face|edge");
            println!("--sky-latitude DEG --sky-longitude DEG (Earth observer; default Dublin city centre)\n--sky-utc now|YYYY-MM-DDTHH:MM:SS (UTC; default live now)\n--sky-track (keep selected star or constellation centred in Earth sky)\n--sky-rate NUMBER (simulation seconds per real second; -600..600; 0 pauses)\n--sky-azimuth DEG --sky-altitude DEG (initial local view; north=0, east=90)\n--constellations all|none|ori,uma,... (sky overlay; all 88 by default)\n--inertial-sky (catalogue reference view for comparison)");
            println!("--sky-pattern ori|uma|big-dipper|umi (centre a figure in either view)\n--exoplanets (full local NASA confirmed-planet layer)\n--hecate (all local HECATE catalogue objects)\n--structure-tracers (independent existing tracer populations)\n--object-id NAME (find and centre any layer object; unknown distance opens sky)");
            println!("--catalogue-maps (extra verified full-population image view)\n--map-frame full_face|full_edge|detail_face|detail_edge\n--map-cache DIR");
            println!("--maser-tracers (separate verified radio-region overlay)\n--maser-catalogue reid2019|vera2020\n--maser-min-snr NUMBER (default 5)\n--maser-include-evolved (VERA AGB/RSG comparison)\n--maser-cache DIR");
            println!("--galaxy-data young (verified nearby ap_hot tracers; individual stars)\n--young-profile younger_hot_candidates|nearby_ob_candidates|parallax_snr10|model_age_upper_200myr|next_best_parameters\n--young-cache DIR (pin verified native-row publication)");
            println!("--gc-radius-kpc NUMBER|all (Galaxy selection sphere, default 30 kpc from GC)\n--gc-half-height-kpc NUMBER|all (optional |z| selection, default all; independent of camera zoom)");
            println!("--catalogue galaxies / --mode galaxies (complete verified catalogue centres; independent Mpc camera)\n--galaxies-catalogue combined|ned|hecate|sga|glade|illustrated (default combined)\n--galaxies-view map|sky|images\n--galaxies-quality all|source-flags|distance|error30\n--galaxies-object-type galaxies|systems|quasars|all\n--galaxies-dir DIR (illustrated collection, default datasets/galaxy_atlas)\nF5 Galaxies; F4 Milky Way (Gaia); Escape returns to the previous stellar view");
            println!(
                "Native Rust/wgpu Starmaps\n--catalogue legacy|hipparcos-1997|gaia-dr4|galaxy-preview (explicit stellar catalogue; fallback: legacy)\n--view external|sky (Galaxy preview is external only)\n--radius PC (named catalogue visible radius and zoom; alias for Galaxy view scale)\n--view-scale PC (alias for external visible radius; Galaxy default 30000)\n--sample-per-stratum COUNT (Galaxy display; saved acquisition profile, fallback 8)\n--max-stars COUNT (external only; default 200000; spatial budget for preview)\n--collection FILE\n--galaxy-cache DIR (pin a verified preview cache; otherwise import completed strata locally)\n--galaxy-distribution coverage|population (default coverage; population recovers a capacity-limited random prefix)\n--galaxy-mode stars|coverage|uncertainty (default stars; density aliases stars + overlay; density-map is diagnostic)\n--density-overlay (optional faint layer beneath stars; off by default)\n--density-opacity FRACTION (0.02..0.25; default 0.12)\n--overlay-distance-spread (use interval spread for context)\n--density-median (disable central-interval spread)\n--density-raw (disable display smoothing)\n--density-exposure FACTOR (0.25..4; default 1)\n--density-depth PC (column half-depth; default 30000)\n--galaxy-edge-on\n--galaxy-focus core|sun (default core; Sun for nearby inspection)\n--include-nearby-core (optional dense nearby overlay; sample-only is default)\n--no-nearby-core (explicit sample-only)\n--download-progress (open sky-cell/distance progress grid)\n--structure-work-dir DIR (local verified download checkpoint)\n--inspect-id ID\n--no-vbs (Gaia main sample only; hide labelled Hipparcos-V supplement)\n--audit JSON (no window)\n--smoke-screenshot PNG (capture GPU window and exit)\n--galaxy-stress-report DIR (native 200k test; prepare with verify_galaxy_live_stress.py)\n--galaxy-downloaded-stress-report DIR (background native test of downloaded shapes and detail transitions)\nF1/F2/F3 source; F4 Galaxy preview; N view; H Orion/face-on; drag/arrows look; wheel sky/Galaxy camera zoom; Esc quit"
            );
            println!("--pan-pc X,Y,Z (external target offset in ICRS pc)\n--hide-controls (Tab restores; F11 fullscreen)\n--structure-analysis (live unsmoothed four-panel Gaia diagnostic)\n--star-type ALL|O|B|A|F|G|K|M|UCD|AGBC|WD|OTHER|UNKNOWN\n--planet-hosts (exact NASA release-specific host IDs)\nExternal: drag orbit, right/middle/Shift-drag pan, wheel dolly. Sun sky: fixed observer head-look and field-of-view zoom.");
            println!("--galaxy-data archive|sample (Galaxy uses verified bulk archive by default)\n--archive-cache DIR (explicit verified cache; native importer runs separately)\n--archive-sampling population|centre-detail (default centre-detail)\n--max-distance-half-width FRACTION (native (p84-p16)/(2*median), e.g. 0.2)\n--min-parallax-snr NUMBER (native parallax/formal error, e.g. 10; cuts off by default)\nThe old --galaxy-cache / --structure-work-dir / --galaxy-distribution / --sample-per-stratum flags select the original sample unless --galaxy-data is explicit.");
            std::process::exit(0);
        }
        let value = args.next().context("Missing option value")?;
        match flag.as_str() {
            "--sky-latitude"=>o.sky_latitude=value.parse()?,
            "--sky-longitude"=>o.sky_longitude=value.parse()?,
            "--sky-utc"=>o.sky_utc=value,
            "--sky-rate"=>{let rate:f64=value.parse()?;ensure!(rate.is_finite()&&rate.abs()<=600.,"Sky rate must be between -600 and 600 (0 pauses)");o.sky_rate=Some(rate);},
            "--sky-azimuth"=>o.sky_azimuth=value.parse()?,
            "--sky-altitude"=>o.sky_altitude=value.parse()?,
            "--constellations"=>o.constellations=Some(value),
            "--sky-pattern"=>{ensure!(["ori","uma","big-dipper","umi"].contains(&value.as_str()),"Unknown sky pattern");o.sky_pattern=Some(value);},
            "--object-id"=>o.object_query=Some(value),
            "--gc-radius-kpc"=>o.gc_volume.radius_pc=if value=="all"{None}else{Some(value.parse::<f64>()?*1000.)},
            "--gc-half-height-kpc"=>o.gc_volume.half_height_pc=if value=="all"{None}else{Some(value.parse::<f64>()?*1000.)},
            "--galaxy-data"=>{o.galaxy_data=value;explicit_data=true;},
            "--archive-cache"=>{o.archive_cache=value.into();explicit_archive_cache=true;},
            "--archive-sampling"=>{ensure!(["population","centre-detail"].contains(&value.as_str()),"Unknown archive sampling");o.archive_sampling=value;o.galaxy_data="archive".into();explicit_data=true;},
            "--max-distance-half-width"=>o.distance_quality.max_relative_half_interval=Some(value.parse()?),
            "--min-parallax-snr"=>o.distance_quality.min_parallax_snr=Some(value.parse()?),
            "--galaxies-dir" => {o.galaxies_dir=value.into();o.galaxies_catalogue="illustrated".into();galaxy_choice_explicit=true;},
            "--galaxies-catalogue"=>{ensure!(matches!(value.as_str(),"combined"|"ned"|"hecate"|"sga"|"glade"|"illustrated"),"Unknown galaxy catalogue");o.galaxies_catalogue=value;galaxy_choice_explicit=true;},
            "--galaxies-quality"=>{o.galaxies_quality=match value.as_str(){"all"=>0,"source-flags"=>1,"distance"=>2,"error30"=>3,_=>anyhow::bail!("Galaxy quality must be all, source-flags, distance or error30")};},
            "--galaxies-object-type"=>{o.galaxies_kind=match value.as_str(){"galaxies"=>0,"systems"=>1,"quasars"=>2,"all"=>3,_=>anyhow::bail!("Galaxy object type must be galaxies, systems, quasars or all")};},
            "--galaxies-view" => {ensure!(matches!(value.as_str(),"map"|"sky"|"images"),"Galaxies view must be map, sky or images");o.galaxies_view=value;},
            "--mode" => {ensure!(matches!(value.as_str(),"stars"|"galaxies"),"Mode must be stars or galaxies");o.extragalactic=value=="galaxies";},
            "--star-type"=>o.star_type=value,
            "--catalogue" => o.source = value,
            "--young-cache" => o.young_cache = value.into(),
            "--young-profile" => o.young_profile = value,
            "--maser-cache"=>o.maser_cache=value.into(),
            "--map-cache"=>o.map_cache=value.into(),
            "--milky-way-exposure"=>o.milky_way_exposure=value.parse()?,
            "--diagnostic-method"=>{o.diagnostic_method=value;o.gaia_diagnostics=true;},
            "--diagnostic-axis"=>{o.diagnostic_axis=value;o.gaia_diagnostics=true;},
            "--map-frame"=>{o.map_frame=value;o.catalogue_maps=true;},
            "--maser-catalogue"=>o.maser_catalogue=value,
            "--maser-min-snr"=>o.maser_snr=value.parse()?,
            "--galaxy-distribution" => {o.galaxy_distribution = value;if !explicit_data{o.galaxy_data="sample".into();}},
            "--view" => {
                ensure!(value == "sky" || value == "external", "Unknown view");
                o.sky = value == "sky";
            }
            "--view-scale" => {o.requested_scale=Some(value.parse()?);explicit_scale=true;}
            "--pan-pc" => {let xyz=value.split(',').map(str::parse).collect::<std::result::Result<Vec<f64>,_>>()?;ensure!(xyz.len()==3 && xyz.iter().all(|v|v.is_finite()),"Pan requires x,y,z in ICRS pc");o.pan_pc.copy_from_slice(&xyz);}
            "--radius" => {
                o.radius = value.parse()?;
                explicit_scale = true;
            }
            "--galaxy-mode" => {
                ensure!(["stars","density","density-map","uncertainty","coverage"].contains(&value.as_str()),"Unknown Galaxy mode");
                o.galaxy_mode=value;
            }
            "--density-opacity" => o.density_opacity=value.parse()?,
            "--density-exposure" => o.density_exposure=value.parse()?,
            "--density-depth" => o.density_depth=value.parse()?,
            "--sample-per-stratum" => {o.sample_per_stratum = value.parse()?;if !explicit_data{o.galaxy_data="sample".into();}},
            "--max-stars" => o.budget = value.parse()?,
            "--collection" => o.collection = value.into(),
            "--structure-work-dir" => {o.structure_work = value.into();if !explicit_data{o.galaxy_data="sample".into();}},
            "--smoke-wait-for-rows" => o.smoke_wait_for_rows = value.parse()?,
            "--galaxy-cache" => {o.galaxy_cache = Some(value.into());if !explicit_data{o.galaxy_data="sample".into();}},
            "--inspect-id" => o.inspect_id = Some(value),
            "--mars-rock-position"=>{let distance:f64=value.parse()?;anyhow::ensure!(distance.is_finite()&&(0. ..=5.5).contains(&distance),"Rock drive position must be 0..5.5 m");o.mars_rock_m=Some(distance);o.mars_demo=true;},
            "--mars-distance"=>{o.mars_distance=value.parse()?;o.mars_demo=true;},
            "--fiction-work"=>o.fiction_work=Some(value),
            "--fiction-universe"=>o.fiction_universe=Some(value),
            "--galaxy-focus" => {
                explicit_focus=true;
                ensure!(
                    value == "core" || value == "sun",
                    "Galaxy focus must be core or sun"
                );
                o.galaxy_focus_sun = value == "sun";
            }
            "--audit" => o.audit = Some(value.into()),
            "--smoke-screenshot" => o.screenshot = Some(value.into()),
            _ => anyhow::bail!("Unknown option {flag}"),
        }
    }
    if o.source=="galaxies" {o.extragalactic=true;o.source="legacy".into();}
    // Preserve existing explicit photo/star/planet inspection commands. Full
    // catalogue inspection is requested with --galaxies-catalogue.
    if o.extragalactic&&o.inspect_id.is_some()&&!galaxy_choice_explicit{o.galaxies_catalogue="illustrated".into();}
    if o.galaxies_view=="sky"&&!galaxy_choice_explicit{o.galaxies_catalogue="ned".into();}
    if o.galaxies_view=="images"&&!galaxy_choice_explicit{o.galaxies_catalogue="illustrated".into();}
    ensure!(o.galaxies_view!="images"||matches!(o.galaxies_catalogue.as_str(),"hecate"|"sga"|"illustrated"),"The image browser uses --galaxies-catalogue hecate (all downloaded observations) or illustrated (prepared models)");
    ensure!(o.galaxies_catalogue!="combined"||o.galaxies_view=="map","The integrated catalogue uses the 3D map; choose a native catalogue for its sky projection");
    ensure!(
        o.source == "galaxy-preview" || SOURCES.iter().any(|(id, _)| *id == o.source),
        "Unknown catalogue"
    );
    ensure!(!o.sky_track || (o.sky && !o.inertial_sky && !o.extragalactic), "--sky-track requires --view sky (Earth observer view)");
    ensure!(matches!(o.galaxy_distribution.as_str(),"coverage"|"population"),"Galaxy distribution must be coverage or population");
    ensure!(o.galaxy_distribution!="population" || !o.include_core,"Population view uses the model sample without the optional nearby-core overlay");
    ensure!(
        o.budget > 0 && o.radius.is_finite() && o.radius > 0.0,
        "Positive radius and budget required"
    );
    ensure!(
        (1..=4096).contains(&o.sample_per_stratum),
        "Sample display cap must be 1..4096 per stratum"
    );
    ensure!(
        o.smoke_wait_for_rows == 0 || o.screenshot.is_some(),
        "--smoke-wait-for-rows requires --smoke-screenshot"
    );
    if o.galaxy_mode=="density" {o.galaxy_mode="stars".into();o.density_overlay=true;}
    ensure!(o.density_opacity.is_finite() && (0.02..=starmaps_app::galaxy_overlay::MAX_OPACITY).contains(&o.density_opacity),"Density overlay opacity must be 0.02..0.25");
    ensure!(o.density_exposure.is_finite() && (0.25..=4.).contains(&o.density_exposure),"Density exposure must be 0.25..4");
    ensure!(o.density_depth.is_finite() && (1000. ..=100000.).contains(&o.density_depth),"Density half-depth must be 1000..100000 pc");
    if o.source == "galaxy-preview" {
        ensure!(
            !o.sky,
            "Galaxy preview is an external model-distance view; use a named catalogue for Sun sky"
        );
        if let Some(scale)=o.requested_scale {o.radius=scale;} else if !explicit_scale {o.radius=30000.;}
        o.radius = o.radius.clamp(
            galaxy_view::MIN_VIEW_SCALE_PC,
            galaxy_view::MAX_VIEW_SCALE_PC,
        );
    }
    ensure!(o.requested_scale.is_none_or(|v|v.is_finite() && v>0.),"Positive finite view scale required");
    if o.source!="galaxy-preview" {if let Some(scale)=o.requested_scale {o.radius=scale;}}
    ensure!(matches!(o.galaxy_data.as_str(),"archive"|"sample"|"young"),"Galaxy data must be archive, sample or young");
    starmaps_app::young::profile_index(&o.young_profile)?;
    ensure!(matches!(o.maser_catalogue.as_str(),"reid2019"|"vera2020") && o.maser_snr.is_finite() && o.maser_snr>=0.,"Invalid radio-tracer catalogue or S/N filter");
    ensure!(matches!(o.map_frame.as_str(),"full_face"|"full_edge"|"detail_face"|"detail_edge"),"Invalid full-catalogue map frame");
    ensure!(o.milky_way_exposure.is_finite()&&(0.05..=4.).contains(&o.milky_way_exposure),"Invalid Milky Way exposure");
    ensure!(["hybrid","best_broad","best_near","native","parallax5","supported","uncertain","fallback","stellar"].contains(&o.diagnostic_method.as_str())&&["face","edge"].contains(&o.diagnostic_axis.as_str()),"Invalid Gaia diagnostic method/axis");
    ensure!(!o.maser_tracers || o.source=="galaxy-preview","Radio overlay requires --catalogue galaxy-preview");
    ensure!(o.galaxy_data=="sample"||!o.include_core,"Only the original sample supports a separate nearby-core overlay");
    if o.galaxy_data=="young" {
        ensure!(o.galaxy_mode=="stars" && !o.density_overlay,"Young tracers use individual stars; statistical comparisons are separate");
        if !explicit_scale && o.requested_scale.is_none() {o.radius=6000.;}
        if !explicit_focus {o.galaxy_focus_sun=true;}
    }
    if !explicit_archive_cache {o.archive_cache=archive_cache_for(&o.archive_sampling);}
    ensure!(o.distance_quality.valid(),"Distance-quality thresholds must be finite and positive");
    ensure!(o.gc_volume.valid(),"GC radius and half-height must be finite and positive, or all");
    ensure!(!o.distance_quality.active() || (o.source=="galaxy-preview" && o.galaxy_data=="archive"),"Distance-quality filters require the Gaia bulk archive preview");
    ensure!(["ALL","O","B","A","F","G","K","M","UCD","AGBC","WD","OTHER","UNKNOWN"].contains(&o.star_type.as_str()),"Unknown published-type group");
    if o.star_type!="ALL" || o.planet_hosts || o.distance_quality.active() || (o.source=="galaxy-preview" && o.gc_volume.active()) {o.density_overlay=false;}
    ensure!(o.sky_latitude.is_finite()&&(-90. ..=90.).contains(&o.sky_latitude)&&o.sky_longitude.is_finite()&&(-180. ..=180.).contains(&o.sky_longitude),"Invalid observer coordinates");
    ensure!(o.sky_azimuth.is_finite()&&o.sky_altitude.is_finite()&&(-85. ..=89.).contains(&o.sky_altitude),"Invalid local sky pointing");
    Ok(o)
}
struct App {
    fiction:fiction_ui::State,
    mars:mars_drive_ui::State,
    mars_journeys:mars_journeys_ui::State,
    cache_budget:cache_budget::Budget,
    cache_resume:HashMap<String,String>,
    cache_gpu:Option<eframe::egui_wgpu::RenderState>,
    earth:earth_sky_ui::State,
    sky_layers:sky_layers_ui::State,
    galaxies: extragalactic_ui::State,
    options: Options,
    loaded: HashMap<String, Arc<Catalogue>>,
    density: density_ui::State,
    overlay: overlay_ui::State,
    active: String,
    pending: Option<(String, mpsc::Receiver<Result<Catalogue>>)>,
    error: String,
    camera: Camera,
    fov: f64,
    brightness: f64,
    scene: Vec<usize>,
    selection_rows:Vec<usize>,
    selection_generation:u64,
    gc_coverage:starmaps_app::gc_selection::Coverage,
    eligible: usize,
    dirty: bool,
    selected: Option<usize>,
    glow: egui::TextureHandle,
    ready_frames: usize,
    requested: bool,
    saved: Arc<AtomicBool>,
    gpu: String,
    last_frame: Instant,
    frame_time: f32,
    visible_glyphs: usize,
    masers:maser_ui::State,
    population_sample: Option<galaxy_view::PopulationSample>,
    regular_pan:[f64;3],galaxy_pan:[f64;3],show_guides:bool,show_controls:bool,fullscreen:bool,
    show_intervals: bool,
    highlight_core: bool,
    regular_pose: Option<(Camera, f64, bool)>,
    galaxy_pose: Option<(Camera, f64, bool)>,
    download: Option<DownloadProgress>,
    progress_pending: Option<mpsc::Receiver<Result<DownloadProgress>>>,
    progress_error: String,
    last_probe: Instant,
    last_archive_probe:Instant,
    probe_generation: u64,
    refresh_gate: RefreshGate,
    auto_refresh: bool,
    auto_refreshes: usize,
    auto_refresh_failures: usize,
    retained_rows_on_error: Option<usize>,
    pending_auto: bool,
    last_refresh: Option<Instant>,
    download_panel: download_ui::Panel,
    structure_panel:structure_ui::State,
    catalogue_maps_panel:catalogue_maps_ui::State,
    gaia_sky:gaia_sky_ui::State,
    gaia_diagnostics:gaia_diagnostics_ui::State,
    catalogue_panel:catalogue_ui::State,
}
impl App {
    fn new(
        cc: &eframe::CreationContext<'_>,
        mut options: Options,
        legacy: Catalogue,
        saved: Arc<AtomicBool>,
    ) -> Self {
        viewer_ui::configure(&cc.egui_ctx);
        let pixels = (0..4096)
            .map(|i| {
                let x = (i % 64) as f32 / 31.5 - 1.0;
                let y = (i / 64) as f32 / 31.5 - 1.0;
                Color32::from_rgba_unmultiplied(
                    255,
                    255,
                    255,
                    ((1.0 - (x * x + y * y).sqrt()).max(0.0).powf(2.5) * 255.0) as u8,
                )
            })
            .collect();
        let glow = cc.egui_ctx.load_texture(
            "shared glow",
            egui::ColorImage::new([64, 64], pixels),
            egui::TextureOptions::LINEAR,
        );
        let gpu = cc
            .wgpu_render_state
            .as_ref()
            .map(|s| {
                format!(
                    "{:?}: {}",
                    s.adapter.get_info().backend,
                    s.adapter.get_info().name
                )
            })
            .unwrap_or_default();
        println!("Rust viewer GPU: {gpu}");
        let desired = options.source.clone();
        // Keep the requested Galaxy pose separate while Current is loading.
        let initial_galaxy_pose = if desired == "galaxy-preview" {
            let pose = (
                if options.galaxy_edge_on {
                    Camera::galaxy_edge_on()
                } else {
                    Camera::galaxy_face_on()
                },
                options.radius,
                false,
            );
            options.radius = 2.;
            options.sky = false;
            Some(pose)
        } else {
            None
        };
        let download_open = options.download_progress;
        let mut structure_panel=structure_ui::State::default();structure_panel.open=options.structure_analysis;
        let catalogue_maps_panel=catalogue_maps_ui::State::new(options.map_cache.clone(),options.catalogue_maps,options.map_frame.clone());
        let gaia_sky=gaia_sky_ui::State::new(options.milky_way,options.milky_way_exposure);
        let gaia_diagnostics=gaia_diagnostics_ui::State::new(options.gaia_diagnostics,options.diagnostic_method.clone(),options.diagnostic_axis.clone());
        let catalogue_panel=catalogue_ui::State::new(options.star_type.clone(),options.planet_hosts);
        let mut galaxies=extragalactic_ui::State::new(options.galaxies_dir.clone(),options.extragalactic,&options.galaxies_view);
        galaxies.catalogue.format=cc.wgpu_render_state.as_ref().map(|s|s.target_format).unwrap_or(eframe::wgpu::TextureFormat::Bgra8UnormSrgb);
        cc.egui_ctx.data_mut(|d|d.insert_temp(egui::Id::new("galaxy-volume-target-format"),galaxies.catalogue.format));
        galaxies.configure_initial_catalogue(&options.galaxies_catalogue);
        galaxies.catalogue.filter.quality=options.galaxies_quality;galaxies.catalogue.filter.kind=options.galaxies_kind;
        if options.extragalactic {galaxies.inspect_on_load(options.inspect_id.clone());}
        galaxies.layers.planets=options.exoplanets;galaxies.layers.tracers=options.structure_tracers;
        let pan=options.pan_pc;let show_controls=!options.hide_controls;
        let masers=maser_ui::State::new(options.maser_cache.clone(),options.maser_tracers,options.maser_catalogue.clone(),options.maser_snr,options.maser_evolved);
        let mut sky_layers=sky_layers_ui::State::default();sky_layers.pattern_names=!options.hide_constellation_names;sky_layers.planets=options.exoplanets;sky_layers.galaxies=options.hecate;sky_layers.tracers=options.structure_tracers;
        let mut earth=earth_sky_ui::State::new(options.sky_latitude,options.sky_longitude,options.sky_utc.clone());earth.azimuth=options.sky_azimuth.rem_euclid(360.);earth.altitude=options.sky_altitude;if let Some(rate)=options.sky_rate{earth.set_playback(rate);}
        let mut fiction=fiction_ui::State::default();if options.fiction_work.is_some()||options.fiction_universe.is_some(){fiction.apply(starmaps_app::science_fiction::Selection{work:options.fiction_work.clone().unwrap_or_default(),universe:options.fiction_universe.clone().unwrap_or_default(),..Default::default()});}
        let mut mars=mars_drive_ui::State::default();mars.active=options.mars_demo;mars.initial_distance_m=options.mars_distance;mars.initial_rock_m=options.mars_rock_m;mars.sun_shadows=options.mars_sun_shadows;mars.format=cc.wgpu_render_state.as_ref().map(|s|s.target_format).unwrap_or(eframe::wgpu::TextureFormat::Bgra8UnormSrgb);
        let mut app = Self {
            fiction,mars,mars_journeys:{let mut state=mars_journeys_ui::State::default();state.active=options.mars_journeys;state},
            cache_budget:Default::default(),cache_resume:HashMap::new(),cache_gpu:cc.wgpu_render_state.clone(),
            earth,
            sky_layers,
            options,catalogue_panel,galaxies,masers,
            loaded: HashMap::from([("legacy".into(), Arc::new(legacy))]),
            density: density_ui::State::default(),
            overlay: overlay_ui::State::default(),
            active: "legacy".into(),
            pending: None,
            error: String::new(),
            camera: Camera::north_up(84.0, -2.0),
            fov: 90.0,
            brightness: 2.0,
            scene: Vec::new(),
            selection_rows:Vec::new(),selection_generation:0,gc_coverage:Default::default(),
            eligible: 0,
            dirty: true,
            selected: None,
            glow,
            ready_frames: 0,
            requested: false,
            saved,
            gpu,
            last_frame: Instant::now(),
            frame_time: 0.0,
            visible_glyphs: 0,
            population_sample: None,
            regular_pan:if desired=="galaxy-preview" {[0.;3]}else{pan},galaxy_pan:if desired=="galaxy-preview" {pan}else{[0.;3]},show_guides:true,show_controls,fullscreen:false,
            show_intervals: false,
            highlight_core: false,
            regular_pose: None,
            galaxy_pose: initial_galaxy_pose,
            download: None,
            progress_pending: None,
            progress_error: String::new(),
            last_probe: Instant::now() - POLL_INTERVAL,
            last_archive_probe:Instant::now()-POLL_INTERVAL,
            probe_generation: 0,
            refresh_gate: RefreshGate::default(),
            auto_refresh: true,
            auto_refreshes: 0,
            auto_refresh_failures: 0,
            retained_rows_on_error: None,
            pending_auto: false,
            last_refresh: None,
            structure_panel,
            catalogue_maps_panel,
            gaia_sky,gaia_diagnostics,
            download_panel: download_ui::Panel {
                open: download_open,
                selected_cell: 0,
            },
        };
        app.request(&desired);
        app
    }
    fn request(&mut self, source: &str) {
        if self.pending.is_some() || (self.active == source && self.loaded.contains_key(source) && source != "galaxy-preview") {
            return;
        }
        self.error.clear();
        self.ready_frames = 0;
        if source != "galaxy-preview" && self.loaded.contains_key(source) {
            // Use the same switch path below to restore the previous regular pose.
            if self.active == "galaxy-preview" {
                self.galaxy_pose =
                    Some((self.camera.clone(), self.options.radius, self.options.sky));
                if let Some((c, r, s)) = self.regular_pose.take() {
                    self.camera = c;
                    self.options.radius = r;
                    self.options.sky = s;
                }
            }
            self.active = source.into();
            self.dirty = true;
            self.selected = None;
            return;
        }
        let collection = self.options.collection.clone();
        let pinned = self.options.galaxy_cache.clone();
        let work = self.options.structure_work.clone();
        let include_core = self.options.include_core;
        let archive_cache=self.options.archive_cache.clone();let archive_mode=self.options.galaxy_data=="archive";
        let young_cache=self.options.young_cache.clone();let young_mode=self.options.galaxy_data=="young";
        let existing_core = self
            .loaded
            .get("galaxy-preview")
            .and_then(|c| c.galaxy_layers.as_ref())
            .map(|l| l.core.clone());
        let name = source.to_owned();
        let (send, recv) = mpsc::channel();
        std::thread::spawn(move || {
            let result = if name == "galaxy-preview" {
                (if young_mode {starmaps_app::young::load(&young_cache)} else if archive_mode {load_galaxy_archive(&archive_cache)} else {pinned
                    .as_deref()
                    .map(load_galaxy)
                    .unwrap_or_else(|| load_galaxy_live(&work))})
                    .and_then(|mut c| {
                        if include_core && c.archive.is_none() && c.young.is_none() {
                            let core = match existing_core {
                                Some(core) => core,
                                None => starmaps_app::gaia_core::load(&collection)?,
                            };
                            c.attach_core(core)?;
                        }
                        Ok(c)
                    })
            } else {
                load(&name, &collection)
            };
            let _ = send.send(result);
        });
        self.pending = Some((source.into(), recv));
    }
    fn poll(&mut self) {
        let result = self
            .pending
            .as_ref()
            .and_then(|(_, recv)| recv.try_recv().ok());
        if let Some(result) = result {
            let (name, _) = self.pending.take().unwrap();
            match result {
                Ok(c) => {
                    let selection = self.cache_resume.remove(&name).or_else(|| if self.active == name && name == "galaxy-preview" {
                        self.selected
                            .and_then(|i| self.loaded.get(&self.active).and_then(|d|d.stars.get(i)))
                            .map(|s| s.id.clone())
                    } else {
                        self.options.inspect_id.clone()
                    });
                    if name == "galaxy-preview" {
                        self.refresh_gate.consume(self.probe_generation);
                        self.last_refresh = Some(Instant::now());
                        if self.pending_auto {
                            self.auto_refreshes += 1;
                        }
                    }
                    if name == "galaxy-preview" && self.active != "galaxy-preview" {
                        self.regular_pose =
                            Some((self.camera.clone(), self.options.radius, self.options.sky));
                        if let Some((camera, radius, _)) = self.galaxy_pose.take() {
                            self.camera = camera;
                            self.options.radius = radius;
                        } else {
                            self.camera = if self.options.galaxy_edge_on {
                                Camera::galaxy_edge_on()
                            } else {
                                Camera::galaxy_face_on()
                            };
                            if self.options.source != "galaxy-preview" {
                                self.options.radius = 30000.;
                            }
                        }
                        self.options.sky = false;
                    } else if name != "galaxy-preview" && self.active == "galaxy-preview" {
                        self.galaxy_pose =
                            Some((self.camera.clone(), self.options.radius, self.options.sky));
                        if let Some((camera, radius, sky)) = self.regular_pose.take() {
                            self.camera = camera;
                            self.options.radius = radius;
                            self.options.sky = sky;
                        }
                    }
                    println!(
                        "Loaded {name}: {} sources; {} external positions",
                        c.source_rows, c.external_eligible
                    );
                    self.loaded.insert(name.clone(), Arc::new(c));
                    self.active = name;
                    self.dirty = true;
                    self.selected = None;
                    if let Some(id) = selection {
                        self.selected = self.loaded[&self.active]
                            .stars
                            .iter()
                            .position(|s| s.id == id);
                    }
                }
                Err(e) => {
                    if self.pending_auto {
                        self.auto_refresh_failures += 1;
                        self.retained_rows_on_error = Some(self.loaded[&self.active].source_rows);
                    }
                    self.error = format!("{e:#}");
                    eprintln!("Load failed, retaining {}: {}", self.active, self.error);
                }
            }
            self.pending_auto = false;
        }
    }
    fn poll_download(&mut self) {
        if let Some(result) = self
            .progress_pending
            .as_ref()
            .and_then(|r| r.try_recv().ok())
        {
            self.progress_pending = None;
            match result {
                Ok(p) => {
                    self.download = Some(p);
                    self.probe_generation += 1;
                    self.progress_error.clear();
                }
                Err(e) => {
                    self.progress_error = format!("{e:#}");
                }
            }
        }
        if self.progress_pending.is_none() && self.last_probe.elapsed() >= POLL_INTERVAL {
            let work = self.options.structure_work.clone();
            let (send, recv) = mpsc::channel();
            std::thread::spawn(move || {
                let _ = send.send(download_progress(&work));
            });
            self.progress_pending = Some(recv);
            self.last_probe = Instant::now();
        }
        if self.active=="galaxy-preview" && self.options.galaxy_data=="young" {return;}
        if self.active=="galaxy-preview" && self.options.galaxy_data=="archive" {
            if self.auto_refresh && self.pending.is_none() && self.last_archive_probe.elapsed()>=POLL_INTERVAL {
                self.last_archive_probe=Instant::now();self.probe_generation+=1;
                if let Ok(observed)=starmaps_catalog::archive::fingerprint(&self.options.archive_cache) {
                    let loaded=&self.loaded[&self.active].galaxy.as_ref().unwrap().summary.input_sha256;
                    if self.refresh_gate.due(self.probe_generation,Instant::now(),&observed,loaded){self.request("galaxy-preview");self.pending_auto=self.pending.is_some();}
                }
            }
            return;
        }
        if self.active == "galaxy-preview"
            && self.auto_refresh
            && self.options.galaxy_cache.is_none()
            && self.pending.is_none()
            && self.progress_error.is_empty()
        {
            if let Some(p) = &self.download {
                let loaded = &self.loaded[&self.active]
                    .galaxy
                    .as_ref()
                    .unwrap()
                    .summary
                    .input_sha256;
                if self.refresh_gate.due(
                    self.probe_generation,
                    Instant::now(),
                    &p.fingerprint,
                    loaded,
                ) {
                    self.request("galaxy-preview");
                    self.pending_auto = true;
                }
            }
        }
    }
}
impl eframe::App for App {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        self.maintain_caches();
        if self.options.sky&&!self.galaxies.active&&!self.options.inertial_sky{self.earth.tick();self.earth.update_tracking();}
        self.frame_time = 0.9 * self.frame_time + 0.1 * self.last_frame.elapsed().as_secs_f32();
        self.last_frame = Instant::now();
        if self.mars_journeys.active {if self.mars_journeys.show(ctx,_frame){self.mars.active=true;}return;}
        if self.mars.active {self.mars.show(ctx);if self.mars.journeys_requested {self.mars.journeys_requested=false;self.mars_journeys.open();}self.capture_mars(ctx);return;}
        if !ctx.wants_keyboard_input() && ctx.input(|i|i.key_pressed(egui::Key::F5)) {self.galaxies.active=true;ctx.send_viewport_cmd(egui::ViewportCommand::Title("Starmaps — Galaxies".into()));}
        if self.galaxies.active {
            if self.galaxies.uses_shared_layers() {self.galaxies.layers.poll();}
            if self.galaxies.uses_shared_layers() && self.galaxies.layers.data.is_some() {
                if let Some(id)=self.options.sky_pattern.take(){if let Some(f)=self.galaxies.layers.focus_pattern(&id){self.galaxies.apply_layer_focus(f);}}
                if let Some(query)=self.options.object_query.take(){
                    if let Some(f)=self.galaxies.layers.focus_query(&query){self.galaxies.apply_layer_focus(f);}
                }
            }
            if !ctx.wants_keyboard_input() && ctx.input(|i|i.key_pressed(egui::Key::F11)) {self.fullscreen=!self.fullscreen;ctx.send_viewport_cmd(egui::ViewportCommand::Fullscreen(self.fullscreen));}
            if let Some(source)=self.galaxies.show(ctx) {
                self.galaxies.active=false;
                ctx.send_viewport_cmd(egui::ViewportCommand::Title("Starmaps".into()));
                self.ready_frames=0;
                if let Some(view)=app_navigation::View::from_route(&source){self.open_view(view);}
                else if source=="earth-sky"{self.open_view(app_navigation::View::EarthSky);}
                else if !source.is_empty() {self.pending=None;self.request(&source);}
            }
            if let Some(selection)=self.galaxies.take_fiction_selection(){self.fiction.apply(selection);self.open_view(app_navigation::View::Stars3d);}
            if self.galaxies.active{self.capture_galaxies(ctx);}
            return;
        }
        self.poll();
        if !self.loaded.contains_key(&self.active) {
            if self.pending.is_none()&&self.error.is_empty(){let source=self.active.clone();self.request(&source);}
            let mut switch=None;
            egui::TopBottomPanel::top("cache-reload-navigation").show(ctx,|ui|{
                ui.horizontal(|ui|{ui.strong("STARMAPS");if let Some(view)=app_navigation::menu(ui,if self.options.sky{app_navigation::View::EarthSky}else{app_navigation::View::Stars3d}){switch=Some(view);}});
            });
            egui::CentralPanel::default().show(ctx,|ui|{
                if self.error.is_empty(){ui.spinner();ui.label("Reloading the selected catalogue…");}
                else {ui.colored_label(Color32::LIGHT_RED,&self.error);if ui.button("Retry catalogue").clicked(){self.error.clear();}}
            });
            self.gaia_diagnostics.show(ctx);
            if let Some(view)=switch{self.open_view(view);}
            ctx.request_repaint_after(std::time::Duration::from_millis(100));return;
        }
        let layers_were_ready=self.sky_layers.data.is_some();
        self.sky_layers.poll();
        if !layers_were_ready&&self.sky_layers.data.is_some(){self.dirty=true;}
        if self.pending.is_none() && self.sky_layers.ready() && (!self.options.sky||self.options.inertial_sky||self.earth.ready()) {
            if let Some(id)=self.options.sky_pattern.take(){if let Some(f)=self.sky_layers.focus_pattern(&id){self.apply_sky_focus(f);}}
            if let Some(query)=self.options.object_query.take(){
                if let Some(f)=self.sky_layers.focus_query(&query){self.apply_sky_focus(f);}else{self.error=format!("Unknown catalogue object: {query}");}
            }
            if let Some(selection)=self.options.constellations.take(){
                self.sky_layers.selected_patterns=match selection.as_str(){"all"=>self.sky_layers.data.as_ref().unwrap().patterns.iter().filter(|p|p.id!="big-dipper").map(|p|p.id.clone()).collect(),"none"=>Default::default(),_=>selection.split(',').map(str::to_owned).collect()};
            }
            if self.options.sky_track && self.options.sky && !self.options.inertial_sky {
                if let Some(target)=self.sky_tracking_target(){self.earth.start_tracking(target);self.options.sky_track=false;}
            }
        }
        self.poll_download();
        let hotkeys = !ctx.wants_keyboard_input();
        if hotkeys && ctx.input(|i|i.key_pressed(egui::Key::Tab)) {self.show_controls=!self.show_controls;}
        if hotkeys && ctx.input(|i|i.key_pressed(egui::Key::F11)) {self.fullscreen=!self.fullscreen;ctx.send_viewport_cmd(egui::ViewportCommand::Fullscreen(self.fullscreen));}
        if ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
            if self.gaia_diagnostics.open {self.gaia_diagnostics.open=false;}
            else if self.catalogue_maps_panel.open {self.catalogue_maps_panel.open=false;}
            else if self.download_panel.open { self.download_panel.open = false; }
            else if self.selected.is_some() { self.selected = None; }
            else if self.fullscreen {self.fullscreen=false;ctx.send_viewport_cmd(egui::ViewportCommand::Fullscreen(false));}
            else if !self.show_controls {self.show_controls=true;}
            else { ctx.send_viewport_cmd(egui::ViewportCommand::Close); }
        }
        for (key, (id, _)) in [egui::Key::F1, egui::Key::F2, egui::Key::F3]
            .into_iter()
            .zip(SOURCES)
        {
            if ctx.input(|i| i.key_pressed(key)) {
                self.request(id);
            }
        }
        if hotkeys && ctx.input(|i| i.key_pressed(egui::Key::F4)) {
            self.request("galaxy-preview");
        }
        if hotkeys && self.active != "galaxy-preview" && ctx.input(|i| i.key_pressed(egui::Key::N))
        {
            self.options.sky = !self.options.sky;
            self.dirty = true;
        }
        if hotkeys && ctx.input(|i| i.key_pressed(egui::Key::H)) {
            if self.options.sky&&!self.options.inertial_sky{self.earth.stop_tracking();self.earth.azimuth=180.;self.earth.altitude=20.;self.fov=90.;}
            self.camera = if self.active == "galaxy-preview" {
                if self.options.galaxy_focus_sun {
                    self.options.radius = 30000.;
                    self.dirty = true;
                }
                self.options.galaxy_focus_sun = false;
                self.galaxy_pan = [0.;3];
                Camera::galaxy_face_on()
            } else {
                Camera::north_up(84.0, -2.0)
            };
        }
        for (key, radius) in [
            (egui::Key::Num0, 1.0),
            (egui::Key::Num1, 5.0),
            (egui::Key::Num2, 20.0),
            (egui::Key::Num3, 50.0),
            (egui::Key::Num4, 100.0),
            (egui::Key::Num5, 200.0),
            (egui::Key::Num6, 400.0),
            (egui::Key::Num7, 750.0),
            (egui::Key::Num8, 1000.0),
            (egui::Key::Num9, 1500.0),
        ] {
            if hotkeys && self.active != "galaxy-preview" && ctx.input(|i| i.key_pressed(key)) {
                self.options.radius = radius;
                self.regular_pan=[0.;3];
                self.dirty = true;
            }
        }
        for (key, right, up) in [
            (egui::Key::ArrowRight, 1.0, 0.0),
            (egui::Key::ArrowLeft, -1.0, 0.0),
            (egui::Key::ArrowUp, 0.0, 1.0),
            (egui::Key::ArrowDown, 0.0, -1.0),
        ] {
            if hotkeys && ctx.input(|i| i.key_pressed(key)) {
                if self.options.sky&&!self.options.inertial_sky{self.earth.turn(right,up);}else{self.camera.turn(
                    right * std::f64::consts::PI / 180.0,
                    up * std::f64::consts::PI / 180.0,
                );}
            }
        }
        if self.catalogue_panel.tick() {self.dirty=true;}
        self.controls(ctx);
        if self.fiction.fit_requested{if let Some((target,scale))=self.fiction.fit(){self.options.sky=false;self.options.galaxy_mode="stars".into();self.apply_sky_focus(sky_layers_ui::Focus{ra:170.,dec:25.,fov:90.,target,scale,sky_only:false});}}
        if self.dirty {
            let quality_active=self.active=="galaxy-preview" && self.loaded[&self.active].archive.is_some() && self.options.distance_quality.active();
            let galaxy=self.active=="galaxy-preview";
            let filtered=self.catalogue_panel.active() || quality_active || galaxy;
            let budget=if filtered {usize::MAX} else {self.options.budget};
            (self.scene, self.eligible) = if self.active == "galaxy-preview" {
                if self.loaded[&self.active].young.is_some(){self.population_sample=None;let rows=self.loaded[&self.active].young_scene(&self.options.young_profile);let n=rows.len();(rows,n)} else if self.loaded[&self.active].archive.is_some(){self.population_sample=None;self.loaded[&self.active].archive_scene(budget)} else if self.options.galaxy_distribution=="population" {
                    let (rows,eligible,sample)=self.loaded[&self.active].galaxy_population_scene(budget);
                    self.population_sample=Some(sample); (rows,eligible)
                } else {
                    self.population_sample=None;
                    self.loaded[&self.active].galaxy_scene(if filtered {4096}else{self.options.sample_per_stratum},budget)
                }
            } else {
                self.population_sample=None;
                self.loaded[&self.active].scene_with_supplement(
                    self.options.sky,
                    self.options.radius,
                    budget,
                    self.options.include_vbs,
                )
            };
            if filtered {
                if self.catalogue_panel.active() || quality_active || (galaxy && self.options.gc_volume.active()) {self.options.density_overlay=false;}
                if self.catalogue_panel.active() {if let Some(p)=&self.catalogue_panel.data {
                    self.scene.retain(|i|self.loaded[&self.active].matches_properties(*i,p,&self.catalogue_panel.group,self.catalogue_panel.hosts));
                } else {self.scene.clear();}}
                if quality_active {self.scene.retain(|i|self.loaded[&self.active].matches_distance_quality(*i,self.options.distance_quality));}
                if galaxy {self.scene.retain(|i|self.options.gc_volume.contains(self.loaded[&self.active].stars[*i].position));}
                self.eligible=self.scene.len();
                if galaxy {
                    self.selection_rows=self.scene.clone();
                    self.gc_coverage=starmaps_app::gc_selection::Coverage::from_positions(self.scene.iter().filter_map(|i|self.loaded[&self.active].stars[*i].position));
                    self.selection_generation+=1;
                }
                self.loaded[&self.active].limit_filtered(&mut self.scene,self.options.sky,self.options.budget);
            }
            if self.options.sky {self.sky_layers.sync_base_sky_anchors(&self.loaded[&self.active],&self.scene);}
            self.dirty = false;
        }
        if self.active=="galaxy-preview" {self.structure_panel.show(ctx,self.loaded.get("galaxy-preview").cloned(),&self.selection_rows,self.selection_generation);}
        let mut glyphs = 0usize;
        let mut glyph_checks = Vec::new();
        let mut plot_rect = [0.; 4];
        self.download_panel
            .show(ctx, self.download.as_ref(), &self.progress_error);
        egui::CentralPanel::default()
            .frame(egui::Frame::NONE.fill(Color32::from_rgb(6, 10, 14)))
            .show(ctx, |ui| {
                if self.show_controls {
                ui.heading(if self.active=="galaxy-preview" && self.loaded[&self.active].young.is_some() {"Gaia · nearby young tracers"} else if self.active=="galaxy-preview" && self.options.galaxy_mode!="stars" {"Gaia · full-parent diagnostic"} else if self.active=="galaxy-preview" && self.loaded[&self.active].archive.is_some() {if self.loaded[&self.active].archive_population(){"Gaia · observed star counts"}else{"Gaia · GC-centred spatial sample"}} else if self.active=="galaxy-preview" && self.options.galaxy_mode=="stars" {if self.options.galaxy_distribution=="population" {"Survey population · individual stars"} else {"Sun-centred coverage sample · individual stars"}} else if self.active=="galaxy-preview" && self.options.galaxy_mode!="stars" {match self.options.galaxy_mode.as_str() {"coverage"=>"Verified coverage","uncertainty"=>"Distance effect",_=>"Galaxy density"}} else if self.active=="galaxy-preview" {if self.loaded[&self.active].galaxy_layers.is_some() {"Galaxy preview · nearby core + partial sample"} else {"Galaxy preview · partial sample"}} else if self.options.sky {
                    "Earth sky · local observer"
                } else {
                    "External · Sun at origin"
                });
                ui.label(if self.active=="galaxy-preview" && self.loaded[&self.active].young.is_some() {"Individual hot-star candidates · native distances and uncertainties · nearby arm study"} else if self.active=="galaxy-preview" && self.options.galaxy_mode!="stars" {"Independent of GC/type/quality star selection · return to individual stars to see selected records"} else if self.active=="galaxy-preview" && self.loaded[&self.active].archive.is_some() {if self.loaded[&self.active].archive_population(){"GC selection volume · observed Gaia distribution · model distances"}else{"GC selection volume · finer spatial detail near centre · point density is display allocation"}} else if self.active=="galaxy-preview" && self.options.galaxy_mode=="stars" {if self.options.density_overlay {"Individual stars · faint weighted context · coverage shown separately"} else {if self.options.galaxy_distribution=="population" {"Gaia-observed population · GSP-Phot model distances"} else {"Equal quotas per Sun-centred sky/distance pair · coverage diagnostic"}}} else if self.active=="galaxy-preview" && self.options.galaxy_mode!="stars" {"Gaia model sample · Galactic centre · partial coverage"} else if self.active=="galaxy-preview" {if self.loaded[&self.active].galaxy_layers.is_some() {"Core: corrected parallax ± formal σ · Sample: GSP-Phot 16th/84th percentiles · not a density map"} else {"GSP-Phot model distances · 16th/84th percentiles · sampled points, not a density map"}} else {"ICRS · native catalogue epochs"});
                }
                let (response, painter) =
                    ui.allocate_painter(ui.available_size(), Sense::click_and_drag());
                let rect = response.rect;
                plot_rect=[rect.min.x,rect.min.y,rect.width(),rect.height()];
                let size = [rect.width() as f64, rect.height() as f64];
                if let Some(fov)=self.sky_layers.fitted_fov(size){self.fov=if self.options.sky&&!self.options.inertial_sky{self.sky_layers.data.as_ref().and_then(|d|d.patterns.iter().find(|p|p.id==self.sky_layers.active_pattern)).and_then(|p|self.earth.fitted_pattern_fov(p,size)).unwrap_or(fov)}else{fov};}
                self.pointer_motion(ctx,&response,size);
                let orbit_target=self.orbit_target();let view_scale=self.view_scale();
                let density_mode=self.active=="galaxy-preview" && self.options.galaxy_mode!="stars";
                let density_view=starmaps_app::galaxy_density::MapView {camera_rows:self.camera.rows,
                    target_icrs_pc:orbit_target,scale_pc:view_scale,
                    size,half_depth_pc:self.options.density_depth};
                let overlay_mode=self.active=="galaxy-preview" && self.options.galaxy_mode=="stars" && self.options.density_overlay;
                if self.options.sky&&!self.options.inertial_sky{self.earth.update_tracking();}
                let earth_frame=self.earth.frame.clone();let earth_elapsed=self.earth.elapsed();let horizon_camera=self.earth.camera();let earth_enabled=self.options.sky&&!self.options.inertial_sky;let ground=self.earth.ground;
                if self.options.sky && self.active!="galaxy-preview" && (!earth_enabled||earth_frame.is_some()) {
                    self.gaia_sky.paint(ctx,&painter,rect,if earth_enabled{&horizon_camera}else{&self.camera},self.fov,if earth_enabled{earth_frame.as_deref()}else{None},earth_elapsed,ground);
                }
                if overlay_mode {self.overlay.paint(ctx,&painter,rect,self.loaded[&self.active].clone(),density_view.clone(),self.options.overlay_spread,self.options.density_opacity);}
                if density_mode {
                    self.density.paint(ctx,&painter,rect,self.loaded[&self.active].clone(),density_view.clone(),density_ui::Style {layer:match self.options.galaxy_mode.as_str() {"coverage"=>density_ui::Layer::Coverage,"uncertainty"=>density_ui::Layer::Uncertainty,_=>density_ui::Layer::Density},spread:self.options.density_spread,smooth:self.options.density_smooth,exposure:self.options.density_exposure});
                    if let Some(pos)=response.hover_pos() {if let Some(text)=self.density.hover(pos,rect,self.options.density_spread) {response.clone().on_hover_text(text);}}
                }
                let project = |v| {
                    if self.options.sky {
                        if earth_enabled{earth_frame.as_ref().and_then(|frame|{let enu=frame.horizontal(v,earth_elapsed);if ground&&enu[2]<0.{None}else{horizon_camera.sky(enu,size,self.fov)}})}else{self.camera.sky(v, size, self.fov)}
                    } else {
                        if self.active=="galaxy-preview" {
                            if density_mode {Some(density_view.project(v))} else {galaxy_view::project(&self.camera,v,orbit_target,size,view_scale)}
                        } else {galaxy_view::project(&self.camera,v,orbit_target,size,view_scale)}
                    }
                };
                if self.active=="galaxy-preview" {
                    for (v,label,color) in [([0.,0.,0.],"Sun",if density_mode {Color32::from_rgb(204,186,153)} else {Color32::YELLOW}),([8200.,0.,0.],if density_mode {"Galactic centre"} else {"GC guide · 8.2 kpc"},if density_mode {Color32::from_gray(180)} else {Color32::LIGHT_BLUE})] {
                        if let Some(xy)=project(galactic_to_icrs(v)) {
                            let p=rect.min+Vec2::new(xy[0] as f32,xy[1] as f32);painter.circle_stroke(p,4.,egui::Stroke::new(1.,color));
                            painter.text(p+Vec2::new(7.,-7.),egui::Align2::LEFT_BOTTOM,label,egui::FontId::proportional(12.),color);
                        }
                    }
                } else if !self.options.sky {
                    self.distance_guides(&painter,rect,size);
                    if let Some(xy)=project([0.;3]) {painter.circle_filled(rect.min+Vec2::new(xy[0] as f32,xy[1] as f32),3.,Color32::YELLOW);}
                }
                let c = &self.loaded[&self.active];
                let mut mesh = egui::Mesh::with_texture(self.glow.id());
                self.sky_layers.constellation_backdrop=if self.options.sky{Some(painter.add(egui::Shape::Noop))}else{None};
                let mut nearest = None;
                let mut near_sq = 100.0;
                for index in self.scene.iter().filter(|_|!density_mode) {
                    let s = &c.stars[*index];
                    let vector = if self.options.sky {
                        Some(s.direction)
                    } else {
                        s.position
                    };
                    let Some(xy) = vector.and_then(&project) else {
                        continue;
                    };
                    let p = rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
                    if !rect.expand(20.0).contains(p) {
                        continue;
                    }
                    let radius = if c.galaxy.is_some() {(0.9*10_f64.powf(0.05*self.brightness)) as f32} else {(2.0 * 10_f64.powf(-0.15 * (s.magnitude - 2.0 - self.brightness))).clamp(0.7, 14.0) as f32};
                    if c.galaxy.is_some() && (self.show_intervals || self.selected==Some(*index)) {
                        if let Some((direction,lo,hi))=c.interval(*index) {
                            if let (Some(a),Some(b))=(project(direction.map(|v|v*lo)),project(direction.map(|v|v*hi))) {
                                painter.line_segment([rect.min+Vec2::new(a[0] as f32,a[1] as f32),rect.min+Vec2::new(b[0] as f32,b[1] as f32)],egui::Stroke::new(0.6,Color32::from_gray(if self.selected==Some(*index){170}else{55})));
                            }
                        }
                    }
                    if self.highlight_core && c.core_record(*index).is_some() {
                        painter.circle_stroke(p,radius+1.5,egui::Stroke::new(0.6,Color32::from_rgb(70,170,195)));
                    }
                    let [r, g, b] = STAR_COLOURS[s.palette];
                    mesh.add_rect_with_uv(
                        Rect::from_center_size(p, Vec2::splat(2.0 * radius)),
                        Rect::from_min_max(Pos2::ZERO, Pos2::new(1.0, 1.0)),
                        if c.galaxy.is_some() {Color32::from_rgba_unmultiplied(r,g,b,210)} else {Color32::from_rgb(r, g, b)},
                    );
                    glyphs += 1;
                    if self.options.screenshot.is_some() && glyph_checks.len()<64 && rect.shrink(5.).contains(p) {glyph_checks.push(serde_json::json!({"id":s.id,"layer":c.layer_name(*index),"logical_xy":[p.x,p.y]}));}
                    if self.selected == Some(*index) {
                        painter.circle_stroke(
                            p,
                            radius + 4.0,
                            egui::Stroke::new(1.0, Color32::LIGHT_BLUE),
                        );
                    }
                    if response.clicked() {
                        if let Some(click) = response.interact_pointer_pos() {
                            let d = p.distance_sq(click);
                            if d < near_sq {
                                near_sq = d;
                                nearest = Some(*index);
                            }
                        }
                    }
                }
                painter.add(egui::Shape::mesh(mesh));
                if self.active=="galaxy-preview" && !density_mode && glyphs==0 {
                    painter.text(rect.center()+Vec2::new(0.,35.),egui::Align2::CENTER_TOP,"No sampled stars intersect this field. Zoom out or wait for further coverage.",egui::FontId::proportional(13.),Color32::GRAY);
                }
                if response.clicked() {
                    self.selected = nearest;
                }
                if self.active=="galaxy-preview" && !density_mode {
                    let clicked=if response.clicked(){response.interact_pointer_pos()}else{None};
                    if self.masers.draw(&painter,rect,project,clicked){self.selected=None;}
                }else{self.masers.glyphs.clear();}
                if self.sky_layers.draw(&painter,rect,self.options.sky,&self.camera,self.fov,project,if response.clicked(){response.interact_pointer_pos()}else{None}){self.selected=None;}
                if self.fiction.paint(&painter,rect,project,if response.clicked(){response.interact_pointer_pos()}else{None}){self.selected=None;self.sky_layers.selected=None;self.sky_layers.selected_anchor=None;}
                if earth_enabled{if self.earth.paint(&painter,rect,self.fov,if response.clicked(){response.interact_pointer_pos()}else{None}){self.selected=None;self.sky_layers.selected=None;self.sky_layers.selected_anchor=None;}}
            });
        self.sky_layers.inspector(ctx);
        self.fiction.inspector(ctx);
        if self.options.sky&&!self.options.inertial_sky{self.earth.inspector(ctx);}
        self.sky_layers.photos.poll(ctx);
        if let Some(index)=self.sky_layers.focus_requested.take(){let focus=self.sky_layers.focus_object(index);self.apply_sky_focus(focus);}
        self.visible_glyphs = glyphs;
        self.catalogue_maps_panel.show(ctx);
        self.gaia_diagnostics.show(ctx);
        if self.active=="galaxy-preview" {self.masers.inspector(ctx);}
        if self.options.screenshot.is_some()
            && self.pending.is_none()
            && (self.options.gaia_diagnostics || self.sky_layers.ready())
            && (!self.options.sky||self.options.inertial_sky||self.earth.ready())
            && (!self.options.structure_analysis || self.structure_panel.ready())
            && (!self.options.catalogue_maps || self.catalogue_maps_panel.ready())
            && (!self.options.gaia_diagnostics || self.gaia_diagnostics.ready())
            && (!self.options.sky || self.gaia_sky.ready())
            && (self.active!="galaxy-preview" || self.options.galaxy_mode=="stars" || self.density.ready)
            && (self.active!="galaxy-preview" || self.options.galaxy_mode!="stars" || !self.options.density_overlay || self.overlay.ready)
            && self.error.is_empty()
            && self.loaded[&self.active].archive.as_ref().map_or(self.loaded[&self.active].source_rows,|a|a.valid_3d_rows as usize) >= self.options.smoke_wait_for_rows
            && (!self.options.download_progress || self.download.is_some())
        {
            self.ready_frames += 1;
            if self.ready_frames >= 5 && !self.requested {
                ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(egui::UserData::default()));
                self.requested = true;
            }
            let screenshot = ctx.input(|i| {
                i.events.iter().find_map(|e| {
                    if let egui::Event::Screenshot { image, .. } = e {
                        Some(image.clone())
                    } else {
                        None
                    }
                })
            });
            if let Some(image) = screenshot {
                let path = self.options.screenshot.as_ref().unwrap();
                if let Some(parent) = path.parent() {
                    fs::create_dir_all(parent).unwrap();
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
                let report = serde_json::json!({"status":"captured_native_rust_gpu_viewer","gpu":self.gpu,"catalogue":self.active,"sky":self.options.sky,"fov_deg":self.fov,"radius_pc":self.options.radius,"scene_records":self.scene.len(),"eligible":self.eligible,"on_screen_glyphs":glyphs,"frame_time_ms":self.frame_time*1000.,"include_vbs":self.options.include_vbs,
                    "cache_budget":self.cache_budget.audit(),"gaia_faint_sky":self.gaia_sky.audit(),"gaia_distance_diagnostics":self.gaia_diagnostics.audit(),
                    "earth_observer":if self.options.sky&&!self.options.inertial_sky{self.earth.audit()}else{serde_json::Value::Null},"sky_layers":self.sky_layers.audit(),"radio_tracers":if self.active=="galaxy-preview"{self.masers.audit()}else{serde_json::json!({"enabled":false})},"young_layer":self.loaded[&self.active].young.as_ref().map(|y|&y.summary),"young_profile":self.options.young_profile,"galaxy_mode":self.options.galaxy_mode,"galaxy_distribution":if self.loaded[&self.active].young.is_some(){"young_tracers"}else if self.loaded[&self.active].archive.is_some(){self.loaded[&self.active].archive_sampling_name()}else{self.options.galaxy_distribution.as_str()},"population_sample":self.population_sample,"density_overlay":if self.active=="galaxy-preview" && self.options.galaxy_mode=="stars" && self.options.density_overlay {self.overlay.audit(self.options.density_opacity)} else {serde_json::json!({"enabled":false,"coverage_overlay":false})},"galaxy_density":if self.active=="galaxy-preview" && self.options.galaxy_mode!="stars" {self.density.audit(self.options.density_spread,self.options.galaxy_mode=="uncertainty")} else {serde_json::Value::Null},
                    "view_scale_pc":self.view_scale(),"orbit_target_icrs_pc":self.orbit_target(),"pan_icrs_pc":if self.active=="galaxy-preview" {self.galaxy_pan}else{self.regular_pan},"controls_visible":self.show_controls,"structure_analysis":self.structure_panel.audit(),"full_catalogue_maps":self.catalogue_maps_panel.audit(),"scientific_subset":self.catalogue_panel.audit(),"fiction_subset":self.fiction.audit(),"clip_shape":"rectangle","camera_rows":if self.options.sky&&!self.options.inertial_sky{self.earth.camera().rows}else{self.camera.rows},"include_nearby_core":self.options.include_core,
                    "galaxy_display":self.loaded[&self.active].galaxy_display_audit(&self.scene,self.options.sample_per_stratum),
                    "orbit_pivot_icrs_pc":if self.active=="galaxy-preview" && !self.options.galaxy_focus_sun {galactic_centre_icrs()} else {[0.;3]},
                    "auto_refresh_enabled":self.auto_refresh && self.options.galaxy_cache.is_none() && self.loaded[&self.active].young.is_none(),"automatic_refreshes":self.auto_refreshes,"automatic_refresh_failures":self.auto_refresh_failures,"retained_rows_on_error":self.retained_rows_on_error,
                    "selected_id":self.selected.map(|i|&self.loaded[&self.active].stars[i].id),
                    "selected_layer":self.selected.map(|i|self.loaded[&self.active].layer_name(i)),
                    "gc_selection":if self.active=="galaxy-preview"{serde_json::json!({"volume":self.options.gc_volume,"coverage":self.gc_coverage,"scope":"retained verified preview before draw budget","occupied_sectors_are_not_completeness":true})}else{serde_json::Value::Null},"distance_quality":self.options.distance_quality,"archive":self.loaded[&self.active].archive,"galaxy_layers":self.loaded[&self.active].galaxy_layers.as_ref().map(|l|l.summary(&self.loaded[&self.active])),"drawn_layers":self.loaded[&self.active].galaxy.as_ref().map(|_|self.loaded[&self.active].layer_counts(&self.scene)),"download_progress":self.download,"download_progress_error":self.progress_error,"download_grid_open":self.download_panel.open,
                    "vbs":self.loaded[&self.active].supplement,"galaxy":self.loaded[&self.active].galaxy.as_ref().map(|p|&p.summary),"plot_rect":plot_rect,"pixels_per_point":ctx.pixels_per_point(),"glyph_checks":glyph_checks,"colour_histogram":self.loaded[&self.active].audit_with_supplement(self.options.include_vbs)["colour_histogram"]});
                fs::write(
                    path.with_extension("json"),
                    serde_json::to_vec_pretty(&report).unwrap(),
                )
                .unwrap();
                self.saved.store(true, Ordering::Relaxed);
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            }
        }
        if self.options.screenshot.is_some()
            && self.options.smoke_wait_for_rows == 0
            && !self.error.is_empty()
        {
            ctx.send_viewport_cmd(egui::ViewportCommand::Close);
        }
        ctx.request_repaint();
    }
}
fn run() -> Result<()> {
    let args: Vec<_> = std::env::args_os().collect();
    if args.get(1).is_some_and(|s|s=="--galaxy-continuity-review") {
        ensure!(args.len()==3,"Expected evidence output directory");
        return extragalactic_ui::run_continuity_review(PathBuf::from(&args[2]));
    }
    if args.get(1).is_some_and(|s| s == "--galaxy-loading-stress-report") {
        ensure!(args.len() == 3, "--galaxy-loading-stress-report requires an output directory");
        return galaxy_images_ui::loading_stress::run(PathBuf::from(&args[2]));
    }
    if args.get(1).is_some_and(|s| s == "--galaxy-downloaded-stress-report") {
        ensure!(args.len() == 3, "--galaxy-downloaded-stress-report requires an output directory");
        return galaxy_images_ui::downloaded_stress::run(PathBuf::from(&args[2]));
    }
    if args.get(1).is_some_and(|s| s == "--galaxy-stress-report") {
        ensure!(args.len() == 3, "--galaxy-stress-report requires an output directory");
        return galaxy_images_ui::stress::run(PathBuf::from(&args[2]));
    }
    let options = options()?;
    if options.extragalactic {
        if let Some(path)=&options.audit {
            if options.galaxies_catalogue=="combined" {
                use starmaps_app::extragalactic_unified as map;
                let mut store=map::Store::open(&map::default_cache())?;
                let scene=store.query(&map::View{camera:Camera::north_up(170.,35.),target:[0.;3],scale:200.,size:[1400.,900.],mask:15,nearest:false,local_volume:true,slice:None,nearby_quality:false})?;
                let report=serde_json::json!({"representation":"integrated_galaxy_map","generation":store.manifest.generation,"totals":store.manifest.totals,"draw_instances":scene.bytes.len()/16,"represented":scene.represented,"query_ms":scene.elapsed_ms});
                if let Some(parent)=path.parent(){fs::create_dir_all(parent)?;}fs::write(path,serde_json::to_vec_pretty(&report)?)?;return Ok(());
            }
            if options.galaxies_catalogue!="illustrated"&&options.galaxies_view!="images" {
                use starmaps_app::extragalactic_catalogue as galaxies;
                let index=galaxies::index(&galaxies::default_index())?;
                let source=index.collections.iter().find(|c|c.source==options.galaxies_catalogue).context("Requested galaxy catalogue is not yet published")?;
                let cancel=std::sync::atomic::AtomicBool::new(false);let data=galaxies::load_for_view(source,&cancel)?;let filter=galaxies::Filter{quality:options.galaxies_quality,kind:options.galaxies_kind,sky:options.galaxies_view=="sky",..galaxies::Filter::default()};
                let selection=galaxies::select_for_view(&data,&filter,&cancel)?;
                let report=serde_json::json!({"representation":"native_catalogue_centres_gpu","source":source,"source_records_loaded":data.len(),"memory":data.memory_audit(),"submitted_native_records":selection.indices.len(),"metadata_matches":selection.matched,"held_from_projection":selection.held,"sky":filter.sky,"kind_filter":filter.kind,"quality_filter":filter.quality,"radial_coordinate":galaxies::BASIS,"positions_are_comoving":false,"no_spatial_thinning":true,"draw_budget":null,"synthetic_galaxies":0,"clip_shape":"rectangle"});
                if let Some(parent)=path.parent(){fs::create_dir_all(parent)?;}fs::write(path,serde_json::to_vec_pretty(&report)?)?;return Ok(());
            }
            let data=starmaps_app::extragalactic::load(&options.galaxies_dir)?;
            if let Some(parent)=path.parent() {fs::create_dir_all(parent)?;}
            fs::write(path,serde_json::to_vec_pretty(&data.audit())?)?;
            return Ok(());
        }
    }
    if let Some(path) = &options.audit {
        let mut c = if options.source == "galaxy-preview" {
            if options.galaxy_data=="young" {starmaps_app::young::load(&options.young_cache)?} else if options.galaxy_data=="archive" {load_galaxy_archive(&options.archive_cache)?} else {options
                .galaxy_cache
                .as_deref()
                .map(load_galaxy)
                .unwrap_or_else(|| load_galaxy_live(&options.structure_work))?}
        } else {
            load(&options.source, &options.collection)?
        };
        if options.source == "galaxy-preview" && options.include_core {
            c.attach_core(starmaps_app::gaia_core::load(&options.collection)?)?;
        }
        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent)?;
        }
        let mut report = c.audit_with_supplement(options.include_vbs);
        report["sky_layers"]=starmaps_app::sky_layers::load(&starmaps_app::sky_layers::default_cache())?.audit();
        let property_filtered=options.star_type!="ALL" || options.planet_hosts;
        let quality_filtered=c.archive.is_some() && options.distance_quality.active();
        let filtered=property_filtered || quality_filtered || options.source=="galaxy-preview";
        let budget=if filtered {usize::MAX} else {options.budget};
        let (mut rows, mut eligible) = if options.source == "galaxy-preview" {
            if c.young.is_some(){let rows=c.young_scene(&options.young_profile);let n=rows.len();(rows,n)} else if c.archive.is_some(){c.archive_scene(budget)} else if options.galaxy_distribution=="population" {
                let (rows,eligible,sample)=c.galaxy_population_scene(budget);
                report["population_sample"]=serde_json::to_value(sample)?; (rows,eligible)
            } else { c.galaxy_scene(if filtered {4096}else{options.sample_per_stratum}, budget) }
        } else {
            c.scene_with_supplement(
                options.sky,
                options.radius,
                budget,
                options.include_vbs,
            )
        };
        if property_filtered {
            let properties=starmaps_app::properties::Properties::load(&repository().join("data/processed/star-database/properties.json"))?;
            rows.retain(|i|c.matches_properties(*i,&properties,&options.star_type,options.planet_hosts));
            report["scientific_subset"]=serde_json::json!({"published_type":options.star_type,"planet_hosts_only":options.planet_hosts,"annotation_sha256":properties.sha256});
        }
        if quality_filtered {rows.retain(|i|c.matches_distance_quality(*i,options.distance_quality));}
        if options.source=="galaxy-preview" {
            rows.retain(|i|options.gc_volume.contains(c.stars[*i].position));
            report["gc_selection"]=serde_json::json!({"volume":options.gc_volume,"coverage":starmaps_app::gc_selection::Coverage::from_positions(rows.iter().filter_map(|i|c.stars[*i].position)),"scope":"retained verified preview before draw budget","occupied_sectors_are_not_completeness":true});
        }
        if filtered {eligible=rows.len();c.limit_filtered(&mut rows,options.sky,options.budget);}
        report["distance_quality"]=serde_json::to_value(options.distance_quality)?;
        if options.maser_tracers {
            let radio=starmaps_app::maser::load(&options.maser_cache)?;
            report["radio_tracers"]=radio.audit(&options.maser_catalogue,options.maser_snr,options.maser_evolved,"ALL");
        }else{report["radio_tracers"]=serde_json::json!({"enabled":false});}
        if c.young.is_some() {report["young_profile"]=serde_json::json!(options.young_profile);}
        report["download_progress"] =
            serde_json::to_value(download_progress(&options.structure_work).ok())?;
        report["requested_scene"] = serde_json::json!({"sky":options.sky,"radius_pc":options.radius,"budget":options.budget,"layers":c.galaxy.as_ref().map(|_|c.layer_counts(&rows)),"eligible":eligible,"rows":rows.len(),"ids":rows.iter().map(|i|&c.stars[*i].id).collect::<Vec<_>>()});
        report["galaxy_display"] = c.galaxy_display_audit(&rows, options.sample_per_stratum);
        report["galaxy_mode"]=serde_json::json!(options.galaxy_mode);
        report["galaxy_distribution"]=serde_json::json!(if c.young.is_some(){"young_tracers"}else if c.archive.is_some(){c.archive_sampling_name()}else{options.galaxy_distribution.as_str()});
        if options.source=="galaxy-preview" && options.galaxy_mode!="stars" {
            let camera=if options.galaxy_edge_on {Camera::galaxy_edge_on()} else {Camera::galaxy_face_on()};
            let view=starmaps_app::galaxy_density::MapView {camera_rows:camera.rows,target_icrs_pc:galaxy_view::target(options.galaxy_focus_sun),scale_pc:options.radius,size:[1000.,700.],half_depth_pc:options.density_depth};
            report["galaxy_density"]=serde_json::json!({"spread_intervals":options.density_spread,"sensitivity_view":options.galaxy_mode=="uncertainty","map":starmaps_app::galaxy_density::build(c.galaxy.as_ref().unwrap(),view)});
        }
        report["density_overlay"]=serde_json::json!({"enabled":false,"coverage_overlay":false});
        if options.source=="galaxy-preview" && options.galaxy_mode=="stars" && options.density_overlay {
            let camera=if options.galaxy_edge_on {Camera::galaxy_edge_on()} else {Camera::galaxy_face_on()};
            let view=starmaps_app::galaxy_density::MapView {camera_rows:camera.rows,target_icrs_pc:galaxy_view::target(options.galaxy_focus_sun),scale_pc:options.radius,size:[1000.,700.],half_depth_pc:options.density_depth};
            report["density_overlay"]=serde_json::json!({"enabled":true,"opacity":options.density_opacity,"projection":"star_camera_perspective","units":"relative_projected_N_over_k","stars_drawn_above":true,"coverage_overlay":false,"map":starmaps_app::galaxy_overlay::build(c.galaxy.as_ref().unwrap(),view)});
        }
        report["view_scale_pc"] = serde_json::json!(options.requested_scale.unwrap_or(options.radius));
        let base=if options.source == "galaxy-preview" {
            galaxy_view::target(options.galaxy_focus_sun)
        } else {
            [0.; 3]
        };
        report["orbit_pivot_icrs_pc"]=serde_json::json!(std::array::from_fn::<_,3,_>(|i|base[i]+options.pan_pc[i]));
        report["clip_shape"]=serde_json::json!("rectangle");
        fs::write(path, serde_json::to_vec_pretty(&report)?)?;
        if c.galaxy.is_some() {
            println!(
                "Verified Rust Galaxy view: {} unique sources; {} external positions",
                c.source_rows, c.external_eligible
            );
        } else {
            println!(
                "Verified Rust load: {} | {} bright sky | {} approved 3D",
                c.id,
                c.scene_with_supplement(true, options.radius, options.budget, options.include_vbs)
                    .1,
                c.external_eligible
            );
        }
        return Ok(());
    }
    let legacy = load("legacy", &options.collection)?;
    let smoke = options.screenshot.is_some();
    let saved = Arc::new(AtomicBool::new(false));
    let flag = saved.clone();
    let native = eframe::NativeOptions {
        renderer: eframe::Renderer::Wgpu,
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([1440.0, 900.0])
            .with_active(!smoke)
            .with_window_level(if smoke {
                egui::WindowLevel::AlwaysOnBottom
            } else {
                egui::WindowLevel::Normal
            })
            .with_title(if options.extragalactic {"Starmaps — Galaxies"}else{"Starmaps"}),
        ..Default::default()
    };
    eframe::run_native(
        "Starmaps",
        if smoke {starmaps_app::native_window::background(native)} else {native},
        Box::new(move |cc| Ok(Box::new(App::new(cc, options, legacy, flag)))),
    )
    .map_err(|e| anyhow::anyhow!("GPU viewer: {e}"))?;
    ensure!(
        !smoke || saved.load(Ordering::Relaxed),
        "GPU screenshot was not captured"
    );
    Ok(())
}
fn main() {
    starmaps_app::launch_diagnostics::start();
    if let Err(error) = run() {
        starmaps_app::launch_diagnostics::event(&format!("launch_error: {error:#}"),None);
        eprintln!("Starmaps Rust: {error:#}");
        std::process::exit(1);
    }
    starmaps_app::launch_diagnostics::event("exit",None);
}

#[cfg(test)]
mod startup_tests {
    use super::*;
    fn parse(args:&[&str])->Options {
        options_from(args.iter().map(|s|s.to_string())).unwrap()
    }
    #[test]
    fn plain_launch_opens_integrated_milky_way_home() {
        let options=parse(&[]);
        assert!(options.extragalactic);
        assert_eq!(options.galaxies_catalogue,"combined");
        assert_eq!(options.galaxies_view,"map");
        assert_eq!(options.source,"legacy","Stellar view remains ready to open from Views");
    }
    #[test]
    fn explicit_stellar_sky_galaxy_and_tool_launches_keep_their_destinations() {
        for args in [vec!["--mode","stars"],vec!["--catalogue","legacy"],
            vec!["--catalogue","gaia-dr4"],vec!["--view","sky"],vec!["--gaia-diagnostics"],
            vec!["--audit","datasets/default-home-parser-only.json"]] {
            assert!(!parse(&args).extragalactic,"Changed explicit launch: {args:?}");
        }
        assert!(parse(&["--view","sky"]).sky);
        let native=parse(&["--mode","galaxies","--galaxies-catalogue","hecate"]);
        assert!(native.extragalactic);assert_eq!(native.galaxies_catalogue,"hecate");
    }
}
