//! Native SQL access to the verified scientific catalogue store.
use anyhow::Result;
use duckdb::{Connection,Config,AccessMode,params};
use serde::Serialize;
use std::path::Path;

#[derive(Debug,Serialize)]
pub struct StarRow {
    pub catalogue_id:String,
    pub source_id:String,
    pub ra_deg:Option<f64>,
    pub dec_deg:Option<f64>,
    pub native_spectral_type:Option<String>,
    pub spectral_group:Option<String>,
    pub spectral_type_source:Option<String>,
    pub spectral_type_quality:Option<String>,
    pub linked_planet_count:i64,
}

/// A fixed parameterized query; catalogue release is part of every identity.
pub fn query(path:&Path,catalogue:&str,spectral:Option<&str>,hosts:bool,limit:usize)->Result<Vec<StarRow>> {
    let c=Connection::open_with_flags(path,Config::default().access_mode(AccessMode::ReadOnly)?)?;
    let mut statement=c.prepare("SELECT catalogue_id,CAST(source_id AS VARCHAR),ra_deg,dec_deg,native_spectral_type,spectral_group,spectral_type_source,spectral_type_quality,linked_planet_count FROM objects WHERE catalogue_id=? AND (? IS NULL OR coalesce(spectral_group,'UNKNOWN')=?) AND (NOT ? OR linked_planet_count>0) ORDER BY source_id LIMIT ?")?;
    let rows=statement.query_map(params![catalogue,spectral,spectral,hosts,limit as i64],|r|Ok(StarRow {
        catalogue_id:r.get(0)?,source_id:r.get(1)?,ra_deg:r.get(2)?,dec_deg:r.get(3)?,native_spectral_type:r.get(4)?,spectral_group:r.get(5)?,spectral_type_source:r.get(6)?,spectral_type_quality:r.get(7)?,linked_planet_count:r.get(8)?,
    }))?;
    Ok(rows.collect::<duckdb::Result<Vec<_>>>()?)
}
