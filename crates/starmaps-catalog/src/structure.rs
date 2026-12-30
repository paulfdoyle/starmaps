//! Pin completed acquisition strata and build an explicitly partial model-distance preview.
use super::{safe_file, sha256_file};
use anyhow::{Context, Result, ensure};
use arrow_array::{
    Array, ArrayRef, BooleanArray, Float32Array, Float64Array, Int64Array, RecordBatch,
    StringArray, UInt64Array,
};
use arrow_ipc::{reader::FileReader, writer::FileWriter};
use arrow_schema::{Field, Schema};
use base64::{Engine, engine::general_purpose::STANDARD};
use parquet::arrow::arrow_reader::ParquetRecordBatchReaderBuilder;
use quick_xml::{Reader, events::Event};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use starmaps_core::icrs_direction;
use std::{
    collections::{BTreeMap, HashMap, HashSet},
    fs::{self, File},
    path::{Path, PathBuf},
    sync::Arc,
};

pub const FORMAT: &str = "starmaps.galaxy-preview";
pub const POLICY: &str = "gspphot_valid_ordered_interval_preview_v1";
pub fn configured_preview_budget() -> Result<(u64, u64)> {
    let path = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../data/processed/planning/parallel_catalogue_budget.json");
    if !path.exists() {
        return Ok((2 << 30, 100 << 30));
    }
    let value: Value = serde_json::from_slice(&fs::read(path)?)?;
    ensure!(
        value["format"] == "starmaps.parallel-acquisition-budget",
        "Invalid download budget format"
    );
    let cap = value["preview_cap_bytes"]
        .as_u64()
        .context("Missing preview cap")?;
    let reserve = value["reserve_bytes"]
        .as_u64()
        .context("Missing disk reserve")?;
    ensure!(
        cap > 0 && reserve >= 10 << 30,
        "Invalid preview disk policy"
    );
    Ok((cap, reserve))
}
const SHELLS: [f64; 10] = [
    0., 300., 1000., 3000., 6000., 10000., 16000., 25000., 50000., 100001.,
];

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct PreviewRecord {
    pub source_id: u64,
    pub random_index: u64,
    pub stratum: String,
    pub ra_deg: f64,
    pub dec_deg: f64,
    pub direction: [f64; 3],
    pub distance_pc: f64,
    pub lower_pc: Option<f64>,
    pub upper_pc: Option<f64>,
    pub position: Option<[f64; 3]>,
    pub g_mag: Option<f64>,
    pub bp_mag: Option<f64>,
    pub rp_mag: Option<f64>,
    pub parallax_mas: Option<f64>,
    pub parallax_error_mas: Option<f64>,
    pub unreliable_astrometry: Option<bool>,
    pub model_library: Option<String>,
    pub mcmc_spread: Option<f64>,
    pub population: u64,
    pub sample_rows: u64,
    pub inclusion_probability: f64,
    pub population_weight: f64,
}
impl PreviewRecord {
    pub fn renderable(&self) -> bool {
        self.position.is_some()
    }
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct PreviewSummary {
    pub rows: usize,
    pub renderable: usize,
    pub held_invalid_interval: usize,
    pub completed_strata: usize,
    pub planned_strata: usize,
    pub sky_cells: usize,
    pub distance_shells: usize,
    pub distance_range_pc: [f64; 2],
    pub represented_parent_rows: u64,
    pub input_sha256: String,
    pub partial: bool,
}
#[derive(Debug)]
pub struct Preview {
    pub strata: Vec<StratumProgress>,
    pub summary: PreviewSummary,
    pub progress: SamplingProgress,
    pub records: Vec<PreviewRecord>,
    pub cache: Option<PathBuf>,
}
#[derive(Deserialize)]
struct Receipt {
    bytes: u64,
    sha256: String,
}
#[derive(Deserialize)]
struct Part {
    id: String,
    cell: u64,
    healpix_nested_level: u32,
    source_id_lo: u64,
    source_id_hi: u64,
    distance_lo_pc: f64,
    distance_hi_pc: f64,
    population_rows: u64,
    sample_rows: u64,
    inclusion_probability: Option<f64>,
    population_weight: Option<f64>,
    max_random_index: Option<u64>,
    #[serde(default)]
    sample_quota: Option<u64>,
    #[serde(default)]
    data_prefix: Option<String>,
    files: BTreeMap<String, Receipt>,
    #[serde(default)]
    acquisition_route: Option<String>,
}
impl Part {
    fn prefix(&self) -> &str {
        self.data_prefix.as_deref().unwrap_or(&self.id)
    }
    fn quota(&self, final_quota: u64, legacy_quota: u64) -> Result<u64> {
        let q = self.sample_quota.unwrap_or(legacy_quota);
        ensure!(q > 0 && q <= final_quota, "Invalid stratum quota");
        ensure!(
            match (&self.data_prefix, self.sample_quota) {
                (Some(prefix), Some(_)) => prefix == &format!("{}-q{:04}", self.id, q),
                (None, None) => true,
                _ => false,
            },
            "Invalid stratum evidence prefix"
        );
        ensure!(
            self.sample_rows == q.min(self.population_rows),
            "Incomplete stratum count"
        );
        Ok(q)
    }
}
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct SamplingProgress {
    pub coverage_quota: u64,
    pub final_quota: u64,
    pub coverage_complete_strata: usize,
    pub detail_complete_strata: usize,
}
fn sampling_progress(state: &Value, parts: &[Part]) -> Result<SamplingProgress> {
    let final_quota = state["quota_per_stratum"]
        .as_u64()
        .context("Missing sample quota")?;
    let coverage_quota = state["coverage_quota"].as_u64().unwrap_or(final_quota);
    let legacy_quota = state["legacy_quota_per_stratum"]
        .as_u64()
        .unwrap_or(final_quota);
    ensure!(
        (1..=4096).contains(&final_quota) && coverage_quota > 0 && coverage_quota <= final_quota,
        "Invalid coverage/final quota"
    );
    for part in parts {
        part.quota(final_quota, legacy_quota)?;
    }
    Ok(SamplingProgress {
        coverage_quota,
        final_quota,
        coverage_complete_strata: parts
            .iter()
            .filter(|p| p.sample_rows >= coverage_quota.min(p.population_rows))
            .count(),
        detail_complete_strata: parts
            .iter()
            .filter(|p| p.sample_rows >= final_quota.min(p.population_rows))
            .count(),
    })
}
fn source_fingerprint(state: &Value) -> Result<String> {
    let mut source = json!({"adapter":"rust-structure-v1-native-evidence","partitions":state["partitions"],"quota":state["quota_per_stratum"],"shell_edges_pc":state["shell_edges_pc"],"selection":state["selection"],"distance_method":state["distance_method"],"policy":POLICY});
    if let Some(q) = state.get("coverage_quota") {
        source["coverage_quota"] = q.clone();
        source["pass_quotas"] = state["pass_quotas"].clone();
    }
    if let Some(q) = state.get("legacy_quota_per_stratum") {
        source["legacy_quota_per_stratum"] = q.clone();
    }
    Ok(format!(
        "{:x}",
        Sha256::digest(serde_json::to_vec(&source)?)
    ))
}
fn num(b: &RecordBatch, field: &str, i: usize) -> Result<Option<f64>> {
    let a = b
        .column_by_name(field)
        .with_context(|| format!("Missing {field}"))?;
    if a.is_null(i) {
        return Ok(None);
    }
    if let Some(v) = a.as_any().downcast_ref::<Float64Array>() {
        return Ok(Some(v.value(i)));
    }
    if let Some(v) = a.as_any().downcast_ref::<Float32Array>() {
        return Ok(Some(v.value(i) as f64));
    }
    anyhow::bail!("Expected native float {field}")
}
fn integer(b: &RecordBatch, field: &str, i: usize) -> Result<u64> {
    let a = b.column_by_name(field).context("Missing exact integer")?;
    ensure!(!a.is_null(i), "Null {field}");
    if let Some(v) = a.as_any().downcast_ref::<Int64Array>() {
        return u64::try_from(v.value(i)).context("Negative integer identity/rank");
    }
    if let Some(v) = a.as_any().downcast_ref::<UInt64Array>() {
        return Ok(v.value(i));
    }
    anyhow::bail!("Expected exact integer {field}")
}
fn string(b: &RecordBatch, field: &str, i: usize) -> Result<Option<String>> {
    let a = b
        .column_by_name(field)
        .context("Missing text")?
        .as_any()
        .downcast_ref::<StringArray>()
        .context("Expected UTF8")?;
    Ok((!a.is_null(i)).then(|| a.value(i).to_owned()))
}
fn boolean(b: &RecordBatch, field: &str, i: usize) -> Result<Option<bool>> {
    let a = b
        .column_by_name(field)
        .context("Missing bool")?
        .as_any()
        .downcast_ref::<BooleanArray>()
        .context("Expected bool")?;
    Ok((!a.is_null(i)).then(|| a.value(i)))
}
fn units(schema: &Schema, fields: &[(&str, &str)]) -> Result<()> {
    for (name, unit) in fields {
        ensure!(
            schema
                .field_with_name(name)?
                .metadata()
                .get("unit")
                .map(String::as_str)
                == Some(*unit),
            "Wrong unit {name}"
        );
    }
    Ok(())
}
fn batches(path: &Path, product: &str, fields: usize) -> Result<Vec<RecordBatch>> {
    let builder = ParquetRecordBatchReaderBuilder::try_new(File::open(path)?)?;
    let s = builder.schema();
    for (key, value) in [
        ("format", "starmaps.gaia-native-galaxy-sample"),
        ("version", "1"),
        ("source_table", product),
        ("frame", "ICRS"),
        ("epoch_scale", "TCB"),
    ] {
        ensure!(
            s.metadata().get(key).map(String::as_str) == Some(value),
            "Native schema mismatch {key}"
        );
    }
    ensure!(s.fields().len() == fields, "Missing native fields");
    for field in s.fields() {
        ensure!(
            field.metadata().contains_key("source_metadata_json")
                && field.metadata().contains_key("unit"),
            "Lost native field metadata"
        );
    }
    if product == "gaiadr4.gaia_source" {
        units(
            s,
            &[
                ("ra", "deg"),
                ("dec", "deg"),
                ("ref_epoch", "yr"),
                ("distance_gspphot", "pc"),
                ("parallax", "mas"),
                ("parallax_error", "mas"),
                ("phot_g_mean_mag", "mag"),
                ("phot_bp_mean_mag", "mag"),
                ("phot_rp_mean_mag", "mag"),
            ],
        )?;
    } else {
        units(
            s,
            &[
                ("distance_gspphot", "pc"),
                ("distance_gspphot_lower", "pc"),
                ("distance_gspphot_upper", "pc"),
            ],
        )?;
    }
    builder
        .build()?
        .collect::<std::result::Result<Vec<_>, _>>()
        .map_err(Into::into)
}

/// Count-only VOTables, including trailing TAP errors. No external streams.
fn vot_count(path: &Path) -> Result<u64> {
    let content = fs::read_to_string(path)?;
    let mut reader = Reader::from_str(&content);
    let mut status = 0;
    let mut tables = 0;
    let mut fields = 0;
    let mut td = false;
    let mut td_count = 0;
    let mut stream = false;
    let mut text = String::new();
    let mut encoded = String::new();
    let mut binary2 = false;
    loop {
        match reader.read_event()? {
            Event::Start(e) | Event::Empty(e) => {
                let name = e.local_name();
                if name.as_ref() == b"TABLE" {
                    tables += 1;
                }
                if name.as_ref() == b"FIELD" {
                    fields += 1;
                    let attrs = e
                        .attributes()
                        .map(|a| {
                            let a = a?;
                            Ok((
                                a.key.as_ref().to_vec(),
                                a.normalized_value(quick_xml::XmlVersion::Implicit1_0)?
                                    .to_string(),
                            ))
                        })
                        .collect::<Result<HashMap<_, _>>>()?;
                    ensure!(
                        attrs.get(b"name".as_slice()).map(String::as_str) == Some("n")
                            && attrs.get(b"datatype".as_slice()).map(String::as_str)
                                == Some("long"),
                        "Wrong count VOTable field"
                    );
                }
                if name.as_ref() == b"INFO" {
                    let attrs = e
                        .attributes()
                        .map(|a| {
                            let a = a?;
                            Ok((
                                a.key.as_ref().to_vec(),
                                a.normalized_value(quick_xml::XmlVersion::Implicit1_0)?
                                    .to_string(),
                            ))
                        })
                        .collect::<Result<HashMap<_, _>>>()?;
                    if attrs
                        .get(b"name".as_slice())
                        .is_some_and(|s| s == "QUERY_STATUS")
                    {
                        ensure!(
                            attrs.get(b"value".as_slice()).is_some_and(|s| s == "OK"),
                            "TAP count response failed"
                        );
                        status += 1;
                    }
                }
                if name.as_ref() == b"TD" {
                    td = true;
                    td_count += 1;
                }
                if name.as_ref() == b"BINARY2" {
                    binary2 = true;
                }
                if name.as_ref() == b"STREAM" {
                    ensure!(
                        e.attributes()
                            .all(|a| a.is_ok_and(|a| a.key.local_name().as_ref() != b"href")),
                        "External count stream"
                    );
                    stream = true;
                }
            }
            Event::End(e) => {
                if e.local_name().as_ref() == b"TD" {
                    td = false;
                }
                if e.local_name().as_ref() == b"STREAM" {
                    stream = false;
                }
            }
            Event::Text(e) => {
                let t = std::str::from_utf8(e.as_ref())?;
                if td {
                    text.push_str(t);
                }
                if stream {
                    encoded.push_str(t);
                }
            }
            Event::Eof => break,
            _ => {}
        }
    }
    ensure!(
        status > 0 && tables == 1 && fields == 1,
        "Incomplete count VOTable"
    );
    if !encoded.is_empty() {
        let bytes = STANDARD.decode(encoded.split_whitespace().collect::<String>())?;
        let offset = usize::from(binary2);
        ensure!(
            bytes.len() == 8 + offset && (!binary2 || bytes[0] == 0),
            "Invalid/multiple/null counts"
        );
        return u64::try_from(i64::from_be_bytes(bytes[offset..].try_into()?))
            .context("Negative count");
    }
    ensure!(td_count == 1, "Expected exactly one count row");
    text.trim().parse().context("Invalid count value")
}
pub fn interval_valid(d: f64, lo: Option<f64>, hi: Option<f64>) -> bool {
    matches!((lo,hi),(Some(l),Some(h)) if d.is_finite() && l.is_finite() && h.is_finite() && 0.<l && l<=d && d<=h)
}

struct BulkProof {
    receipt_name: String,
    populations: Vec<u64>,
    prefixes: Vec<Vec<(u64,u64)>>,
}
fn region_span(region: &str) -> Result<(u64,u64)> {
    ensure!((3..=7).contains(&region.len()),"Invalid bulk region length");
    let mut chars=region.chars();let face=chars.next().unwrap().to_digit(16).context("Invalid bulk face")? as u64;
    ensure!(face<12,"Invalid bulk face");let mut index=face;
    for c in chars { index=index*4+c.to_digit(4).context("Invalid bulk child")? as u64; }
    let width=1_u64 << (59-2*(region.len()-1));Ok((index*width,(index+1)*width))
}
fn bulk_proof(work: &Path, part: &Part) -> Result<BulkProof> {
    let prefix=format!("bulk-cell-{:03}-",part.cell);
    let receipts:Vec<_>=part.files.keys().filter(|n|n.starts_with(&prefix)&&n.ends_with(".json")).collect();
    ensure!(receipts.len()==1,"Expected one complete-cell bulk receipt");
    let name=receipts[0];let receipt:Value=serde_json::from_slice(&fs::read(safe_file(work,name)?)?)?;
    ensure!(receipt["cell"].as_u64()==Some(part.cell),"Bulk receipt cell mismatch");
    let quota=receipt["quota"].as_u64().context("Missing bulk candidate quota")?;
    ensure!(quota>0 && quota<=4096,"Invalid bulk candidate quota");
    let populations:Vec<u64>=serde_json::from_value(receipt["population_by_shell"].clone())?;
    ensure!(populations.len()==9,"Missing bulk population counts");
    for product in ["source","ap"] {
        let plan=receipt["plan"][product].as_array().context("Missing bulk file plan")?;
        let files=receipt["native_files"][product].as_array().context("Missing bulk file receipts")?;
        ensure!(!plan.is_empty() && plan.len()==files.len(),"Incomplete bulk file inventory");
        let manifest_suffix=format!("{product}-_data_file_sizes.txt");
        let manifest_names:Vec<_>=part.files.keys().filter(|n|n.ends_with(&manifest_suffix)).collect();
        let checksum_suffix=format!("{product}-_MD5SUM.txt");
        let checksum_names:Vec<_>=part.files.keys().filter(|n|n.ends_with(&checksum_suffix)).collect();
        ensure!(manifest_names.len()==1 && checksum_names.len()==1,"Missing or ambiguous official bulk inventories");
        let mut expected_files=HashMap::new();
        for line in fs::read_to_string(safe_file(work,manifest_names[0])?)?.lines() {
            let values:Vec<_>=line.split_whitespace().collect();ensure!(values.len()==2,"Invalid bulk size inventory");
            let region=values[0].split("/region=").nth(1).and_then(|v|v.split('/').next()).context("Missing manifest region")?;
            let (lo,hi)=region_span(region)?;
            if lo>=part.source_id_lo && hi<=part.source_id_hi {ensure!(expected_files.insert(values[0].to_owned(),values[1].parse::<u64>()?).is_none(),"Duplicate bulk file inventory entry");}
        }
        let mut expected_sums=HashMap::new();
        for line in fs::read_to_string(safe_file(work,checksum_names[0])?)?.lines() {
            let values:Vec<_>=line.split_whitespace().collect();ensure!(values.len()==2,"Invalid bulk checksum inventory");
            if expected_files.contains_key(values[1]) {ensure!(expected_sums.insert(values[1].to_owned(),values[0].to_owned()).is_none(),"Duplicate bulk checksum entry");}
        }
        ensure!(expected_files.len()==plan.len() && expected_sums.len()==plan.len(),"Incomplete official bulk file inventory");
        let mut regions=HashSet::new();let mut filenames=HashSet::new();let mut spans=Vec::new();let mut total=0_u64;
        let mut sums=vec![0_u64;9];
        for (entry,proof) in plan.iter().zip(files) {
            ensure!(&proof["entry"]==entry && &proof["native_file"]["entry"]==entry,"Bulk file provenance mismatch");
            ensure!(entry["product"].as_str()==Some(product) && entry["bytes"].as_u64().is_some_and(|n|n>0)
                && proof["native_rows"].as_u64().is_some_and(|n|n>0),"Invalid bulk file dimensions");
            let url=entry["url"].as_str().context("Missing bulk URL")?;
            ensure!(url.starts_with("https://cdn.gea.esac.esa.int/Gaia/gdr4/") && filenames.insert(url),"Invalid/duplicate bulk source URL");
            let md5=entry["md5"].as_str().context("Missing official checksum")?;
            let path=entry["path"].as_str().context("Missing bulk source path")?;
            let folder=if product=="source" {"GaiaSource"} else {"Astrophysical_parameters/ApXp"};
            ensure!(expected_files.get(path).copied()==entry["bytes"].as_u64()
                && expected_sums.get(path).map(String::as_str)==Some(md5)
                && url==format!("https://cdn.gea.esac.esa.int/Gaia/gdr4/{folder}/{}",path.trim_start_matches("./")),"Bulk plan differs from official file inventories");
            let sha=proof["native_file"]["sha256"].as_str().context("Missing local checksum")?;
            ensure!(md5.len()==32 && sha.len()==64 && md5.bytes().chain(sha.bytes()).all(|c|c.is_ascii_hexdigit())
                && proof["native_file"]["md5"].as_str()==Some(md5),"Invalid bulk checksums");
            let region=entry["region"].as_str().context("Missing bulk region")?;
            if regions.insert(region) { spans.push(region_span(region)?); }
            total+=proof["native_rows"].as_u64().unwrap();
            if product=="source" {
                let counts:Vec<u64>=serde_json::from_value(proof["population_by_shell"].clone())?;
                ensure!(counts.len()==9 && counts.iter().sum::<u64>()<=proof["native_rows"].as_u64().unwrap(),"Invalid bulk file population counts");
                for (sum,n) in sums.iter_mut().zip(counts) { *sum+=n; }
            }
        }
        spans.sort_unstable();ensure!(spans.first().unwrap().0==part.source_id_lo && spans.last().unwrap().1==part.source_id_hi
            && spans.windows(2).all(|s|s[0].1==s[1].0),"Bulk regions do not cover the complete cell");
        let total_key=if product=="source" {"source_rows_scanned"} else {"ap_rows_scanned"};
        ensure!(receipt[total_key].as_u64()==Some(total),"Bulk row totals disagree");
        if product=="source" {ensure!(sums==populations,"Bulk population totals disagree");}
    }
    let candidate_name=name.trim_end_matches(".json").to_owned()+"-candidates.parquet";
    ensure!(part.files.contains_key(&candidate_name),"Missing complete bulk candidate proof");
    let mut prefixes=vec![Vec::new();9];let mut seen=HashSet::new();
    for batch in batches(&safe_file(work,&candidate_name)?,"gaiadr4.gaia_source",37)? {
        for i in 0..batch.num_rows() {
            let id=integer(&batch,"source_id",i)?;let rank=integer(&batch,"random_index",i)?;
            let d=num(&batch,"distance_gspphot",i)?.context("Missing bulk candidate distance")?;
            let shell=SHELLS.windows(2).position(|s|d>0. && d>=s[0] && d<s[1]).context("Invalid bulk candidate range")?;
            ensure!(id>=part.source_id_lo && id<part.source_id_hi && seen.insert(id)
                && num(&batch,"classprob_dsc_combmod_star",i)?.is_some_and(|p|p>=0.9)
                && num(&batch,"ref_epoch",i)?==Some(2017.5),"Invalid bulk candidate selection");
            prefixes[shell].push((rank,id));
        }
    }
    for (shell,values) in prefixes.iter_mut().enumerate() {
        values.sort_unstable();ensure!(values.len() as u64==quota.min(populations[shell])
            && values.windows(2).all(|p|p[0].0<p[1].0),"Incomplete/duplicate bulk random prefix");
    }
    Ok(BulkProof {receipt_name:name.clone(),populations,prefixes})
}
fn tree_bytes(root: &Path) -> Result<u64> {
    if !root.exists() {
        return Ok(0);
    }
    let mut n = 0;
    for p in fs::read_dir(root)? {
        let p = p?.path();
        n += if p.is_dir() {
            tree_bytes(&p)?
        } else {
            p.metadata()?.len()
        };
    }
    Ok(n)
}
fn check_space(root: &Path, pending: u64, max_bytes: u64, reserve: u64) -> Result<()> {
    ensure!(
        tree_bytes(root)? + pending <= max_bytes,
        "Galaxy preview storage cap reached"
    );
    ensure!(
        fs2::available_space(root)?.saturating_sub(pending) >= reserve,
        "Galaxy preview free-space reserve reached"
    );
    Ok(())
}

pub const DISTANCE_EDGES_PC: [f64; 10] = SHELLS;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct StratumProgress {
    pub id: String,
    pub cell: usize,
    pub shell: usize,
    pub population_rows: u64,
    pub sample_rows: u64,
    pub coverage_complete: bool,
    pub detail_complete: bool,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct DownloadProgress {
    pub fingerprint: String,
    pub rows: u64,
    pub sampling: SamplingProgress,
    pub strata: Vec<StratumProgress>,
    pub phase: String,
    pub active_pass_quota: Option<u64>,
    pub deferred: Vec<String>,
    pub runner_active: Option<bool>,
    pub retained_bytes: Option<u64>,
    pub max_bytes: Option<u64>,
    pub reserve_bytes: Option<u64>,
    pub free_bytes: u64,
    #[serde(default)]
    pub bulk: Option<crate::bulk_progress::BulkProgress>,
}
fn checkpoint_parts(state: &Value) -> Result<Vec<Part>> {
    ensure!(
        state["format"] == "starmaps.gaia-structure-work"
            && state["version"] == 1
            && state["healpix_nested_level"] == 2
            && state["strata_count"] == 1728
            && serde_json::from_value::<Vec<f64>>(state["shell_edges_pc"].clone())? == SHELLS,
        "Unsupported structure acquisition"
    );
    let parts: Vec<Part> = serde_json::from_value(state["partitions"].clone())?;
    sampling_progress(state, &parts)?;
    let mut slots = HashSet::new();
    for p in &parts {
        let shell = SHELLS
            .windows(2)
            .position(|s| s == [p.distance_lo_pc, p.distance_hi_pc])
            .context("Invalid distance shell")?;
        ensure!(
            p.healpix_nested_level == 2
                && p.cell < 192
                && p.source_id_lo == p.cell * (1 << 55)
                && p.source_id_hi == (p.cell + 1) * (1 << 55),
            "Invalid spatial cell"
        );
        ensure!(
            p.id == format!("cell-{:02}-shell-{:02}", p.cell, shell)
                && slots.insert((p.cell, shell)),
            "Duplicate/mislabeled stratum"
        );
    }
    ensure!(
        state["completed_rows"].as_u64().unwrap_or(0)
            == parts.iter().map(|p| p.sample_rows).sum::<u64>()
            && state["completed_strata"].as_u64().unwrap_or(0) == parts.len() as u64,
        "Checkpoint totals disagree"
    );
    Ok(parts)
}

fn active_deferrals(state: &Value, parts: &[Part], sampling: &SamplingProgress) -> Vec<String> {
    let mut ids = Vec::new();
    if let Some(entries) = state["deferred_strata"].as_object() {
        for key in entries.keys() {
            let Some((quota, id)) = key.split_once(':') else { continue };
            let Some(quota) = quota.strip_prefix('q').and_then(|q| q.parse::<u64>().ok()) else { continue };
            // Target expansion keeps historical errors as evidence, but those
            // retired jobs are not current retries. A successful larger prefix
            // also supersedes a failed smaller upgrade.
            if quota < sampling.coverage_quota || quota > sampling.final_quota {
                continue;
            }
            if parts.iter().any(|p| p.id == id && p.sample_rows >= quota.min(p.population_rows)) {
                continue;
            }
            ids.push(id.to_owned());
        }
    }
    ids.sort();
    ids.dedup();
    ids
}

fn stratum_progress(parts: &[Part], sampling: &SamplingProgress) -> Vec<StratumProgress> {
    parts.iter().map(|p| StratumProgress {
        id: p.id.clone(), cell: p.cell as usize,
        shell: SHELLS.windows(2).position(|s| s == [p.distance_lo_pc,p.distance_hi_pc]).unwrap(),
        population_rows:p.population_rows, sample_rows:p.sample_rows,
        coverage_complete:p.sample_rows >= sampling.coverage_quota.min(p.population_rows),
        detail_complete:p.sample_rows >= sampling.final_quota.min(p.population_rows),
    }).collect()
}

/// Downloader-declared progress only. Native verification happens before display.
pub fn download_progress(work: &Path) -> Result<DownloadProgress> {
    let state: Value = serde_json::from_slice(&fs::read(work.join("state.json"))?)?;
    let parts = checkpoint_parts(&state)?;
    let sampling = sampling_progress(&state, &parts)?;
    let deferred = active_deferrals(&state, &parts, &sampling);
    let runner_active = [".runner.lock", ".lock"]
        .iter()
        .filter_map(|name| {
            let f = File::open(work.join(name)).ok()?;
            Some(match fs2::FileExt::try_lock_shared(&f) {
                Ok(()) => false,
                Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => true,
                Err(_) => return None,
            })
        })
        .reduce(|a, b| a || b);
    Ok(DownloadProgress {
        fingerprint: source_fingerprint(&state)?,
        rows: parts.iter().map(|p| p.sample_rows).sum(),
        strata: parts
            .iter()
            .map(|p| StratumProgress {
                id: p.id.clone(),
                cell: p.cell as usize,
                shell: SHELLS
                    .windows(2)
                    .position(|s| s == [p.distance_lo_pc, p.distance_hi_pc])
                    .unwrap(),
                population_rows: p.population_rows,
                sample_rows: p.sample_rows,
                coverage_complete: p.sample_rows >= sampling.coverage_quota.min(p.population_rows),
                detail_complete: p.sample_rows >= sampling.final_quota.min(p.population_rows),
            })
            .collect(),
        sampling,
        phase: state["phase"].as_str().unwrap_or("unknown").to_owned(),
        active_pass_quota: state["active_pass_quota"].as_u64(),
        deferred,
        runner_active,
        retained_bytes: state["disk"]["retained_bytes"].as_u64(),
        max_bytes: state["disk"]["max_workspace_and_candidate_bytes"].as_u64(),
        reserve_bytes: state["disk"]["reserve_bytes"].as_u64(),
        free_bytes: fs2::available_space(work)?,
        bulk: (state["query_mode"].as_str()==Some("bulk-parquet")).then(||crate::bulk_progress::read(work,runner_active,
            state["active_request"]["cell"].as_u64().and_then(|v|usize::try_from(v).ok()))),
    })
}

struct Prepared {
    preview: Preview,
    copy_files: BTreeMap<String, u64>,
}

/// Pin one atomic checkpoint and verify native evidence without writing a cache.
/// The acquisition retains every referenced native version while this is read.
pub fn read_completed(work: &Path) -> Result<Preview> {
    let bytes = fs::read(work.join("state.json"))?;
    Ok(prepare_completed(work, &bytes)?.preview)
}

fn prepare_completed(work: &Path, bytes: &[u8]) -> Result<Prepared> {
    let state: Value = serde_json::from_slice(bytes)?;
    let parts = checkpoint_parts(&state)?;
    ensure!(
        !parts.is_empty(),
        "No completed verified strata available yet"
    );
    let progress = sampling_progress(&state, &parts)?;
    let quota = progress.final_quota;
    let legacy_quota = state["legacy_quota_per_stratum"].as_u64().unwrap_or(quota);
    let digest = source_fingerprint(&state)?;
    let mut ids = HashSet::new();
    let mut slots = HashSet::new();
    let mut records = Vec::new();
    let mut copy_files = BTreeMap::new();
    let mut checked_files:HashMap<String,(u64,String)>=HashMap::new();
    let mut bulk_proofs:HashMap<u64,BulkProof>=HashMap::new();
    let mut represented = 0;
    for part in &parts {
        ensure!(
            part.healpix_nested_level == 2
                && part.cell < 192
                && part.source_id_lo == part.cell * (1 << 55)
                && part.source_id_hi == (part.cell + 1) * (1 << 55),
            "Invalid spatial cell"
        );
        let shell = SHELLS
            .windows(2)
            .position(|p| p == [part.distance_lo_pc, part.distance_hi_pc])
            .context("Invalid distance shell")?;
        ensure!(
            part.id == format!("cell-{:02}-shell-{:02}", part.cell, shell)
                && slots.insert((part.cell, shell)),
            "Duplicate/mislabeled stratum"
        );
        ensure!(
            part.sample_rows == part.quota(quota, legacy_quota)?.min(part.population_rows),
            "Incomplete stratum count"
        );
        let n = part.sample_rows;
        if n > 0 {
            ensure!(
                part.inclusion_probability == Some(n as f64 / part.population_rows as f64)
                    && part.population_weight == Some(part.population_rows as f64 / n as f64),
                "Wrong sampling probability/weight"
            );
        } else {
            ensure!(
                part.population_rows == 0
                    && part.population_weight.is_none()
                    && part.inclusion_probability.is_none()
                    && part.max_random_index.is_none(),
                "Invalid empty stratum"
            );
        }
        for (name, info) in &part.files {
            if let Some((bytes,sha))=checked_files.get(name) {
                ensure!(*bytes==info.bytes && sha==&info.sha256,"Conflicting shared file checksum");
                continue;
            }
            let path = safe_file(work, name)?;
            ensure!(
                path.metadata()?.len() == info.bytes && sha256_file(&path)? == info.sha256,
                "Stratum checksum/size failed {name}"
            );
            copy_files.insert(name.clone(), info.bytes);
            checked_files.insert(name.clone(),(info.bytes,info.sha256.clone()));
        }
        let is_bulk=match part.acquisition_route.as_deref() {
            None=>false,
            Some("official_bulk_parquet_complete_cell")=>true,
            Some(_)=>anyhow::bail!("Unknown acquisition route"),
        };
        if is_bulk {
            if !bulk_proofs.contains_key(&part.cell) {bulk_proofs.insert(part.cell,bulk_proof(work,part)?);}
            let proof=&bulk_proofs[&part.cell];
            ensure!(part.files.contains_key(&proof.receipt_name)
                && part.files.contains_key(&(proof.receipt_name.trim_end_matches(".json").to_owned()+"-candidates.parquet"))
                && proof.populations[shell]==part.population_rows,"Missing or inconsistent bulk population proof");
        } else {
            for suffix in ["-count-before.vot", "-count-after.vot"] {
                let name = format!("{}{suffix}", part.prefix());
                ensure!(part.files.contains_key(&name), "Missing count evidence");
                ensure!(vot_count(&work.join(name))? == part.population_rows,"Population count changed");
            }
        }
        represented += part.population_rows;
        if n == 0 {
            continue;
        }
        let main_name = format!("{}-measurements.parquet", part.prefix());
        let ap_name = format!("{}-ap.parquet", part.prefix());
        for name in [&main_name, &ap_name] {
            ensure!(part.files.contains_key(name), "Missing native measurements");
        }
        let aps = batches(&work.join(&ap_name), "gaiadr4.ap_xp", 8)?;
        let mut ap = HashMap::new();
        for b in &aps {
            for i in 0..b.num_rows() {
                ensure!(
                    ap.insert(
                        integer(b, "source_id", i)?,
                        (
                            num(b, "distance_gspphot", i)?,
                            num(b, "distance_gspphot_lower", i)?,
                            num(b, "distance_gspphot_upper", i)?,
                            string(b, "libname_gspphot", i)?,
                            num(b, "logpost_spread_gspphot", i)?
                        )
                    )
                    .is_none(),
                    "Duplicate AP identity"
                );
            }
        }
        ensure!(ap.len() == n as usize, "Incomplete AP identities");
        let mains = batches(&work.join(&main_name), "gaiadr4.gaia_source", 37)?;
        let mut seen = 0;
        let mut previous = None;
        let mut actual_prefix=Vec::new();
        for b in &mains {
            for i in 0..b.num_rows() {
                let id = integer(b, "source_id", i)?;
                let rank = integer(b, "random_index", i)?;
                ensure!(
                    id > 0
                        && id >= part.source_id_lo
                        && id < part.source_id_hi
                        && ids.insert(id)
                        && previous.is_none_or(|p| rank > p),
                    "Duplicate/invalid IDs, rank order or cell"
                );
                previous = Some(rank);
                actual_prefix.push((rank,id));
                let d = num(b, "distance_gspphot", i)?.context("Missing model distance")?;
                ensure!(
                    d.is_finite()
                        && d > 0.
                        && d >= part.distance_lo_pc
                        && d < part.distance_hi_pc
                        && num(b, "classprob_dsc_combmod_star", i)?.is_some_and(|v| v >= 0.9)
                        && num(b, "ref_epoch", i)? == Some(2017.5),
                    "Selection/epoch mismatch"
                );
                let (median, lo, hi, library, spread) =
                    ap.remove(&id).context("Wrong AP membership")?;
                ensure!(median == Some(d), "Main/AP median disagreement");
                let ra = num(b, "ra", i)?.context("Missing RA")?;
                let dec = num(b, "dec", i)?.context("Missing Dec")?;
                let direction =
                    icrs_direction(Some(ra), Some(dec)).context("Invalid native direction")?;
                let position = interval_valid(d, lo, hi).then(|| direction.map(|v| v * d));
                records.push(PreviewRecord {
                    source_id: id,
                    random_index: rank,
                    stratum: part.id.clone(),
                    ra_deg: ra,
                    dec_deg: dec,
                    direction,
                    distance_pc: d,
                    lower_pc: lo,
                    upper_pc: hi,
                    position,
                    g_mag: num(b, "phot_g_mean_mag", i)?,
                    bp_mag: num(b, "phot_bp_mean_mag", i)?,
                    rp_mag: num(b, "phot_rp_mean_mag", i)?,
                    parallax_mas: num(b, "parallax", i)?,
                    parallax_error_mas: num(b, "parallax_error", i)?,
                    unreliable_astrometry: boolean(b, "unreliable_astrometry", i)?,
                    model_library: library,
                    mcmc_spread: spread,
                    population: part.population_rows,
                    sample_rows: n,
                    inclusion_probability: part.inclusion_probability.unwrap(),
                    population_weight: part.population_weight.unwrap(),
                });
                seen += 1;
            }
        }
        ensure!(
            seen == n && ap.is_empty() && previous == part.max_random_index,
            "Missing source identities/rank cutoff"
        );
        if is_bulk {
            ensure!(bulk_proofs[&part.cell].prefixes[shell].iter().take(n as usize).copied().eq(actual_prefix),"Incomplete bulk random-rank prefix");
        } else {
            let name = format!("{}-rank-count.vot", part.prefix());
            ensure!(part.files.contains_key(&name) && vot_count(&work.join(name))? == n,"Incomplete random-rank prefix");
        }
    }
    ensure!(
        state["completed_rows"].as_u64() == Some(records.len() as u64)
            && state["completed_strata"].as_u64() == Some(parts.len() as u64),
        "Checkpoint totals disagree"
    );
    ensure!(
        !records.is_empty(),
        "Completed strata contain no sampled stars yet"
    );
    let summary = PreviewSummary {
        rows: records.len(),
        renderable: records.iter().filter(|r| r.renderable()).count(),
        held_invalid_interval: records.iter().filter(|r| !r.renderable()).count(),
        completed_strata: parts.len(),
        planned_strata: 1728,
        sky_cells: slots.iter().map(|p| p.0).collect::<HashSet<_>>().len(),
        distance_shells: slots.iter().map(|p| p.1).collect::<HashSet<_>>().len(),
        distance_range_pc: [
            records
                .iter()
                .map(|r| r.distance_pc)
                .fold(f64::INFINITY, f64::min),
            records.iter().map(|r| r.distance_pc).fold(0., f64::max),
        ],
        represented_parent_rows: represented,
        input_sha256: digest.clone(),
        partial: progress.detail_complete_strata < 1728,
    };
    Ok(Prepared {
        preview: Preview {
            strata: stratum_progress(&parts, &progress),
            summary,
            progress,
            records,
            cache: None,
        },
        copy_files,
    })
}

/// Publish a self-contained snapshot explicitly; live refresh uses read_completed.
pub fn import_completed(
    work: &Path,
    output: &Path,
    max_bytes: u64,
    reserve: u64,
) -> Result<PathBuf> {
    let bytes = fs::read(work.join("state.json"))?;
    let state: Value = serde_json::from_slice(&bytes)?;
    let parts = checkpoint_parts(&state)?;
    let digest = source_fingerprint(&state)?;
    fs::create_dir_all(output)?;
    let output_lock = fs::OpenOptions::new()
        .create(true)
        .truncate(false)
        .read(true)
        .write(true)
        .open(output.join(".import.lock"))?;
    fs2::FileExt::try_lock_exclusive(&output_lock)
        .context("Another Galaxy preview import is active")?;
    let destination = output.join(format!("gaia-preview-v1-{}", &digest[..16]));
    if destination.exists() {
        load_preview(&destination)?;
        return Ok(destination);
    }
    let prepared = prepare_completed(work, &bytes)?;
    let Preview {
        summary,
        progress,
        records,
        ..
    } = prepared.preview;
    let copy_files = prepared.copy_files;
    let estimate = copy_files.values().sum::<u64>()
        + bytes.len() as u64
        + records.len() as u64 * 2048
        + 1024 * 1024;
    check_space(output, estimate, max_bytes, reserve)?;
    let stage = tempfile::Builder::new()
        .prefix(".galaxy-preview-")
        .tempdir_in(output)?;
    fs::create_dir(stage.path().join("native"))?;
    let mut files = BTreeMap::new();
    for name in copy_files.keys() {
        let dst = stage.path().join("native").join(name);
        fs::copy(work.join(name), &dst)?;
        ensure!(
            sha256_file(&dst)? == parts.iter().find_map(|p| p.files.get(name)).unwrap().sha256,
            "Native copy changed"
        );
        files.insert(
            format!("native/{name}"),
            json!({"sha256":sha256_file(&dst)?,"bytes":dst.metadata()?.len()}),
        );
    }
    fs::write(stage.path().join("acquisition-state.json"), &bytes)?;
    write_records(&records, &stage.path().join("stars.arrow"), &digest)?;
    for name in ["acquisition-state.json", "stars.arrow"] {
        let p = stage.path().join(name);
        files.insert(
            name.into(),
            json!({"sha256":sha256_file(&p)?,"bytes":p.metadata()?.len()}),
        );
    }
    let manifest = json!({"format":FORMAT,"version":1,"status":"verified_partial_model_distance_preview","frame":"ICRS","reference_epoch_jyear":2017.5,"epoch_scale":"TCB","distance_policy":POLICY,"distance_method":"Gaia DR4 ap_xp GSP-Phot median; 16th/84th percentiles; single-star model; not precision-core approval","source_work":work.canonicalize()?,"summary":summary,"sampling_progress":progress,"completed_partitions":state["partitions"],"files":files,"sampling":"Stratified points; population weights apply to selected Gaia parent population, not unobserved Galactic stars"});
    fs::write(
        stage.path().join("manifest.json"),
        serde_json::to_vec_pretty(&manifest)?,
    )?;
    load_preview(stage.path())?;
    fs::rename(stage.path(), &destination)?;
    Ok(destination)
}

fn write_records(rows: &[PreviewRecord], path: &Path, digest: &str) -> Result<()> {
    let mut fields = Vec::new();
    let mut arrays: Vec<ArrayRef> = Vec::new();
    macro_rules! field {
        ($name:expr,$unit:expr,$array:expr) => {{
            let a: ArrayRef = Arc::new($array);
            fields.push(
                Field::new($name, a.data_type().clone(), true)
                    .with_metadata(HashMap::from([("unit".into(), $unit.into())])),
            );
            arrays.push(a);
        }};
    }
    field!(
        "source_id",
        "1",
        UInt64Array::from(rows.iter().map(|r| r.source_id).collect::<Vec<_>>())
    );
    field!(
        "random_index",
        "1",
        UInt64Array::from(rows.iter().map(|r| r.random_index).collect::<Vec<_>>())
    );
    field!(
        "stratum",
        "1",
        StringArray::from(rows.iter().map(|r| r.stratum.as_str()).collect::<Vec<_>>())
    );
    macro_rules! float {
        ($name:expr,$unit:expr,$value:expr) => {
            field!(
                $name,
                $unit,
                Float64Array::from(rows.iter().map($value).collect::<Vec<_>>())
            );
        };
    }
    float!("ra_deg", "deg", |r: &PreviewRecord| Some(r.ra_deg));
    float!("dec_deg", "deg", |r: &PreviewRecord| Some(r.dec_deg));
    float!("distance_pc", "pc", |r: &PreviewRecord| Some(r.distance_pc));
    float!("lower_pc", "pc", |r: &PreviewRecord| r.lower_pc);
    float!("upper_pc", "pc", |r: &PreviewRecord| r.upper_pc);
    for (axis, name) in ["x", "y", "z"].iter().enumerate() {
        float!(format!("direction_{name}"), "1", |r: &PreviewRecord| Some(
            r.direction[axis]
        ));
        float!(format!("position_{name}_pc"), "pc", |r: &PreviewRecord| r
            .position
            .map(|v| v[axis]));
    }
    for (name, getter, unit) in [
        (
            "g_mag",
            (|r: &PreviewRecord| r.g_mag) as fn(&PreviewRecord) -> Option<f64>,
            "mag",
        ),
        ("bp_mag", |r: &PreviewRecord| r.bp_mag, "mag"),
        ("rp_mag", |r: &PreviewRecord| r.rp_mag, "mag"),
        ("parallax_mas", |r: &PreviewRecord| r.parallax_mas, "mas"),
        (
            "parallax_error_mas",
            |r: &PreviewRecord| r.parallax_error_mas,
            "mas",
        ),
        ("mcmc_spread", |r: &PreviewRecord| r.mcmc_spread, "1"),
    ] {
        float!(name, unit, getter);
    }
    float!("population_weight", "1", |r: &PreviewRecord| Some(
        r.population_weight
    ));
    float!("inclusion_probability", "1", |r: &PreviewRecord| Some(
        r.inclusion_probability
    ));
    field!(
        "population",
        "1",
        UInt64Array::from(rows.iter().map(|r| r.population).collect::<Vec<_>>())
    );
    field!(
        "sample_rows",
        "1",
        UInt64Array::from(rows.iter().map(|r| r.sample_rows).collect::<Vec<_>>())
    );
    field!(
        "model_library",
        "1",
        StringArray::from(
            rows.iter()
                .map(|r| r.model_library.as_deref())
                .collect::<Vec<_>>()
        )
    );
    field!(
        "unreliable_astrometry",
        "1",
        BooleanArray::from(
            rows.iter()
                .map(|r| r.unreliable_astrometry)
                .collect::<Vec<_>>()
        )
    );
    field!(
        "renderable",
        "1",
        BooleanArray::from(rows.iter().map(|r| r.renderable()).collect::<Vec<_>>())
    );
    let schema = Arc::new(Schema::new_with_metadata(
        fields,
        HashMap::from([
            ("format".into(), FORMAT.into()),
            ("version".into(), "1".into()),
            ("frame".into(), "ICRS".into()),
            ("reference_epoch_jyear".into(), "2017.5".into()),
            ("epoch_scale".into(), "TCB".into()),
            ("distance_policy".into(), POLICY.into()),
            ("input_sha256".into(), digest.into()),
        ]),
    ));
    let batch = RecordBatch::try_new(schema.clone(), arrays)?;
    let mut writer = FileWriter::try_new(File::create(path)?, &schema)?;
    writer.write(&batch)?;
    writer.finish()?;
    Ok(())
}

pub fn load_preview(cache: &Path) -> Result<Preview> {
    let m: Value = serde_json::from_slice(&fs::read(cache.join("manifest.json"))?)?;
    ensure!(
        m["format"] == FORMAT
            && m["version"] == 1
            && m["status"] == "verified_partial_model_distance_preview"
            && m["distance_policy"] == POLICY,
        "Unsupported Galaxy preview"
    );
    for (name, info) in m["files"].as_object().context("Missing preview files")? {
        ensure!(
            !Path::new(name).is_absolute()
                && Path::new(name)
                    .components()
                    .all(|c| matches!(c, std::path::Component::Normal(_))),
            "Invalid preview path"
        );
        let p = cache.join(name);
        ensure!(
            p.metadata()?.len() == info["bytes"].as_u64().context("Missing size")?
                && sha256_file(&p)? == info["sha256"].as_str().context("Missing checksum")?,
            "Preview integrity failure {name}"
        );
    }
    let summary: PreviewSummary = serde_json::from_value(m["summary"].clone())?;
    ensure!(
        m["files"].get("stars.arrow").is_some()
            && m["files"].get("acquisition-state.json").is_some(),
        "Missing preview cache evidence"
    );
    let parts: Vec<Part> = serde_json::from_value(m["completed_partitions"].clone())?;
    ensure!(
        parts.len() == summary.completed_strata,
        "Preview coverage mismatch"
    );
    let state: Value = serde_json::from_slice(&fs::read(cache.join("acquisition-state.json"))?)?;
    checkpoint_parts(&state)?;
    ensure!(
        state["partitions"] == m["completed_partitions"],
        "Pinned acquisition membership mismatch"
    );
    ensure!(
        source_fingerprint(&state)? == summary.input_sha256,
        "Pinned acquisition fingerprint mismatch"
    );
    let progress = sampling_progress(&state, &parts)?;
    if let Some(saved) = m.get("sampling_progress") {
        ensure!(
            serde_json::from_value::<SamplingProgress>(saved.clone())? == progress,
            "Sampling progress mismatch"
        );
    }
    for part in &parts {
        for (name, info) in &part.files {
            let copied = &m["files"][format!("native/{name}")];
            ensure!(
                copied["sha256"] == info.sha256 && copied["bytes"] == info.bytes,
                "Missing native evidence {name}"
            );
        }
    }
    let reader = FileReader::try_new(File::open(cache.join("stars.arrow"))?, None)?;
    let schema = reader.schema();
    for (key, value) in [
        ("version", "1"),
        ("frame", "ICRS"),
        ("reference_epoch_jyear", "2017.5"),
        ("epoch_scale", "TCB"),
    ] {
        ensure!(
            schema.metadata().get(key).map(String::as_str) == Some(value),
            "Preview coordinate/format metadata changed: {key}"
        );
    }
    ensure!(
        schema.metadata().get("format").map(String::as_str) == Some(FORMAT)
            && schema.metadata().get("distance_policy").map(String::as_str) == Some(POLICY)
            && schema.metadata().get("input_sha256") == Some(&summary.input_sha256),
        "Preview cache metadata mismatch"
    );
    units(
        &schema,
        &[
            ("distance_pc", "pc"),
            ("lower_pc", "pc"),
            ("upper_pc", "pc"),
            ("position_x_pc", "pc"),
            ("position_y_pc", "pc"),
            ("position_z_pc", "pc"),
            ("direction_x", "1"),
            ("direction_y", "1"),
            ("direction_z", "1"),
            ("parallax_mas", "mas"),
            ("parallax_error_mas", "mas"),
            ("population_weight", "1"),
            ("inclusion_probability", "1"),
            ("g_mag", "mag"),
        ],
    )?;
    let mut records = Vec::new();
    let mut ids = HashSet::new();
    for batch in reader {
        let b = batch?;
        for i in 0..b.num_rows() {
            let direction = [
                num(&b, "direction_x", i)?.context("Missing direction")?,
                num(&b, "direction_y", i)?.context("Missing direction")?,
                num(&b, "direction_z", i)?.context("Missing direction")?,
            ];
            let id = integer(&b, "source_id", i)?;
            ensure!(
                id > 0 && ids.insert(id),
                "Duplicate/invalid cache source ID"
            );
            let ra = num(&b, "ra_deg", i)?.context("Missing RA")?;
            let dec = num(&b, "dec_deg", i)?.context("Missing Dec")?;
            let expected =
                icrs_direction(Some(ra), Some(dec)).context("Invalid cached direction")?;
            ensure!(
                expected
                    .iter()
                    .zip(direction)
                    .all(|(a, b)| (a - b).abs() < 2e-14),
                "Cached/native direction disagreement"
            );
            let d = num(&b, "distance_pc", i)?.context("Missing model median")?;
            let lo = num(&b, "lower_pc", i)?;
            let hi = num(&b, "upper_pc", i)?;
            ensure!(d.is_finite() && d > 0., "Invalid cached model median");
            let position = match (
                num(&b, "position_x_pc", i)?,
                num(&b, "position_y_pc", i)?,
                num(&b, "position_z_pc", i)?,
            ) {
                (Some(x), Some(y), Some(z)) => Some([x, y, z]),
                (None, None, None) => None,
                _ => anyhow::bail!("Partial Cartesian position"),
            };
            ensure!(
                position.is_some() == interval_valid(d, lo, hi)
                    && boolean(&b, "renderable", i)? == Some(position.is_some()),
                "Invalid preview distance hold"
            );
            if let Some(p) = position {
                ensure!(
                    p.iter()
                        .zip(direction)
                        .all(|(p, v)| (p - v * d).abs() < 1e-8),
                    "Changed model position"
                );
            }
            records.push(PreviewRecord {
                source_id: id,
                random_index: integer(&b, "random_index", i)?,
                stratum: string(&b, "stratum", i)?.context("Missing stratum")?,
                ra_deg: num(&b, "ra_deg", i)?.context("Missing RA")?,
                dec_deg: num(&b, "dec_deg", i)?.context("Missing Dec")?,
                direction,
                distance_pc: d,
                lower_pc: lo,
                upper_pc: hi,
                position,
                g_mag: num(&b, "g_mag", i)?,
                bp_mag: num(&b, "bp_mag", i)?,
                rp_mag: num(&b, "rp_mag", i)?,
                parallax_mas: num(&b, "parallax_mas", i)?,
                parallax_error_mas: num(&b, "parallax_error_mas", i)?,
                unreliable_astrometry: boolean(&b, "unreliable_astrometry", i)?,
                model_library: string(&b, "model_library", i)?,
                mcmc_spread: num(&b, "mcmc_spread", i)?,
                population: integer(&b, "population", i)?,
                sample_rows: integer(&b, "sample_rows", i)?,
                inclusion_probability: num(&b, "inclusion_probability", i)?
                    .context("Missing probability")?,
                population_weight: num(&b, "population_weight", i)?.context("Missing weight")?,
            });
        }
    }
    ensure!(
        records.len() == summary.rows
            && records.iter().filter(|r| r.renderable()).count() == summary.renderable,
        "Incomplete preview cache"
    );
    ensure!(
        summary.held_invalid_interval == summary.rows - summary.renderable
            && summary.planned_strata == 1728
            && summary.partial == (progress.detail_complete_strata < 1728),
        "Invalid preview summary"
    );
    for r in &records {
        ensure!(
            r.sample_rows > 0
                && r.population >= r.sample_rows
                && r.population_weight == r.population as f64 / r.sample_rows as f64
                && r.inclusion_probability == r.sample_rows as f64 / r.population as f64,
            "Changed cached sampling weights"
        );
    }
    Ok(Preview {
        strata: stratum_progress(&parts, &progress),
        summary,
        progress,
        records,
        cache: Some(cache.to_owned()),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn bulk_meter_changes_never_change_catalogue_fingerprint_or_block_progress() {
        let dir=tempfile::tempdir().unwrap();let work=dir.path();fs::create_dir(work.join("bulk-v1")).unwrap();
        let state=json!({"format":"starmaps.gaia-structure-work","version":1,"healpix_nested_level":2,
            "strata_count":1728,"shell_edges_pc":SHELLS,"partitions":[],"completed_rows":0,"completed_strata":0,
            "quota_per_stratum":4096,"coverage_quota":256,"query_mode":"bulk-parquet"});
        fs::write(work.join("state.json"),serde_json::to_vec(&state).unwrap()).unwrap();
        let path=work.join("bulk-v1/transfer.json");fs::write(&path,b"{\"wire_bytes\":100}").unwrap();
        let a=download_progress(work).unwrap();fs::write(&path,b"{\"wire_bytes\":200}").unwrap();
        let b=download_progress(work).unwrap();assert_eq!(a.fingerprint,b.fingerprint);assert_eq!(b.bulk.unwrap().wire_bytes,Some(200));
        fs::write(&path,b"broken").unwrap();let c=download_progress(work).unwrap();
        assert_eq!(a.fingerprint,c.fingerprint);assert!(c.bulk.unwrap().error.is_some());
    }
    #[test]
    fn retired_and_satisfied_deferrals_are_not_reported_as_pending_retries() {
        let state = json!({"deferred_strata": {
            "q8:cell-00-shell-00": {}, "q256:cell-01-shell-00": {},
            "q256:cell-02-shell-00": {}, "q1024:cell-02-shell-00": {},
            "q256:cell-03-shell-00": {}
        }});
        let parts: Vec<Part> = serde_json::from_value(json!([{
            "id":"cell-01-shell-00", "cell":1,"healpix_nested_level":2,
            "source_id_lo":0,"source_id_hi":0,"distance_lo_pc":0,"distance_hi_pc":300,
            "population_rows":1000,"sample_rows":256,"files":{}
        }])).unwrap();
        let sampling = SamplingProgress { coverage_quota:256, final_quota:4096,
            coverage_complete_strata:1, detail_complete_strata:0 };
        assert_eq!(active_deferrals(&state,&parts,&sampling), vec!["cell-02-shell-00", "cell-03-shell-00"]);
    }
    #[test]
    fn preview_disk_budget_includes_pending_writes_and_reserve() {
        let d = tempfile::tempdir().unwrap();
        fs::write(d.path().join("existing"), b"1234").unwrap();
        assert!(check_space(d.path(), 4, 7, 0).is_err());
        assert!(check_space(d.path(), 0, 1024, u64::MAX).is_err());
        assert!(check_space(d.path(), 4, 1024, 0).is_ok());
    }
    #[test]
    fn uncertain_distances_require_finite_ordered_positive_bounds() {
        assert!(interval_valid(12000., Some(10000.), Some(18000.)));
        for (lo, hi) in [
            (None, Some(18000.)),
            (Some(0.), Some(18000.)),
            (Some(15000.), Some(18000.)),
            (Some(10000.), Some(9000.)),
            (Some(f64::NAN), Some(18000.)),
        ] {
            assert!(!interval_valid(12000., lo, hi));
        }
    }
    #[test]
    fn count_votables_reject_trailing_errors_and_external_streams() {
        let d = tempfile::tempdir().unwrap();
        let p = d.path().join("count.vot");
        let good = "<VOTABLE><RESOURCE><INFO name=\"QUERY_STATUS\" value=\"OK\"/><TABLE><FIELD name=\"n\" datatype=\"long\"/><DATA><TABLEDATA><TR><TD>256</TD></TR></TABLEDATA></DATA></TABLE></RESOURCE></VOTABLE>";
        fs::write(&p, good).unwrap();
        assert_eq!(vot_count(&p).unwrap(), 256);
        fs::write(&p, good.replace("</TR>", "</TR><TR><TD>10</TD></TR>")).unwrap();
        assert!(vot_count(&p).is_err());
        fs::write(
            &p,
            good.replace(
                "</RESOURCE>",
                "<INFO name=\"QUERY_STATUS\" value=\"ERROR\"/></RESOURCE>",
            ),
        )
        .unwrap();
        assert!(vot_count(&p).is_err());
    }
}
