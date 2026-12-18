#!/usr/bin/env bash
# Crawls with numbers, as CI runs them. Results in results/ and the crawl_runs table.
#   1. books.toscrape.com, direct                       speed, success rate
#   2. the same again                                   conditional GET: 304 instead of downloads
#   3. through the proxy pool with a dead proxy, retries on / off
#   4. demo shop: day 0, prices change, day 1          price history, only changed pages fetched
#   5. JS catalogue: Playwright vs embedded JSON        when a browser is worth it
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p results
dc="docker compose"
crawl() {  # run_id spider [extra env...]
  local run=$1 spider=$2; shift 2
  $dc run --rm -e CRAWL_RUN_ID="$run" "$@" crawler scrapy crawl "$spider" -s LOG_LEVEL=INFO > "results/$run.log" 2>&1 \
    || { tail -50 "results/$run.log"; return 1; }
}
psql() { $dc exec -T postgres psql -U crawler -d crawler -At -c "$1"; }
validators_reset() { $dc exec -T redis redis-cli --scan --pattern 'validators:*' | xargs -r $dc exec -T redis redis-cli del > /dev/null; }

$dc up -d --build --wait postgres redis demo-shop proxy-a proxy-b api
$dc build crawler

echo "== 1. books, direct"
crawl books-direct books
echo "== 2. books again: unchanged pages answer 304"
crawl books-incremental books

echo "== 3. books through proxies: two working, one dead (connection refused)"
POOL="http://proxy-a:3128,http://proxy-b:3128,http://proxy-a:3999"
validators_reset
crawl books-proxies-retry books -e PROXY_LIST="$POOL"
validators_reset
crawl books-proxies-noretry books -e PROXY_LIST="$POOL" -e RETRY_ENABLED=false

echo "== 4. demo shop: two days of prices"
crawl demoshop-day0 demoshop
curl -s -X POST localhost:8001/admin/next-day | tee results/demoshop-next-day.json; echo
crawl demoshop-day1 demoshop

echo "== 5. JS catalogue"
crawl laptops-browser laptops_browser
crawl laptops-json laptops_json

echo "== API"
curl -s "localhost:8000/products?source=books&limit=2" > results/api-products.json
changed=$(psql "SELECT product_id FROM prices GROUP BY product_id HAVING count(*) > 1 LIMIT 1")
curl -s "localhost:8000/products/$changed/prices" > results/api-price-history.json
curl -s "localhost:8000/stats/crawls?limit=20" > results/api-crawls.json
psql "SELECT source, count(*) FROM products GROUP BY source ORDER BY source" | tee results/products-by-source.txt

echo "== report"
psql "COPY (SELECT run_id, spider, requests, responses_ok, not_modified, retries, failed, items, price_changes,
             pages_per_min, round(success_rate * 100, 1) AS success_pct,
             round(extract(epoch from finished_at - started_at)::numeric, 1) AS seconds,
             coalesce((stats->>'proxy/benched')::int, 0) AS proxies_benched
      FROM crawl_runs ORDER BY id) TO STDOUT WITH CSV HEADER" | tee results/crawl_runs.csv
cat results/api-price-history.json; echo
