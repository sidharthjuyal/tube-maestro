import json
from concurrent.futures import ThreadPoolExecutor

import httplib2
import pytest
from google.oauth2.credentials import Credentials

from yt_hands import quota
from yt_hands.config import Limits
from yt_hands.errors import QuotaError
from yt_hands.google_api import build_service, execute
from yt_hands.quota import QuotaLedger


def test_hard_stop_and_persistence():
    ledger = QuotaLedger(Limits(general_units=2))
    ledger.charge("general_units", 2)
    with pytest.raises(QuotaError, match="Daily budget reached"):
        QuotaLedger(Limits(general_units=2)).charge("general_units", 1)
    assert ledger.status()["general_units"] == {"used": 2, "limit": 2}
    ledger.charge("search_calls", 1)  # buckets are independent


def test_resets_on_a_new_pacific_day(monkeypatch):
    ledger = QuotaLedger(Limits(general_units=1))
    monkeypatch.setattr(quota, "today", lambda: "2026-12-01")
    ledger.charge("general_units", 1)
    monkeypatch.setattr(quota, "today", lambda: "2026-12-02")
    ledger.charge("general_units", 1)


@pytest.mark.parametrize(
    "content",
    ["", "{", "[]", '{"date": "x"}'.replace("x", quota.today()), "negative"],
)
def test_damaged_ledger_fails_closed(home, content):
    ledger = QuotaLedger(Limits())
    ledger.path.parent.mkdir(parents=True)
    if content == "negative":
        used = {"general_units": -5, "search_calls": 0, "upload_calls": 0}
        content = json.dumps({"date": quota.today(), "used": used})
    ledger.path.write_text(content, encoding="utf-8")
    with pytest.raises(QuotaError, match="Cannot read"):
        ledger.charge("general_units", 1)


def test_concurrent_charges_are_not_lost():
    ledger = QuotaLedger(Limits(general_units=1000))
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _: ledger.charge("general_units", 1), range(80)))
    assert ledger.status()["general_units"]["used"] == 80


def test_over_budget_request_is_never_sent(monkeypatch):
    sent = []

    def fake(self, uri, *args, **kwargs):
        sent.append(uri)
        return httplib2.Response({"status": "200"}), b"{}"

    monkeypatch.setattr(httplib2.Http, "request", fake)
    youtube = build_service(
        "youtube", "v3", Credentials(token="t"), QuotaLedger(Limits(search_calls=1))
    )
    execute(youtube.search().list(part="snippet", q="a"))
    with pytest.raises(QuotaError):
        execute(youtube.search().list(part="snippet", q="b"))
    assert len(sent) == 1
