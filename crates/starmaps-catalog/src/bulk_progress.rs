//! Read-only transfer telemetry. Meter errors never invalidate verified stars.
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::{fs, path::Path, time::{SystemTime, UNIX_EPOCH}};

const GIB: f64 = (1_u64 << 30) as f64;

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct BulkProgress {
    pub phase: String,
    pub wire_bytes: Option<u64>,
    pub transfer_limit_bytes: Option<u64>,
    #[serde(default)]
    pub transfer_unlimited: bool,
    pub recent_bytes_per_second: Option<f64>,
    pub cell: Option<usize>,
    pub cell_transfer_total_bytes: Option<u64>,
    pub cell_transfer_remaining_bytes: Option<u64>,
    pub cap_eta_seconds: Option<f64>,
    pub cell_transfer_eta_seconds: Option<f64>,
    pub plan_transfer_total_bytes: Option<u64>,
    pub plan_transfer_remaining_bytes: Option<u64>,
    pub plan_transfer_eta_seconds: Option<f64>,
    pub snapshot_age_seconds: Option<f64>,
    pub stale: bool,
    pub error: Option<String>,
    pub message: Option<String>,
}

fn json(path: &Path) -> Option<Value> {
    serde_json::from_slice(&fs::read(path).ok()?).ok()
}

fn allowance(value: &Value) -> Option<u64> {
    value.as_f64().filter(|v| v.is_finite() && *v > 0. && *v < u64::MAX as f64 / GIB)
        .map(|v| (v * GIB) as u64)
}

pub fn from_values(raw: &Value, run: &Value, plan: &Value, running: Option<bool>, cell: Option<usize>, now: f64) -> BulkProgress {
    let mut phase = if running == Some(false) && matches!(run["phase"].as_str(), Some("paused_limits" | "complete")) {
        run["phase"].as_str()
    } else { raw["phase"].as_str().or(run["phase"].as_str()) }.unwrap_or("unavailable").to_owned();
    let unlimited=raw.get("transfer_limit_bytes").is_some_and(Value::is_null);
    if running==Some(false) && (matches!(phase.as_str(), "starting"|"downloading"|"preparing_cell"|"processing"|"verifying_file"|"publishing")
        || (unlimited && phase=="paused_limits" && run["reason"].as_str().is_some_and(|s|s.contains("transfer limit")))) {phase="idle".into();}
    let active = matches!(phase.as_str(), "starting" | "downloading" | "preparing_cell" | "processing" | "verifying_file" | "publishing");
    let age = raw["updated_unix_seconds"].as_f64().filter(|v|v.is_finite()).map(|v|(now-v).max(0.));
    let stale = active && age.is_none_or(|v|v>15.);
    let rate = if active && running == Some(true) && !stale {
        raw["recent_bytes_per_second"].as_f64().filter(|v|v.is_finite() && *v>=0.)
    } else { None };
    let wire = raw["wire_bytes"].as_u64();
    let limit = if unlimited {None} else {raw["transfer_limit_bytes"].as_u64().filter(|v|*v>0)
        .or_else(||allowance(&run["transfer_limit_gib"]))
        .or_else(||allowance(&plan["transfer_limit_gib"]))};
    let remaining = raw["cell_transfer_remaining_bytes"].as_u64();
    let eta = |bytes: Option<u64>| rate.filter(|v|*v>0.).zip(bytes)
        .map(|(rate,bytes)|bytes as f64/rate).filter(|v|v.is_finite());
    let plan_remaining=raw["plan_transfer_remaining_bytes"].as_u64();
    BulkProgress { phase, wire_bytes:wire, transfer_limit_bytes:limit,transfer_unlimited:unlimited,
        recent_bytes_per_second:rate, cell:raw["cell"].as_u64().and_then(|v|usize::try_from(v).ok()).filter(|v|*v<192).or(cell),
        cell_transfer_total_bytes:raw["cell_transfer_total_bytes"].as_u64(), cell_transfer_remaining_bytes:remaining,
        cap_eta_seconds:eta(wire.zip(limit).map(|(wire,limit)|limit.saturating_sub(wire))),
        cell_transfer_eta_seconds:eta(remaining.filter(|v|*v>0)),snapshot_age_seconds:age,stale,error:None,
        plan_transfer_total_bytes:raw["plan_transfer_total_bytes"].as_u64(),plan_transfer_remaining_bytes:plan_remaining,
        plan_transfer_eta_seconds:eta(plan_remaining.filter(|v|*v>0)),
        message:run["reason"].as_str().map(str::to_owned) }
}

pub fn read(work: &Path, running: Option<bool>, cell: Option<usize>) -> BulkProgress {
    let root=work.join("bulk-v1");
    let run=json(&root.join("run.json")).unwrap_or(Value::Null);
    let plan=json(&root.join("plan.json")).unwrap_or(Value::Null);
    let Some(raw)=json(&root.join("transfer.json")) else {
        return BulkProgress { phase:"unavailable".into(),cell,error:Some("Transfer metrics temporarily unavailable".into()),..Default::default() };
    };
    let now=SystemTime::now().duration_since(UNIX_EPOCH).map(|v|v.as_secs_f64()).unwrap_or(0.);
    from_values(&raw,&run,&plan,running,cell,now)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    #[test]
    fn estimates_use_remaining_bytes_and_actual_allowance() {
        let p=from_values(&json!({"phase":"downloading","wire_bytes":400,"transfer_limit_bytes":1000,
            "recent_bytes_per_second":100.,"updated_unix_seconds":100.,"cell_transfer_remaining_bytes":200}),
            &Value::Null,&Value::Null,Some(true),Some(17),105.);
        assert_eq!(p.cap_eta_seconds,Some(6.));assert_eq!(p.cell_transfer_eta_seconds,Some(2.));assert_eq!(p.cell,Some(17));
    }
    #[test]
    fn paused_stale_zero_rate_and_verifying_never_claim_completion_eta() {
        let raw=json!({"phase":"downloading","wire_bytes":999,"transfer_limit_bytes":1000,
            "recent_bytes_per_second":100.,"updated_unix_seconds":100.,"cell_transfer_remaining_bytes":200});
        for (running,run,now) in [(Some(false),json!({"phase":"paused_limits"}),101.),(Some(true),Value::Null,120.)] {
            let p=from_values(&raw,&run,&Value::Null,running,None,now);assert_eq!(p.cap_eta_seconds,None);assert_eq!(p.recent_bytes_per_second,None);
        }
        let mut zero=raw.clone();zero["recent_bytes_per_second"]=json!(0.);
        let p=from_values(&zero,&Value::Null,&Value::Null,Some(true),None,101.);assert_eq!(p.cap_eta_seconds,None);
        zero["recent_bytes_per_second"]=json!(100.);zero["cell_transfer_remaining_bytes"]=json!(0);
        let p=from_values(&zero,&Value::Null,&Value::Null,Some(true),None,101.);assert_eq!(p.cell_transfer_eta_seconds,None);
    }
    #[test]
    fn legacy_checkpoint_keeps_bytes_and_real_cap_without_inventing_speed() {
        let p=from_values(&json!({"wire_bytes":500}),&json!({"phase":"paused_limits"}),&json!({"transfer_limit_gib":64}),Some(false),Some(153),100.);
        assert_eq!(p.transfer_limit_bytes,Some(64<<30));assert_eq!(p.wire_bytes,Some(500));assert_eq!(p.recent_bytes_per_second,None);assert_eq!(p.phase,"paused_limits");
    }
    #[test]
    fn explicit_unlimited_overrides_the_old_trial_allowance_and_estimates_remaining_plan() {
        let p=from_values(&json!({"phase":"downloading","wire_bytes":400,"transfer_limit_bytes":null,
            "recent_bytes_per_second":100.,"updated_unix_seconds":100.,"plan_transfer_remaining_bytes":2000}),
            &json!({"transfer_limit_gib":64}),&json!({"transfer_limit_gib":64}),Some(true),None,101.);
        assert!(p.transfer_unlimited);assert_eq!(p.transfer_limit_bytes,None);assert_eq!(p.cap_eta_seconds,None);
        assert_eq!(p.plan_transfer_eta_seconds,Some(20.));
    }
    #[test]
    fn invalid_or_missing_meter_is_isolated_from_catalogue_loading() {
        let dir=tempfile::tempdir().unwrap();fs::create_dir(dir.path().join("bulk-v1")).unwrap();
        fs::write(dir.path().join("bulk-v1/transfer.json"),b"broken").unwrap();
        assert!(read(dir.path(),Some(true),None).error.is_some());
        let p=from_values(&json!({"phase":"downloading","wire_bytes":1200,"transfer_limit_bytes":1000,
            "recent_bytes_per_second":100.,"updated_unix_seconds":100.}),&Value::Null,&Value::Null,Some(true),None,101.);
        assert_eq!(p.cap_eta_seconds,Some(0.));
    }
}
