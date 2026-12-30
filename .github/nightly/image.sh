#!/bin/bash
# Uses an image as people use Meilisearch's, with nothing changed but the name: with every command of its documentation's
# page about Docker, and with what the compose files of others have it start and ask.
#   image.sh IMAGE
set -euo pipefail
image=$1
cd "$(mktemp -d)"
ask() { curl -fsS --retry 30 --retry-delay 1 --retry-all-errors "$@"; echo; }

# On a terminal, and with a folder of ours that isn't there at first, as on that page.
start() {
  echo "== $1 IMAGE $2"
  script -qec "docker run -it --rm -p 7700:7700 $1 -v $(pwd)/meili_data:/meili_data $image $2" said > /dev/null &
  running=$!
  ask localhost:7700/health
}
# It has to end well.
end() { docker stop "$(docker ps -q --filter "ancestor=$image")" && wait "$running"; }
# Sends what makes a task, and waits until it's done.
does() {
  local task; task=$(ask "$@" | tee /dev/stderr | grep -o '"taskUid":[0-9]*' | grep -o '[0-9]*$')
  for _ in {1..60}; do
    ask "localhost:7700/tasks/$task" | tee task
    ! grep -q '"status":"succeeded"' task || return 0
    ! grep -q '"status":"failed"' task || return 1
    sleep 1
  done
  return 1
}
finds() { ask 'localhost:7700/indexes/books/search?q=elephnat' "$@" | grep '"an elephant"'; }
needs_key() {
  finds -H 'Authorization: Bearer MASTER_KEY'
  [ "$(curl -s -o /dev/null -w '%{http_code}' localhost:7700/indexes)" = 401 ]
}

start '' ''
does localhost:7700/indexes/books/documents -H 'Content-Type: application/json' -d '[{"id":1,"title":"an elephant"}]'
does -X POST localhost:7700/dumps
end
start "-e MEILI_MASTER_KEY='MASTER_KEY'" ''; needs_key; end
start '' 'meilisearch --master-key="MASTER_KEY"'; needs_key; end
start '' ''; finds; end
sudo rm -r meili_data/data.ms
start '' "meilisearch --import-dump /meili_data/dumps/$(ls meili_data/dumps)"; finds; end
start '' 'meilisearch --schedule-snapshot --snapshot-dir /meili_data/snapshots'
# The first by itself would come after a day.
does -X POST localhost:7700/snapshots
end
sudo rm -r meili_data/data.ms
start '' 'meilisearch --import-snapshot /meili_data/snapshots/data.ms.snapshot'; finds; end

# What waits for a server whose check fails never starts. The checks are those of Laravel Scout and of Meilisearch's
# demo of an online service, and the command is that of Strapi's plugin.
cat > compose.yml <<EOF
services:
  scout:
    image: $image
    healthcheck:
      test: ["CMD", "wget", "--no-verbose", "--spider",  "http://localhost:7700/health"]
      retries: 3
      timeout: 5s
  demo:
    image: $image
    environment:
      MEILI_MASTER_KEY: ''
    volumes: ["demo:/meili_data"]
    healthcheck:
      test: set -o pipefail;curl -fsS http://localhost:7700/health | grep -q '{"status":"available"}'
      retries: 3
      timeout: 5s
  strapi:
    image: $image
    command: meilisearch
  after:
    image: $image
    command: ["sh", "-c", "for s in scout demo strapi; do curl -fsS http://\$\$s:7700/health || exit; done"]
    depends_on:
      scout: {condition: service_healthy}
      demo: {condition: service_healthy}
      strapi: {condition: service_started}
volumes: {demo: {}}
EOF
echo "== compose"
docker compose run --rm after || { docker inspect -f "{{json .State.Health}}" $(docker compose ps -aq scout demo); exit 1; }
docker compose exec strapi sh -c 'ls -l /bin/meilisearch /meilisearch && ps'
docker compose down -v
echo "All of it works with $image"
