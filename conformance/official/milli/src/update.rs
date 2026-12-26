//! Settings and the loading of documents, with the steps that milli's tests go through.

use std::collections::{BTreeMap, BTreeSet, HashSet};

pub use real::update::Setting;
use http_client::policy::IpPolicy;
use serde_json::{json, Value};

use crate::progress::Progress;
use crate::server::{patch, run};
use crate::{Criterion, Error, FilterableAttributesRule, Index, MustStopProcessing, RwTxn};

#[derive(Default)]
pub struct MissingDocumentPolicy;

#[derive(Default)]
pub struct RuntimeTogglableFeatures;

#[derive(Default)]
pub struct StaticIndexerConfig {
    pub max_memory: Option<usize>,
    pub max_threads: Option<usize>,
}

#[derive(Clone, Copy)]
pub struct IndexerConfig;

impl StaticIndexerConfig {
    pub fn grenad_parameters(&self) -> IndexerConfig {
        IndexerConfig
    }
}

impl IndexerConfig {
    pub fn new(_: &StaticIndexerConfig, _: RuntimeTogglableFeatures) -> Self {
        IndexerConfig
    }

    pub fn grenad_parameters(&self) -> IndexerConfig {
        IndexerConfig
    }
}

/// Collects settings and sends them all at once.
pub struct Settings {
    index: Index,
    primary_key: Option<String>,
    body: Value,
}

impl Settings {
    pub fn new(_: &mut RwTxn<'_>, index: &Index, _: IndexerConfig) -> Self {
        Self::of(index)
    }

    pub(crate) fn of(index: &Index) -> Self {
        Settings { index: index.clone(), primary_key: None, body: json!({}) }
    }

    pub fn set_primary_key(&mut self, name: String) {
        self.primary_key = Some(name);
    }

    pub fn set_searchable_fields(&mut self, names: Vec<String>) {
        self.body["searchableAttributes"] = json!(names);
    }

    pub fn set_displayed_fields(&mut self, names: Vec<String>) {
        self.body["displayedAttributes"] = json!(names);
    }

    pub fn set_filterable_fields(&mut self, rules: Vec<FilterableAttributesRule>) {
        self.body["filterableAttributes"] = json!(rules);
    }

    pub fn set_sortable_fields(&mut self, names: HashSet<String>) {
        self.body["sortableAttributes"] = json!(names);
    }

    pub fn set_criteria(&mut self, criteria: Vec<Criterion>) {
        self.body["rankingRules"] = criteria.iter().map(|rule| rule.to_string()).collect();
    }

    pub fn set_distinct_field(&mut self, name: String) {
        self.body["distinctAttribute"] = json!(name);
    }

    pub fn reset_distinct_field(&mut self) {
        self.body["distinctAttribute"] = Value::Null;
    }

    pub fn set_stop_words(&mut self, words: BTreeSet<String>) {
        self.body["stopWords"] = json!(words);
    }

    pub fn set_synonyms(&mut self, synonyms: BTreeMap<String, Vec<String>>) {
        self.body["synonyms"] = json!(synonyms);
    }

    pub fn set_authorize_typos(&mut self, enabled: bool) {
        self.body["typoTolerance"]["enabled"] = json!(enabled);
    }

    pub fn set_min_word_len_one_typo(&mut self, length: u8) {
        self.body["typoTolerance"]["minWordSizeForTypos"]["oneTypo"] = json!(length);
    }

    pub fn set_min_word_len_two_typos(&mut self, length: u8) {
        self.body["typoTolerance"]["minWordSizeForTypos"]["twoTypos"] = json!(length);
    }

    pub fn set_exact_words(&mut self, words: BTreeSet<String>) {
        self.body["typoTolerance"]["disableOnWords"] = json!(words);
    }

    pub fn set_exact_attributes(&mut self, names: HashSet<String>) {
        self.body["typoTolerance"]["disableOnAttributes"] = json!(names);
    }

    pub(crate) fn send(self) -> Result<(), Error> {
        if let Some(name) = self.primary_key {
            run(patch(&self.index.path(""), json!({ "primaryKey": name })))?;
        }
        run(patch(&self.index.path("/settings"), self.body))
    }

    pub fn execute(
        self,
        _: &MustStopProcessing,
        _: &Progress,
        _: &IpPolicy,
        _: (),
    ) -> Result<(), Error> {
        self.send()
    }
}

pub mod new {
    pub mod indexer {
        use bumpalo::Bump;
        use http_client::policy::IpPolicy;

        use crate::progress::Progress;
        use crate::update::{IndexerConfig, MissingDocumentPolicy};
        use crate::vector::RuntimeEmbedders;
        use crate::{Error, FieldsIdsMap, Index, MustStopProcessing, RoTxn, RwTxn};

        pub struct Stats {
            pub error: Option<Error>,
        }

        /// The documents to send.
        pub struct IndexOperations(Vec<u8>);

        impl IndexOperations {
            pub fn new() -> Self {
                IndexOperations(Vec::new())
            }

            pub fn replace_documents(
                &mut self,
                documents: &memmap2::Mmap,
                _: MissingDocumentPolicy,
            ) -> Result<(), Error> {
                self.0.extend_from_slice(documents);
                Ok(())
            }

            #[allow(clippy::too_many_arguments, clippy::type_complexity)]
            pub fn into_changes(
                self,
                _: &Bump,
                _: &Index,
                _: &RoTxn<'_>,
                _: Option<&str>,
                _: &mut FieldsIdsMap,
                _: &MustStopProcessing,
                _: Progress,
                _: Option<()>,
            ) -> Result<(Vec<u8>, Vec<Stats>, Option<()>), Error> {
                Ok((self.0, Vec::new(), None))
            }
        }

        #[allow(clippy::too_many_arguments)]
        pub fn index(
            _: &mut RwTxn<'_>,
            index: &Index,
            _: &crate::ThreadPoolNoAbortBuilder,
            _: IndexerConfig,
            _: &FieldsIdsMap,
            _: FieldsIdsMap,
            _: Option<()>,
            documents: &[u8],
            _: RuntimeEmbedders,
            _: &MustStopProcessing,
            _: &Progress,
            _: &IpPolicy,
            _: &(),
            _: (),
        ) -> Result<(), Error> {
            index.send_documents(documents)
        }
    }
}
