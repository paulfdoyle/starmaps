//! Monotonic observing clock, independent of ephemeris snapshot arrival times.
use std::time::Instant;

pub struct Clock {
    epoch: f64,
    anchor: Instant,
    pub rate: f64,
    pub playing: bool,
}
impl Clock {
    pub fn new(epoch: f64) -> Self {
        Self {
            epoch,
            anchor: Instant::now(),
            rate: 60.,
            playing: false,
        }
    }
    pub fn at(&self, now: Instant) -> f64 {
        self.epoch
            + if self.playing {
                now.duration_since(self.anchor).as_secs_f64() * self.rate
            } else {
                0.
            }
    }
    pub fn seconds(&self) -> f64 {
        self.at(Instant::now())
    }
    pub fn set_playing(&mut self, playing: bool) {
        self.play_at(playing, Instant::now());
    }
    fn play_at(&mut self, playing: bool, now: Instant) {
        self.epoch = self.at(now);
        self.anchor = now;
        self.playing = playing;
    }
    pub fn set_rate(&mut self, rate: f64) {
        self.rate_at(rate, Instant::now());
    }
    fn rate_at(&mut self, rate: f64, now: Instant) {
        self.epoch = self.at(now);
        self.anchor = now;
        self.rate = rate;
    }
    pub fn seek(&mut self, epoch: f64) {
        self.epoch = epoch;
        self.anchor = Instant::now();
    }
}

pub fn format_utc(seconds: f64) -> String {
    chrono::DateTime::from_timestamp(seconds.floor() as i64, 0)
        .expect("bounded observing clock")
        .to_rfc3339_opts(chrono::SecondsFormat::Secs, true)
}
pub fn parse_utc(input: &str) -> Result<f64, String> {
    let input = input.trim();
    let parsed = chrono::DateTime::parse_from_rfc3339(input)
        .map(|t| t.timestamp_millis() as f64 / 1000.)
        .or_else(|_| {
            chrono::NaiveDateTime::parse_from_str(input, "%Y-%m-%dT%H:%M:%S%.f")
                .map(|t| t.and_utc().timestamp_millis() as f64 / 1000.)
        })
        .map_err(|_| "Use UTC as YYYY-MM-DDTHH:MM:SS, optionally followed by Z.".to_owned())?;
    if !(MIN_TIME..=MAX_TIME).contains(&parsed) {
        return Err("Choose an observing date between 1900 and 2100.".into());
    }
    Ok(parsed)
}
pub const MIN_TIME: f64 = -2208988800.; // 1900-01-01
pub const MAX_TIME: f64 = 4133980799.; // 2100-12-31 23:59:59

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Duration;
    #[test]
    fn pause_reverse_and_speed_changes_preserve_the_instant() {
        let mut clock = Clock::new(1000.);
        let start = clock.anchor;
        clock.play_at(true, start);
        let t = start + Duration::from_secs(2);
        assert_eq!(clock.at(t), 1120.);
        clock.rate_at(-600., t);
        assert_eq!(clock.at(t), 1120.);
        let t = t + Duration::from_secs(1);
        assert_eq!(clock.at(t), 520.);
        clock.play_at(false, t);
        assert_eq!(clock.at(t + Duration::from_secs(100)), 520.);
    }
    #[test]
    fn utc_rollover_and_validation() {
        let epoch = parse_utc("2026-12-26T23:59:00Z").unwrap();
        assert_eq!(format_utc(epoch + 120.), "2026-12-27T00:01:00Z");
        assert_eq!(parse_utc("2026-12-26T23:59:00").unwrap(), epoch);
        assert!(parse_utc("2026-02-30T12:00:00Z").is_err());
        assert!(parse_utc("2200-01-01T00:00:00Z").is_err());
        assert_eq!(format_utc(MAX_TIME), "2100-12-31T23:59:59Z");
    }
}
