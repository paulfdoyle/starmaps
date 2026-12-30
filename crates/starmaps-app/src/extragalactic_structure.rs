//! Independent stellar tracers, never a reconstructed mesh or complete census.
use anyhow::{Context, Result, ensure};
use serde::Deserialize;
use std::{collections::{BTreeMap, HashSet}, fs, path::Path};

pub const FORMAT: &str = "starmaps.galaxy-structure-evidence.v1";
/// Rounded present-day comoving particle-horizon reference, not a catalogue cut.
pub const OBSERVABLE_RADIUS_GLY: f64 = 46.5;
pub const MPC_TO_GLY: f64 = 0.0032615637771674333;
pub const OBSERVABLE_RADIUS_MPC: f64 = OBSERVABLE_RADIUS_GLY / MPC_TO_GLY;
pub const UNIVERSE_SOURCE: &str = "https://nepp.nasa.gov/docs/etw/2022/13-JUN-MON/1055-Geithner-v3-20220009134.pdf";

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all="snake_case")]
pub enum Method { Geometric, StandardCandle }
#[derive(Clone, Debug, Deserialize)]
pub struct Point {
    pub id: String,
    pub host: String,
    pub source: String,
    pub method: Method,
    pub ra_deg: f64,
    pub dec_deg: f64,
    pub distance_mpc: f64,
    pub error_mpc: f64,
    pub xyz_mpc: [f64;3],
    pub eligible: bool,
}
#[derive(Default, Debug)]
pub struct Data {
    pub rows: Vec<Point>,
    pub counts: BTreeMap<String,usize>,
}
#[derive(Deserialize)]
struct Export { format: String, coordinate_frame: String, units: String, rows: Vec<Point> }
impl Point {
    fn validate(&self) -> Result<()> {
        let d=starmaps_core::icrs_direction(Some(self.ra_deg),Some(self.dec_deg))
            .context("Invalid tracer sky position")?;
        ensure!(matches!(self.host.as_str(),"MW"|"LMC"|"SMC"|"MBR")
            && matches!(self.source.as_str(),"skowron2025"|"reid2019"|"vera2020"|"ogle-cepheids-2016"|"ogle-rrlyrae-2017")
            && self.distance_mpc.is_finite() && self.distance_mpc>0.
            && self.error_mpc.is_finite() && self.error_mpc>0.
            && (0..3).all(|k|self.xyz_mpc[k].is_finite()
                && (self.xyz_mpc[k]-d[k]*self.distance_mpc).abs()<1e-10),
            "Invalid tracer identity, units or unchanged radial placement");
        ensure!((self.method==Method::Geometric)==matches!(self.source.as_str(),"reid2019"|"vera2020"),
            "A calibrated stellar distance cannot be labelled geometric");
        Ok(())
    }
}
pub fn load(root: &Path) -> Result<Data> {
    let manifest:serde_json::Value=serde_json::from_slice(&fs::read(root.join("manifest.json"))?)?;
    ensure!(manifest["format"]==FORMAT && manifest["status"]=="verified" && manifest["file"]=="tracers.json", "Unsupported 3D tracer publication");
    let path=root.join("tracers.json");
    ensure!(fs::metadata(&path)?.len()<24*1024*1024,"3D tracer publication exceeds budget");
    crate::check_hash(&path,manifest["sha256"].as_str().context("Missing tracer hash")?)?;
    let export:Export=serde_json::from_slice(&fs::read(path)?)?;
    ensure!(export.format==FORMAT && export.units=="Mpc" && export.coordinate_frame=="ICRS"
        && export.rows.len()==manifest["rows"].as_u64().unwrap_or(0) as usize
        && export.rows.len()<=40_000,"Tracer metadata or row count changed");
    let mut ids=HashSet::new();let mut counts=BTreeMap::new();let mut all=BTreeMap::new();
    for r in &export.rows {
        r.validate()?;
        ensure!(ids.insert((&r.source,&r.id)),"Duplicate publication identity");
        *all.entry(r.source.clone()).or_insert(0usize)+=1;
        if r.eligible {*counts.entry(r.source.clone()).or_insert(0usize)+=1;}
    }
    ensure!(serde_json::to_value(&counts)?==manifest["eligible_counts"] && serde_json::to_value(&all)?==manifest["source_counts"],"Tracer selection changed");
    Ok(Data{rows:export.rows,counts})
}
impl Data {
    pub fn bytes(&self)->usize {self.rows.capacity()*std::mem::size_of::<Point>()
        +self.rows.iter().map(|p|p.id.capacity()+p.host.capacity()+p.source.capacity()).sum::<usize>()}
    pub fn host_count(&self,host:&str,rr:bool)->usize {self.rows.iter().filter(|p|
        p.eligible&&p.host==host&&(rr||p.source!="ogle-rrlyrae-2017")).count()}
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn published_tracers_are_unshifted_and_distance_methods_are_distinct() {
        let root=crate::repository().join("datasets/galaxy-structure-evidence/processed/v1");
        let data=load(&root).unwrap();
        assert_eq!(data.rows.iter().filter(|p|p.source=="ogle-cepheids-2016").count(),8885);
        assert_eq!(data.rows.iter().filter(|p|p.source=="ogle-rrlyrae-2017").count(),22859);
        assert!(data.host_count("LMC",false)>4000 && data.host_count("SMC",false)>4500);
        assert!(data.rows.iter().filter(|p|p.method==Method::Geometric&&p.eligible).count()>=168);
        assert!(data.bytes()<12*1024*1024);
        let mut bad=data.rows[0].clone();bad.xyz_mpc[0]+=0.01;assert!(bad.validate().is_err());
        let mut bad=data.rows[0].clone();bad.method=Method::Geometric;assert!(bad.validate().is_err());
    }
    #[test]
    fn horizon_reference_has_distinct_radius_and_diameter() {
        assert!((OBSERVABLE_RADIUS_MPC*MPC_TO_GLY-46.5).abs()<1e-12);
        assert!((2.*OBSERVABLE_RADIUS_MPC*MPC_TO_GLY-93.).abs()<1e-12);
        assert!(OBSERVABLE_RADIUS_MPC>14_000.&&OBSERVABLE_RADIUS_MPC<14_500.);
    }
}

/// A literature-constrained orientation with an explicitly illustrative thickness.
/// These are modelled light distributions, never per-star distance measurements.
#[derive(Clone, Copy, Debug)]
pub struct Disc {
    pub name:&'static str, pub inclination_deg:f64, pub pa_deg:f64, pub source:&'static str,
}
pub fn disc(pgc:u64)->Option<Disc> {
    match pgc {
        2557=>Some(Disc{name:"M31 / Andromeda",inclination_deg:77.,pa_deg:38.,
            source:"https://arxiv.org/abs/0909.3846"}),
        5818=>Some(Disc{name:"M33 / Triangulum",inclination_deg:54.,pa_deg:22.,
            source:"https://arxiv.org/abs/1409.2665"}),
        _=>None,
    }
}
impl Disc {
    pub fn mean_depth(self,base:[f64;3],ra:f64,dec:f64)->f64 {
        let(a,d,p)=(ra.to_radians(),dec.to_radians(),self.pa_deg.to_radians());
        let east=[-a.sin(),a.cos(),0.];let north=[-d.sin()*a.cos(),-d.sin()*a.sin(),d.cos()];
        (0..3).map(|k|base[k]*(east[k]*p.cos()-north[k]*p.sin())).sum::<f64>()*self.inclination_deg.to_radians().tan()
    }
    pub fn depth(self,base:[f64;3],line:[f64;3],ra:f64,dec:f64,normal:f64)->f64 {
        let los=(0..3).map(|k|base[k]*line[k]).sum::<f64>();
        let projected_r2=base.iter().map(|v|v*v).sum::<f64>()-los*los;
        // Thickness and central rounding are deliberately bounded assumptions;
        // the orientation is constrained by published kinematics. No unseen arms.
        let sigma=0.025+0.08*(-projected_r2.max(0.)/0.18_f64.powi(2)).exp();
        (self.mean_depth(base,ra,dec).clamp(-1.25,1.25)+normal.clamp(-2.5,2.5)*sigma).clamp(-1.5,1.5)
    }
}
