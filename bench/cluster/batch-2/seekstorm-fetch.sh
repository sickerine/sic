#!/bin/bash
# seekstorm-fetch.sh: SeekStorm's source with what it's built from, and sic's, for its splitter of words. After `fetch.sh 31`, once.
# Needs the internet, git and the home folder that the job will have, for sic's compiler. Builds nothing. Decides nothing by itself.
set -euo pipefail; mkdir -p "$SHARE/batch-2/seekstorm"; cd "$SHARE/batch-2/seekstorm"
export RUSTUP_HOME=$PWD/rustup CARGO_HOME=$PWD/cargo BLOOD_TOOLCHAIN_AUTO=1; export PATH=$CARGO_HOME/bin:$PATH
[ -x cargo/bin/cargo ] || curl -fsSL https://sh.rustup.rs | sh -s -- -y -q --profile minimal --no-modify-path
[ -d storm ] || git clone -q https://github.com/SeekStorm/SeekStorm storm; git -C storm checkout -q --detach 890be13ac
# Its author strongly recommends this allocator, but each program has to choose it. Two lines, nothing else is changed.
grep -q '^mimalloc' storm/seekstorm_server/Cargo.toml || sed -i '0,/^\[dependencies\]/s//[dependencies]\nmimalloc = "3.7.3"/' storm/seekstorm_server/Cargo.toml
grep -q global_allocator storm/seekstorm_server/src/main.rs || sed -i 's/^use crate::server::initialize;$/&\n\n#[global_allocator]\nstatic GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;/' storm/seekstorm_server/src/main.rs
git -C storm diff --stat; (cd storm && cargo fetch -q)
[ -d sic ] || git clone -q https://github.com/sickerine/sic sic; git -C sic checkout -q --detach v0.1.0-nightly.${NIGHTLY:-31}; (cd sic && blood pkg fetch)
echo "RIGHT: everything is there to build both"
