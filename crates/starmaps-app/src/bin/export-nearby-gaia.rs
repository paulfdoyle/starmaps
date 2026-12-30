//! Export a bounded, verified, local Gaia subset for both galaxy viewers.
use anyhow::Result;
use starmaps_app::{
    extragalactic_nearby::{Nearby, NearbyStar, RADIUS_PC},
    gaia_core,
};
fn main() -> Result<()> {
    let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../..")
        .canonicalize()?;
    let names_path = root.join("datasets/galaxy_atlas/nearby-gaia-names.json");
    let names_bytes = std::fs::read(&names_path)?;
    let names: serde_json::Value = serde_json::from_slice(&names_bytes)?;
    anyhow::ensure!(
        names["format"] == "starmaps.gaia-name-links.v1" && names["catalogue_id"] == "gaia-dr4",
        "Unsupported Gaia name links"
    );
    let core = gaia_core::load(&root.join("data/processed/catalogue_sources.json"))?;
    let mut stars: Vec<_> = core
        .records
        .iter()
        .filter(|s| s.distance_pc <= RADIUS_PC)
        .map(|s| {
            let annotation = &names["stars"][s.source_id.to_string()];
            let strings = |key: &str| {
                annotation[key]
                    .as_array()
                    .map(|a| {
                        a.iter()
                            .filter_map(|v| v.as_str().map(str::to_owned))
                            .collect()
                    })
                    .unwrap_or_default()
            };
            NearbyStar {
                source_id: s.source_id.to_string(),
                position_pc: s.position_pc,
                distance_pc: s.distance_pc,
                g_mag: s.g_mag,
                rgb: serde_json::from_value(annotation["appearance_rgb"].clone()).unwrap_or_else(
                    |_| {
                        starmaps_app::extragalactic_nearby::photometric_rgb(
                            s.bp_mag.zip(s.rp_mag).map(|(b, r)| b - r),
                        )
                    },
                ),
                colour_source: if annotation["appearance_rgb"].is_array() {
                    "Approximate visible blackbody colour from published effective temperature"
                } else if s.bp_mag.zip(s.rp_mag).is_some() {
                    "Approximate observed colour from Gaia BP–RP; no inferred temperature"
                } else {
                    "Neutral display colour; no colour data"
                }
                .into(),
                stellar_parameters: serde_json::from_value(
                    annotation["stellar_parameters"].clone(),
                )
                .ok(),
                names: strings("names"),
                planets: strings("planets"),
                planetary_system: serde_json::from_value(annotation["planetary_system"].clone())
                    .unwrap_or_default(),
                name_source: annotation
                    .is_object()
                    .then(|| names["source"].as_str().unwrap_or("").to_owned()),
                ra_deg: Some(s.ra_deg),
                dec_deg: Some(s.dec_deg),
                bp_mag: s.bp_mag,
                rp_mag: s.rp_mag,
                parallax_mas: Some(s.parallax_mas),
                parallax_error_mas: Some(s.parallax_error_mas),
                formal_sigma_pc: Some(s.formal_sigma_pc),
                review_sigma_pc: Some(s.review_sigma_pc),
            }
        })
        .collect();
    stars.sort_by(|a, b| {
        a.distance_pc
            .total_cmp(&b.distance_pc)
            .then(a.source_id.cmp(&b.source_id))
    });
    let count = stars.len();
    let mut provenance = serde_json::to_value(&core.provenance)?;
    provenance["name_links"] = serde_json::json!({"sha256":starmaps_app::extragalactic::hash(&names_bytes),"source":names["source"],"database_manifest_sha256":names["database_manifest_sha256"]});
    let data = Nearby {
        format: "starmaps.nearby-gaia.v1".into(),
        frame: "ICRS".into(),
        epoch: "J2017.5 TCB; static catalogue positions, no propagation".into(),
        radius_pc: RADIUS_PC,
        provenance,
        stars,
    };
    let out = root.join("datasets/galaxy_atlas");
    let bytes = serde_json::to_vec(&data)?;
    std::fs::write(
        out.join("nearby-gaia-manifest.json"),
        serde_json::to_vec_pretty(
            &serde_json::json!({"format":"starmaps.nearby-gaia-manifest.v1","sha256":starmaps_app::extragalactic::hash(&bytes),"stars":count,"radius_pc":RADIUS_PC,"generator":"cargo run --release --offline -p starmaps-app --bin export-nearby-gaia","source_cache_sha256":core.provenance.cache_sha256}),
        )?,
    )?;
    std::fs::write(out.join("nearby-gaia.json"), bytes)?;
    Nearby::load(&out)?;
    println!(
        "Exported {count} verified Gaia stars within {RADIUS_PC} pc; source catalogues unchanged."
    );
    Ok(())
}
