use super::*;
pub(super) struct Input {
    pub(super) generation: u64,
    pub(super) revision: (u64, usize),
    pub(super) candidates: Arc<Vec<Candidate>>,
    pub(super) represented: Arc<HashSet<u64>>,
    pub(super) sources: Vec<Option<Arc<Source>>>,
    pub(super) known: Vec<bool>,
}
impl Input {
    pub(super) fn estimated_bytes(&self) -> usize {
        self.candidates.capacity() * std::mem::size_of::<Candidate>()
            + self.sources.capacity() * std::mem::size_of::<Option<Arc<Source>>>()
            + self.known.capacity()
            + self.represented.capacity() * 9
    }
}
pub(super) struct Built {
    pub(super) generation: u64,
    pub(super) prepared: Arc<Prepared>,
}
pub(super) enum Retired {
    Prepared(Arc<Prepared>),
    Capture(Capture),
    Input(Input),
}
impl Retired {
    fn dispose(self) {
        match self {
            Self::Prepared(v) => drop(v),
            Self::Capture(v) => drop(v),
            Self::Input(v) => drop(v),
        }
    }
}
#[derive(Default)]
struct Mailbox {
    job: Option<Input>,
    result: Option<Built>,
    retired: Vec<Retired>,
    stopping: bool,
}
pub(super) struct Shared {
    mailbox: Mutex<Mailbox>,
    wake: Condvar,
    generation: AtomicU64,
    pub(super) working_bytes: AtomicUsize,
    pub(super) discarded: AtomicUsize,
}
pub(super) struct Worker {
    pub(super) shared: Arc<Shared>,
}
impl Worker {
    pub(super) fn new(ctx: egui::Context) -> Self {
        Self::start(ctx, Prepared::build)
    }
    pub(super) fn start(
        ctx: egui::Context,
        build: impl Fn(Input, &AtomicU64) -> Option<Prepared> + Send + 'static,
    ) -> Self {
        let shared = Arc::new(Shared {
            mailbox: Mutex::new(Mailbox::default()),
            wake: Condvar::new(),
            generation: AtomicU64::new(0),
            working_bytes: AtomicUsize::new(0),
            discarded: AtomicUsize::new(0),
        });
        let thread_shared = shared.clone();
        std::thread::Builder::new()
            .name("galaxy-lod-cache".into())
            .spawn(move || {
                let shared = thread_shared;
                loop {
                    let (job, retired, stop, old_result) = {
                        let mut mailbox = shared.mailbox.lock().unwrap();
                        while mailbox.job.is_none()
                            && mailbox.retired.is_empty()
                            && !mailbox.stopping
                            && !mailbox.result.as_ref().is_some_and(|r| {
                                r.generation != shared.generation.load(Ordering::Acquire)
                            })
                        {
                            mailbox = shared.wake.wait(mailbox).unwrap();
                        }
                        let stop = mailbox.stopping;
                        let stale = stop
                            || mailbox.result.as_ref().is_some_and(|r| {
                                r.generation != shared.generation.load(Ordering::Acquire)
                            });
                        (
                            mailbox.job.take(),
                            std::mem::take(&mut mailbox.retired),
                            stop,
                            if stale { mailbox.result.take() } else { None },
                        )
                    };
                    for garbage in retired {
                        garbage.dispose();
                    }
                    drop(old_result);
                    if stop {
                        drop(job);
                        shared.working_bytes.store(0, Ordering::Relaxed);
                        break;
                    }
                    if let Some(input) = job {
                        let generation = input.generation;
                        if generation != shared.generation.load(Ordering::Acquire) {
                            drop(input);
                            shared.discarded.fetch_add(1, Ordering::Relaxed);
                            shared.working_bytes.store(0, Ordering::Relaxed);
                            continue;
                        }
                        let result = build(input, &shared.generation);
                        if let Some(prepared) = result {
                            let prepared = Arc::new(prepared);
                            let old = {
                                let mut mailbox = shared.mailbox.lock().unwrap();
                                if !mailbox.stopping
                                    && generation == shared.generation.load(Ordering::Acquire)
                                {
                                    mailbox.result.replace(Built {
                                        generation,
                                        prepared,
                                    })
                                } else {
                                    shared.discarded.fetch_add(1, Ordering::Relaxed);
                                    drop(mailbox);
                                    drop(prepared);
                                    None
                                }
                            };
                            drop(old);
                            ctx.request_repaint();
                        } else {
                            shared.discarded.fetch_add(1, Ordering::Relaxed);
                        }
                        shared.working_bytes.store(0, Ordering::Relaxed);
                    }
                }
            })
            .expect("Cannot start galaxy geometry worker");
        Self { shared }
    }
    pub(super) fn invalidate(&self, generation: u64) {
        self.shared.generation.store(generation, Ordering::Release);
        self.shared.wake.notify_one();
    }
    pub(super) fn retire(&self, garbage: Retired) -> Result<(), Retired> {
        let mut mailbox = self.shared.mailbox.lock().unwrap();
        if mailbox.retired.len() >= RETIRED_LIMIT {
            return Err(garbage);
        }
        mailbox.retired.push(garbage);
        drop(mailbox);
        self.shared.wake.notify_one();
        Ok(())
    }
    pub(super) fn submit(&self, input: Input) -> Result<(), Input> {
        let mut mailbox = self.shared.mailbox.lock().unwrap();
        if mailbox.job.is_some() {
            return Err(input);
        }
        // Account for input plus a conservative estimate of the built output.
        self.shared.working_bytes.store(
            input.estimated_bytes() + input.candidates.len() * 224,
            Ordering::Relaxed,
        );
        mailbox.job = Some(input);
        drop(mailbox);
        self.shared.wake.notify_one();
        Ok(())
    }
    pub(super) fn take_ready(&self, generation: u64) -> Option<Built> {
        let mut mailbox = self.shared.mailbox.lock().unwrap();
        if mailbox.retired.len() >= RETIRED_LIMIT {
            return None;
        }
        if mailbox
            .result
            .as_ref()
            .is_some_and(|r| r.generation == generation)
        {
            mailbox.result.take()
        } else {
            None
        }
    }
    pub(super) fn stop(&self, garbage: Vec<Retired>) {
        self.shared.generation.fetch_add(1, Ordering::AcqRel);
        let mut mailbox = self.shared.mailbox.lock().unwrap();
        mailbox.stopping = true;
        mailbox.retired.extend(garbage);
        drop(mailbox);
        self.shared.wake.notify_one();
    }
}
