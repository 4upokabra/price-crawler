"""Runs the spiders on a schedule (APScheduler), one process per crawl.

CRAWL_SCHEDULE="books=0 3 * * *;demoshop=*/30 * * * *;laptops_json=0 * * * *"
"""

import logging
import os
import subprocess
from datetime import UTC, datetime

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

log = logging.getLogger("scheduler")
DEFAULT = "books=0 3 * * *;demoshop=*/30 * * * *;laptops_json=0 * * * *"


def parse_schedule(text: str) -> dict[str, CronTrigger]:
    jobs = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        spider, _, cron = part.partition("=")
        jobs[spider.strip()] = CronTrigger.from_crontab(cron.strip(), timezone="UTC")
    return jobs


def crawl(spider: str) -> None:
    run_id = f"{spider}-{datetime.now(UTC):%Y%m%dT%H%M%S}"
    log.info("starting %s (%s)", spider, run_id)
    result = subprocess.run(
        ["scrapy", "crawl", spider], env={**os.environ, "CRAWL_RUN_ID": run_id}, check=False
    )
    log.info("%s finished with code %s", spider, result.returncode)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    scheduler = BlockingScheduler(timezone="UTC")
    for spider, trigger in parse_schedule(os.getenv("CRAWL_SCHEDULE", DEFAULT)).items():
        # one crawl of a spider at a time; a missed run is run once, not N times
        scheduler.add_job(crawl, trigger, args=[spider], id=spider, max_instances=1, coalesce=True)
        log.info("scheduled %s: %s", spider, trigger)
    scheduler.start()


if __name__ == "__main__":
    main()
