//! Compare complete render selections through the production Rust reader.
use anyhow::{Context, Result, ensure};
use serde_json::json;
use sha2::{Digest, Sha256};
use starmaps_app::extragalactic_catalogue::{self as catalogue, Filter};
use std::{path::Path, sync::atomic::AtomicBool};

fn verify(path: &Path) -> Result<serde_json::Value> {
    let registry = catalogue::index(path)?;
    let cancel = AtomicBool::new(false);
    let mut result = serde_json::Map::new();
    for source in registry.collections {
        eprintln!("Reading {}: {} records", source.source, source.records);
        let data = catalogue::load_for_view(&source, &cancel)?;
        let mut views = vec![];
        for sky in [false, true] {
            let selection = catalogue::select_for_view(
                &data,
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
        // Exercise random-access cold pages, including the end of each source.
        for i in [0, data.len() / 2, data.len().saturating_sub(1)] {
            data.row(i)?;
        }
        result.insert(
            source.source.clone(),
            json!({"records":data.len(),"views":views}),
        );
        eprintln!(
            "Verified {} sky/map selection and cold detail reads",
            source.source
        );
    }
    Ok(result.into())
}
fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    ensure!(
        args.len() == 3,
        "Usage: verify-render-cache PREPARED_INDEX ORIGINAL_INDEX REPORT_JSON"
    );
    let prepared = verify(Path::new(&args[0]))?;
    let original = verify(Path::new(&args[1]))?;
    ensure!(
        prepared == original,
        "Native counts, selection indices or GPU coordinates differ"
    );
    let report = json!({"equivalent_counts_indices_and_gpu_bytes":true,"prepared_index":args[0],
        "prepared_index_sha256":format!("{:x}",Sha256::digest(std::fs::read(&args[0])?)),
        "original_index":args[1],"collections":prepared});
    std::fs::write(
        &args[2],
        serde_json::to_vec_pretty(&report).context("Serialize verification")?,
    )?;
    println!("All source records, sky/map selections and cold pages verified");
    Ok(())
}
