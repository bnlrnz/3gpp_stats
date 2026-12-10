from __future__ import annotations

import json

from gpp_stats.fetch import meetings as fetch_meetings


class FakeClient:
    def __init__(self, count: int):
        self.meetings = [
            {"Id": i, "StartDate": f"20{10 + i // 100:02d}-01-01 00:00:00",
             "ShortTitle": f"3GPPRAN{i}"}
            for i in range(count)
        ]
        self.calls = []

    def post(self, url, body):
        req = body["getMeetingsInput"]
        self.calls.append((req["StartRow"], req["StartDate"]))
        start = req["StartRow"]
        return self.meetings[start:start + req["ResultsPerPage"]]


def test_paginates_and_merges(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "meetings.json").write_text(
        json.dumps([{"Id": -1, "StartDate": "2001-01-01 00:00:00"}]),
        encoding="utf-8")

    client = FakeClient(2500)
    path = fetch_meetings.fetch(client, raw, start="2010-01-01")
    data = json.loads(path.read_text(encoding="utf-8"))

    assert len(data) == 2501
    assert data[-1]["Id"] == -1  # older existing meeting kept
    assert [c[0] for c in client.calls] == [0, 1000, 2000]
    assert all(c[1] == "2010-01-01 00:00:00" for c in client.calls)
