from __future__ import annotations

from PIL import Image

from gpp_stats.render import animate
from gppstats.animation import Frame, prepare


def test_coop_prepare_keeps_all_at_least_min_value():
    frames = [Frame("M1", {"A": 10, "B": 6, "C": 5, "D": 1})]
    folded, order, _ = prepare("coop", frames, "cumulative", top=15, sort="final", min_value=6)
    assert set(order) == {"A", "B", "Other"}
    assert folded[-1].values == {"A": 10, "B": 6, "Other": 6}


def test_prepare_top_still_caps_without_min_value():
    frames = [Frame("M1", {"A": 10, "B": 6, "C": 5})]
    _, order, _ = prepare("spec", frames, "cumulative", top=2, sort="final")
    assert set(order) == {"A", "B", "Other"}


def test_gif_is_written(ingested_db, tmp_path):
    path = animate.make_gif(ingested_db, out=tmp_path / "countries.gif",
                            grain="year", fps=2)
    assert path.exists()
    with Image.open(path) as im:
        assert im.n_frames >= 1
        assert im.size[0] > 0 and im.size[1] > 0
