//! Embed the shared rover journey renderer in the native Starmaps window.
//! The native landing-site simulator remains independent and retains its state.
use eframe::egui;
use std::{io::{Read, Write}, net::{SocketAddr, TcpListener, TcpStream}, path::PathBuf,
    process::{Child, Command, Stdio}, sync::mpsc, time::Duration};

#[derive(Clone, Copy, PartialEq, Eq, Default)]
enum Page { #[default] Routes, Sites }
impl Page {
    fn query(self) -> &'static str { match self {
        Self::Routes => "explorer=journeys&host=starmaps",
        Self::Sites => "explorer=mars-stereo-route&host=starmaps",
    }}
}
struct Service { base: String, child: Option<Child> }
impl Drop for Service {
    fn drop(&mut self) { if let Some(child)=self.child.as_mut() { let _=child.kill(); let _=child.wait(); } }
}
fn compatible(port: u16, root: &std::path::Path) -> bool {
    let address=SocketAddr::from(([127,0,0,1],port));
    let Ok(mut stream)=TcpStream::connect_timeout(&address,Duration::from_millis(150)) else { return false; };
    let _=stream.set_read_timeout(Some(Duration::from_millis(500)));
    let _=stream.set_write_timeout(Some(Duration::from_millis(500)));
    if stream.write_all(b"GET /api/mars-app HTTP/1.0\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n").is_err() {return false;}
    let mut bytes=String::new(); if stream.take(8192).read_to_string(&mut bytes).is_err(){return false;}
    let Some((_,body))=bytes.split_once("\r\n\r\n") else{return false;};
    serde_json::from_str::<serde_json::Value>(body).is_ok_and(|v| v["protocol"]=="starmaps.mars-app.v1" && v["quality"]=="sharp-map-gaps-v1" && v["repository"].as_str()==root.to_str())
}
fn start_service(root: PathBuf) -> anyhow::Result<Service> {
    if compatible(8774,&root) {return Ok(Service{base:"http://127.0.0.1:8774".into(),child:None});}
    // Use a private loopback port if a different companion already owns 8774.
    // Never terminate or replace another process to obtain the port.
    let listener=TcpListener::bind(("127.0.0.1",0))?;let port=listener.local_addr()?.port();drop(listener);
    let python=root.join(".venv/bin/python");anyhow::ensure!(python.is_file(),"The Starmaps Python environment is missing");
    let log_dir=std::env::temp_dir().join("starmaps-mars");std::fs::create_dir_all(&log_dir)?;
    let log=std::fs::File::create(log_dir.join(format!("service-{port}.log")))?;
    let child=Command::new(python).current_dir(&root).arg("-u").arg(root.join("tools/galaxy_atlas/atlas.py"))
        .args(["serve","--port",&port.to_string(),"--owner-pid",&std::process::id().to_string()]).stdin(Stdio::null()).stdout(log.try_clone()?).stderr(log).spawn()?;
    let mut service=Service{base:format!("http://127.0.0.1:{port}"),child:Some(child)};
    for _ in 0..80 {
        if compatible(port,&root){return Ok(service);}
        if let Some(status)=service.child.as_mut().unwrap().try_wait()? {anyhow::bail!("Mars service exited: {status}. Log: {}",log_dir.display());}
        std::thread::sleep(Duration::from_millis(100));
    }
    anyhow::bail!("The local Mars service did not become ready; use Retry")
}

#[derive(Default)]
pub struct State {
    pub active: bool,
    page: Page,
    service: Option<Service>,
    pending: Option<mpsc::Receiver<anyhow::Result<Service>>>,
    error: String,
    #[cfg(target_os="macos")]
    web: [Option<mac::WebView>;2],
}
impl State {
    pub fn open(&mut self) {self.active=true;}
    fn ensure_service(&mut self) {
        if self.service.is_some()||self.pending.is_some()||!self.error.is_empty(){return;}
        let (tx,rx)=mpsc::channel();self.pending=Some(rx);let root=starmaps_app::repository();
        std::thread::spawn(move||{let _=tx.send(start_service(root));});
    }
    fn hide(&mut self) {
        #[cfg(target_os="macos")]
        for web in self.web.iter().flatten(){web.hide();}
    }
    /// Returns true when the native landing-site driving lab was selected.
    pub fn show(&mut self,ctx:&egui::Context,frame:&eframe::Frame)->bool {
        self.ensure_service();
        if let Some(result)=self.pending.as_ref().and_then(|rx|rx.try_recv().ok()) {
            self.pending=None;match result {Ok(service)=>self.service=Some(service),Err(e)=>self.error=e.to_string()}
        }
        let mut lab=false;let mut retry=false;
        egui::TopBottomPanel::top("mars-journeys-native-nav").show(ctx,|ui|{
            ui.horizontal_wrapped(|ui|{
                if ui.button("‹ Back to Starmaps").clicked(){self.active=false;}
                ui.strong("Mars exploration");ui.separator();
                ui.selectable_value(&mut self.page,Page::Routes,"Follow full rover routes");
                ui.selectable_value(&mut self.page,Page::Sites,"Local driving sites");
                if ui.button("Landing-site driving lab · 50 m").clicked(){lab=true;self.active=false;}
            });
            ui.small(match self.page {
                Page::Routes=>"Four recorded rover journeys · real stereo at available sites · sharp orbital route maps between sites · photographs and sky on demand",
                Page::Sites=>"Perseverance local driving patches · real RGB imagery and suspension · explicit transfers across missing terrain",
            });
        });
        if !self.active {self.hide();return lab;}
        egui::CentralPanel::default().frame(egui::Frame::NONE).show(ctx,|ui|{
            if !self.error.is_empty(){ui.heading("Mars exploration could not open");ui.label(&self.error);retry=ui.button("Retry Mars view").clicked();return;}
            let Some(service)=&self.service else{ui.spinner();ui.label("Preparing rover journeys inside Starmaps…");return;};
            #[cfg(target_os="macos")]
            {
                let slot=if self.page==Page::Routes{0}else{1};
                for (i,web) in self.web.iter().enumerate(){if i!=slot{if let Some(web)=web{web.hide();}}}
                if self.web[slot].is_none() {
                    match mac::WebView::new(frame) {Ok(web)=>{web.load(&format!("{}/mars.html?{}",service.base,self.page.query()));self.web[slot]=Some(web);},Err(e)=>{self.error=e.to_string();return;}}
                }
                let web=self.web[slot].as_ref().unwrap();
                web.show(ui.available_rect_before_wrap(),ctx.content_rect());
                if web.wants_back(){self.active=false;web.hide();}
            }
            #[cfg(not(target_os="macos"))]
            {let _=frame;ui.hyperlink_to("Open rover journeys",format!("{}/mars.html?{}",service.base,self.page.query()));}
        });
        if retry {self.hide();self.error.clear();self.service=None;#[cfg(target_os="macos")] {self.web=[None,None];}}
        ctx.request_repaint_after(Duration::from_millis(100));lab
    }
}

#[cfg(target_os="macos")]
mod mac {
    use super::*;
    use objc2::{class, msg_send, rc::Retained, runtime::{AnyObject,Bool}};
    use objc2_foundation::{NSPoint, NSRect, NSSize, NSString};
    use winit::raw_window_handle::{HasWindowHandle,RawWindowHandle};
    #[link(name="WebKit",kind="framework")]
    unsafe extern "C" {}

    pub struct WebView {view:Retained<AnyObject>,parent:Retained<AnyObject>,visible:std::cell::Cell<bool>}
    impl WebView {
        pub fn new(frame:&eframe::Frame)->anyhow::Result<Self>{
            anyhow::ensure!(objc2::MainThreadMarker::new().is_some(),"Mars WebKit view requires the main thread");
            let RawWindowHandle::AppKit(handle)=frame.window_handle()?.as_raw() else{anyhow::bail!("No native macOS window");};
            unsafe {
                let parent=Retained::retain(handle.ns_view.as_ptr().cast::<AnyObject>()).ok_or_else(||anyhow::anyhow!("Missing Starmaps content view"))?;
                let configuration:Retained<AnyObject>=msg_send![class!(WKWebViewConfiguration),new];
                let allocated:*mut AnyObject=msg_send![class!(WKWebView),alloc];
                let rect=NSRect::new(NSPoint::new(0.,0.),NSSize::new(1.,1.));
                let initialized:*mut AnyObject=msg_send![allocated,initWithFrame:rect,configuration:&*configuration];
                let view=Retained::from_raw(initialized).ok_or_else(||anyhow::anyhow!("Could not create the Mars web view"))?;
                let _:()=msg_send![&*parent,addSubview:&*view];
                Ok(Self{view,parent,visible:std::cell::Cell::new(false)})
            }
        }
        pub fn load(&self,url:&str){unsafe{
            let text=NSString::from_str(url);
            let url:*mut AnyObject=msg_send![class!(NSURL),URLWithString:&*text];
            let request:*mut AnyObject=msg_send![class!(NSURLRequest),requestWithURL:url];
            let _navigation:*mut AnyObject=msg_send![&*self.view,loadRequest:request];
        }}
        pub fn show(&self,rect:egui::Rect,screen:egui::Rect){unsafe{
            if !self.visible.replace(true){
                let script=NSString::from_str("window.starmapsHostSuspended=false;if(location.protocol==='http:'){history.replaceState(null,'',location.pathname+location.search);if(!document.querySelector('dialog.mars-demo[open]')){if(new URLSearchParams(location.search).get('explorer')==='mars-stereo-route')window.openStereoCorridor?.(window.marsStereoCorridorState?.station_distance_m??0);else window.openMarsJourneys?.();}}");
                let _:()=msg_send![&*self.view,evaluateJavaScript:&*script,completionHandler:std::ptr::null::<AnyObject>()];
            }
            let bounds:NSRect=msg_send![&*self.parent,bounds];let flipped:Bool=msg_send![&*self.parent,isFlipped];
            let factor=bounds.size.width/(screen.width() as f64).max(1.);
            let y=if flipped.as_bool(){rect.top() as f64*factor}else{bounds.size.height-rect.bottom() as f64*factor};
            let native=NSRect::new(NSPoint::new(rect.left() as f64*factor,y),NSSize::new(rect.width() as f64*factor,rect.height() as f64*factor));
            let _:()=msg_send![&*self.view,setFrame:native];let _:()=msg_send![&*self.view,setHidden:false];
        }}
        pub fn hide(&self){unsafe{
            if !self.visible.replace(false){return;}
            let script=NSString::from_str("window.starmapsHostSuspended=true;window.dispatchEvent(new Event('blur'));window.dispatchEvent(new Event('starmaps-host-pause'))");
            let _:()=msg_send![&*self.view,evaluateJavaScript:&*script,completionHandler:std::ptr::null::<AnyObject>()];
            let _:()=msg_send![&*self.view,setHidden:true];
            let window:*mut AnyObject=msg_send![&*self.parent,window];
            if !window.is_null(){let _:Bool=msg_send![window,makeFirstResponder:&*self.parent];}
        }}
        pub fn wants_back(&self)->bool{unsafe{
            let url:*mut AnyObject=msg_send![&*self.view,URL];if url.is_null(){return false;}
            let text:Option<Retained<NSString>>=msg_send![url,fragment];text.is_some_and(|s|s.to_string()=="starmaps-back")
        }}
    }
    impl Drop for WebView {fn drop(&mut self){unsafe{let _:()=msg_send![&*self.view,stopLoading];let _:()=msg_send![&*self.view,removeFromSuperview];}}}
}
