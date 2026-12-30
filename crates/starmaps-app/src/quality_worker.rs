//! One bounded native quality-retention worker; no Python or network calls.
use anyhow::{Context, Result, ensure};
use fs2::FileExt;
use std::{fs::{self, File, OpenOptions}, path::{Path,PathBuf}, process::{Command,Stdio}, thread, time::Duration};
use crate::distance_quality::Filter;

pub fn cache_for(parent:&Path,filter:Filter)->Result<PathBuf> {
    Ok(parent.join(starmaps_catalog::archive::quality_cache_name(filter)?))
}
fn held(path:&Path)->Result<bool> {
    let lock=File::options().read(true).write(true).create(true).truncate(false).open(path)?;
    match lock.try_lock_exclusive() {
        Ok(())=>{FileExt::unlock(&lock)?;Ok(false)},
        Err(e) if e.kind()==std::io::ErrorKind::WouldBlock=>Ok(true),
        Err(e)=>Err(e.into()),
    }
}
pub fn ensure_worker(repository:&Path,output:&Path,filter:Filter)->Result<()> {
    ensure!(filter.active() && filter.valid(),"Active valid retention cuts required");
    let parent=output.parent().context("Quality output parent required")?;
    fs::create_dir_all(parent)?;
    let gate=File::options().read(true).write(true).create(true).truncate(false).open(parent.join(".quality-handoff.lock"))?;
    gate.try_lock_exclusive().context("Another viewer is updating the quality sample")?;
    let lock=parent.join(".quality-watch.lock");
    let owner_path=parent.join(".quality-watch.json");
    let binary=std::env::current_exe()?.with_file_name("starmaps-catalog").canonicalize().context("Build starmaps-catalog alongside the viewer")?;
    if held(&lock)? {
        let owner:serde_json::Value=serde_json::from_slice(&fs::read(&owner_path)?)?;
        ensure!(owner["format"]=="starmaps.centre-quality-worker.v1","Unknown quality worker owner");
        if owner["output"].as_str()==output.to_str() && serde_json::from_value::<Filter>(owner["filter"].clone())?==filter {return Ok(());}
        let pid=owner["pid"].as_u64().context("Missing quality worker PID")?;
        ensure!(pid>1 && pid<=u32::MAX as u64,"Invalid quality worker PID");
        ensure!(owner["binary"].as_str()==binary.to_str(),"Quality worker belongs to another binary");
        let command=Command::new("ps").args(["-p",&pid.to_string(),"-o","command="]).output()?;
        let command=String::from_utf8(command.stdout)?;
        let owned_output=owner["output"].as_str().context("Missing quality output")?;
        ensure!(command.starts_with(binary.to_str().context("Non-UTF8 binary")?) && command.contains(" import-archive ") && command.contains(owned_output)
            && (command.contains(" --max-distance-half-width ") || command.contains(" --min-parallax-snr ")),"Refusing to stop a process without matching native quality-worker identity");
        ensure!(Command::new("kill").args(["-TERM",&pid.to_string()]).status()?.success(),"Could not stop previous quality worker");
        for _ in 0..100 {if !held(&lock)? {break;}thread::sleep(Duration::from_millis(100));}
        ensure!(!held(&lock)?,"Previous quality worker still owns its lock");
    }
    fs::create_dir_all(output)?;
    let log=OpenOptions::new().create(true).append(true).open(output.join("worker.log"))?;
    let mut command=Command::new(&binary);
    command.current_dir(repository).args(["import-archive","--sampling","centre-detail","--input"])
        .arg(repository.join("data/raw/candidates/gaia-archive-v1")).arg("--output").arg(output)
        .args(["--max-regions","16","--watch-seconds","5"]);
    if let Some(value)=filter.max_relative_half_interval {command.arg("--max-distance-half-width").arg(value.to_string());}
    if let Some(value)=filter.min_parallax_snr {command.arg("--min-parallax-snr").arg(value.to_string());}
    let mut child=command.stdin(Stdio::null()).stdout(Stdio::from(log.try_clone()?)).stderr(Stdio::from(log)).spawn()?;
    for _ in 0..50 {
        ensure!(child.try_wait()?.is_none(),"Native quality worker stopped; inspect its log");
        if held(&lock)? {
            if let Ok(bytes)=fs::read(&owner_path) {
                let owner:serde_json::Value=serde_json::from_slice(&bytes)?;
                if owner["pid"].as_u64()==Some(child.id() as u64) {
                    thread::spawn(move||{let _=child.wait();});
                    return Ok(());
                }
            }
        }
        thread::sleep(Duration::from_millis(100));
    }
    thread::spawn(move||{let _=child.wait();});
    anyhow::bail!("Quality worker has not published its ownership yet")
}
