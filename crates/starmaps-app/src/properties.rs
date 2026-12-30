//! Verified native annotations; absence means unknown, never a colour-derived type.
use anyhow::{Context,Result,ensure};
use arrow_array::{Array,Int64Array,RecordBatch,StringArray};
use parquet::arrow::arrow_reader::ParquetRecordBatchReaderBuilder;
use serde::Serialize;
use std::{collections::HashMap,fs::{self,File},path::Path};
use starmaps_catalog::sha256_file;

#[derive(Debug,Serialize)]
pub struct Tag {
    pub native_type:Option<String>,pub group:Option<String>,pub type_source:Option<String>,
    pub quality_flag:Option<String>,pub linked_planet_count:i64,
}
pub struct Properties {
    pub rows:usize,pub sha256:String,pub by_catalogue:HashMap<String,HashMap<String,Tag>>,
}
fn text(b:&RecordBatch,n:&str,i:usize)->Result<Option<String>> {
    let c=b.column_by_name(n).context("Missing annotation column")?.as_any().downcast_ref::<StringArray>().context("Expected native text")?;
    Ok((!c.is_null(i)).then(||c.value(i).to_owned()))
}
impl Properties {
    pub fn load(manifest:&Path)->Result<Self> {
        let m:serde_json::Value=serde_json::from_slice(&fs::read(manifest)?)?;
        ensure!(m["status"]=="verified","Unverified property index");
        let filename=m["file"].as_str().context("Missing annotation file")?;
        ensure!(Path::new(filename).components().count()==1,"Annotation path must be a basename");
        let path=manifest.parent().context("Missing annotation directory")?.join(filename);
        let hash=sha256_file(&path)?;ensure!(m["sha256"].as_str()==Some(&hash),"Changed annotation index");
        let reader=ParquetRecordBatchReaderBuilder::try_new(File::open(path)?)?.with_batch_size(65536).build()?;
        let mut by_catalogue=HashMap::<String,HashMap<String,Tag>>::new();let mut rows=0;
        for batch in reader {
            let b=batch?;let counts=b.column_by_name("linked_planet_count").context("Missing planet count")?.as_any().downcast_ref::<Int64Array>().context("Expected exact planet count")?;
            for i in 0..b.num_rows() {
                let cat=text(&b,"catalogue_id",i)?.context("Missing catalogue identity")?;
                let id=text(&b,"source_id",i)?.context("Missing source identity")?;
                let tag=Tag{native_type:text(&b,"native_type",i)?,group:text(&b,"spectral_group",i)?,type_source:text(&b,"spectral_type_source",i)?,quality_flag:text(&b,"quality_flag",i)?,linked_planet_count:counts.value(i)};
                ensure!(by_catalogue.entry(cat).or_default().insert(id,tag).is_none(),"Duplicate catalogue/source annotation");rows+=1;
            }
        }
        ensure!(m["rows"].as_u64()==Some(rows as u64),"Incomplete annotation index");
        Ok(Self{rows,sha256:hash,by_catalogue})
    }
    pub fn get(&self,cat:&str,id:&str)->Option<&Tag> {self.by_catalogue.get(if cat=="galaxy-preview" {"gaia-dr4"}else{cat}).and_then(|v|v.get(id))}
    pub fn matches(&self,cat:&str,id:&str,group:&str,hosts:bool)->bool {
        let tag=self.get(cat,id);
        (group=="ALL" || tag.and_then(|t|t.group.as_deref()).unwrap_or("UNKNOWN")==group)
            && (!hosts || tag.is_some_and(|t|t.linked_planet_count>0))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn unknowns_release_keys_and_planet_hosts_remain_distinct() {
        let mut by=HashMap::new();by.insert("gaia-dr4".into(),HashMap::from([("1".into(),Tag{native_type:Some("K".into()),group:Some("K".into()),type_source:Some("native".into()),quality_flag:Some("1".into()),linked_planet_count:2})]));
        let p=Properties{rows:1,sha256:String::new(),by_catalogue:by};
        assert!(p.matches("galaxy-preview","1","K",true));
        assert!(!p.matches("hipparcos-1997","1","K",true));
        assert!(p.matches("hipparcos-1997","1","UNKNOWN",false));
        assert!(!p.matches("gaia-dr4","2","UNKNOWN",true));
    }
}
