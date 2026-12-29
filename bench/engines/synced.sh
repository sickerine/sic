#!/usr/bin/env bash
# What a server writes safely to the disk before it answers an upload. Needs Linux, strace and curl.
#
#     synced.sh PROGRAM FILE [UPLOADS]
#
# PROGRAM is Meilisearch or sic, FILE has a JSON object with an `id` in each line. Sends UPLOADS (10) uploads of 100 lines, one after another, and
# prints the system calls that concern an upload: its file being opened and renamed, everything that makes a file safe, and the answer.
set -eu
program=$(realpath "$1"); file=$(realpath "$2"); uploads=${3:-10}; port=${PORT:-17700}
folder=$(mktemp -d); trap 'rm -rf "$folder"' EXIT; cd "$folder"
head -n $((uploads * 100)) "$file" | split -l 100 -a 3 -d - upload.
calls=openat,rename,renameat,renameat2,link,linkat,fsync,fdatasync,msync,sync,syncfs,sync_file_range,io_uring_enter,write,writev,sendto,sendmsg
strace -f -y -ttt -s 24 -e trace=$calls -o calls "$program" --db-path data --http-addr 127.0.0.1:$port --no-analytics > log 2>&1 & traced=$!
until curl -s 127.0.0.1:$port/health > health; do kill -0 $traced || { cat log; exit 1; }; sleep 0.1; done
for part in upload.*; do
  curl -s -X POST -H 'Content-Type: application/x-ndjson' --data-binary @$part "127.0.0.1:$port/indexes/docs/documents?primaryKey=id" > answer
  grep -q '"enqueued"' answer || { cat answer; exit 1; }
done
sleep 3; pkill -TERM -P $traced; wait $traced || true
grep -E 'sync|(update_files|uploads?/).*O_CREAT|rename|link|HTTP/1.1 202' calls | grep -v ENOENT | sed "s#AT_FDCWD<$folder>, ##g; s#$folder/##g"
