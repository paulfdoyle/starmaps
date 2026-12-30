//! Scientific subset controls and full-row acquisition telemetry.
use eframe::egui;
use starmaps_app::{repository,properties::Properties};
use std::{sync::{Arc,mpsc},time::{Duration,Instant}};

pub struct State {
    pub group:String,pub hosts:bool,pub data:Option<Arc<Properties>>,pub error:String,
    pending:Option<mpsc::Receiver<anyhow::Result<Properties>>>,stamp:String,last:Instant,
    archive:Vec<serde_json::Value>,
}
impl State {
    pub fn new(group:String,hosts:bool)->Self {
        let data=Properties::load(&repository().join("data/processed/star-database/properties.json"));
        let (data,error)=match data {Ok(p)=>(Some(Arc::new(p)),String::new()),Err(e)=>(None,e.to_string())};
        Self{group,hosts,data,error,pending:None,stamp:String::new(),last:Instant::now()-Duration::from_secs(10),archive:Vec::new()}
    }
    pub fn active(&self)->bool {self.group!="ALL" || self.hosts}
    pub fn tick(&mut self)->bool {
        let mut changed=false;
        if let Some(result)=self.pending.as_ref().and_then(|r|r.try_recv().ok()) {
            match result {Ok(p)=>{self.data=Some(Arc::new(p));self.error.clear();changed=true;},Err(e)=>self.error=e.to_string()};self.pending=None;
        }
        if self.last.elapsed()<Duration::from_secs(5) {return changed;}
        self.last=Instant::now();let path=repository().join("data/processed/star-database/properties.json");
        if let Ok(stamp)=std::fs::read_to_string(&path) {
            if stamp!=self.stamp && self.pending.is_none() {
                self.stamp=stamp;let (send,recv)=mpsc::channel();
                std::thread::spawn(move||{let _=send.send(Properties::load(&path));});self.pending=Some(recv);
            }
        }
        self.archive=(0..2).filter_map(|i|std::fs::read(repository().join(format!("data/raw/candidates/gaia-archive-v1/worker-{i}/progress.json"))).ok().and_then(|b|serde_json::from_slice(&b).ok())).collect();
        changed
    }
    pub fn controls(&mut self,ui:&mut egui::Ui)->bool {
        let previous=(self.group.clone(),self.hosts);
        egui::CollapsingHeader::new("Scientific subsets").show(ui,|ui| {
            ui.add_enabled_ui(self.data.is_some(),|ui| {
                egui::ComboBox::from_label("Published type").selected_text(&self.group).show_ui(ui,|ui| {
                    for t in ["ALL","O","B","A","F","G","K","M","UCD","AGBC","WD","OTHER","UNKNOWN"] {ui.selectable_value(&mut self.group,t.into(),t);}
                });
                ui.checkbox(&mut self.hosts,"Confirmed planet hosts");
            });
            ui.small("Native published type labels; original quality flags retained. Unclassified or not yet enriched = UNKNOWN.");
            ui.small("NASA host tags require exact release-specific IDs. No tag does not mean no planets.");
            ui.small("Type/host cuts select retained preview stars before the draw limit. Structure maps follow the selection; acquisition coverage describes downloaded data.");
            if let Some(p)=&self.data {ui.small(format!("{} verified type/host annotations",super::viewer_ui::number(p.rows)));}
            if !self.error.is_empty() {ui.colored_label(egui::Color32::LIGHT_RED,&self.error);}
        });
        previous!=(self.group.clone(),self.hosts)
    }
    pub fn downloads(&self,ui:&mut egui::Ui) {
        if self.archive.is_empty() {return;}
        egui::CollapsingHeader::new("Full-row Gaia archive").default_open(true).show(ui,|ui| {
            let sum=|key:&str|self.archive.iter().map(|v|v[key].as_u64().unwrap_or(0)).sum::<u64>();
            let rows=|kind:&str|self.archive.iter().map(|v|v["verified_rows_by_product"][kind].as_u64().unwrap_or(0)).sum::<u64>();
            ui.label(format!("{} main-source rows retained",super::viewer_ui::number(rows("source"))));
            ui.small(format!("{} AP rows (overlap; not extra stars)",super::viewer_ui::number(rows("ap"))));
            ui.small(format!("{} / {} whole files verified",super::viewer_ui::number(sum("verified_files")),super::viewer_ui::number(sum("assigned_files"))));
            ui.small(format!("{:.2} GiB transferred · {:.2} GiB compact",sum("wire_bytes") as f64/1073741824.,sum("retained_bytes") as f64/1073741824.));
            ui.small(format!("{:.0} GiB archive allocation · live 20 GiB writer reserve",sum("cap_bytes") as f64/1073741824.));
            ui.small("Full-row products are separate from the model-sample preview. The database indexes only sealed verified files.");
            for v in &self.archive {ui.small(format!("Worker {} · {} · last verified {}",v["worker"],v["phase"].as_str().unwrap_or("unknown"),v["updated_utc"].as_str().unwrap_or("unknown")));}
        });
    }
    pub fn audit(&self)->serde_json::Value {serde_json::json!({"published_type":self.group,"planet_hosts_only":self.hosts,"annotation_sha256":self.data.as_ref().map(|p|&p.sha256),"unknown_means":"unclassified or not enriched; no inferred types","archive":self.archive})}
}
