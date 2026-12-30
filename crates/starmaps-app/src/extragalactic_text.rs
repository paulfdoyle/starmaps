//! Native catalogue text with allocation-free storage for short identifiers.
//! Bytes are preserved exactly, including UTF-8. Long values remain untruncated.
use std::{fmt, ops::Deref};

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum NativeText {
    Inline { len: u8, bytes: [u8; 22] },
    Heap(Box<str>),
}
impl From<&str> for NativeText {
    fn from(value: &str) -> Self {
        if value.len() <= 22 {
            let mut bytes = [0; 22];
            bytes[..value.len()].copy_from_slice(value.as_bytes());
            Self::Inline {
                len: value.len() as u8,
                bytes,
            }
        } else {
            Self::Heap(value.into())
        }
    }
}
impl From<String> for NativeText {
    fn from(value: String) -> Self {
        Self::from(value.as_str())
    }
}
impl Deref for NativeText {
    type Target = str;
    fn deref(&self) -> &str {
        match self {
            Self::Inline { len, bytes } => {
                std::str::from_utf8(&bytes[..*len as usize]).expect("native UTF-8")
            }
            Self::Heap(text) => text,
        }
    }
}
impl fmt::Display for NativeText {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self)
    }
}
impl PartialEq<&str> for NativeText {
    fn eq(&self, other: &&str) -> bool {
        self.deref() == *other
    }
}
impl serde::Serialize for NativeText {
    fn serialize<S: serde::Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        serializer.serialize_str(self)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn short_and_long_native_utf8_and_null_bytes_remain_exact() {
        for value in [
            "",
            "23181758",
            "NGC4736",
            "α Centauri",
            "a\0b",
            "1234567890123456789012",
            "12345678901234567890123",
            "A long native galaxy alias with UTF-8: αβγ",
        ] {
            let text = NativeText::from(value);
            assert_eq!(&*text, value);
            assert_eq!(text.clone(), text);
            assert_eq!(
                serde_json::to_string(&text).unwrap(),
                serde_json::to_string(value).unwrap()
            );
            assert_eq!(matches!(text, NativeText::Inline { .. }), value.len() <= 22);
        }
        assert_eq!(
            std::mem::size_of::<NativeText>(),
            std::mem::size_of::<String>()
        );
    }
}
