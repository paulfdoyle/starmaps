//! Bounded local database browsing. Orbital elements never become fake ephemerides.
use eframe::egui;
use serde_json::Value;
use std::{sync::mpsc,time::{Duration,Instant}};

pub struct State {
    search:String,
    class:String,
    neo:bool,
    offset:usize,
    data:Value,
    status:Value,
    error:String,
    pending:Option<mpsc::Receiver<Result<Value,String>>>,
    last_probe:Instant,
}
impl Default for State {
    fn default()->Self {Self{search:String::new(),class:String::new(),neo:false,offset:0,
        data:Value::Null,status:Value::Null,error:String::new(),pending:None,
        last_probe:Instant::now()-Duration::from_secs(10)}}
}
impl State {
    fn request(&mut self) {
        if self.pending.is_some(){return;}
        let root=starmaps_app::repository();let search=self.search.clone();let class=self.class.clone();
        let neo=self.neo;let offset=self.offset;let(send,receive)=mpsc::channel();
        std::thread::spawn(move||{
            let result=(||->Result<Value,String>{
                let mut cmd=std::process::Command::new(root.join(".venv/bin/python"));
                cmd.arg(root.join("scripts/query_small_bodies.py")).arg("--search").arg(search)
                    .arg("--class").arg(class).arg("--offset").arg(offset.to_string()).current_dir(&root);
                if neo{cmd.arg("--neo");}
                let out=cmd.output().map_err(|e|e.to_string())?;
                if out.stdout.len()>2*1024*1024{return Err("Local query exceeded bounded response".into());}
                let value:Value=serde_json::from_slice(&out.stdout).map_err(|e|e.to_string())?;
                if !out.status.success(){return Err(value["error"].as_str().unwrap_or("Local query failed").into());}
                Ok(value)
            })();let _=send.send(result);
        });self.pending=Some(receive);
    }
    pub fn controls(&mut self,ui:&mut egui::Ui){
        ui.collapsing("JPL small-body database",|ui|{
            if self.last_probe.elapsed()>Duration::from_secs(5){
                self.last_probe=Instant::now();
                if let Ok(b)=std::fs::read(starmaps_app::repository().join("datasets/jpl-sbdb/status.json")){
                    if let Ok(v)=serde_json::from_slice::<Value>(&b){self.status=v;}
                }
            }
            if let Some(result)=self.pending.as_ref().and_then(|r|r.try_recv().ok()){
                self.pending=None;match result{Ok(data)=>{self.data=data;self.error.clear();},Err(e)=>self.error=e}
            }
            let complete=self.status["status"]=="verified_complete";
            let count=if complete{self.status["rows"].as_u64()}else{self.status["rows_verified"].as_u64()}.unwrap_or(0);
            ui.label(format!("{count} small bodies {}",if complete{"verified · full catalogue"}else{"verified so far · download running"}));
            ui.small("Measured orbits and physical properties. No current positions or shapes inferred from these elements.");
            ui.add(egui::TextEdit::singleline(&mut self.search).hint_text("Name, designation or SPK-ID"));
            egui::ComboBox::from_id_salt("jpl-orbit-class").selected_text(if self.class.is_empty(){"All orbit classes"}else{&self.class}).show_ui(ui,|ui|{
                ui.selectable_value(&mut self.class,String::new(),"All orbit classes");
                if let Some(classes)=self.status["classes"].as_object(){for(code,count)in classes{
                    if code!="null"{ui.selectable_value(&mut self.class,code.clone(),format!("{code} · {count}"));}
                }}
            });
            ui.checkbox(&mut self.neo,"Near-Earth objects only");
            if ui.add_enabled(complete&&self.pending.is_none(),egui::Button::new("Search local database")).clicked(){self.offset=0;self.request();}
            if self.pending.is_some(){ui.spinner();ui.ctx().request_repaint_after(Duration::from_millis(100));}
            if !self.error.is_empty(){ui.small(&self.error);}
            if let Some(rows)=self.data["rows"].as_array(){
                ui.small(if rows.is_empty(){"No matching bodies".into()}else{format!("{} matches · entries {}–{}",self.data["total_matching"],self.offset+1,self.offset+rows.len())});
                for row in rows {
                    let name=row["full_name"].as_str().unwrap_or("Unnamed source");
                    ui.collapsing(name,|ui|{
                        ui.code(format!("SPK-ID {} · {}",row["spkid"].as_str().unwrap_or(""),row["class"].as_str().unwrap_or("")));
                        ui.small("epoch and tp: Julian date TDB · a/q/ad: au · angles: degrees. Native uncertainties retained; no covariance inferred.");
                        egui::Grid::new(("small-body-fields",name)).striped(true).show(ui,|ui|{
                            if let Some(values)=row.as_object(){for(key,value)in values{
                                ui.label(key).on_hover_text(self.data["field_metadata"][key]["description"].as_str().unwrap_or("Native JPL field"));ui.label(value.as_str().unwrap_or("Not supplied"));
                                ui.label(self.data["field_metadata"][key]["units"].as_str().unwrap_or(""));ui.end_row();
                            }}
                        });
                        ui.hyperlink_to("Native JPL record",format!("https://ssd.jpl.nasa.gov/tools/sbdb_lookup.html#/?sstr={}",row["spkid"].as_str().unwrap_or("")));
                    });
                }
                let total=self.data["total_matching"].as_u64().unwrap_or(0)as usize;
                ui.horizontal(|ui|{
                    if ui.add_enabled(self.offset>0&&self.pending.is_none(),egui::Button::new("Previous 25")).clicked(){self.offset=self.offset.saturating_sub(25);self.request();}
                    if ui.add_enabled(self.offset+25<total&&self.pending.is_none(),egui::Button::new("Next 25")).clicked(){self.offset+=25;self.request();}
                });
                ui.small(self.data["note"].as_str().unwrap_or(""));
            }
            ui.hyperlink_to("JPL SBDB source and units","https://ssd-api.jpl.nasa.gov/doc/sbdb_query.html");
        });
    }
}
