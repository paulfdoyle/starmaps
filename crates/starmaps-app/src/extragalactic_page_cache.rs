//! Byte-budgeted LRU. A borrowed page stays alive until its reader releases it.
use std::{
    collections::{HashMap, VecDeque},
    hash::Hash,
};

struct Entry<V> {
    value: V,
    bytes: usize,
    touched: u64,
}
pub(super) struct Cache<K, V> {
    entries: HashMap<K, Entry<V>>,
    order: VecDeque<(K, u64)>,
    budget: usize,
    limit: usize,
    bytes: usize,
    clock: u64,
    hits: u64,
    misses: u64,
    evictions: u64,
}
impl<K: Copy + Eq + Hash, V> Cache<K, V> {
    pub fn new(budget: usize, limit: usize) -> Self {
        Self {
            entries: HashMap::new(),
            order: VecDeque::new(),
            budget,
            limit,
            bytes: 0,
            clock: 0,
            hits: 0,
            misses: 0,
            evictions: 0,
        }
    }
    pub fn get(&mut self, key: &K) -> Option<&V> {
        self.clock += 1;
        if let Some(entry) = self.entries.get_mut(key) {
            self.hits += 1;
            entry.touched = self.clock;
            self.order.push_back((*key, self.clock));
            // Repeated hot-page visits must not grow the access queue forever.
            if self.order.len() > self.entries.len() * 4 + 64 {
                self.order
                    .retain(|(k, t)| self.entries.get(k).is_some_and(|e| e.touched == *t));
            }
        } else {
            self.misses += 1;
        }
        self.peek(key)
    }
    pub fn peek(&self, key: &K) -> Option<&V> {
        self.entries.get(key).map(|e| &e.value)
    }
    pub fn insert(&mut self, key: K, value: V, payload: usize) {
        if let Some(old) = self.entries.remove(&key) {
            self.bytes -= old.bytes;
        }
        let bytes = payload + std::mem::size_of::<(K, Entry<V>)>() + 64;
        while !self.entries.is_empty()
            && (self.bytes + bytes > self.budget || self.entries.len() >= self.limit)
        {
            let Some((victim, touched)) = self.order.pop_front() else {
                break;
            };
            if self
                .entries
                .get(&victim)
                .is_some_and(|e| e.touched == touched)
            {
                self.bytes -= self.entries.remove(&victim).unwrap().bytes;
                self.evictions += 1;
            }
        }
        // A degenerate spatial leaf may exceed the budget by itself. Retain
        // only that one page, preserving all records rather than truncating it.
        self.clock += 1;
        self.entries.insert(
            key,
            Entry {
                value,
                bytes,
                touched: self.clock,
            },
        );
        self.order.push_back((key, self.clock));
        self.bytes += bytes;
    }
    pub fn bytes(&self) -> usize {
        self.bytes + self.order.capacity() * std::mem::size_of::<(K, u64)>()
    }
    pub fn audit(&self) -> serde_json::Value {
        serde_json::json!({"entries":self.entries.len(),"resident_bytes":self.bytes(),"budget_bytes":self.budget,
            "hits":self.hits,"misses":self.misses,"evictions":self.evictions,"whole_cache_flushes":0,
            "oversized_single_page":self.entries.len()==1 && self.bytes>self.budget})
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn eviction_keeps_revisited_pages_and_bounds_access_history() {
        let mut c = Cache::new(1_000_000, 3);
        for i in 0..3 {
            c.insert(i, vec![i; 20], 20);
        }
        assert!(c.get(&0).is_some());
        c.insert(3, vec![3; 20], 20);
        assert!(c.peek(&1).is_none());
        assert!(c.peek(&0).is_some() && c.peek(&2).is_some() && c.peek(&3).is_some());
        for _ in 0..10_000 {
            c.get(&0);
        }
        assert!(c.order.len() <= c.entries.len() * 4 + 65);
        assert_eq!(c.evictions, 1);
    }
    #[test]
    fn byte_pressure_evicts_only_as_much_as_needed() {
        let mut c = Cache::new(400, 100);
        c.insert(1, 1, 100);
        c.insert(2, 2, 100);
        c.get(&1);
        c.insert(3, 3, 100);
        assert!(c.peek(&1).is_some() && c.peek(&3).is_some());
        assert!(c.peek(&2).is_none());
    }
}
