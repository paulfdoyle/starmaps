//! Background windows must not activate the application as the event loop starts.
pub fn background(mut options: eframe::NativeOptions) -> eframe::NativeOptions {
    options.viewport = options
        .viewport
        .with_active(false)
        .with_window_level(eframe::egui::WindowLevel::AlwaysOnBottom);
    #[cfg(target_os = "macos")]
    {
        let previous = options.event_loop_builder.take();
        options.event_loop_builder = Some(Box::new(move |builder| {
            if let Some(previous) = previous {
                previous(builder);
            }
            use winit::platform::macos::EventLoopBuilderExtMacOS;
            // Window.active alone is insufficient: winit otherwise activates
            // NSApplication at launch even for an explicitly inactive window.
            builder.with_activate_ignoring_other_apps(false);
        }));
    }
    options
}
