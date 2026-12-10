from __future__ import annotations

from PIL import Image

from gpp_stats.render import timeline


def test_timeline_is_written(ingested_db, tmp_path):
    path = timeline.make_timeline(ingested_db, out=tmp_path / "timeline.png",
                                  grain="year", top=6, smooth=1)
    assert path.exists()
    with Image.open(path) as im:
        assert im.width > 500 and im.height > 300


def test_timeline_can_filter_small_periods(ingested_db, tmp_path):
    path = timeline.make_timeline(ingested_db, out=tmp_path / "t.png",
                                  grain="year", min_attendees=100)
    assert path.exists()
