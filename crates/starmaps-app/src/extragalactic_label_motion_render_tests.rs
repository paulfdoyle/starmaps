//! Frame-by-frame checks through the same production UI and Metal renderer.
use super::*;

fn check_labels(s: &State) {
    let bounds = |v: &serde_json::Value| {
        egui::Rect::from_min_max(
            egui::pos2(
                v["bounds"][0].as_f64().unwrap() as f32,
                v["bounds"][1].as_f64().unwrap() as f32,
            ),
            egui::pos2(
                v["bounds"][2].as_f64().unwrap() as f32,
                v["bounds"][3].as_f64().unwrap() as f32,
            ),
        )
    };
    for (i, a) in s.annotation_checks.iter().enumerate() {
        for b in &s.annotation_checks[i + 1..] {
            assert!(
                !bounds(a).expand(4.).intersects(bounds(b)),
                "Moving labels overlap: {} / {}",
                a["text"],
                b["text"]
            );
        }
        if a["opacity"].as_f64().unwrap() > 0.8 {
            assert!(
                a["relocation_pixels"].as_f64().unwrap() <= 21.01,
                "Visible text must respect the 420 logical px/s relocation bound at dt<=50 ms"
            );
        }
    }
    if let Some(id) = s.selected {
        let highlight = s
            .selection_check
            .as_ref()
            .expect("Selection must survive camera motion and incomplete scene metadata");
        assert_eq!(highlight["id"], id);
        assert_eq!(highlight["during_flight"], s.flight.is_some());
    } else {
        assert!(s.selection_check.is_none());
    }
}

pub(super) fn walkthrough(
    s: &mut State,
    draw: &mut impl FnMut(&mut State),
    device: &wgpu::Device,
    queue: &wgpu::Queue,
    texture: &wgpu::Texture,
    output: &std::path::Path,
) {
    let mut frames = vec![];
    let mut record = |phase: &str, s: &mut State| {
        draw(s);
        check_labels(s);
        frames.push(serde_json::json!({"phase":phase,"selected":s.selected,
            "flight":s.flight.is_some(),"highlight":s.selection_check,"labels":s.annotation_checks}));
    };
    for _ in 0..24 {
        s.camera.turn(0.012, 0.004);
        s.changed();
        record("overview-orbit", s);
    }
    let overview = s.pose();
    s.focus_named(s.place_galaxy(2557).unwrap());
    for frame in 0..48 {
        s.sample_flight_for_render_test(frame as f64/47.);
        record("approach", s);
        if frame == 18 {
            snapshot(
                device,
                queue,
                texture,
                &output.join("selection-approach.png"),
            );
        }
    }
    assert!(s.flight.is_none());
    s.labels = false;
    for _ in 0..24 {
        s.camera.turn(0.014, -0.003);
        s.changed();
        record("selected-orbit-names-off", s);
        assert!(
            s.annotation_checks.iter().any(|a| a["selected"] == true),
            "Selected name must stay available with ordinary names off"
        );
    }
    snapshot(
        device,
        queue,
        texture,
        &output.join("selection-names-off.png"),
    );
    s.back();
    for frame in 0..48 {
        s.sample_flight_for_render_test(frame as f64/47.);
        record("return", s);
    }
    assert_eq!(s.pose().target, overview.target);
    assert_eq!(s.pose().camera.rows, overview.camera.rows);
    assert_eq!(s.pose().scale, overview.scale);
    assert!(s.grid && s.labels);
    let report = serde_json::json!({"scope":"144 production egui/Metal frames; camera projection and relative label motion are tested separately; not native-vsync FPS",
        "pairwise_overlap_checks":"passed","bounded_relocation_checks":"passed","selected_during_approach":"passed",
        "selected_name_with_names_off":"passed","exact_camera_return":"passed","frames":frames});
    std::fs::write(
        output.join("label-motion-verification.json"),
        serde_json::to_vec_pretty(&report).unwrap(),
    )
    .unwrap();
}
