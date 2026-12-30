//! Depth-buffered terrain/rover pass, composited into egui without CPU projection.
use eframe::{egui, egui_wgpu, wgpu};
use std::sync::{
    Arc,
    atomic::{AtomicU64, Ordering},
};
static SCENE_GENERATION: AtomicU64 = AtomicU64::new(1);
pub fn scene_generation() -> u64 {
    SCENE_GENERATION.fetch_add(1, Ordering::Relaxed)
}
use wgpu::util::DeviceExt;

pub struct Scene {
    pub generation: u64,
    pub ground_vertices: Vec<u8>,
    pub ground_indices: Vec<u8>,
    pub rover_vertices: Vec<u8>,
    pub rover_indices: Vec<u8>,
    pub ground_rgba: Vec<u8>,
    pub ground_size: [u32; 2],
    pub rover_rgba: Vec<u8>,
    pub rover_size: [u32; 2],
    pub sky_rgba: Vec<u8>,
    pub sky_size: [u32; 2],
}
pub struct Draw {
    pub scene: Arc<Scene>,
    pub uniforms: Vec<f32>,
    pub effects: Vec<f32>,
    pub ruts: Option<starmaps_app::mars_regolith::Upload>,
    pub size: [u32; 2],
    pub format: wgpu::TextureFormat,
}
struct Geometry {
    vertices: wgpu::Buffer,
    indices: wgpu::Buffer,
    count: u32,
}
struct Resources {
    token: u64,
    terrain: Geometry,
    rover: Geometry,
    uniform: wgpu::Buffer,
    group: wgpu::BindGroup,
    terrain_texture: wgpu::BindGroup,
    rover_texture: wgpu::BindGroup,
    sky_texture: wgpu::BindGroup,
    shadow_depth: wgpu::TextureView,
    shadow_group: wgpu::BindGroup,
    shadow_pipeline: wgpu::RenderPipeline,
    ground_pipeline: wgpu::RenderPipeline,
    rover_pipeline: wgpu::RenderPipeline,
    effects_pipeline: wgpu::RenderPipeline,
    effects: wgpu::Buffer,
    rut_texture: wgpu::Texture,
    rut_group: wgpu::BindGroup,
    sky_pipeline: wgpu::RenderPipeline,
    composite: wgpu::RenderPipeline,
    composite_layout: wgpu::BindGroupLayout,
    size: [u32; 2],
    colour: wgpu::TextureView,
    depth: wgpu::TextureView,
    composite_group: wgpu::BindGroup,
}
fn buffer(device: &wgpu::Device, bytes: &[u8], usage: wgpu::BufferUsages) -> wgpu::Buffer {
    device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
        label: Some("Mars source geometry"),
        contents: bytes,
        usage,
    })
}
fn geometry(device: &wgpu::Device, v: &[u8], i: &[u8]) -> Geometry {
    Geometry {
        vertices: buffer(device, v, wgpu::BufferUsages::VERTEX),
        indices: buffer(device, i, wgpu::BufferUsages::INDEX),
        count: (i.len() / 4) as u32,
    }
}
fn texture(
    device: &wgpu::Device,
    queue: &wgpu::Queue,
    layout: &wgpu::BindGroupLayout,
    rgba: &[u8],
    size: [u32; 2],
) -> wgpu::BindGroup {
    let mip_count = 1 + size[0].max(size[1]).ilog2();
    let tex = device.create_texture(&wgpu::TextureDescriptor {
        label: Some("Mars photographic mip chain"),
        size: wgpu::Extent3d {
            width: size[0],
            height: size[1],
            depth_or_array_layers: 1,
        },
        mip_level_count: mip_count,
        sample_count: 1,
        dimension: wgpu::TextureDimension::D2,
        format: wgpu::TextureFormat::Rgba8UnormSrgb,
        usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
        view_formats: &[],
    });
    let mut image = image::RgbaImage::from_raw(size[0], size[1], rgba.to_vec()).unwrap();
    for level in 0..mip_count {
        queue.write_texture(
            wgpu::TexelCopyTextureInfo {
                texture: &tex,
                mip_level: level,
                origin: wgpu::Origin3d::ZERO,
                aspect: wgpu::TextureAspect::All,
            },
            image.as_raw(),
            wgpu::TexelCopyBufferLayout {
                offset: 0,
                bytes_per_row: Some(image.width() * 4),
                rows_per_image: Some(image.height()),
            },
            wgpu::Extent3d {
                width: image.width(),
                height: image.height(),
                depth_or_array_layers: 1,
            },
        );
        if level + 1 < mip_count {
            image = image::imageops::resize(
                &image,
                (image.width() / 2).max(1),
                (image.height() / 2).max(1),
                image::imageops::FilterType::Triangle,
            );
        }
    }
    let sampler = device.create_sampler(&wgpu::SamplerDescriptor {
        label: Some("16x anisotropic ground sampling"),
        mag_filter: wgpu::FilterMode::Linear,
        min_filter: wgpu::FilterMode::Linear,
        mipmap_filter: wgpu::FilterMode::Linear,
        anisotropy_clamp: 16,
        ..Default::default()
    });
    device.create_bind_group(&wgpu::BindGroupDescriptor {
        label: None,
        layout,
        entries: &[
            wgpu::BindGroupEntry {
                binding: 0,
                resource: wgpu::BindingResource::TextureView(&tex.create_view(&Default::default())),
            },
            wgpu::BindGroupEntry {
                binding: 1,
                resource: wgpu::BindingResource::Sampler(&sampler),
            },
        ],
    })
}
fn sampled_layout(device: &wgpu::Device) -> wgpu::BindGroupLayout {
    device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
        label: None,
        entries: &[
            wgpu::BindGroupLayoutEntry {
                binding: 0,
                visibility: wgpu::ShaderStages::FRAGMENT,
                ty: wgpu::BindingType::Texture {
                    sample_type: wgpu::TextureSampleType::Float { filterable: true },
                    view_dimension: wgpu::TextureViewDimension::D2,
                    multisampled: false,
                },
                count: None,
            },
            wgpu::BindGroupLayoutEntry {
                binding: 1,
                visibility: wgpu::ShaderStages::FRAGMENT,
                ty: wgpu::BindingType::Sampler(wgpu::SamplerBindingType::Filtering),
                count: None,
            },
        ],
    })
}
impl Resources {
    fn new(device: &wgpu::Device, queue: &wgpu::Queue, d: &Draw) -> Self {
        let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("Mars terrain and material lighting"),
            source: wgpu::ShaderSource::Wgsl(include_str!("mars_gpu.wgsl").into()),
        });
        let ul = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: None,
            entries: &[wgpu::BindGroupLayoutEntry {
                binding: 0,
                visibility: wgpu::ShaderStages::VERTEX_FRAGMENT,
                ty: wgpu::BindingType::Buffer {
                    ty: wgpu::BufferBindingType::Uniform,
                    has_dynamic_offset: false,
                    min_binding_size: None,
                },
                count: None,
            }],
        });
        let uniform = device.create_buffer(&wgpu::BufferDescriptor {
            label: None,
            size: 960,
            usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });
        let group = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: None,
            layout: &ul,
            entries: &[wgpu::BindGroupEntry {
                binding: 0,
                resource: uniform.as_entire_binding(),
            }],
        });
        let tl = sampled_layout(device);
        let shadow_layout = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("Mars shadow receiver"),
            entries: &[
                wgpu::BindGroupLayoutEntry {
                    binding: 0,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Texture {
                        sample_type: wgpu::TextureSampleType::Depth,
                        view_dimension: wgpu::TextureViewDimension::D2,
                        multisampled: false,
                    },
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 1,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Sampler(wgpu::SamplerBindingType::Comparison),
                    count: None,
                },
            ],
        });
        let shadow_depth = device
            .create_texture(&wgpu::TextureDescriptor {
                label: Some("2048px rover sun shadow"),
                size: wgpu::Extent3d {
                    width: 2048,
                    height: 2048,
                    depth_or_array_layers: 1,
                },
                mip_level_count: 1,
                sample_count: 1,
                dimension: wgpu::TextureDimension::D2,
                format: wgpu::TextureFormat::Depth32Float,
                usage: wgpu::TextureUsages::RENDER_ATTACHMENT
                    | wgpu::TextureUsages::TEXTURE_BINDING,
                view_formats: &[],
            })
            .create_view(&Default::default());
        let shadow_sampler = device.create_sampler(&wgpu::SamplerDescriptor {
            label: Some("Mars shadow PCF"),
            address_mode_u: wgpu::AddressMode::ClampToEdge,
            address_mode_v: wgpu::AddressMode::ClampToEdge,
            compare: Some(wgpu::CompareFunction::LessEqual),
            mag_filter: wgpu::FilterMode::Linear,
            min_filter: wgpu::FilterMode::Linear,
            ..Default::default()
        });
        let shadow_group = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("Mars sun visibility"),
            layout: &shadow_layout,
            entries: &[
                wgpu::BindGroupEntry {
                    binding: 0,
                    resource: wgpu::BindingResource::TextureView(&shadow_depth),
                },
                wgpu::BindGroupEntry {
                    binding: 1,
                    resource: wgpu::BindingResource::Sampler(&shadow_sampler),
                },
            ],
        });
        let shadow_pl = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("Mars shadow caster"),
            bind_group_layouts: &[&ul],
            push_constant_ranges: &[],
        });
        let rut_layout = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("Simulated soil height offsets"),
            entries: &[wgpu::BindGroupLayoutEntry {
                binding: 0,
                visibility: wgpu::ShaderStages::VERTEX_FRAGMENT,
                ty: wgpu::BindingType::Texture {
                    sample_type: wgpu::TextureSampleType::Float { filterable: false },
                    view_dimension: wgpu::TextureViewDimension::D2,
                    multisampled: false,
                },
                count: None,
            }],
        });
        let rut_texture = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("5 cm reversible regolith field"),
            size: wgpu::Extent3d {
                width: starmaps_app::mars_regolith::SIDE as u32,
                height: starmaps_app::mars_regolith::SIDE as u32,
                depth_or_array_layers: 1,
            },
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: wgpu::TextureFormat::R32Float,
            usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
            view_formats: &[],
        });
        let rut_group = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("Ruts shared by terrain and tread geometry"),
            layout: &rut_layout,
            entries: &[wgpu::BindGroupEntry {
                binding: 0,
                resource: wgpu::BindingResource::TextureView(
                    &rut_texture.create_view(&Default::default()),
                ),
            }],
        });
        let pl = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: None,
            bind_group_layouts: &[&ul, &tl, &shadow_layout, &rut_layout],
            push_constant_ranges: &[],
        });
        let create = |vertex: &str,
                      fragment: &str,
                      buffers: &[wgpu::VertexBufferLayout<'_>],
                      depth: bool| {
            device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
                label: Some(vertex),
                layout: Some(&pl),
                vertex: wgpu::VertexState {
                    module: &shader,
                    entry_point: Some(vertex),
                    compilation_options: Default::default(),
                    buffers,
                },
                fragment: Some(wgpu::FragmentState {
                    module: &shader,
                    entry_point: Some(fragment),
                    compilation_options: Default::default(),
                    targets: &[Some(wgpu::ColorTargetState {
                        format: wgpu::TextureFormat::Rgba8UnormSrgb,
                        blend: if vertex == "vs_effect" {
                            Some(wgpu::BlendState::ALPHA_BLENDING)
                        } else {
                            None
                        },
                        write_mask: wgpu::ColorWrites::ALL,
                    })],
                }),
                primitive: wgpu::PrimitiveState {
                    cull_mode: if vertex == "vs_ground" {
                        Some(wgpu::Face::Back)
                    } else {
                        None
                    },
                    ..Default::default()
                },
                depth_stencil: Some(wgpu::DepthStencilState {
                    format: wgpu::TextureFormat::Depth32Float,
                    depth_write_enabled: depth,
                    depth_compare: wgpu::CompareFunction::LessEqual,
                    stencil: Default::default(),
                    bias: Default::default(),
                }),
                multisample: Default::default(),
                multiview: None,
                cache: None,
            })
        };
        let vb = [wgpu::VertexBufferLayout {
            array_stride: 48,
            step_mode: wgpu::VertexStepMode::Vertex,
            attributes: &wgpu::vertex_attr_array![0=>Float32x3,1=>Float32x3,2=>Float32x2,3=>Float32x4],
        }];
        let shadow_pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("Mars articulated rover shadow caster"),
            layout: Some(&shadow_pl),
            vertex: wgpu::VertexState {
                module: &shader,
                entry_point: Some("vs_shadow_rover"),
                compilation_options: Default::default(),
                buffers: &vb,
            },
            fragment: None,
            primitive: wgpu::PrimitiveState {
                cull_mode: None,
                ..Default::default()
            },
            depth_stencil: Some(wgpu::DepthStencilState {
                format: wgpu::TextureFormat::Depth32Float,
                depth_write_enabled: true,
                depth_compare: wgpu::CompareFunction::LessEqual,
                stencil: Default::default(),
                bias: wgpu::DepthBiasState {
                    constant: 1,
                    slope_scale: 1.,
                    clamp: 0.,
                },
            }),
            multisample: Default::default(),
            multiview: None,
            cache: None,
        });
        let ground_pipeline = create("vs_ground", "fs_ground", &vb, true);
        let rover_pipeline = create("vs_rover", "fs_rover", &vb, true);
        let effects_pipeline = create("vs_effect", "fs_effect", &vb, false);
        let effects = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("Bounded Mars tracks and dust"),
            size: ((starmaps_app::mars_effects::MAX_TRACKS + starmaps_app::mars_effects::MAX_DUST)
                * 6
                * 48) as u64,
            usage: wgpu::BufferUsages::VERTEX | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });
        let sky_pipeline = create("vs_sky", "fs_sky", &[], false);
        let composite_layout = sampled_layout(device);
        let cpl = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: None,
            bind_group_layouts: &[&composite_layout],
            push_constant_ranges: &[],
        });
        let composite_shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("Mars viewport blit"),
            source: wgpu::ShaderSource::Wgsl(
                include_str!("mars_composite.wgsl")
                    .replace(
                        "const ENCODE: bool = false;",
                        &format!("const ENCODE: bool = {};", !d.format.is_srgb()),
                    )
                    .into(),
            ),
        });
        let composite = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("Mars viewport composite"),
            layout: Some(&cpl),
            vertex: wgpu::VertexState {
                module: &composite_shader,
                entry_point: Some("vs_main"),
                compilation_options: Default::default(),
                buffers: &[],
            },
            fragment: Some(wgpu::FragmentState {
                module: &composite_shader,
                entry_point: Some("fs_main"),
                compilation_options: Default::default(),
                targets: &[Some(wgpu::ColorTargetState {
                    format: d.format,
                    blend: None,
                    write_mask: wgpu::ColorWrites::ALL,
                })],
            }),
            primitive: Default::default(),
            depth_stencil: None,
            multisample: Default::default(),
            multiview: None,
            cache: None,
        });
        let (colour, depth, composite_group) = Self::targets(device, d.size, &composite_layout);
        Self {
            token: d.scene.generation,
            terrain: geometry(device, &d.scene.ground_vertices, &d.scene.ground_indices),
            rover: geometry(device, &d.scene.rover_vertices, &d.scene.rover_indices),
            uniform,
            group,
            terrain_texture: texture(
                device,
                queue,
                &tl,
                &d.scene.ground_rgba,
                d.scene.ground_size,
            ),
            rover_texture: texture(device, queue, &tl, &d.scene.rover_rgba, d.scene.rover_size),
            sky_texture: texture(device, queue, &tl, &d.scene.sky_rgba, d.scene.sky_size),
            ground_pipeline,
            shadow_depth,
            shadow_group,
            shadow_pipeline,
            rover_pipeline,
            effects_pipeline,
            effects,
            rut_texture,
            rut_group,
            sky_pipeline,
            composite,
            composite_layout,
            size: d.size,
            colour,
            depth,
            composite_group,
        }
    }
    fn targets(
        device: &wgpu::Device,
        size: [u32; 2],
        layout: &wgpu::BindGroupLayout,
    ) -> (wgpu::TextureView, wgpu::TextureView, wgpu::BindGroup) {
        let make = |format, usage| {
            device
                .create_texture(&wgpu::TextureDescriptor {
                    label: Some("Mars viewport target"),
                    size: wgpu::Extent3d {
                        width: size[0],
                        height: size[1],
                        depth_or_array_layers: 1,
                    },
                    mip_level_count: 1,
                    sample_count: 1,
                    dimension: wgpu::TextureDimension::D2,
                    format,
                    usage,
                    view_formats: &[],
                })
                .create_view(&Default::default())
        };
        let colour = make(
            wgpu::TextureFormat::Rgba8UnormSrgb,
            wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::TEXTURE_BINDING,
        );
        let depth = make(
            wgpu::TextureFormat::Depth32Float,
            wgpu::TextureUsages::RENDER_ATTACHMENT,
        );
        let sampler = device.create_sampler(&wgpu::SamplerDescriptor {
            mag_filter: wgpu::FilterMode::Linear,
            min_filter: wgpu::FilterMode::Linear,
            ..Default::default()
        });
        let group = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: None,
            layout,
            entries: &[
                wgpu::BindGroupEntry {
                    binding: 0,
                    resource: wgpu::BindingResource::TextureView(&colour),
                },
                wgpu::BindGroupEntry {
                    binding: 1,
                    resource: wgpu::BindingResource::Sampler(&sampler),
                },
            ],
        });
        (colour, depth, group)
    }
}
impl egui_wgpu::CallbackTrait for Draw {
    fn prepare(
        &self,
        device: &wgpu::Device,
        queue: &wgpu::Queue,
        _: &egui_wgpu::ScreenDescriptor,
        encoder: &mut wgpu::CommandEncoder,
        resources: &mut egui_wgpu::CallbackResources,
    ) -> Vec<wgpu::CommandBuffer> {
        if resources
            .get::<Resources>()
            .is_none_or(|r| r.token != self.scene.generation)
        {
            resources.insert(Resources::new(device, queue, self));
        }
        let r = resources.get_mut::<Resources>().unwrap();
        if r.size != self.size {
            let (c, d, g) = Resources::targets(device, self.size, &r.composite_layout);
            r.colour = c;
            r.depth = d;
            r.composite_group = g;
            r.size = self.size;
        }
        if let Some(upload) = &self.ruts {
            queue.write_texture(
                wgpu::TexelCopyTextureInfo {
                    texture: &r.rut_texture,
                    mip_level: 0,
                    origin: wgpu::Origin3d {
                        x: upload.origin[0],
                        y: upload.origin[1],
                        z: 0,
                    },
                    aspect: wgpu::TextureAspect::All,
                },
                &upload
                    .values
                    .iter()
                    .flat_map(|v| v.to_le_bytes())
                    .collect::<Vec<_>>(),
                wgpu::TexelCopyBufferLayout {
                    offset: 0,
                    bytes_per_row: Some(upload.size[0] * 4),
                    rows_per_image: Some(upload.size[1]),
                },
                wgpu::Extent3d {
                    width: upload.size[0],
                    height: upload.size[1],
                    depth_or_array_layers: 1,
                },
            );
        }
        queue.write_buffer(
            &r.uniform,
            0,
            &self
                .uniforms
                .iter()
                .flat_map(|v| v.to_le_bytes())
                .collect::<Vec<_>>(),
        );
        if !self.effects.is_empty() {
            queue.write_buffer(
                &r.effects,
                0,
                &self
                    .effects
                    .iter()
                    .flat_map(|v| v.to_le_bytes())
                    .collect::<Vec<_>>(),
            );
        }
        {
            let mut pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("Mars sun shadow, articulated rover"),
                color_attachments: &[],
                depth_stencil_attachment: Some(wgpu::RenderPassDepthStencilAttachment {
                    view: &r.shadow_depth,
                    depth_ops: Some(wgpu::Operations {
                        load: wgpu::LoadOp::Clear(1.),
                        store: wgpu::StoreOp::Store,
                    }),
                    stencil_ops: None,
                }),
                timestamp_writes: None,
                occlusion_query_set: None,
            });
            pass.set_pipeline(&r.shadow_pipeline);
            pass.set_bind_group(0, &r.group, &[]);
            pass.set_vertex_buffer(0, r.rover.vertices.slice(..));
            pass.set_index_buffer(r.rover.indices.slice(..), wgpu::IndexFormat::Uint32);
            pass.draw_indexed(0..r.rover.count, 0, 0..1);
        }
        let mut pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
            label: Some("Mars depth-buffered photographic scene"),
            color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                view: &r.colour,
                resolve_target: None,
                depth_slice: None,
                ops: wgpu::Operations {
                    load: wgpu::LoadOp::Clear(wgpu::Color::BLACK),
                    store: wgpu::StoreOp::Store,
                },
            })],
            depth_stencil_attachment: Some(wgpu::RenderPassDepthStencilAttachment {
                view: &r.depth,
                depth_ops: Some(wgpu::Operations {
                    load: wgpu::LoadOp::Clear(1.),
                    store: wgpu::StoreOp::Store,
                }),
                stencil_ops: None,
            }),
            timestamp_writes: None,
            occlusion_query_set: None,
        });
        pass.set_bind_group(0, &r.group, &[]);
        pass.set_bind_group(2, &r.shadow_group, &[]);
        pass.set_bind_group(3, &r.rut_group, &[]);
        pass.set_bind_group(1, &r.sky_texture, &[]);
        pass.set_pipeline(&r.sky_pipeline);
        pass.draw(0..3, 0..1);
        for (g, p, t) in [
            (&r.terrain, &r.ground_pipeline, &r.terrain_texture),
            (&r.rover, &r.rover_pipeline, &r.rover_texture),
        ] {
            pass.set_pipeline(p);
            pass.set_bind_group(1, t, &[]);
            pass.set_vertex_buffer(0, g.vertices.slice(..));
            pass.set_index_buffer(g.indices.slice(..), wgpu::IndexFormat::Uint32);
            pass.draw_indexed(0..g.count, 0, 0..1);
        }
        if !self.effects.is_empty() {
            pass.set_pipeline(&r.effects_pipeline);
            pass.set_vertex_buffer(0, r.effects.slice(..));
            pass.draw(0..(self.effects.len() / 12) as u32, 0..1);
        }
        vec![]
    }
    fn paint(
        &self,
        _: egui::PaintCallbackInfo,
        pass: &mut wgpu::RenderPass<'static>,
        resources: &egui_wgpu::CallbackResources,
    ) {
        let r = resources.get::<Resources>().unwrap();
        pass.set_pipeline(&r.composite);
        pass.set_bind_group(0, &r.composite_group, &[]);
        pass.draw(0..3, 0..1);
    }
}
