//! Warm and verify the disposable local GLADE index against the complete
//! production render proof, including on-demand reads of original metadata.
use anyhow::{Context, Result, ensure};
use serde_json::json;
use sha2::{Digest, Sha256};
use starmaps_app::extragalactic_catalogue::{self as catalogue, Filter};
use std::{sync::atomic::AtomicBool, time::Instant};
fn main() -> Result<()> {
    let report = std::env::args()
        .nth(1)
        .context("Usage: verify-galaxy-index REPORT_JSON")?;
    let source = catalogue::index(&catalogue::default_index())?
        .collections
        .into_iter()
        .find(|s| s.source == "glade")
        .context("No GLADE catalogue")?;
    let cancel = AtomicBool::new(false);
    let started = Instant::now();
    let original = catalogue::load_for_view(&source, &cancel)?;
    let initial_seconds = started.elapsed().as_secs_f64();
    let rows = [0, original.len() / 2, original.len() - 1].map(|i| original.row(i).unwrap());
    drop(original);
    let started = Instant::now();
    let cached = catalogue::load_for_view(&source, &cancel)?;
    let cached_seconds = started.elapsed().as_secs_f64();
    let initial_audit = cached.memory_audit();
    ensure!(
        initial_audit["local_numeric_cache"] == true && initial_audit["open_verified_parts"] == 0,
        "Local numeric index did not load independently of cold metadata"
    );
    let proof: serde_json::Value = serde_json::from_slice(&std::fs::read(
        catalogue::default_index()
            .parent()
            .unwrap()
            .join("compression-rust.json"),
    )?)?;
    let mut views = vec![];
    for sky in [false, true] {
        let selection = catalogue::select_for_view(
            &cached,
            &Filter {
                sky,
                ..Filter::default()
            },
            &cancel,
        )?;
        let mut indices = Sha256::new();
        for i in &selection.indices {
            indices.update(i.to_le_bytes());
        }
        views.push(json!({"sky":sky,"matched":selection.matched,"held":selection.held,
            "eligible":selection.indices.len(),"gpu_sha256":format!("{:x}",Sha256::digest(&selection.gpu_bytes)),
            "indices_sha256":format!("{:x}",indices.finalize())}));
    }
    ensure!(
        json!(views) == proof["collections"]["glade"]["views"],
        "Full numeric/GPU selection differs from original catalogue proof"
    );
    for (i, expected) in [0, cached.len() / 2, cached.len() - 1]
        .into_iter()
        .zip(rows)
    {
        let row = cached.row(i)?;
        ensure!(
            row.id == expected.id
                && row.name == expected.name
                && row.aliases == expected.aliases
                && row.source_row == expected.source_row
                && row.redshift.to_bits() == expected.redshift.to_bits()
                && row.magnitude.to_bits() == expected.magnitude.to_bits(),
            "Cold original metadata changed"
        );
    }
    let result = json!({"all_23181758_records_available":cached.len()==23_181_758,
        "all_sky_map_indices_and_gpu_bytes_equal_original_proof":true,
        "source_generation":source.generation(),"source_parts":source.parts.len(),
        "initial_load_seconds":initial_seconds,"local_numeric_load_seconds":cached_seconds,
        "before_cold_details":initial_audit,"after_cold_details":cached.memory_audit(),"views":views});
    std::fs::write(&report, serde_json::to_vec_pretty(&result)?)?;
    println!(
        "Verified all {} records; local load {:.3}s; cold Samsung_T5 metadata available; {}",
        cached.len(),
        cached_seconds,
        report
    );
    Ok(())
}
