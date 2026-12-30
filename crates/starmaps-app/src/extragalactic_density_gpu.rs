//! Exact per-screen-pixel counts: every in-view eligible input contributes once.
use eframe::wgpu;
pub struct Density {
    compute_layout: wgpu::BindGroupLayout,
    render_layout: wgpu::BindGroupLayout,
    accumulate: wgpu::ComputePipeline,
    reduce: wgpu::ComputePipeline,
    render: wgpu::RenderPipeline,
    pub bins: wgpu::Buffer,
    compute_groups: Vec<wgpu::BindGroup>,
    render_group: Option<wgpu::BindGroup>,
    dimensions: [u32; 2],
    token: u64,
    view: Vec<u8>,
}
fn buffer_entry(
    binding: u32,
    visibility: wgpu::ShaderStages,
    ty: wgpu::BufferBindingType,
) -> wgpu::BindGroupLayoutEntry {
    wgpu::BindGroupLayoutEntry {
        binding,
        visibility,
        ty: wgpu::BindingType::Buffer {
            ty,
            has_dynamic_offset: false,
            min_binding_size: None,
        },
        count: None,
    }
}
impl Density {
    pub fn new(device: &wgpu::Device, format: wgpu::TextureFormat) -> Self {
        let compute_layout = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("Galaxy density compute"),
            entries: &[
                buffer_entry(
                    0,
                    wgpu::ShaderStages::COMPUTE,
                    wgpu::BufferBindingType::Uniform,
                ),
                buffer_entry(
                    1,
                    wgpu::ShaderStages::COMPUTE,
                    wgpu::BufferBindingType::Storage { read_only: true },
                ),
                buffer_entry(
                    2,
                    wgpu::ShaderStages::COMPUTE,
                    wgpu::BufferBindingType::Storage { read_only: false },
                ),
            ],
        });
        let render_layout = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("Galaxy density display"),
            entries: &[
                buffer_entry(
                    0,
                    wgpu::ShaderStages::FRAGMENT,
                    wgpu::BufferBindingType::Uniform,
                ),
                buffer_entry(
                    1,
                    wgpu::ShaderStages::FRAGMENT,
                    wgpu::BufferBindingType::Storage { read_only: true },
                ),
            ],
        });
        let compute_shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("Count every native galaxy"),
            source: wgpu::ShaderSource::Wgsl(include_str!("extragalactic_density.wgsl").into()),
        });
        let compute_pipeline_layout =
            device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
                label: None,
                bind_group_layouts: &[&compute_layout],
                push_constant_ranges: &[],
            });
        let pipeline = |entry| {
            device.create_compute_pipeline(&wgpu::ComputePipelineDescriptor {
                label: Some(entry),
                layout: Some(&compute_pipeline_layout),
                module: &compute_shader,
                entry_point: Some(entry),
                compilation_options: Default::default(),
                cache: None,
            })
        };
        let accumulate = pipeline("accumulate");
        let reduce = pipeline("reduce");
        let render_shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("Galaxy density display"),
            source: wgpu::ShaderSource::Wgsl(
                include_str!("extragalactic_density_render.wgsl").into(),
            ),
        });
        let render_pipeline_layout =
            device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
                label: None,
                bind_group_layouts: &[&render_layout],
                push_constant_ranges: &[],
            });
        let render = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("Galaxy density image"),
            layout: Some(&render_pipeline_layout),
            vertex: wgpu::VertexState {
                module: &render_shader,
                entry_point: Some("vertex"),
                compilation_options: Default::default(),
                buffers: &[],
            },
            fragment: Some(wgpu::FragmentState {
                module: &render_shader,
                entry_point: Some("fragment"),
                compilation_options: Default::default(),
                targets: &[Some(wgpu::ColorTargetState {
                    format,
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
        let bins = device.create_buffer(&wgpu::BufferDescriptor {
            label: None,
            size: 8,
            usage: wgpu::BufferUsages::STORAGE
                | wgpu::BufferUsages::COPY_DST
                | wgpu::BufferUsages::COPY_SRC,
            mapped_at_creation: false,
        });
        Self {
            compute_layout,
            render_layout,
            accumulate,
            reduce,
            render,
            bins,
            compute_groups: vec![],
            render_group: None,
            dimensions: [0, 0],
            token: u64::MAX,
            view: vec![],
        }
    }
    pub fn prepare(
        &mut self,
        device: &wgpu::Device,
        encoder: &mut wgpu::CommandEncoder,
        uniform: &wgpu::Buffer,
        values: &[f32],
        buffers: &[(wgpu::Buffer, u32)],
        token: u64,
    ) -> bool {
        let dimensions = [
            values[16].ceil().clamp(1., 2048.) as u32,
            values[17].ceil().clamp(1., 2048.) as u32,
        ];
        let changed = dimensions != self.dimensions;
        if changed {
            self.bins = device.create_buffer(&wgpu::BufferDescriptor {
                label: Some("Exact galaxy pixel counts"),
                size: 8 + dimensions[0] as u64 * dimensions[1] as u64 * 20,
                usage: wgpu::BufferUsages::STORAGE
                    | wgpu::BufferUsages::COPY_DST
                    | wgpu::BufferUsages::COPY_SRC,
                mapped_at_creation: false,
            });
            self.dimensions = dimensions;
        }
        if changed || token != self.token {
            self.compute_groups = buffers
                .iter()
                .map(|(points, _)| {
                    device.create_bind_group(&wgpu::BindGroupDescriptor {
                        label: None,
                        layout: &self.compute_layout,
                        entries: &[
                            wgpu::BindGroupEntry {
                                binding: 0,
                                resource: uniform.as_entire_binding(),
                            },
                            wgpu::BindGroupEntry {
                                binding: 1,
                                resource: points.as_entire_binding(),
                            },
                            wgpu::BindGroupEntry {
                                binding: 2,
                                resource: self.bins.as_entire_binding(),
                            },
                        ],
                    })
                })
                .collect();
            self.render_group = Some(device.create_bind_group(&wgpu::BindGroupDescriptor {
                label: None,
                layout: &self.render_layout,
                entries: &[
                    wgpu::BindGroupEntry {
                        binding: 0,
                        resource: uniform.as_entire_binding(),
                    },
                    wgpu::BindGroupEntry {
                        binding: 1,
                        resource: self.bins.as_entire_binding(),
                    },
                ],
            }));
        }
        let view: Vec<u8> = values[..20].iter().flat_map(|v| v.to_ne_bytes()).collect();
        if !changed && token == self.token && view == self.view {
            return false;
        }
        encoder.clear_buffer(&self.bins, 0, None);
        if !buffers.is_empty() {
            let mut pass = encoder.begin_compute_pass(&Default::default());
            pass.set_pipeline(&self.accumulate);
            for ((_, count), group) in buffers.iter().zip(&self.compute_groups) {
                pass.set_bind_group(0, group, &[]);
                pass.dispatch_workgroups(count.div_ceil(256), 1, 1);
            }
            pass.set_pipeline(&self.reduce);
            pass.set_bind_group(0, &self.compute_groups[0], &[]);
            pass.dispatch_workgroups((dimensions[0] * dimensions[1]).div_ceil(256), 1, 1);
        }
        self.token = token;
        self.view = view;
        true
    }
    pub fn paint(&self, pass: &mut wgpu::RenderPass<'_>) {
        if let Some(group) = &self.render_group {
            pass.set_pipeline(&self.render);
            pass.set_bind_group(0, group, &[]);
            pass.draw(0..3, 0..1);
        }
    }
    /// Brighter three-pixel display markers for the offscreen comparison only.
    /// The count buffer and underlying catalogue geometry are unchanged.
    #[cfg(test)]
    pub fn use_readable_comparison(&mut self,device:&wgpu::Device,format:wgpu::TextureFormat){
        let shader=device.create_shader_module(wgpu::ShaderModuleDescriptor{label:Some("Readable catalogue comparison"),source:wgpu::ShaderSource::Wgsl(include_str!("extragalactic_density_readable.wgsl").into())});
        let layout=device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor{label:None,bind_group_layouts:&[&self.render_layout],push_constant_ranges:&[]});
        self.render=device.create_render_pipeline(&wgpu::RenderPipelineDescriptor{label:Some("Readable fixed-scale comparison"),layout:Some(&layout),vertex:wgpu::VertexState{module:&shader,entry_point:Some("vertex"),compilation_options:Default::default(),buffers:&[]},fragment:Some(wgpu::FragmentState{module:&shader,entry_point:Some("fragment"),compilation_options:Default::default(),targets:&[Some(wgpu::ColorTargetState{format,blend:Some(wgpu::BlendState::PREMULTIPLIED_ALPHA_BLENDING),write_mask:wgpu::ColorWrites::ALL})]}),primitive:Default::default(),depth_stencil:None,multisample:Default::default(),multiview:None,cache:None});
    }
}
