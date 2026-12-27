//! Prints what charabia makes of texts, one JSON request per line on stdin, one answer per line.
//! With `speed FILE`, how fast it splits the texts of a file, a JSON string to a line.
//! Request: {"text", "stop"?, "separators"?, "nonSeparators"?, "dictionary"?, "locales"?, "map"?}
//! Answer: {"tokens": [[kind, lemma, start, end, script, language, map?]], "words": [[lemma, position]], "place": n}
use std::collections::BTreeSet;
use std::io::{BufRead, Write};

use charabia::normalizer::NormalizerOption;
use charabia::separators::DEFAULT_SEPARATORS;
use charabia::StrDetection;
use charabia::{Language, Normalize, SeparatorKind, Token, TokenKind, TokenizerBuilder};
use serde_json::{json, Value};

fn strings(v: &Value, k: &str) -> Option<BTreeSet<String>> {
    v.get(k)?.as_array().map(|a| a.iter().map(|s| s.as_str().unwrap().to_string()).collect())
}

fn kind(t: &Token) -> &'static str {
    match t.kind {
        TokenKind::Word => "word",
        TokenKind::StopWord => "stop",
        TokenKind::Separator(SeparatorKind::Hard) => "hard",
        TokenKind::Separator(SeparatorKind::Soft) => "soft",
        TokenKind::Unknown => "unknown",
    }
}

/// Words and positions as milli's `process_tokens` and `tokenize_field` give them.
fn words(tokens: &[Token], start: u32) -> (Vec<(String, u32)>, u32) {
    let mut out = Vec::new();
    let (mut offset, mut last) = (start, start);
    let mut prev: Option<TokenKind> = None;
    if start >= 65536 {
        return (out, start + 8);
    }
    for t in tokens.iter().skip_while(|t| t.is_separator()) {
        let mut word = false;
        match t.kind {
            TokenKind::Word | TokenKind::StopWord if !t.lemma().is_empty() => {
                offset += match prev {
                    Some(TokenKind::Separator(SeparatorKind::Hard)) => 8,
                    Some(_) => 1,
                    None => 0,
                };
                prev = Some(t.kind);
                word = t.kind == TokenKind::Word;
            }
            TokenKind::Separator(SeparatorKind::Hard) => prev = Some(t.kind),
            TokenKind::Separator(SeparatorKind::Soft) if prev != Some(TokenKind::Separator(SeparatorKind::Hard)) => prev = Some(t.kind),
            _ => {}
        }
        if !word {
            continue;
        }
        if offset >= 65536 {
            break;
        }
        let w = t.lemma().trim();
        if !w.is_empty() && w.len() <= 250 {
            last = offset;
            out.push((w.to_string(), offset));
        }
    }
    (out, last + 8)
}

/// milli's `normalize_facet`.
fn facet(s: &str) -> String {
    use unicode_normalization::UnicodeNormalization;
    s.trim().chars().flat_map(|c| c.nfkd().collect::<Vec<char>>()).collect::<String>().to_lowercase()
}

/// milli's `normalize_facet_string`, without the cut to its longest length.
fn search(s: &str, locales: Option<&[Language]>) -> String {
    let options = NormalizerOption { lossy: true, ..Default::default() };
    let mut d = StrDetection::new(s, locales);
    let language = match locales {
        Some(&[l]) => Some(l),
        Some(l) if l.len() > 1 => d.language(),
        _ => None,
    };
    let t = Token { lemma: std::borrow::Cow::Borrowed(s), script: d.script(), language, ..Default::default() };
    t.normalize(&options).lemma.into_owned()
}

/// How fast it splits the texts of a file, a JSON string to a line, on one core. The median of five times.
fn speed(file: &str) {
    let lines = std::fs::read_to_string(file).unwrap();
    let texts: Vec<String> = lines.lines().map(|l| serde_json::from_str(l).unwrap()).collect();
    let mut b = TokenizerBuilder::<Vec<u8>>::new();
    let t = b.build();
    let mut count = 0;
    let mut run = || {
        let before = std::time::Instant::now();
        count = texts.iter().map(|x| words(&t.tokenize(x).collect::<Vec<_>>(), 0).0.len()).sum();
        before.elapsed().as_secs_f64()
    };
    // Dictionaries are unpacked the first time.
    run();
    let mut times: Vec<f64> = (0..5).map(|_| run()).collect();
    times.sort_by(f64::total_cmp);
    let bytes: usize = texts.iter().map(|t| t.len()).sum();
    eprintln!("{:.1} MB/s, {:.2} million words per second, {count} words", bytes as f64 / times[2] / 1e6, count as f64 / times[2] / 1e6);
}

fn main() {
    if let [_, mode, file] = &std::env::args().collect::<Vec<_>>()[..] {
        if mode == "speed" {
            return speed(file);
        }
    }
    let input = std::io::stdin().lock();
    let mut out = std::io::BufWriter::new(std::io::stdout().lock());
    for line in input.lines() {
        let line = line.unwrap();
        let v: Value = serde_json::from_str(&line).unwrap();
        let text = v["text"].as_str().unwrap();
        // Settings, as milli stores them and hands them to charabia.
        let stop: Option<BTreeSet<String>> = strings(&v, "stop")
            .map(|s| s.iter().map(|w| w.as_str().normalize(&NormalizerOption::default()).into_owned()).collect());
        let stop = stop.map(|s| fst::Set::from_iter(s).unwrap());
        let defaults = || DEFAULT_SEPARATORS.iter().map(|s| s.to_string());
        let mut separators = strings(&v, "separators").map(|mut s| {
            s.extend(defaults());
            s
        });
        if let Some(non) = strings(&v, "nonSeparators") {
            separators = Some(&separators.unwrap_or_else(|| defaults().collect()) - &non);
        }
        let dictionary = strings(&v, "dictionary");
        let separators: Option<Vec<&str>> = separators.as_ref().map(|s| s.iter().map(|x| x.as_str()).collect());
        let dictionary: Option<Vec<&str>> = dictionary.as_ref().map(|s| s.iter().map(|x| x.as_str()).collect());
        let locales: Option<Vec<Language>> =
            strings(&v, "locales").map(|s| s.iter().map(|c| Language::from_code(c).unwrap()).collect());
        let map = v.get("map").and_then(|m| m.as_bool()).unwrap_or(false);

        let mut b = TokenizerBuilder::new();
        if let Some(s) = &stop {
            b.stop_words(s);
        }
        if let Some(d) = &dictionary {
            b.words_dict(d);
        }
        if let Some(s) = &separators {
            b.separators(s);
        }
        b.create_char_map(map);
        let t = b.build();
        let tokens: Vec<Token> = t.tokenize_with_allow_list(text, locales.as_deref()).collect();
        let start = v.get("place").and_then(|p| p.as_u64()).unwrap_or(0) as u32;
        let (w, place) = words(&tokens, start);
        let list: Vec<Value> = tokens
            .iter()
            .map(|t| {
                let mut a = vec![
                    json!(kind(t)),
                    json!(t.lemma()),
                    json!(t.byte_start),
                    json!(t.byte_end),
                    json!(t.script.name()),
                    json!(t.language.map(|l| l.code())),
                ];
                if map {
                    a.push(json!(t.char_map));
                }
                Value::Array(a)
            })
            .collect();
        serde_json::to_writer(&mut out, &json!({"tokens": list, "words": w, "place": place, "facet": facet(text), "search": search(text, locales.as_deref())})).unwrap();
        out.write_all(b"\n").unwrap();
    }
}
