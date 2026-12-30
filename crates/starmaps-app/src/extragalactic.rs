//! External galaxies in Mpc, deliberately separate from stellar catalogues in pc.
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use sha2::{Digest, Sha256};
use starmaps_core::{icrs_direction, Camera};
use std::{
    collections::HashSet,
    fs,
    path::{Component, Path},
};

pub const CREDIT: &str = "Legacy Surveys / D. Lang (Perimeter Institute)";
pub const POLICY: &str = "https://www.legacysurvey.org/acknowledgment/";
pub const THUMB_SIZE: u32 = 128;

#[derive(Clone, Debug, Default, Deserialize, Serialize)]
#[serde(default)]
pub struct Classification {
    pub code: String,
    pub display: String,
    pub bar: String,
    pub ring: String,
    pub source: String,
    pub source_url: String,
    pub hecate_t: Option<f64>,
    pub uncertain: bool,
}
#[derive(Clone, Debug, Default, Deserialize, Serialize)]
#[serde(default)]
pub struct Orientation {
    pub inclination_deg: Option<f64>,
    pub position_angle_deg: Option<f64>,
    pub limitations: String,
}
#[derive(Clone, Debug, Default, Deserialize, Serialize)]
#[serde(default)]
pub struct Observation {
    pub id: String,
    pub title: String,
    pub band: String,
    pub path: String,
    pub url: String,
    pub source_page: String,
    pub sha256: String,
    pub credit: String,
    pub policy_url: String,
    pub license_url: String,
    pub license_label: String,
    pub coverage: String,
    pub width: u32,
    pub height: u32,
}
#[derive(Clone, Debug, Default, Deserialize, Serialize)]
#[serde(default)]
pub struct Reference {
    pub title: String,
    pub url: String,
}
#[derive(Clone, Debug, Default, Deserialize, Serialize)]
#[serde(default)]
pub struct Details {
    pub aliases: Vec<String>,
    pub description: String,
    pub classification: Classification,
    pub orientation: Orientation,
    pub observations: Vec<Observation>,
    pub references: Vec<Reference>,
    pub image_model: Option<crate::extragalactic_mesh::Specification>,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Galaxy {
    pub pgc: u64,
    pub name: String,
    pub display_name: String,
    pub ra_deg: f64,
    pub dec_deg: f64,
    pub distance_mpc: f64,
    pub distance_lo68_mpc: Option<f64>,
    pub distance_hi68_mpc: Option<f64>,
    pub distance_method: String,
    pub distance_measurements: u64,
    pub semi_major_arcmin: f64,
    pub physical_diameter_kpc: f64,
    pub morphology: String,
    pub b_mag: f64,
    pub x_mpc: f64,
    pub y_mpc: f64,
    pub z_mpc: f64,
    pub native_json: String,
    pub image_path: String,
    pub image_sha256: String,
    pub image_url: String,
    pub fov_deg: f64,
    pub credit: String,
    pub policy_url: String,
    #[serde(default)]
    pub details: Details,
}
impl Galaxy {
    pub fn position(&self) -> [f64; 3] {
        [self.x_mpc, self.y_mpc, self.z_mpc]
    }
    pub fn direction(&self) -> [f64; 3] {
        self.position().map(|v| v / self.distance_mpc)
    }
    pub fn matches(&self, query: &str, kind: &str, max_distance: f64) -> bool {
        self.distance_mpc <= max_distance
            && (kind == "All" || self.morphology == kind)
            && (query.is_empty()
                || format!(
                    "{} {} PGC {} {}",
                    self.name,
                    self.display_name,
                    self.pgc,
                    self.details.aliases.join(" ")
                )
                .to_lowercase()
                .contains(query))
    }
    fn validate(&self) -> Result<()> {
        let direction = icrs_direction(Some(self.ra_deg), Some(self.dec_deg))
            .context("Invalid galaxy direction")?;
        ensure!(
            self.distance_mpc.is_finite() && self.distance_mpc > 0.,
            "Missing/invalid galaxy distance"
        );
        for i in 0..3 {
            ensure!(
                self.position()[i].is_finite()
                    && (self.position()[i] - direction[i] * self.distance_mpc).abs() < 1e-8,
                "Galaxy Mpc/coordinate mismatch"
            );
        }
        ensure!(
            self.fov_deg.is_finite() && self.fov_deg > 0. && self.fov_deg < 180.,
            "Invalid image FOV"
        );
        ensure!(
            self.semi_major_arcmin.is_finite() && self.semi_major_arcmin > 0.,
            "Invalid galaxy size"
        );
        ensure!(
            matches!(self.distance_method.as_str(), "N" | "C" | "Cv" | "Z" | "Zv"),
            "Unknown distance method"
        );
        let native: Value = serde_json::from_str(&self.native_json)?;
        ensure!(
            native["PGC"].as_str().and_then(|v| v.parse::<u64>().ok()) == Some(self.pgc),
            "Changed PGC identity"
        );
        for (key, value) in [
            ("RA", self.ra_deg),
            ("DEC", self.dec_deg),
            ("D", self.distance_mpc),
        ] {
            ensure!(
                native[key].as_str().and_then(|v| v.parse::<f64>().ok()) == Some(value),
                "Changed native {key}"
            );
        }
        ensure!(
            !self.credit.trim().is_empty() && self.policy_url.starts_with("https://"),
            "Missing image attribution"
        );
        ensure!(
            valid_image_source(&self.image_url),
            "Unexpected image source"
        );
        for value in [
            self.details.orientation.inclination_deg,
            self.details.orientation.position_angle_deg,
        ]
        .into_iter()
        .flatten()
        {
            ensure!(
                value.is_finite() && (0. ..=360.).contains(&value),
                "Invalid model orientation"
            );
        }
        Ok(())
    }
}
#[derive(Deserialize)]
struct Export {
    metadata: Value,
    galaxies: Vec<Galaxy>,
}
pub struct Thumbnail {
    pub rgba: Vec<u8>,
    pub original_jpeg: Vec<u8>,
}
pub struct Photo {
    pub record: Observation,
    pub jpeg: Vec<u8>,
}
pub struct Collection {
    pub rows: Vec<Galaxy>,
    pub images: Vec<Thumbnail>,
    pub metadata: Value,
    pub export_sha256: String,
    pub observations: Vec<Vec<Photo>>,
    pub models: Vec<Vec<crate::extragalactic_model::Particle>>,
    pub guides: Vec<Option<crate::extragalactic_mesh::Guide>>,
}
/// Read one attributed prepared model without opening any other galaxy image.
/// The integrated map uses this only when that galaxy is resolved on screen.
pub fn load_single_guide(root:&Path,pgc:u64)->Result<(Galaxy,crate::extragalactic_mesh::Guide)> {
    let manifest:Value=serde_json::from_slice(&fs::read(root.join("manifest.json"))?)?;
    let bytes=fs::read(root.join("galaxies.json"))?;
    ensure!(bytes.len()<16*1024*1024&&manifest["json_sha256"].as_str()==Some(hash(&bytes).as_str()),"Prepared galaxy publication changed");
    let export:Export=serde_json::from_slice(&bytes)?;
    let galaxy=export.galaxies.into_iter().find(|g|g.pgc==pgc).context("No prepared model for requested galaxy")?;
    galaxy.validate()?;
    let spec=galaxy.details.image_model.as_ref().context("No observed model guide")?;
    ensure!(galaxy.details.observations.iter().any(|o|o.sha256==spec.source_image_sha256&&o.path==spec.texture.rgb_path
        &&valid_image_source(&o.url)&&!o.credit.is_empty()&&o.policy_url.starts_with("https://")),"Model source is not an attributed observation");
    let guide=crate::extragalactic_mesh::load(root,spec)?;
    Ok((galaxy,guide))
}
fn valid_image_source(url: &str) -> bool {
    [
        "https://www.legacysurvey.org/viewer/jpeg-cutout?",
        "https://cdn.eso.org/images/screen/",
        "https://cdn.esahubble.org/archives/images/screen/",
        "https://alasky.cds.unistra.fr/hips-image-services/hips2fits?",
    ]
    .iter()
    .any(|prefix| url.starts_with(prefix))
}
pub fn hash(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
pub fn image_path(root: &Path, relative: &str) -> Result<std::path::PathBuf> {
    let path = Path::new(relative);
    ensure!(
        path.starts_with("images")
            && path.extension().is_some_and(|e| e == "jpg")
            && path.components().all(|c| matches!(c, Component::Normal(_))),
        "Unsafe image path"
    );
    let target = root.join(path).canonicalize()?;
    ensure!(
        target.starts_with(root.join("images").canonicalize()?),
        "Image escaped collection"
    );
    Ok(target)
}
pub fn load(root: &Path) -> Result<Collection> {
    let manifest: Value = serde_json::from_slice(&fs::read(root.join("manifest.json"))?)?;
    let bytes = fs::read(root.join("galaxies.json"))?;
    ensure!(bytes.len() < 16 * 1024 * 1024, "Galaxy export too large");
    let digest = hash(&bytes);
    if let Some(expected) = manifest["json_sha256"].as_str() {
        ensure!(digest == expected, "Galaxy export checksum mismatch");
    }
    let export: Export = serde_json::from_slice(&bytes)?;
    let count = export.galaxies.len();
    ensure!(
        (1..=1000).contains(&count)
            && export.metadata["count"].as_u64() == Some(count as u64)
            && manifest["count"].as_u64() == Some(count as u64),
        "Galaxy collection count mismatch"
    );
    ensure!(
        export.metadata["created_at"] == manifest["created_at"]
            && export.metadata["catalogue"] == manifest["catalogue"],
        "Galaxy publication in progress; previous view retained"
    );
    ensure!(
        export.metadata["schema_version"] == 1 && export.metadata["catalogue"]["name"] == "HECATE",
        "Unsupported galaxy catalogue"
    );
    ensure!(
        export.metadata["coordinates"]
            .as_str()
            .is_some_and(|v| v.contains("Mpc") && v.contains("J2000")),
        "Galaxy coordinate units/frame absent"
    );
    let mut identities = HashSet::new();
    let mut images = Vec::with_capacity(count);
    let mut observations = Vec::with_capacity(count);
    for row in &export.galaxies {
        row.validate()?;
        ensure!(identities.insert(row.pgc), "Duplicate PGC identity");
        let path = image_path(root, &row.image_path)?;
        ensure!(
            fs::metadata(&path)?.len() <= 4 * 1024 * 1024,
            "Galaxy image too large"
        );
        let original_jpeg = fs::read(path)?;
        ensure!(
            hash(&original_jpeg) == row.image_sha256,
            "Galaxy image checksum mismatch: PGC {}",
            row.pgc
        );
        let image = image::load_from_memory_with_format(&original_jpeg, image::ImageFormat::Jpeg)?;
        ensure!(
            image.width() == 512 && image.height() == 512,
            "Wrong image dimensions"
        );
        let mut thumb = image
            .resize_exact(
                THUMB_SIZE,
                THUMB_SIZE,
                image::imageops::FilterType::Triangle,
            )
            .into_rgba8();
        for (x, y, pixel) in thumb.enumerate_pixels_mut() {
            let r = ((x as f32 - 63.5).powi(2) + (y as f32 - 63.5).powi(2)).sqrt() / 63.5;
            pixel.0[3] = ((1. - ((r - 0.65) / 0.34).clamp(0., 1.)) * 255.) as u8;
        }
        images.push(Thumbnail {
            rgba: thumb.into_raw(),
            original_jpeg,
        });
        let mut photos = Vec::new();
        ensure!(
            row.details.observations.len() <= 8,
            "Too many observations for one galaxy"
        );
        for record in &row.details.observations {
            ensure!(
                valid_image_source(&record.url)
                    && !record.credit.is_empty()
                    && record.policy_url.starts_with("https://"),
                "Invalid observation source/credit"
            );
            let path = image_path(root, &record.path)?;
            ensure!(
                fs::metadata(&path)?.len() <= 4 * 1024 * 1024,
                "Observation too large"
            );
            let jpeg = fs::read(path)?;
            ensure!(
                hash(&jpeg) == record.sha256,
                "Observation checksum mismatch: {}",
                record.id
            );
            let decoded = image::load_from_memory_with_format(&jpeg, image::ImageFormat::Jpeg)?;
            ensure!(
                (decoded.width(), decoded.height()) == (record.width, record.height)
                    && decoded.width().max(decoded.height()) <= 2048,
                "Observation dimension mismatch"
            );
            photos.push(Photo {
                record: record.clone(),
                jpeg,
            });
        }
        observations.push(photos);
    }
    let mut guides = Vec::with_capacity(count);
    for row in &export.galaxies {
        let guide = if let Some(spec) = &row.details.image_model {
            ensure!(
                row.details.observations.iter().any(
                    |o| o.sha256 == spec.source_image_sha256 && o.path == spec.texture.rgb_path
                ),
                "Model source is not an attributed observation"
            );
            Some(crate::extragalactic_mesh::load(root, spec)?)
        } else {
            None
        };
        guides.push(guide);
    }
    let models = export
        .galaxies
        .iter()
        .enumerate()
        .map(|(i, g)| {
            if let Some(guide) = &guides[i] {
                crate::extragalactic_model::from_image(
                    g,
                    &guide.preview,
                    &guide.preview_rgba,
                    [THUMB_SIZE as usize; 2],
                    crate::extragalactic_model::OVERVIEW_BASE_POINTS,
                )
            } else {
                Vec::new() // Missing image guides remain catalogue markers, without procedural shapes.
            }
        })
        .collect();
    Ok(Collection {
        rows: export.galaxies,
        images,
        metadata: export.metadata,
        export_sha256: digest,
        observations,
        models,
        guides,
    })
}
impl Collection {
    pub fn audit(&self) -> Value {
        serde_json::json!({"mode":"galaxies","objects":self.rows.len(),"verified_images":self.images.len(),
            "units":"Mpc","frame":"equatorial J2000 approximated ICRS","export_sha256":self.export_sha256,
            "stellar_records":0,"distance_range_mpc":[self.rows.iter().map(|r|r.distance_mpc).fold(f64::INFINITY,f64::min),self.rows.iter().map(|r|r.distance_mpc).fold(0.,f64::max)],
            "image_credit":"Per-image attribution retained; Legacy Surveys, CDS DSS2, ESO and ESA/Hubble", "verified_observations":self.observations.iter().map(Vec::len).sum::<usize>(),
            "models":self.models.len(),"model_status":"Photo-coloured volumetric points; continuous disc thickness and rounded bulge are illustrative, not measured stars or N-body dynamics",
            "image_guided_models":self.guides.iter().filter(|g|g.is_some()).count(),
            "photographs":"2D observed images in the inspector; no reconstruction of unobserved far sides","metadata":self.metadata})
    }
}
pub fn project(
    camera: &Camera,
    position: [f64; 3],
    target: [f64; 3],
    size: [f64; 2],
    scale_mpc: f64,
) -> Option<[f64; 2]> {
    if !scale_mpc.is_finite() || scale_mpc <= 0. {
        return None;
    }
    camera.external_about(position, target, size, scale_mpc)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn galaxy_mpc_camera_has_no_stellar_radius_cutoff() {
        let camera = Camera::north_up(180., 25.);
        assert_eq!(
            project(&camera, [40., 20., 10.], [40., 20., 10.], [1000., 800.], 2.),
            Some([500., 400.])
        );
        assert!(project(&camera, [0.; 3], [0.; 3], [1000., 800.], 80.).is_some());
        assert!(project(&camera, [0.; 3], [0.; 3], [1000., 800.], 0.).is_none());
    }
    #[test]
    fn prepared_galaxies_are_not_stars_and_images_are_verified() {
        let root = crate::repository().join("datasets/galaxy_atlas");
        if !root.join("manifest.json").exists() {
            return;
        }
        let data = load(&root).unwrap();
        assert!(data.rows.len() >= 100);
        assert_eq!(data.rows.len(), data.images.len());
        assert_eq!(data.audit()["stellar_records"], 0);
        assert!(image_path(&root, "images/../../Cargo.toml").is_err());
        let mut changed = data.rows[0].clone();
        changed.distance_mpc *= 1_000_000.;
        assert!(changed.validate().is_err());
        changed = data.rows[0].clone();
        changed.pgc += 1;
        assert!(changed.validate().is_err());
    }
}
