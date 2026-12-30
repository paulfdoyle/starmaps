//! Scope macOS user-requested I/O so Dock-launched work isn't deferred by App Nap.
//! The assertion ends on success, error or cancellation and permits idle sleep.
#[cfg(target_os = "macos")]
use {
    objc2::{rc::Retained, runtime::ProtocolObject},
    objc2_foundation::{NSActivityOptions, NSObjectProtocol, NSProcessInfo, NSString},
};

pub struct UserActivity {
    #[cfg(target_os = "macos")]
    info: Retained<NSProcessInfo>,
    #[cfg(target_os = "macos")]
    token: Retained<ProtocolObject<dyn NSObjectProtocol>>,
}
impl UserActivity {
    pub fn begin(reason: &str) -> Self {
        #[cfg(target_os = "macos")]
        {
            let info = NSProcessInfo::processInfo();
            let token = info.beginActivityWithOptions_reason(
                NSActivityOptions::UserInitiatedAllowingIdleSystemSleep,
                &NSString::from_str(reason),
            );
            crate::launch_diagnostics::event("user_activity_begin", None);
            Self { info, token }
        }
        #[cfg(not(target_os = "macos"))]
        {
            let _ = reason;
            Self {}
        }
    }
}
impl Drop for UserActivity {
    fn drop(&mut self) {
        #[cfg(target_os = "macos")]
        {
            // SAFETY: this is the exact retained token returned by beginActivity
            // on this NSProcessInfo. The guard owns it and ends it exactly once.
            unsafe {
                self.info.endActivity(&self.token);
            }
            crate::launch_diagnostics::event("user_activity_end", None);
        }
    }
}
