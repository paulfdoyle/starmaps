//! Projection fidelity, independent of catalogue morphology assumptions.
use super::*;

fn moments(points: impl Iterator<Item = ([f64; 2], f64)>) -> [f64; 3] {
    let (mut n, mut first, mut second) = (0., [0.; 2], [0.; 3]);
    for ([x, y], w) in points {
        n += w;
        first[0] += w * x;
        first[1] += w * y;
        second[0] += w * x * x;
        second[1] += w * x * y;
        second[2] += w * y * y;
    }
    [
        second[0] / n - (first[0] / n).powi(2),
        second[1] / n - first[0] * first[1] / n.powi(2),
        second[2] / n - (first[1] / n).powi(2),
    ]
}
fn ellipse([xx, xy, yy]: [f64; 3]) -> (f64, f64) {
    let gap = ((xx - yy).powi(2) + 4. * xy * xy).sqrt();
    (
        ((xx + yy - gap) / (xx + yy + gap)).max(0.).sqrt(),
        0.5 * (2. * xy).atan2(xx - yy),
    )
}
fn compare(c: &Candidate, r: &Receipt, rgba: &[u8], size: [usize; 2]) -> Value {
    let centre_before = c.centre(false);
    let (model, proxy) = sample_with_proxy(c, r, rgba, size, DETAIL_POINTS);
    assert_eq!(model.len(), DETAIL_POINTS);
    let (axes, _) = proxy.unwrap();
    let camera = inspection_camera(c, &r.native_row);
    assert_eq!(
        camera.rows,
        starmaps_core::Camera::north_up(c.ra, c.dec).rows
    );
    let project = |p: [f32; 3]| -> [f64; 2] {
        std::array::from_fn(|i| (0..3).map(|k| camera.rows[i][k] * p[k] as f64).sum())
    };
    let measured = moments(model.iter().map(|p| (project(p.offset), 1.)));
    // Proxy axes encode two standard deviations from every source pixel,
    // independent of the random 32-point overview sample.
    let expected = std::array::from_fn(|i| {
        let (x, y) = [(0, 0), (0, 1), (1, 1)][i];
        axes.iter()
            .map(|a| project(*a)[x] * project(*a)[y] / 4.)
            .sum::<f64>()
    });
    let mut photographic = moments(rgba.chunks_exact(4).enumerate().map(|(i, px)| {
        let lum = (0.2126 * px[0] as f64 + 0.7152 * px[1] as f64 + 0.0722 * px[2] as f64) / 255.;
        (
            [
                ((i % size[0]) as f64 + 0.5) / size[0] as f64,
                ((i / size[0]) as f64 + 0.5) / size[1] as f64,
            ],
            (px[3] as f64 / 255.).powi(2) * lum.powi(2),
        )
    }));
    photographic[0] += 1. / (12. * (size[0] as f64).powi(2));
    photographic[2] += 1. / (12. * (size[1] as f64).powi(2));
    let (expected_ratio, expected_angle) = ellipse(photographic);
    let (proxy_ratio, proxy_angle) = ellipse(expected);
    assert!((proxy_ratio - expected_ratio).abs() < 1e-5);
    if expected_ratio < 0.85 {
        assert!((proxy_angle - expected_angle).sin().abs() < 1e-5);
    }
    let corners = observed_corners(
        c,
        r.fov_deg,
        &r.provider,
        r.qa["width"].as_u64().unwrap() as f64,
        true,
    )
    .unwrap();
    let line = c.centre(true).unwrap();
    let origin: [f64; 3] = std::array::from_fn(|k| (corners[0][k] - line[k]) / angular_radius(c));
    let du: [f64; 3] = std::array::from_fn(|k| (corners[1][k] - corners[0][k]) / angular_radius(c));
    let dv: [f64; 3] = std::array::from_fn(|k| (corners[3][k] - corners[0][k]) / angular_radius(c));
    for p in &model {
        let pixel = |axis: [f64; 3], n: usize| {
            (0..3)
                .map(|k| (p.offset[k] as f64 - origin[k]) * axis[k])
                .sum::<f64>()
                / axis.iter().map(|v| v * v).sum::<f64>()
                * n as f64
        };
        let (x, y) = (pixel(du, size[0]), pixel(dv, size[1]));
        assert!(x >= -1e-5 && x < size[0] as f64 + 1e-5 && y >= -1e-5 && y < size[1] as f64 + 1e-5);
        if (x - x.round()).abs() > 1e-4 && (y - y.round()).abs() > 1e-4 {
            let index = (y.floor() as usize * size[0] + x.floor() as usize) * 4;
            assert_eq!(p.rgb, rgba[index..index + 3]);
            assert!(rgba[index + 3] > 0);
        }
    }
    let (ratio, angle) = ellipse(measured);
    assert!(
        (ratio - expected_ratio).abs() < 0.018,
        "ratios {ratio} vs {expected_ratio}"
    );
    if expected_ratio < 0.85 {
        assert!(
            (angle - expected_angle).sin().abs() < 2_f64.to_radians(),
            "angles {angle} vs {expected_angle}"
        );
    }
    let sigma = axes[2]
        .iter()
        .map(|v| (*v as f64).powi(2))
        .sum::<f64>()
        .sqrt()
        / 2.;
    let line = c.centre(true).unwrap();
    let depths = model
        .iter()
        .map(|p| (0..3).map(|k| line[k] * p.offset[k] as f64).sum::<f64>())
        .collect::<Vec<_>>();
    assert!(depths.iter().all(|v| v.abs() <= 2.5 * sigma + 1e-6));
    assert!(depths.iter().all(|v| v.abs() < 1e-6));
    assert_eq!(sigma, 0.);
    assert!(sigma <= 0.06 + 1e-7);
    // Changing only the unknown 3D classification/inclination cannot alter an observation.
    let mut unspecified = r.clone();
    unspecified.native_row = json!({});
    assert_eq!(model, sample(c, &unspecified, rgba, size, DETAIL_POINTS));
    assert_eq!(c.centre(false), centre_before);
    json!({"render_key":c.pgc,"projected_axis_ratio_photo":expected_ratio,"projected_axis_ratio_model":ratio,
        "photo_angle_deg":expected_angle.to_degrees(),"model_angle_deg":angle.to_degrees(),
        "depth_sigma_in_catalogue_radii":sigma,"max_abs_depth_in_catalogue_radii":depths.iter().map(|v|v.abs()).fold(0.,f64::max),
        "depth":"unknown; no generated depth","position_distance_and_originals":"unchanged"})
}
#[test]
fn elongated_rotated_and_round_photos_keep_their_projected_shapes() {
    let c = Candidate {
        pgc: 123,
        native_pgc: Some(123),
        ra: 144.6,
        dec: 8.8,
        distance: Some(45.),
        units: "Mpc",
        semi_major_arcmin: 1.,
    };
    let r:Receipt=serde_json::from_value(json!({"format":"starmaps.galaxy-observation.v1","pgc":123,"catalogue_id":"hecate-v1.1","ra_deg":c.ra,"dec_deg":c.dec,"distance_mpc":45.,"fov_deg":0.0466666667,"projection":"TAN","north_up_east_left":true,"image_path":"fixture.jpg","image_sha256":"fixture","bytes":0,"credit":"fixture","policy_url":"fixture","license_url":"fixture","url":"fixture","band":"optical","processing":"fixture","qa":{"width":64},"native_catalogue_sha256":"fixture","provider":"legacy","native_row":{"T":-5,"R1":1,"R2":0.02,"PA":150}})).unwrap();
    for ratio in [0.12, 0.3, 1.] {
        let rgba = (0..64 * 64)
            .flat_map(|i| {
                let (x, y) = ((i % 64) as f64 + 0.5 - 32., (i / 64) as f64 + 0.5 - 32.);
                let a = 37_f64.to_radians();
                let (u, v) = (x * a.cos() + y * a.sin(), -x * a.sin() + y * a.cos());
                let alpha =
                    (255. * (-0.5 * ((u / 10.).powi(2) + (v / (10. * ratio)).powi(2))).exp()) as u8;
                [195, 141, 83, alpha]
            })
            .collect::<Vec<_>>();
        let report = compare(&c, &r, &rgba, [64; 2]);
        assert!((report["projected_axis_ratio_model"].as_f64().unwrap() - ratio).abs() < 0.025);
        assert!(
            sample(&c, &r, &rgba, [64; 2], MINI_POINTS)
                .iter()
                .all(|p| p.rgb == [195, 141, 83])
        );
        assert_eq!(
            sample_with_proxy(&c, &r, &rgba, [64; 2], MINI_POINTS).1,
            sample_with_proxy(&c, &r, &rgba, [64; 2], DETAIL_POINTS).1
        );
    }
    assert!(sample(&c, &r, &[], [0; 2], 20).is_empty());
    assert!(sample(&c, &r, &[0; 16], [2; 2], 20).is_empty());
    assert!(sample(&c, &r, &[255; 8], [2; 2], 20).is_empty());
}
#[test]
#[ignore = "Checks the two locally saved, sealed photo comparison examples"]
fn actual_hecate_and_sga_projection_matches_photos() {
    let root = starmaps_app::repository().join("datasets/galaxy-images/photo-3d-comparison");
    let mut reports = vec![];
    for (name, radius) in [("hecate", 0.543), ("sga", 1.1905614137649536 / 2.)] {
        let bytes = std::fs::read(root.join(format!("{name}-registered.jpg"))).unwrap();
        let r: Receipt = serde_json::from_slice(
            &std::fs::read(root.join(format!("{name}-receipt.json"))).unwrap(),
        )
        .unwrap();
        let c = Candidate {
            pgc: r.pgc,
            native_pgc: None,
            ra: r.ra_deg,
            dec: r.dec_deg,
            distance: r.distance_mpc.or(Some(85.7895)),
            units: "Mpc",
            semi_major_arcmin: radius,
        };
        let loaded = decode_observation(&c, r.clone(), &bytes, DETAIL_POINTS).unwrap();
        let report = compare(&c, &r, &loaded.rgba, loaded.size);
        let camera = inspection_camera(&c, &r.native_row);
        let samples = loaded
            .model
            .iter()
            .map(|p| json!({"offset":p.offset,"rgb":p.rgb}))
            .collect::<Vec<_>>();
        std::fs::write(root.join(format!("{name}-shape-samples.json")),serde_json::to_vec(&json!({"camera":camera.rows,"samples":samples,"registered_image":format!("{name}-registered.jpg"),"depth":"bounded illustrative estimate"})).unwrap()).unwrap();
        assert!(
            report["projected_axis_ratio_model"].as_f64().unwrap() < 0.7,
            "{name}: {report}"
        );
        reports.push(report);
    }
    let report = json!({"format":"starmaps.image-shape-fidelity.v1","examples":reports,"sampling":"unchanged RGB; registered TAN footprint; contrast-weighted (alpha*luminance)^2; bounded estimated LOS depth","point_budget":DETAIL_POINTS});
    std::fs::write(
        root.join("shape-fidelity.json"),
        serde_json::to_vec_pretty(&report).unwrap(),
    )
    .unwrap();
    println!("{report}");
}

#[test]
fn andromeda_has_bounded_inferred_depth_without_stretching_the_observed_projection() {
    let c=Candidate{pgc:2557,native_pgc:Some(2557),ra:10.6847,dec:41.269,distance:Some(0.7722),units:"Mpc",semi_major_arcmin:90.};
    let r:Receipt=serde_json::from_value(json!({"format":"fixture","pgc":2557,"catalogue_id":"hecate-v1.1","ra_deg":c.ra,"dec_deg":c.dec,
        "distance_mpc":0.7722,"fov_deg":4.2,"projection":"TAN","north_up_east_left":true,"image_path":"fixture.jpg","image_sha256":"fixture","bytes":0,
        "credit":"fixture","policy_url":"fixture","license_url":"fixture","url":"fixture","band":"optical","processing":"fixture","qa":{"width":64},
        "native_catalogue_sha256":"fixture","provider":"legacy","native_row":{}})).unwrap();
    let rgba=(0..64*64).flat_map(|i|{let x=(i%64)as f64+0.5-32.;let y=(i/64)as f64+0.5-32.;
        let a=38_f64.to_radians();let(u,v)=(x*a.cos()+y*a.sin(),-x*a.sin()+y*a.cos());
        [190,150,100,(255.*(-0.5*((u/10.).powi(2)+(v/2.5).powi(2))).exp())as u8]}).collect::<Vec<_>>();
    let model=sample(&c,&r,&rgba,[64;2],DETAIL_POINTS);
    let unknown=Candidate{pgc:999_999,native_pgc:None,..c.clone()};
    let flat=sample(&unknown,&r,&rgba,[64;2],DETAIL_POINTS);
    let camera=inspection_camera(&c,&json!({}));let line=c.centre(true).unwrap();
    let depths=model.iter().map(|p|(0..3).map(|k|line[k]*p.offset[k]as f64).sum::<f64>()).collect::<Vec<_>>();
    assert!(depths.iter().map(|v|v*v).sum::<f64>()/depths.len()as f64>0.02);
    assert!(depths.iter().all(|v|v.abs()<=1.500001));
    assert!(model.iter().all(|p|p.rgb==[190,150,100]));
    let project=|p:&Point|std::array::from_fn(|i|(0..3).map(|k|camera.rows[i][k]*p.offset[k]as f64).sum::<f64>());
    let a=moments(model.iter().map(|p|(project(p),1.)));let b=moments(flat.iter().map(|p|(project(p),1.)));
    assert!((ellipse(a).0-ellipse(b).0).abs()<0.015,"Depth must not stretch the photo on the sky");
    assert!(starmaps_app::extragalactic_structure::disc(999_999).is_none());
}
