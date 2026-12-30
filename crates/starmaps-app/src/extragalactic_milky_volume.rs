//! Continuous emissive volume of the existing illustrative Milky Way model.
//! No observed stars, catalogue coordinates or source photographs are changed.
use super::*;
use eframe::wgpu::util::DeviceExt;
pub const SIZE: [u32; 3] = [192, 192, 64];
pub const HALF: [f64; 3] = [1.05, 1.05, 0.25];
pub struct Volume {
    pub rgba: Vec<u8>,
    pub samples: usize,
}
pub fn build(points: &[starmaps_app::extragalactic_model::Particle]) -> Volume {
    let [nx, ny, nz] = SIZE.map(|v| v as usize);
    let n = nx * ny * nz;
    let mut grid = vec![[0_f32; 4]; n];
    for p in points {
        let local = starmaps_core::ICRS_TO_GALACTIC.map(|axis| starmaps_core::dot(axis, p.offset));
        let q: [f64; 3] =
            std::array::from_fn(|k| (local[k] / HALF[k] * 0.5 + 0.5) * (SIZE[k] - 1) as f64);
        if (0..3).any(|k| q[k] < 0. || q[k] >= SIZE[k] as f64 - 1.) {
            continue;
        }
        let xyz = q.map(|v| v.floor() as usize);
        let frac = std::array::from_fn::<_, 3, _>(|k| (q[k] - xyz[k] as f64) as f32);
        for z in 0..2 {
            for y in 0..2 {
                for x in 0..2 {
                    let w = [x, y, z]
                        .iter()
                        .enumerate()
                        .map(|(k, &i)| if i == 0 { 1. - frac[k] } else { frac[k] })
                        .product::<f32>()
                        * p.light;
                    let a = &mut grid[((xyz[2] + z) * ny + xyz[1] + y) * nx + xyz[0] + x];
                    for k in 0..3 {
                        a[k] += p.rgb[k] as f32 / 255. * w;
                    }
                    a[3] += w;
                }
            }
        }
    }
    // Smooth deposited light in physical volume coordinates, once on the
    // background worker. There are no screen-space particle glyphs to resolve.
    let mut scratch = vec![[0_f32; 4]; n];
    for axis in 0..3 {
        let stride = [1, nx, nx * ny][axis];
        for i in 0..n {
            let coord = (i / stride) % [nx, ny, nz][axis];
            let mut v = [0.; 4];
            for (j, w) in [1., 4., 6., 4., 1.].into_iter().enumerate() {
                let d = j as isize - 2;
                let at = coord as isize + d;
                if at < 0 || at >= [nx, ny, nz][axis] as isize {
                    continue;
                }
                let p = grid[(i as isize + d * stride as isize) as usize];
                for k in 0..4 {
                    v[k] += p[k] * (w / 16.);
                }
            }
            scratch[i] = v;
        }
        std::mem::swap(&mut grid, &mut scratch);
    }
    let mut rgba = Vec::with_capacity(n * 4);
    for voxel in grid {
        let density = voxel[3];
        for c in &voxel[..3] {
            rgba.push(if density > 1e-8 {
                (c / density * 255.).clamp(0., 255.) as u8
            } else {
                0
            });
        }
        // Compress the central dynamic range so the existing disc/bar/arms
        // remain visible instead of saturating into a point-like white core.
        rgba.push(((density * 6.).ln_1p() / 4.5 * 255.).clamp(0., 255.) as u8);
    }
    Volume {
        rgba,
        samples: points.len(),
    }
}
pub struct Draw {
    pub volume: Arc<Volume>,
    pub uniforms: Vec<f32>,
    pub format: wgpu::TextureFormat,
}
struct Resources {
    pipeline: wgpu::RenderPipeline,
    group: wgpu::BindGroup,
    uniform: wgpu::Buffer,
    identity: usize,
}
impl egui_wgpu::CallbackTrait for Draw {
    fn prepare(
        &self,
        device: &wgpu::Device,
        queue: &wgpu::Queue,
        _: &egui_wgpu::ScreenDescriptor,
        _: &mut wgpu::CommandEncoder,
        resources: &mut egui_wgpu::CallbackResources,
    ) -> Vec<wgpu::CommandBuffer> {
        let identity = Arc::as_ptr(&self.volume) as usize;
        if resources
            .get::<Resources>()
            .is_none_or(|r| r.identity != identity)
        {
            let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
                label: Some("Estimated Milky Way emissive volume"),
                source: wgpu::ShaderSource::Wgsl(
                    include_str!("extragalactic_milky_volume.wgsl").into(),
                ),
            });
            let layout = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
                label: None,
                entries: &[
                    wgpu::BindGroupLayoutEntry {
                        binding: 0,
                        visibility: wgpu::ShaderStages::VERTEX_FRAGMENT,
                        ty: wgpu::BindingType::Buffer {
                            ty: wgpu::BufferBindingType::Uniform,
                            has_dynamic_offset: false,
                            min_binding_size: None,
                        },
                        count: None,
                    },
                    wgpu::BindGroupLayoutEntry {
                        binding: 1,
                        visibility: wgpu::ShaderStages::FRAGMENT,
                        ty: wgpu::BindingType::Texture {
                            sample_type: wgpu::TextureSampleType::Float { filterable: true },
                            view_dimension: wgpu::TextureViewDimension::D3,
                            multisampled: false,
                        },
                        count: None,
                    },
                    wgpu::BindGroupLayoutEntry {
                        binding: 2,
                        visibility: wgpu::ShaderStages::FRAGMENT,
                        ty: wgpu::BindingType::Sampler(wgpu::SamplerBindingType::Filtering),
                        count: None,
                    },
                ],
            });
            let uniform = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
                label: None,
                contents: &vec![0; 128],
                usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
            });
            let texture = device.create_texture(&wgpu::TextureDescriptor {
                label: Some("MW model light density"),
                size: wgpu::Extent3d {
                    width: SIZE[0],
                    height: SIZE[1],
                    depth_or_array_layers: SIZE[2],
                },
                mip_level_count: 1,
                sample_count: 1,
                dimension: wgpu::TextureDimension::D3,
                format: wgpu::TextureFormat::Rgba8Unorm,
                usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
                view_formats: &[],
            });
            queue.write_texture(
                wgpu::TexelCopyTextureInfo {
                    texture: &texture,
                    mip_level: 0,
                    origin: Default::default(),
                    aspect: wgpu::TextureAspect::All,
                },
                &self.volume.rgba,
                wgpu::TexelCopyBufferLayout {
                    offset: 0,
                    bytes_per_row: Some(SIZE[0] * 4),
                    rows_per_image: Some(SIZE[1]),
                },
                texture.size(),
            );
            let view = texture.create_view(&Default::default());
            let sampler = device.create_sampler(&wgpu::SamplerDescriptor {
                mag_filter: wgpu::FilterMode::Linear,
                min_filter: wgpu::FilterMode::Linear,
                ..Default::default()
            });
            let group = device.create_bind_group(&wgpu::BindGroupDescriptor {
                label: None,
                layout: &layout,
                entries: &[
                    wgpu::BindGroupEntry {
                        binding: 0,
                        resource: uniform.as_entire_binding(),
                    },
                    wgpu::BindGroupEntry {
                        binding: 1,
                        resource: wgpu::BindingResource::TextureView(&view),
                    },
                    wgpu::BindGroupEntry {
                        binding: 2,
                        resource: wgpu::BindingResource::Sampler(&sampler),
                    },
                ],
            });
            let pl = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
                label: None,
                bind_group_layouts: &[&layout],
                push_constant_ranges: &[],
            });
            let pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
                label: Some("Continuous Milky Way"),
                layout: Some(&pl),
                vertex: wgpu::VertexState {
                    module: &shader,
                    entry_point: Some("vs_main"),
                    compilation_options: Default::default(),
                    buffers: &[],
                },
                fragment: Some(wgpu::FragmentState {
                    module: &shader,
                    entry_point: Some("fs_main"),
                    compilation_options: Default::default(),
                    targets: &[Some(wgpu::ColorTargetState {
                        format: self.format,
                        blend: Some(wgpu::BlendState::PREMULTIPLIED_ALPHA_BLENDING),
                        write_mask: wgpu::ColorWrites::ALL,
                    })],
                }),
                primitive: Default::default(),
                depth_stencil: None,
                multisample: Default::default(),
                multiview: None,
                cache: None,
            });
            resources.insert(Resources {
                pipeline,
                group,
                uniform,
                identity,
            });
        }
        let r = resources.get::<Resources>().unwrap();
        let bytes = self
            .uniforms
            .iter()
            .flat_map(|v| v.to_ne_bytes())
            .collect::<Vec<_>>();
        queue.write_buffer(&r.uniform, 0, &bytes);
        vec![]
    }
    fn paint(
        &self,
        _: egui::PaintCallbackInfo,
        pass: &mut wgpu::RenderPass<'static>,
        resources: &egui_wgpu::CallbackResources,
    ) {
        if let Some(r) = resources.get::<Resources>() {
            pass.set_pipeline(&r.pipeline);
            pass.set_bind_group(0, &r.group, &[]);
            pass.draw(0..6, 0..1);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn volume_is_bounded_continuous_and_preserves_input_model() {
        let points = starmaps_app::extragalactic_milky_way::build();
        let first = points[123].clone();
        let v = build(&points);
        assert_eq!(v.rgba.len(), 192 * 192 * 64 * 4);
        assert_eq!(points[123], first);
        assert_eq!(v.samples, 100_000);
        let occupied = v.rgba.chunks_exact(4).filter(|p| p[3] > 0).count();
        assert!(
            occupied > 100_000,
            "Deposited light must form connected diffuse regions"
        );
        assert!(
            occupied < v.rgba.len() / 4 / 2,
            "The model remains a flattened disc, not a solid cube"
        );
    }
}
