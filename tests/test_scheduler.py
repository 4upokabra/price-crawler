from scheduler.run import DEFAULT, parse_schedule


def test_schedule_parsing() -> None:
    jobs = parse_schedule(DEFAULT)
    assert set(jobs) == {"books", "demoshop", "laptops_json"}
    assert parse_schedule("books=*/5 * * * *; ;").keys() == {"books"}
