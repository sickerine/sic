//! Stands in for milli in its own tests: has the parts of its interface that they use, and sends
//! everything to a server over HTTP.
//!
//! The tests look at internal document numbers. Those aren't visible from outside, but they follow
//! from the order in which documents came: the lowest free number goes to each new one.

#![allow(clippy::new_without_default)]

extern crate self as heed;
extern crate self as milli;

mod external;
pub mod score_details;
mod server;
pub mod update;

use std::collections::{BTreeMap, HashMap};
use std::fmt;
use std::marker::PhantomData;
use std::path::Path;
use std::sync::{Arc, Mutex};

use either::Either;
pub use real::{
    normalize_facet, AscDesc, Criterion, DocumentId, FilterableAttributesRule, GeoSortStrategy,
    Member, Object, OrderBy, TermsMatchingStrategy,
};
use roaring::RoaringBitmap;
use serde_json::{json, Value};

use crate::score_details::{ScoreDetails, ScoringStrategy};
use crate::server::{get, post, run};
use crate::update::Settings;

#[macro_export]
macro_rules! documents {
    ($data:tt) => {{
        let documents = match serde_json::json!($data) {
            serde_json::Value::Array(documents) => documents,
            document => vec![document],
        };
        $crate::documents::mmap_from_objects(documents.into_iter().map(|document| match document {
            serde_json::Value::Object(object) => object,
            _ => panic!("documents are objects"),
        }))
    }};
}

pub mod constants {
    pub use real::constants::RESERVED_GEO_FIELD_NAME;
}

pub mod documents {
    use std::io::Write as _;

    /// Writes the objects one after the other.
    pub fn mmap_from_objects(objects: impl IntoIterator<Item = crate::Object>) -> memmap2::Mmap {
        let mut file = tempfile::tempfile().unwrap();
        for object in objects {
            file.write_all(&serde_json::to_vec(&object).unwrap()).unwrap();
        }
        unsafe { memmap2::Mmap::map(&file).unwrap() }
    }
}

pub mod index {
    pub mod tests {
        pub use crate::TempIndex;
    }
}

pub mod progress {
    pub struct Progress;

    impl Progress {
        pub fn quiet() -> Self {
            Progress
        }
    }
}

pub mod vector {
    #[derive(Default)]
    pub struct RuntimeEmbedders;
}

pub mod search {
    pub mod facet {
        pub use crate::IndexFilter;

        #[cfg(test)]
        mod filter;
    }

    #[cfg(test)]
    pub mod new {
        pub mod tests;
    }
}

#[cfg(test)]
mod test_index;

/// What the server says went wrong.
#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    UserError(UserError),
}

#[derive(Debug, PartialEq, Eq)]
pub enum UserError {
    SortRankingRuleMissing,
    Other(String),
}

impl Error {
    fn from_answer(error: &Value) -> Error {
        let message = error["message"].as_str().unwrap_or_else(|| panic!("no message in {error}"));
        // The server puts the name of the index first.
        let message = match message.split_once("`: ") {
            Some((start, rest)) if start.starts_with("Index `") => rest,
            _ => message,
        };
        Error::UserError(if message.starts_with("You must specify where `sort` is listed") {
            UserError::SortRankingRuleMissing
        } else {
            UserError::Other(message.to_owned())
        })
    }
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Error::UserError(UserError::Other(message)) => f.write_str(message),
            other => write!(f, "{other:?}"),
        }
    }
}

// Transactions and options of the database have no counterpart: everything is done right away.

pub struct EnvOpenOptions;

impl EnvOpenOptions {
    pub fn new() -> Self {
        EnvOpenOptions
    }

    pub fn read_txn_without_tls(self) -> Self {
        self
    }

    pub fn map_size(&mut self, _size: usize) {}
}

pub enum CreateOrOpen {
    Create,
}

impl CreateOrOpen {
    pub fn create_without_shards() -> Self {
        CreateOrOpen::Create
    }
}

pub struct RoTxn<'a>(PhantomData<&'a ()>);

pub struct RwTxn<'a>(RoTxn<'a>);

impl<'a> std::ops::Deref for RwTxn<'a> {
    type Target = RoTxn<'a>;

    fn deref(&self) -> &RoTxn<'a> {
        &self.0
    }
}

impl RwTxn<'_> {
    pub fn commit(self) -> Result<(), Error> {
        Ok(())
    }
}

#[derive(Default)]
pub struct MustStopProcessing;

pub struct ThreadPoolNoAbortBuilder;

impl ThreadPoolNoAbortBuilder {
    pub fn new() -> Self {
        ThreadPoolNoAbortBuilder
    }

    pub fn build(self) -> Result<Self, Error> {
        Ok(self)
    }
}

/// Numbers for field names, the same ones for all indexes.
static FIELDS: Mutex<Vec<String>> = Mutex::new(Vec::new());

fn field_number(name: &str) -> u16 {
    let mut fields = FIELDS.lock().unwrap();
    let known = fields.iter().position(|field| field == name);
    known.unwrap_or_else(|| {
        fields.push(name.to_owned());
        fields.len() - 1
    }) as u16
}

#[derive(Clone)]
pub struct FieldsIdsMap;

impl FieldsIdsMap {
    pub fn id(&self, name: &str) -> Option<u16> {
        Some(field_number(name))
    }
}

/// The fields of a document as JSON text.
pub struct Document(HashMap<u16, Vec<u8>>);

impl Document {
    pub fn get(&self, field: u16) -> Option<&[u8]> {
        self.0.get(&field).map(Vec::as_slice)
    }
}

#[derive(Clone)]
pub struct Index {
    uid: String,
    state: Arc<Mutex<State>>,
}

/// What we remember of what was sent.
#[derive(Default)]
struct State {
    primary_key: Option<String>,
    documents: BTreeMap<u32, (String, Object)>,
}

impl State {
    fn number_of(&self, external: &str) -> Option<u32> {
        self.documents.iter().find(|(_, (id, _))| id == external).map(|(&number, _)| number)
    }

    fn external(&self, document: &Object) -> Option<String> {
        document.get(self.primary_key.as_deref()?).map(external_id)
    }
}

fn external_id(value: &Value) -> String {
    value.as_str().map_or_else(|| value.to_string(), str::to_owned)
}

impl Index {
    pub fn new(_: EnvOpenOptions, _: impl AsRef<Path>, _: CreateOrOpen) -> Result<Index, Error> {
        let uid = uuid::Uuid::new_v4().to_string();
        run(post("/indexes", json!({ "uid": uid })))?;
        Ok(Index { uid, state: Default::default() })
    }

    fn path(&self, rest: &str) -> String {
        format!("/indexes/{}{rest}", self.uid)
    }

    pub fn read_txn(&self) -> Result<RoTxn<'_>, Error> {
        Ok(RoTxn(PhantomData))
    }

    pub fn write_txn(&self) -> Result<RwTxn<'_>, Error> {
        Ok(RwTxn(RoTxn(PhantomData)))
    }

    pub fn fields_ids_map(&self, _: &RoTxn<'_>) -> Result<FieldsIdsMap, Error> {
        Ok(FieldsIdsMap)
    }

    pub fn documents(
        &self,
        _: &RoTxn<'_>,
        numbers: impl IntoIterator<Item = u32>,
    ) -> Result<Vec<(u32, Document)>, Error> {
        let state = self.state.lock().unwrap();
        let get = |number| {
            let fields = state.documents[&number].1.iter();
            let fields = fields.map(|(name, value)| (field_number(name), value.to_string().into()));
            (number, Document(fields.collect()))
        };
        Ok(numbers.into_iter().map(get).collect())
    }

    #[allow(clippy::type_complexity)]
    pub fn all_documents(
        &self,
        txn: &RoTxn<'_>,
    ) -> Result<impl Iterator<Item = Result<(u32, Document), Error>>, Error> {
        let numbers: Vec<_> = self.state.lock().unwrap().documents.keys().copied().collect();
        Ok(self.documents(txn, numbers)?.into_iter().map(Ok))
    }

    pub fn external_documents_ids(&self) -> ExternalDocumentsIds {
        ExternalDocumentsIds(self.clone())
    }

    fn setting(&self, path: &str) -> Value {
        get(&self.path("/settings")).unwrap().pointer(path).unwrap().clone()
    }

    pub fn distinct_field(&self, _: &RoTxn<'_>) -> Result<Option<&'static str>, Error> {
        let field = self.setting("/distinctAttribute");
        Ok(field.as_str().map(|field| &*field.to_owned().leak()))
    }

    pub fn min_word_len_one_typo(&self, _: &RoTxn<'_>) -> Result<u8, Error> {
        Ok(self.setting("/typoTolerance/minWordSizeForTypos/oneTypo").as_u64().unwrap() as u8)
    }

    pub fn min_word_len_two_typos(&self, _: &RoTxn<'_>) -> Result<u8, Error> {
        Ok(self.setting("/typoTolerance/minWordSizeForTypos/twoTypos").as_u64().unwrap() as u8)
    }

    /// Sends JSON objects that stand one after the other.
    fn send_documents(&self, payload: &[u8]) -> Result<(), Error> {
        let documents: Vec<Object> = serde_json::Deserializer::from_slice(payload)
            .into_iter()
            .collect::<Result<_, _>>()
            .unwrap();
        run(post(&self.path("/documents"), json!(documents)))?;
        let primary_key = get(&self.path("")).unwrap()["primaryKey"].as_str().map(str::to_owned);
        let mut state = self.state.lock().unwrap();
        state.primary_key = primary_key;
        for document in documents {
            let id = state.external(&document).unwrap();
            let number = state.number_of(&id).unwrap_or_else(|| {
                (0..).find(|number| !state.documents.contains_key(number)).unwrap()
            });
            state.documents.insert(number, (id, document));
        }
        Ok(())
    }

    /// The numbers of the documents in an answer, in its order.
    fn numbers(&self, hits: &Value) -> Vec<u32> {
        let state = self.state.lock().unwrap();
        let number = |hit: &Value| {
            let id = state.external(hit.as_object().unwrap()).unwrap();
            state.number_of(&id).unwrap_or_else(|| panic!("there's no document {id}"))
        };
        hits.as_array().unwrap().iter().map(number).collect()
    }
}

pub struct ExternalDocumentsIds(Index);

impl ExternalDocumentsIds {
    pub fn get(&self, _: &RoTxn<'_>, id: impl AsRef<str>) -> Result<Option<u32>, Error> {
        Ok(self.0.state.lock().unwrap().number_of(id.as_ref()))
    }
}

pub struct TempIndex(Index);

impl std::ops::Deref for TempIndex {
    type Target = Index;

    fn deref(&self) -> &Index {
        &self.0
    }
}

impl TempIndex {
    pub fn new() -> Self {
        TempIndex(Index::new(EnvOpenOptions, "", CreateOrOpen::Create).unwrap())
    }

    pub fn add_documents(&self, documents: memmap2::Mmap) -> Result<(), Error> {
        self.send_documents(&documents)
    }

    pub fn update_settings(&self, update: impl Fn(&mut Settings)) -> Result<(), Error> {
        let mut settings = Settings::of(self);
        update(&mut settings);
        settings.send()
    }

    pub fn search<'a>(&'a self, txn: &'a RoTxn<'a>, fields: &'a FieldsIdsMap) -> Search<'a> {
        Search::new(
            txn,
            self,
            fields,
            "test",
            time::OffsetDateTime::now_utc(),
            &progress::Progress,
        )
    }
}

/// A filter as it's sent. Whether it can be understood comes out when it's used.
#[derive(Debug, Clone, PartialEq)]
pub struct Filter(Value);

impl Filter {
    #[allow(clippy::should_implement_trait)]
    pub fn from_str(filter: &str) -> Result<Option<Filter>, Error> {
        Ok(Some(Filter(filter.into())))
    }

    pub fn from_array<'a, I, J>(array: I) -> Result<Option<Filter>, Error>
    where
        I: IntoIterator<Item = Either<J, &'a str>>,
        J: IntoIterator<Item = &'a str>,
    {
        let part = |part: Either<J, &str>| match part {
            Either::Left(any) => any.into_iter().collect(),
            Either::Right(filter) => Value::from(filter),
        };
        Ok(Some(Filter(array.into_iter().map(part).collect())))
    }
}

#[derive(Debug, Clone)]
pub struct IndexFilter(Value);

impl From<Filter> for IndexFilter {
    fn from(filter: Filter) -> Self {
        IndexFilter(filter.0)
    }
}

impl From<Value> for IndexFilter {
    fn from(filter: Value) -> Self {
        IndexFilter(filter)
    }
}

impl IndexFilter {
    pub fn evaluate(
        &self,
        _: &RoTxn<'_>,
        index: &Index,
        _: &FieldsIdsMap,
    ) -> Result<RoaringBitmap, Error> {
        let answer =
            post(&index.path("/documents/fetch"), json!({ "filter": self.0, "limit": 100_000 }))?;
        Ok(index.numbers(&answer["results"]).into_iter().collect())
    }
}

#[derive(Debug)]
pub struct SearchResult {
    pub documents_ids: Vec<u32>,
    pub document_scores: Vec<Vec<ScoreDetails>>,
    pub candidates: RoaringBitmap,
}

pub struct Search<'a> {
    index: &'a Index,
    body: Object,
    limit: usize,
    offset: usize,
    exhaustive: bool,
    detailed: bool,
}

impl<'a> Search<'a> {
    pub fn new(
        _: &'a RoTxn<'a>,
        index: &'a Index,
        _: &'a FieldsIdsMap,
        _: &str,
        _: time::OffsetDateTime,
        _: &progress::Progress,
    ) -> Search<'a> {
        let body = Object::new();
        Search { index, body, limit: 20, offset: 0, exhaustive: false, detailed: false }
    }

    fn set(&mut self, name: &str, value: impl Into<Value>) -> &mut Self {
        self.body.insert(name.to_owned(), value.into());
        self
    }

    pub fn query(&mut self, query: impl Into<String>) -> &mut Self {
        self.set("q", query.into())
    }

    pub fn limit(&mut self, limit: usize) -> &mut Self {
        self.limit = limit;
        self
    }

    pub fn offset(&mut self, offset: usize) -> &mut Self {
        self.offset = offset;
        self
    }

    pub fn exhaustive_number_hits(&mut self, exhaustive: bool) -> &mut Self {
        self.exhaustive = exhaustive;
        self
    }

    pub fn terms_matching_strategy(&mut self, strategy: TermsMatchingStrategy) -> &mut Self {
        self.set(
            "matchingStrategy",
            match strategy {
                TermsMatchingStrategy::Last => "last",
                TermsMatchingStrategy::All => "all",
                TermsMatchingStrategy::Frequency => "frequency",
            },
        )
    }

    pub fn scoring_strategy(&mut self, strategy: ScoringStrategy) -> &mut Self {
        self.detailed = matches!(strategy, ScoringStrategy::Detailed);
        self
    }

    pub fn sort_criteria(&mut self, criteria: Vec<AscDesc>) -> &mut Self {
        let member = |member: &Member| match member {
            Member::Field(name) => name.clone(),
            Member::Geo([lat, lng]) => format!("_geoPoint({lat}, {lng})"),
        };
        let sort = criteria.iter().map(|criterion| match criterion {
            AscDesc::Asc(by) => format!("{}:asc", member(by)),
            AscDesc::Desc(by) => format!("{}:desc", member(by)),
        });
        self.set("sort", sort.collect::<Vec<_>>())
    }

    pub fn distinct(&mut self, field: String) -> &mut Self {
        self.set("distinct", field)
    }

    pub fn filter(&mut self, filter: Option<IndexFilter>) -> &mut Self {
        self.set("filter", filter.map(|filter| filter.0))
    }

    /// How the engine sorts by distance is its own business; the result is the same.
    pub fn geo_sort_strategy(&mut self, _: GeoSortStrategy) -> &mut Self {
        self
    }

    pub fn geo_max_bucket_size(&mut self, _: u64) -> &mut Self {
        self
    }

    pub fn execute(&self) -> Result<SearchResult, Error> {
        let mut body = self.body.clone();
        if self.exhaustive {
            let pages = self.offset.checked_div(self.limit).unwrap_or(0);
            assert_eq!(pages * self.limit, self.offset, "pages start at multiples of their size");
            body.insert("hitsPerPage".to_owned(), self.limit.into());
            body.insert("page".to_owned(), (pages + 1).into());
        } else {
            body.insert("limit".to_owned(), self.limit.into());
            body.insert("offset".to_owned(), self.offset.into());
        }
        body.insert("showRankingScoreDetails".to_owned(), self.detailed.into());
        let path = self.index.path("/search");
        let answer = post(&path, body.into())?;
        let documents_ids = self.index.numbers(&answer["hits"]);
        let hits = answer["hits"].as_array().unwrap().iter();
        let document_scores = hits
            .map(|hit| match hit.get("_rankingScoreDetails") {
                Some(details) => score_details::from_json(details.as_object().unwrap()),
                None => Vec::new(),
            })
            .collect();
        let candidates = if self.offset == 0 && documents_ids.len() < self.limit {
            documents_ids.iter().copied().collect()
        } else {
            let mut body = self.body.clone();
            body.insert("limit".to_owned(), 1000.into());
            self.index.numbers(&post(&path, body.into())?["hits"]).into_iter().collect()
        };
        Ok(SearchResult { documents_ids, document_scores, candidates })
    }
}

pub struct FacetDistribution<'a> {
    index: &'a Index,
    facets: Vec<String>,
}

impl<'a> FacetDistribution<'a> {
    pub fn new(_: &'a RoTxn<'a>, index: &'a Index, _: &'a FieldsIdsMap) -> Self {
        FacetDistribution { index, facets: Vec::new() }
    }

    pub fn facets<N: AsRef<str>>(&mut self, facets: impl IntoIterator<Item = (N, OrderBy)>) -> &mut Self {
        self.facets = facets.into_iter().map(|(name, _)| name.as_ref().to_owned()).collect();
        self
    }

    pub fn execute(
        &self,
        _: &progress::Progress,
    ) -> Result<BTreeMap<String, BTreeMap<String, u64>>, Error> {
        let answer = post(&self.index.path("/search"), json!({ "facets": self.facets }))?;
        Ok(serde_json::from_value(answer["facetDistribution"].clone()).unwrap())
    }
}
