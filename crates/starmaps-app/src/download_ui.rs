//! Progress is downloader-declared metadata; only fully verified imports draw stars.
use eframe::egui::{self, Align2, Color32, FontId, Pos2, Rect, Sense, Vec2};
use starmaps_app::galaxy_updates::{CellStatus, band_parts, cell_matrix, cell_status};
use starmaps_catalog::bulk_progress::BulkProgress;
use starmaps_catalog::structure::{DISTANCE_EDGES_PC, DownloadProgress};

fn eta(seconds: Option<f64>) -> String {
    let Some(seconds) = seconds.filter(|s| s.is_finite() && *s >= 0.) else {
        return "—".into();
    };
    if seconds < 60. {
        return "<1 min".into();
    }
    if seconds >= 86400. {
        return ">24 h".into();
    }
    let minutes = (seconds / 60.).ceil() as u64;
    if minutes < 60 {
        format!("~{minutes} min")
    } else {
        format!("~{} h {} min", minutes / 60, minutes % 60)
    }
}
fn phase(p: &BulkProgress) -> &'static str {
    match p.phase.as_str() {
        "paused_limits"
            if p.message
                .as_deref()
                .is_some_and(|m| m.contains("free-space")) =>
        {
            "Paused · disk reserve"
        }
        "paused_limits" if p.message.as_deref().is_some_and(|m| m.contains("cache")) => {
            "Paused · cache limit"
        }
        "paused_limits" => "Paused · transfer allowance",
        "waiting_network" => "Waiting for network · retries pending",
        "complete" => "Download plan complete",
        "failed" => "Stopped · checkpoint retained",
        "idle" => "Idle · checkpoint retained",
        "verifying_file" => "Verifying downloaded file",
        "processing" => "Processing and verifying stars",
        "publishing" => "Publishing verified stars",
        "downloading" => "Downloading",
        "starting" | "preparing_cell" => "Preparing download",
        _ => "Waiting for transfer metrics",
    }
}
fn bulk_details(ui: &mut egui::Ui, p: &BulkProgress) {
    let gib = (1_u64 << 30) as f64;
    ui.small(phase(p));
    if let Some((bytes, limit)) = p.wire_bytes.zip(p.transfer_limit_bytes) {
        ui.add(egui::ProgressBar::new((bytes as f64/limit as f64).clamp(0.,1.) as f32)
            .desired_height(17.).text(format!("{:.2} / {:.0} GiB transferred",bytes as f64/gib,limit as f64/gib)))
            .on_hover_text("Cumulative network transfer allowance. Resuming and clearing the raw cache do not reset this counter. The downloader may pause before the next file would exceed the allowance.");
    } else if let Some(bytes) = p.wire_bytes {
        ui.label(format!("{:.2} GiB downloaded", bytes as f64 / gib));
        ui.small(if p.transfer_unlimited {
            "No transfer cap · disk reserve enforced"
        } else {
            "Transfer allowance unavailable"
        });
    } else {
        ui.small("Transferred bytes unavailable");
    }
    if p.transfer_unlimited {
        if let Some((total, left)) = p
            .plan_transfer_total_bytes
            .zip(p.plan_transfer_remaining_bytes)
            .filter(|(total, _)| *total > 0)
        {
            ui.add(
                egui::ProgressBar::new(
                    (total.saturating_sub(left) as f64 / total as f64).clamp(0., 1.) as f32,
                )
                .desired_height(15.)
                .text(format!("~{:.1} GiB transfer remaining", left as f64 / gib)),
            );
        }
    }
    let speed = p
        .recent_bytes_per_second
        .map(|r| format!("{:.1} MiB/s", r / (1_u64 << 20) as f64))
        .unwrap_or_else(|| "—".into());
    ui.small(format!("Recent speed: {speed}"))
        .on_hover_text("Recent ~30-second average, including processing gaps. A paused or stale transfer has no live speed or ETA.");
    if p.transfer_limit_bytes.is_some() {
        ui.small(format!("Transfer cap ETA: {}", eta(p.cap_eta_seconds)));
    } else {
        ui.small(format!(
            "Remaining download ETA: {}",
            eta(p.plan_transfer_eta_seconds)
        ));
    }
    if let Some(cell) = p.cell {
        if p.cell_transfer_remaining_bytes == Some(0)
            && matches!(
                p.phase.as_str(),
                "processing" | "publishing" | "verifying_file"
            )
        {
            ui.small(format!("Cell {cell}: transfer complete; verifying"));
        } else {
            ui.small(format!(
                "Cell {cell} transfer ETA: {}",
                eta(p.cell_transfer_eta_seconds)
            ));
        }
    }
    if p.stale {
        ui.small("No recent transfer update; estimates unavailable.");
    }
    if let Some(error) = &p.error {
        ui.small(error);
    }
    ui.small("Approximate transfer times; verification may add time.");
}
pub fn bulk_overview(ui: &mut egui::Ui, progress: Option<&DownloadProgress>) {
    if let Some(progress) = progress {
        if let Some(p) = &progress.bulk {
            egui::CollapsingHeader::new("Transfer details")
                .default_open(false)
                .show(ui, |ui| {
                    bulk_details(ui, p);
                    ui.small(format!(
                        "Disk free: {:.1} GiB · writer reserve {:.0} GiB",
                        progress.free_bytes as f64 / (1_u64 << 30) as f64,
                        progress.reserve_bytes.unwrap_or(10 << 30) as f64 / (1_u64 << 30) as f64
                    ));
                });
        }
    }
}

/// Always-visible checkpoint summary. Loaded scene counts are shown separately.
pub fn compact(ui: &mut egui::Ui, progress: Option<&DownloadProgress>, error: &str) {
    if !error.is_empty() {
        ui.colored_label(Color32::LIGHT_RED, "Progress temporarily unavailable")
            .on_hover_text(error);
    }
    let Some(p) = progress else {
        ui.small("Reading local checkpoint…");
        return;
    };
    let (cells, bands) = counts(p);
    ui.label(format!(
        "{} stars downloaded",
        crate::viewer_ui::number(p.rows)
    ));
    ui.small(format!("{cells}/192 cells · {bands}/9 distance ranges"));
    ui.add(egui::ProgressBar::new(p.sampling.coverage_complete_strata as f32 / 1728.)
        .desired_height(17.).text(format!("{} / 1,728 pairs at coverage target", p.sampling.coverage_complete_strata)))
        .on_hover_text(format!("{} pairs have samples; {} meet the coverage target of {} stars, or have a fully sampled smaller population. The nine ranges use distance from the Sun.", p.strata.len(), p.sampling.coverage_complete_strata, p.sampling.coverage_quota));
    if let Some(bulk) = &p.bulk {
        ui.horizontal_wrapped(|ui| {
            if p.runner_active == Some(true) {
                let (rect, _) = ui.allocate_exact_size(Vec2::splat(7.), Sense::hover());
                ui.painter()
                    .circle_filled(rect.center(), 3., Color32::from_rgb(99, 202, 205));
            }
            ui.small(phase(bulk));
            if let Some(speed) = bulk.recent_bytes_per_second {
                ui.small(format!("{:.1} MiB/s", speed / (1_u64 << 20) as f64));
            }
        });
        if let Some(cell) = bulk.cell {
            ui.small(format!(
                "Sky cell {cell} · bytes arrive before verified stars"
            ));
        }
    }
    ui.small(format!(
        "{:.1} GiB free · 10 GiB minimum protected",
        p.free_bytes as f64 / (1_u64 << 30) as f64
    ));
}

fn band(shell: usize) -> String {
    format!(
        "{}–{} kpc",
        DISTANCE_EDGES_PC[shell] / 1000.,
        (DISTANCE_EDGES_PC[shell + 1] / 1000.).min(100.)
    )
}
fn color(status: CellStatus) -> Color32 {
    match status {
        CellStatus::Pending => Color32::from_gray(46),
        CellStatus::Partial => Color32::from_rgb(77, 102, 120),
        CellStatus::Deferred => Color32::from_rgb(225, 143, 45),
        CellStatus::Coverage => Color32::from_rgb(59, 159, 215),
        CellStatus::Detail => Color32::from_rgb(88, 190, 115),
        CellStatus::Empty => Color32::from_rgb(142, 129, 174),
    }
}
fn counts(p: &DownloadProgress) -> (usize, usize) {
    let mut cells = [false; 192];
    let mut bands = [false; 9];
    for s in &p.strata {
        cells[s.cell] = true;
        bands[s.shell] = true;
    }
    (
        cells.iter().filter(|v| **v).count(),
        bands.iter().filter(|v| **v).count(),
    )
}
fn status(ui: &mut egui::Ui, p: &DownloadProgress) {
    let (cells, bands) = counts(p);
    ui.label(format!("{} model-sample records downloaded", crate::viewer_ui::number(p.rows)));
    ui.small(format!("{cells}/192 sky cells · {bands}/9 distance ranges"));
    ui.small(format!(
        "{}/1728 pairs with retained samples · coverage target {}",
        p.strata.len(),
        p.sampling.coverage_quota
    ));
    ui.small(format!(
        "Coverage {}/1728 · detail {}/1728",
        p.sampling.coverage_complete_strata, p.sampling.detail_complete_strata
    ));
    ui.small(match p.runner_active {
        Some(true) => format!(
            "Downloader running · pass target {}",
            p.active_pass_quota.unwrap_or(p.sampling.coverage_quota)
        ),
        Some(false) => "Downloader idle; checkpoint retained".into(),
        None => format!("Downloader state: {}", p.phase),
    });
    if !p.deferred.is_empty() {
        ui.colored_label(
            Color32::LIGHT_YELLOW,
            format!("{} deferred pairs; retries pending", p.deferred.len()),
        );
    }
}
pub fn overview(
    ui: &mut egui::Ui,
    progress: Option<&DownloadProgress>,
    error: &str,
    expanded: bool,
) {
    egui::CollapsingHeader::new("Model-sample coverage by distance").default_open(expanded).show(ui,|ui| {
        if !error.is_empty() {ui.colored_label(Color32::LIGHT_RED,format!("Progress unavailable: {error}"));}
        if let Some(p)=progress {
            status(ui,p);
            for shell in 0..9 {
                let complete=band_parts(p,shell).filter(|s|s.coverage_complete).count();
                let detail=band_parts(p,shell).filter(|s|s.detail_complete).count();
                ui.add(egui::ProgressBar::new(complete as f32/192.).desired_height(14.)
                    .text(format!("{}: {complete}/192",band(shell))))
                    .on_hover_text(format!("{complete} cells meet coverage target {}; {detail} meet final target {}. Empty populations count as accounted for.",p.sampling.coverage_quota,p.sampling.final_quota));
            }
            ui.small("Checkpoint counts; stars appear after native verification.");
        } else {ui.small("Waiting for a local downloader checkpoint…");}
    });
}

pub struct Panel {
    pub open: bool,
    pub selected_cell: usize,
}
impl Panel {
    pub fn show(&mut self, ctx: &egui::Context, progress: Option<&DownloadProgress>, error: &str) {
        egui::Window::new("Gaia Galaxy sample · coverage & downloads").open(&mut self.open)
            .default_width(930.).default_height(680.).default_pos(Pos2::new(280.,60.)).resizable(true).vscroll(true).show(ctx,|ui| {
                if !error.is_empty() {ui.colored_label(Color32::LIGHT_RED,error);}
                let Some(p)=progress else {ui.label("Waiting for the local checkpoint. The current view is retained.");return;};
                status(ui,p);
                if let Some(bulk)=&p.bulk {
                    egui::CollapsingHeader::new("Transfer details").show(ui,|ui|bulk_details(ui,bulk));
                    ui.separator();
                }
                ui.small("Nested HEALPix level 2: columns 0–191; rows are Sun-distance bands. Hover a square; click a column to inspect it.");
                ui.horizontal_wrapped(|ui|for (s,label) in [(CellStatus::Pending,"Pending"),(CellStatus::Partial,"Partial, below target"),(CellStatus::Coverage,"Coverage"),(CellStatus::Detail,"Final detail"),(CellStatus::Empty,"Empty, accounted"),(CellStatus::Deferred,"Deferred")] {
                    ui.colored_label(color(s),"■");ui.small(label);
                });
                let matrix=cell_matrix(p);
                let mut entries=[[None;192];9];
                for entry in &p.strata {entries[entry.shell][entry.cell]=Some(entry);}
                egui::ScrollArea::horizontal().id_salt("cell-matrix").show(ui,|ui| {
                    let (rect,_)=ui.allocate_exact_size(Vec2::new(900.,192.),Sense::hover());
                    let origin=rect.min+Vec2::new(105.,25.);let width=4.;let height=17.;
                    for base in 0..12 {
                        ui.painter().text(Pos2::new(origin.x+base as f32*16.*width,rect.min.y+10.),Align2::LEFT_CENTER,
                            (base*16).to_string(),FontId::proportional(11.),Color32::GRAY);
                    }
                    for shell in 0..9 {
                        ui.painter().text(Pos2::new(rect.min.x,origin.y+(shell as f32+0.5)*height),Align2::LEFT_CENTER,
                            band(shell),FontId::proportional(11.),Color32::LIGHT_GRAY);
                        for cell in 0..192 {
                            let r=Rect::from_min_size(origin+Vec2::new(cell as f32*width,shell as f32*height),Vec2::new(width,height));
                            let s=matrix[shell][cell];
                            ui.painter().rect_filled(r.shrink(0.35),0.,color(s));
                            if cell==self.selected_cell {ui.painter().rect_stroke(r,0.,egui::Stroke::new(0.8,Color32::WHITE),egui::StrokeKind::Inside);}
                            let entry=entries[shell][cell];
                            if ui.interact(r,ui.id().with((cell,shell)),Sense::click()).on_hover_ui(|ui| {
                                let text=entry.map(|e|format!("Sky cell {cell} · {}\n{} sampled / {} eligible\n{s:?}",band(shell),e.sample_rows,e.population_rows))
                                    .unwrap_or_else(||format!("Sky cell {cell} · {}\n{s:?}; population not yet verified",band(shell)));
                                ui.label(text);
                            }).clicked() {self.selected_cell=cell;}
                        }
                    }
                });
                ui.horizontal(|ui| {ui.label("Inspect sky cell:");ui.add(egui::DragValue::new(&mut self.selected_cell).range(0..=191));});
                egui::Grid::new("selected-cell-progress").striped(true).show(ui,|ui| {
                    ui.strong("Distance");ui.strong("Sample / population");ui.strong("State");ui.end_row();
                    for shell in 0..9 {
                        let entry=p.strata.iter().find(|s|s.cell==self.selected_cell && s.shell==shell);
                        ui.label(band(shell));
                        ui.label(entry.map(|s|format!("{} / {}",s.sample_rows,s.population_rows)).unwrap_or_else(||"Not yet counted".into()));
                        let s=cell_status(p,self.selected_cell,shell);
                        ui.colored_label(if s == CellStatus::Pending {Color32::GRAY} else {color(s)},format!("{s:?}"));ui.end_row();
                    }
                });
                ui.separator();
                ui.small(format!("Free {:.1} GiB · retained-data cap {:.0} GiB · writer reserve {:.0} GiB · saved-preview cap 2 GiB",
                    p.free_bytes as f64/(1u64<<30) as f64,p.max_bytes.unwrap_or(8<<30) as f64/(1u64<<30) as f64,
                    p.reserve_bytes.unwrap_or(100<<30) as f64/(1u64<<30) as f64));
                ui.small("Reading progress does not download data. Native measurements, IDs, units, masks, intervals and weights are verified before the scene changes.");
            });
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn eta_labels_distinguish_unknown_short_and_long_transfers() {
        assert_eq!(eta(None), "—");
        assert_eq!(eta(Some(f64::NAN)), "—");
        assert_eq!(eta(Some(30.)), "<1 min");
        assert_eq!(eta(Some(61.)), "~2 min");
        assert_eq!(eta(Some(3601.)), "~1 h 1 min");
        assert_eq!(eta(Some(90000.)), ">24 h");
        let p = BulkProgress {
            phase: "paused_limits".into(),
            message: Some("free-space reserve reached".into()),
            ..Default::default()
        };
        assert_eq!(phase(&p), "Paused · disk reserve");
    }
}
