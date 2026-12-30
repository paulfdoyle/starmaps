use anyhow::{Context, Result, bail};
use std::path::PathBuf;

fn run() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let command = args.next().context("Expected import or import-structure")?;
    if command != "import" && command != "import-structure" && command!="import-archive" {
        bail!("Usage: starmaps-catalog import|import-structure --input DIR --output DIR");
    }
    let mut input = None;
    let mut output = None;
    let mut max_regions=8usize;let mut watch_seconds=0u64;
    let mut sampling = String::from("centre-detail");
    let mut quality=starmaps_catalog::distance_quality::Filter::default();
    while let Some(flag) = args.next() {
        let value = args.next().context("Missing argument value")?;
        match flag.as_str() {
            "--max-regions"=>max_regions=value.parse()?,
            "--watch-seconds"=>watch_seconds=value.parse()?,
            "--sampling" => { anyhow::ensure!(["centre-detail", "population"].contains(&value.as_str()), "Unknown archive sampling policy"); sampling=value; },
            "--max-distance-half-width"=>quality.max_relative_half_interval=Some(value.parse()?),
            "--min-parallax-snr"=>quality.min_parallax_snr=Some(value.parse()?),
            "--input" if input.is_none() => input = Some(PathBuf::from(value)),
            "--output" if output.is_none() => output = Some(PathBuf::from(value)),
            _ => bail!("Unknown or duplicate argument: {flag}"),
        }
    }
    let input = input.context("--input required")?;
    let output = output.context("--output required")?;
    if command=="import-archive" {
        anyhow::ensure!(quality.valid(),"Invalid retention-quality thresholds");
        anyhow::ensure!(!quality.active() || sampling=="centre-detail","Retention-quality filters require centre-detail sampling");
        ensure_watch(watch_seconds)?;
        std::fs::create_dir_all(&output)?;
        // A single quality worker per preview collection bounds concurrent
        // rescans. Other samplers and Gaia acquisition use separate locks.
        let _quality_lock=if quality.active() {
            let parent=output.parent().context("Output parent required")?;
            let lock=std::fs::File::create(parent.join(".quality-watch.lock"))?;
            fs2::FileExt::try_lock_exclusive(&lock)?;
            let mut temp=tempfile::NamedTempFile::new_in(parent)?;
            serde_json::to_writer(&mut temp,&serde_json::json!({"format":"starmaps.centre-quality-worker.v1","pid":std::process::id(),"output":output.canonicalize()?,"filter":quality,"binary":std::env::current_exe()?.canonicalize()?}))?;
            temp.as_file().sync_all()?;temp.persist(parent.join(".quality-watch.json"))?;
            Some(lock)
        }else{None};
        let _watch_lock=if watch_seconds>0 {let lock=std::fs::File::create(output.join(".watch.lock"))?;fs2::FileExt::try_lock_exclusive(&lock)?;std::fs::write(output.join("watch.pid"),std::process::id().to_string())?;Some(lock)}else{None};
        loop {
            let result = if quality.active(){starmaps_catalog::archive::update_centre_quality(&input,&output,max_regions,quality)} else if sampling=="population" { starmaps_catalog::archive::update_population(&input,&output,max_regions) } else {starmaps_catalog::archive::update(&input,&output,max_regions)};
            let report=match result{
                Ok(report)=>{let p=output.join("last-error.json");if p.exists(){std::fs::remove_file(p)?;}report},
                Err(error)=>{std::fs::write(output.join("last-error.json"),serde_json::to_vec_pretty(&serde_json::json!({"status":"stopped_previous_verified_cache_retained","error":format!("{error:#}")}))?)?;return Err(error);}
            };
            println!("{}",serde_json::to_string(&report)?);
            if watch_seconds==0 {break;}
            std::thread::sleep(std::time::Duration::from_secs(watch_seconds));
        }
        return Ok(());
    }
    if command == "import-structure" {
        let (cap, reserve) = starmaps_catalog::structure::configured_preview_budget()?;
        let cache = starmaps_catalog::structure::import_completed(&input, &output, cap, reserve)?;
        let data = starmaps_catalog::structure::load_preview(&cache)?;
        println!(
            "{}",
            serde_json::to_string_pretty(
                &serde_json::json!({"cache":cache,"summary":data.summary,"sampling_progress":data.progress})
            )?
        );
        return Ok(());
    }
    let report = starmaps_catalog::import_catalogue(&input, &output)?;
    println!("{}", serde_json::to_string_pretty(&report)?);
    Ok(())
}

fn ensure_watch(seconds:u64)->Result<()> {anyhow::ensure!(seconds==0||seconds>=5,"Watch interval must be zero or at least five seconds");Ok(())}

fn main() {
    if let Err(error) = run() {
        eprintln!("Catalogue import failed: {error:#}");
        std::process::exit(1);
    }
}
