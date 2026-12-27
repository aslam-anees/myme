//! Browser targets are constructed from explicit queries, never model-supplied URLs.
pub fn youtube_target(title: &str) -> Option<(String, bool)> {
    Some((
        format!(
            "https://www.youtube.com/results?search_query={}",
            encode(title.trim())?
        ),
        true,
    ))
}

fn encode(query: &str) -> Option<String> {
    if query.is_empty() || query.chars().count() > 160 || query.chars().any(char::is_control) {
        return None;
    }
    Some(
        query
            .bytes()
            .map(|byte| {
                if byte.is_ascii_alphanumeric() || b"-._~".contains(&byte) {
                    char::from(byte).to_string()
                } else {
                    format!("%{byte:02X}")
                }
            })
            .collect(),
    )
}

#[repr(i32)]
pub enum Action {
    Close,
    Hide,
    Show,
    Back,
    Reload,
}

#[derive(Default)]
pub struct Browser {
    #[cfg(target_os = "macos")]
    platform: Option<mac::WebKit>,
}

impl Browser {
    #[cfg(target_os = "macos")]
    pub fn attach(&mut self, creation: &eframe::CreationContext<'_>) {
        self.platform = mac::WebKit::attach(creation);
    }

    pub fn open(&self, target: (String, bool)) -> bool {
        #[cfg(target_os = "macos")]
        return self.platform.as_ref().is_some_and(|web| web.open(target));
        #[cfg(not(target_os = "macos"))]
        {
            let _ = target;
            false
        }
    }

    pub fn action(&self, action: Action) {
        #[cfg(target_os = "macos")]
        if let Some(web) = &self.platform {
            (web.control)(action as i32);
        }
        #[cfg(not(target_os = "macos"))]
        let _ = action;
    }
}

#[cfg(target_os = "macos")]
mod mac {
    use super::Action;
    use raw_window_handle::{HasWindowHandle, RawWindowHandle};
    use std::{
        ffi::{c_char, c_void, CString},
        os::unix::ffi::OsStrExt,
        ptr::NonNull,
    };

    extern "C" {
        fn dlopen(path: *const c_char, mode: i32) -> *mut c_void;
        fn dlsym(handle: *mut c_void, symbol: *const c_char) -> *mut c_void;
        fn dlclose(handle: *mut c_void) -> i32;
    }

    type Mount = unsafe extern "C" fn(*mut c_void, *const c_char, bool) -> bool;

    pub struct WebKit {
        library: NonNull<c_void>,
        view: NonNull<c_void>,
        mount: Mount,
        pub control: extern "C" fn(i32),
    }

    impl WebKit {
        pub fn attach(creation: &eframe::CreationContext<'_>) -> Option<Self> {
            let RawWindowHandle::AppKit(window) = creation.window_handle().ok()?.as_raw() else {
                return None;
            };
            let path = std::env::current_exe()
                .ok()?
                .with_file_name("libmyme-browser.dylib");
            let path = CString::new(path.as_os_str().as_bytes()).ok()?;
            // The packaged library exposes these two C functions. Keep it loaded
            // until the AppKit view and its WebKit delegates have been released.
            unsafe {
                let library = NonNull::new(dlopen(path.as_ptr(), 2))?;
                let mount = dlsym(library.as_ptr(), b"myme_browser_open\0".as_ptr().cast());
                let control = dlsym(library.as_ptr(), b"myme_browser_control\0".as_ptr().cast());
                if mount.is_null() || control.is_null() {
                    dlclose(library.as_ptr());
                    return None;
                }
                Some(Self {
                    library,
                    view: window.ns_view,
                    mount: std::mem::transmute::<*mut c_void, Mount>(mount),
                    control: std::mem::transmute::<*mut c_void, extern "C" fn(i32)>(control),
                })
            }
        }

        pub fn open(&self, (url, play): (String, bool)) -> bool {
            let Ok(url) = CString::new(url) else {
                return false;
            };
            unsafe { (self.mount)(self.view.as_ptr(), url.as_ptr(), play) }
        }
    }

    impl Drop for WebKit {
        fn drop(&mut self) {
            (self.control)(Action::Close as i32);
            // Swift and WebKit may still have queued callbacks. Retain the library
            // until process exit so their code remains mapped.
            let _ = self.library;
        }
    }
}
