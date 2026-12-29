//! Loads the files of flat.py into Tantivy, or answers questions over an index, one JSON object per line.
//!
//!     tantivy-bench load INDEX FILE...
//!     tantivy-bench serve INDEX

use serde_json::{json, Value as Json};
use std::io::{BufRead, Write};
use std::ops::Bound;
use tantivy::aggregation::{agg_req::Aggregations, AggContextParams, AggregationCollector};
use tantivy::collector::{Count, TopDocs};
use tantivy::merge_policy::NoMergePolicy;
use tantivy::query::*;
use tantivy::schema::*;
use tantivy::store::{Compressor, ZstdCompressor};
use tantivy::{Index, IndexSettings, Order, ReloadPolicy, TantivyDocument, Term};

const NUMBERS: [&str; 5] = ["year", "cited", "date", "score", "time"];
const NAMES: [&str; 5] = ["type", "language", "field", "genres", "by"];

fn schema() -> Schema {
    let mut s = Schema::builder();
    let words = TextFieldIndexing::default().set_tokenizer("whitespace").set_index_option(IndexRecordOption::WithFreqsAndPositions);
    s.add_text_field("id", STRING | STORED);
    s.add_text_field("text", TextOptions::default().set_indexing_options(words));
    for name in NUMBERS {
        s.add_i64_field(name, INDEXED | FAST);
    }
    for name in NAMES {
        s.add_text_field(name, STRING | FAST);
    }
    s.add_bool_field("oa", INDEXED | FAST);
    s.add_text_field("source", STORED);
    s.build()
}

/// Seconds by the processor's own counter, which no time server changes. See machine.py.
fn now() -> f64 {
    let mut t = libc::timespec { tv_sec: 0, tv_nsec: 0 };
    unsafe { libc::clock_gettime(libc::CLOCK_MONOTONIC_RAW, &mut t) };
    t.tv_sec as f64 + t.tv_nsec as f64 / 1e9
}

fn load(folder: &str, files: &[String]) -> tantivy::Result<()> {
    std::fs::create_dir_all(folder)?;
    let settings = IndexSettings { docstore_compression: Compressor::Zstd(ZstdCompressor::default()), ..Default::default() };
    let schema = schema();
    let index = Index::builder().schema(schema.clone()).settings(settings).create_in_dir(folder)?;
    let began = now();
    let mut writer = index.writer(2_000_000_000)?;
    let id = schema.get_field("id")?;
    let (send, receive) = std::sync::mpsc::sync_channel::<Vec<String>>(16);
    let receive = std::sync::Mutex::new(receive);
    std::thread::scope(|scope| {
        let send = send;
        for _ in 0..4 {
            scope.spawn(|| loop {
                let Ok(lines) = receive.lock().unwrap().recv() else { return };
                for line in lines {
                    let doc = TantivyDocument::parse_json(&schema, &line).unwrap();
                    writer.delete_term(Term::from_field_text(id, doc.get_first(id).unwrap().as_str().unwrap()));
                    writer.add_document(doc).unwrap();
                }
            });
        }
        for file in files {
            let mut lines = std::io::BufReader::with_capacity(1 << 20, std::fs::File::open(file).unwrap()).lines();
            loop {
                let part: Vec<String> = lines.by_ref().take(200).map(|l| l.unwrap()).collect();
                if part.is_empty() {
                    break;
                }
                send.send(part).unwrap();
            }
        }
        drop(send);
    });
    writer.commit()?;
    let searchable = now() - began;
    writer.wait_merging_threads()?;
    let segments = index.searchable_segment_ids()?;
    if segments.len() > 1 {
        let mut writer = index.writer_with_num_threads::<TantivyDocument>(1, 50_000_000)?;
        writer.set_merge_policy(Box::new(NoMergePolicy));
        writer.merge(&segments).wait()?;
        writer.garbage_collect_files().wait()?;
    }
    println!("{}", json!({"searchable": searchable, "settled": (now() - began), "segments": segments.len()}));
    Ok(())
}

fn word(field: Field, text: &str, fuzzy: bool, prefix: bool) -> Box<dyn Query> {
    let term = Term::from_field_text(field, text);
    if prefix {
        Box::new(FuzzyTermQuery::new_prefix(term, 0, false))
    } else if fuzzy && text.len() >= 5 {
        Box::new(FuzzyTermQuery::new(term, 1, false))
    } else {
        Box::new(TermQuery::new(term, IndexRecordOption::WithFreqs))
    }
}

fn query(schema: &Schema, ask: &Json) -> tantivy::Result<Box<dyn Query>> {
    let text = schema.get_field("text")?;
    let on = |name: &str| ask[name].as_bool().unwrap_or(false);
    let words: Vec<&str> = ask["words"].as_array().unwrap().iter().map(|w| w.as_str().unwrap()).collect();
    let mut parts: Vec<(Occur, Box<dyn Query>)> = vec![];
    if on("phrase") {
        parts.push((Occur::Must, Box::new(PhraseQuery::new(words.iter().map(|w| Term::from_field_text(text, w)).collect()))));
    } else {
        for (i, w) in words.iter().enumerate() {
            let occur = if on("any") { Occur::Should } else { Occur::Must };
            parts.push((occur, word(text, w, on("fuzzy"), on("prefix") && i + 1 == words.len())));
        }
    }
    for filter in ask["filter"].as_array().into_iter().flatten() {
        let name = filter[0].as_str().unwrap();
        let field = schema.get_field(name)?;
        let value = &filter[2];
        let q: Box<dyn Query> = match (filter[1].as_str().unwrap(), value) {
            (">=", v) => Box::new(RangeQuery::new(Bound::Included(Term::from_field_i64(field, v.as_i64().unwrap())), Bound::Unbounded)),
            (_, Json::Bool(b)) => Box::new(TermQuery::new(Term::from_field_bool(field, *b), IndexRecordOption::Basic)),
            (_, v) => Box::new(TermQuery::new(Term::from_field_text(field, v.as_str().unwrap()), IndexRecordOption::Basic)),
        };
        parts.push((Occur::Must, Box::new(ConstScoreQuery::new(q, 0.0))));
    }
    if parts.len() == 1 {
        return Ok(parts.pop().unwrap().1);
    }
    Ok(Box::new(BooleanQuery::new(parts)))
}

fn serve(folder: &str) -> tantivy::Result<()> {
    let index = Index::open_in_dir(folder)?;
    let reader = index.reader_builder().reload_policy(ReloadPolicy::Manual).try_into()?;
    let schema = index.schema();
    let (id, source) = (schema.get_field("id")?, schema.get_field("source")?);
    println!("ready");
    for line in std::io::stdin().lock().lines() {
        let ask: Json = serde_json::from_str(&line?).unwrap();
        let began = now();
        let searcher = reader.searcher();
        let query = query(&schema, &ask)?;
        let mut facets = Json::Null;
        let docs: Vec<_> = if let Some(field) = ask["sort"].as_str() {
            let top = TopDocs::with_limit(10).order_by_fast_field::<i64>(field, Order::Desc);
            searcher.search(&query, &top)?.into_iter().map(|(_, d)| d).collect()
        } else if let Some(names) = ask["facets"].as_array() {
            let wanted: serde_json::Map<String, Json> = names.iter().map(|n| {
                (n.as_str().unwrap().to_string(), json!({"terms": {"field": n, "size": 100, "segment_size": 65000}}))
            }).collect();
            let wanted: Aggregations = serde_json::from_value(Json::Object(wanted)).unwrap();
            let context = AggContextParams::new(Default::default(), index.tokenizers().clone());
            let (top, found) = searcher.search(&query, &(TopDocs::with_limit(10).order_by_score(), AggregationCollector::from_aggs(wanted, context)))?;
            facets = serde_json::to_value(found).unwrap();
            top.into_iter().map(|(_, d)| d).collect()
        } else {
            searcher.search(&query, &TopDocs::with_limit(10).order_by_score())?.into_iter().map(|(_, d)| d).collect()
        };
        let mut hits = vec![];
        for at in docs {
            let doc: TantivyDocument = searcher.doc(at)?;
            let field = if ask["docs"].as_bool().unwrap_or(false) { source } else { id };
            hits.push(doc.get_first(field).unwrap().as_str().unwrap().to_string());
        }
        let took = (now() - began) * 1000.0;
        let count = if ask["count"].as_bool().unwrap_or(false) { json!(searcher.search(&query, &Count)?) } else { Json::Null };
        println!("{}", json!({"took": took, "hits": hits, "count": count, "facets": facets}));
        std::io::stdout().flush()?;
    }
    Ok(())
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    match args[1].as_str() {
        "load" => load(&args[2], &args[3..]),
        "version" => Ok(println!("{}", tantivy::version_string().trim_start_matches("tantivy v").split(',').next().unwrap_or_default())),
        _ => serve(&args[2]),
    }.unwrap()
}
