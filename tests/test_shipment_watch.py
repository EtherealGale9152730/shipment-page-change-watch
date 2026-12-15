from src.shipment_watch import decide_alert


def test_only_changed_page_creates_alert_decision() -> None:
    first = decide_alert(None, "Arrived at hub")
    same = decide_alert(first.digest, " Arrived at hub ")
    changed = decide_alert(same.digest, "Exception: address check")

    assert first.state == "first_snapshot"
    assert same.state == "unchanged"
    assert changed.state == "changed"
    assert changed.digest != same.digest
