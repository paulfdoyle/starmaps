use anyhow::{Context,Result};
use std::path::PathBuf;
fn main()->Result<()> {
    let mut args=std::env::args().skip(1);let mut db=None;let mut catalogue="gaia-dr4".to_string();let mut spectral=None;let mut hosts=false;let mut limit=100;
    while let Some(flag)=args.next() {
        if flag=="--planet-hosts" {hosts=true;continue;}
        let value=args.next().context("Missing argument value")?;
        match flag.as_str() {"--db"=>db=Some(PathBuf::from(value)),"--catalogue"=>catalogue=value,"--star-type"=>spectral=Some(value),"--limit"=>limit=value.parse()?,_=>anyhow::bail!("Unknown argument {flag}")}
    }
    println!("{}",serde_json::to_string_pretty(&starmaps_db::query(&db.context("--db required")?,&catalogue,spectral.as_deref(),hosts,limit)?)?);Ok(())
}
