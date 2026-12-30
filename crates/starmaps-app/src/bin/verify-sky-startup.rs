//! Read-only catalogue validation and optional regenerable cache warm-up.
use anyhow::{Context, Result, ensure};
use serde_json::json;
use std::{path::PathBuf, time::Instant};
fn main() -> Result<()> {
    let output = std::env::args_os()
        .nth(1)
        .map(PathBuf::from)
        .context("Usage: verify-sky-startup REPORT.json")?;
    let started = Instant::now();
    let data = starmaps_app::sky_layers::load(&starmaps_app::sky_layers::default_cache())?;
    ensure!(
        data.manifest["optional_sga"]["status"] == "verified",
        "SGA publication unavailable: {}",
        data.manifest["optional_sga"]
    );
    let count = |id: &str| data.objects.iter().filter(|o| o.catalogue_id == id).count();
    let object = data
        .objects
        .iter()
        .find(|o| o.catalogue_id == "sga-2020" && o.source_id == "45609")
        .context("SGA comparison galaxy missing")?;
    let report = json!({"format":"starmaps.sky-startup-verification.v1","status":"verified",
        "elapsed_ms":started.elapsed().as_millis(),"objects":data.objects.len(),"hecate_rows":count("hecate-v1.1"),
        "sga_rows":count("sga-2020"),"patterns":data.patterns.len(),"resident_bytes":data.resident_bytes,
        "sga_publication_io":data.manifest["sga_publication_io"],"optional_sga":data.manifest["optional_sga"],
        "comparison_galaxy":{"catalogue_id":object.catalogue_id,"source_id":object.source_id,"name":object.name,
            "ra_deg":object.ra_deg,"dec_deg":object.dec_deg,"distance_pc":object.distance_pc,"distance_source":object.distance_method},
        "original_catalogues_sha256":data.manifest["original_catalogues_sha256"],"source_catalogue_changes":[]});
    if let Some(parent) = output.parent() {
        std::fs::create_dir_all(parent)?;
    }
    std::fs::write(&output, serde_json::to_vec_pretty(&report)?)?;
    println!("{}", serde_json::to_string(&report)?);
    Ok(())
}
