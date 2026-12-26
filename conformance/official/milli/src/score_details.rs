//! The details of a score, read back from the answer. They print as in milli, except that a rank
//! can't be seen from outside, only the score it gives; `prepare.py` changes the snapshots to match.

use serde_json::{Map, Value};

pub enum ScoringStrategy {
    Skip,
    Detailed,
}

#[derive(Debug, Clone, PartialEq)]
pub enum ScoreDetails {
    Words(Words),
    Typo(Typo),
    Proximity(Rank),
    Fid(Rank),
    Position(Rank),
    ExactAttribute(ExactAttribute),
    ExactWords(ExactWords),
    Sort(Sort),
    Vector(Vector),
    GeoSort(GeoSort),
    Skipped,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Rank {
    pub score: f64,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Words {
    pub matching_words: u64,
    pub max_matching_words: u64,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Typo {
    pub typo_count: u64,
    pub max_typo_count: u64,
}

#[derive(Debug, Clone, PartialEq)]
pub enum ExactAttribute {
    ExactMatch,
    MatchesStart,
    NoExactMatch,
}

#[derive(Debug, Clone, PartialEq)]
pub struct ExactWords {
    pub matching_words: u64,
    pub max_matching_words: u64,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Sort {
    pub field_name: String,
    pub ascending: bool,
    pub redacted: bool,
    pub value: Value,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Vector {
    pub similarity: Option<f32>,
}

#[derive(Debug, Clone, PartialEq)]
pub struct GeoSort {
    pub target_point: [f64; 2],
    pub ascending: bool,
    pub value: Option<[f64; 2]>,
}

/// The rules in the order in which they were applied.
pub fn from_json(details: &Map<String, Value>) -> Vec<ScoreDetails> {
    let mut rules: Vec<_> = details.iter().collect();
    rules.sort_by_key(|(_, rule)| rule["order"].as_u64().unwrap());
    let mut all = Vec::new();
    for (name, rule) in rules {
        let count = |field: &str| rule[field].as_u64().unwrap_or_else(|| panic!("{field} in {rule}"));
        let rank = |field: &str| Rank {
            // Without the last digits, which the JSON parser gets wrong.
            score: rule[field].as_f64().map(|score| (score * 1e12).round() / 1e12).unwrap(),
        };
        match name.as_str() {
            "words" => all.push(ScoreDetails::Words(Words {
                matching_words: count("matchingWords"),
                max_matching_words: count("maxMatchingWords"),
            })),
            "typo" => all.push(ScoreDetails::Typo(Typo {
                typo_count: count("typoCount"),
                max_typo_count: count("maxTypoCount"),
            })),
            "proximity" => all.push(ScoreDetails::Proximity(rank("score"))),
            "attribute" => {
                all.push(ScoreDetails::Fid(rank("attributeRankingOrderScore")));
                all.push(ScoreDetails::Position(rank("queryWordDistanceScore")));
            }
            "attributeRank" => all.push(ScoreDetails::Fid(rank("score"))),
            "wordPosition" => all.push(ScoreDetails::Position(rank("score"))),
            "exactness" => match rule["matchType"].as_str().unwrap() {
                "exactMatch" => all.push(ScoreDetails::ExactAttribute(ExactAttribute::ExactMatch)),
                "matchesStart" => {
                    all.push(ScoreDetails::ExactAttribute(ExactAttribute::MatchesStart))
                }
                _ => {
                    all.push(ScoreDetails::ExactAttribute(ExactAttribute::NoExactMatch));
                    all.push(ScoreDetails::ExactWords(ExactWords {
                        matching_words: count("matchingWords"),
                        max_matching_words: count("maxMatchingWords"),
                    }));
                }
            },
            "vectorSort" => all.push(ScoreDetails::Vector(Vector {
                similarity: rule["similarity"].as_f64().map(|similarity| similarity as f32),
            })),
            "skipped" => all.push(ScoreDetails::Skipped),
            sort => {
                let (by, direction) = sort.rsplit_once(':').unwrap();
                let ascending = direction == "asc";
                if let Some(point) = by.strip_prefix("_geoPoint(") {
                    let (lat, lng) = point.trim_end_matches(')').split_once(',').unwrap();
                    let value = &rule["value"];
                    all.push(ScoreDetails::GeoSort(GeoSort {
                        target_point: [lat, lng].map(|number| number.trim().parse().unwrap()),
                        ascending,
                        value: value["lat"].as_f64().zip(value["lng"].as_f64()).map(<[f64; 2]>::from),
                    }));
                } else {
                    all.push(ScoreDetails::Sort(Sort {
                        field_name: by.to_owned(),
                        ascending,
                        redacted: false,
                        value: rule["value"].clone(),
                    }));
                }
            }
        }
    }
    all
}
