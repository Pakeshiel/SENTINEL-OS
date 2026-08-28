from sentinel.domain.identity import new_id, utc_now


def test_new_id_has_prefix():
    identifier = new_id("test")

    assert identifier.startswith("test_")
    assert len(identifier) > len("test_")


def test_ids_are_unique():
    first = new_id("test")
    second = new_id("test")

    assert first != second


def test_utc_now_is_timezone_aware():
    timestamp = utc_now()

    assert timestamp.tzinfo is not None
    assert timestamp.utcoffset() is not None
