import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from gppstats.charts import ANIMATION_CHART_KEYS, CHART_KEYS, STATIC_CHART_KEYS
from gppstats.descriptions import DESCRIPTIONS, sidecar_path, write_text_table


class DescriptionsTest(unittest.TestCase):
    def test_static_and_animation_key_lists(self):
        self.assertEqual(
            STATIC_CHART_KEYS,
            ["meetings", "meetings-positive", "spec", "wi", "scas", "delegate", "coop"],
        )
        self.assertEqual(
            ANIMATION_CHART_KEYS,
            ["meetings", "meetings-positive", "spec", "wi", "scas", "delegate", "coop"],
        )
        self.assertEqual(CHART_KEYS, ANIMATION_CHART_KEYS)
        for removed in ("roaming", "status", "agenda", "type"):
            self.assertNotIn(removed, STATIC_CHART_KEYS)
            self.assertNotIn(removed, ANIMATION_CHART_KEYS)
            self.assertNotIn(removed, DESCRIPTIONS)
            self.assertNotIn(f"{removed}_timeline", DESCRIPTIONS)
    def test_every_chart_and_animation_class_is_described(self):
        for key in STATIC_CHART_KEYS:
            self.assertIn(key, DESCRIPTIONS)
            self.assertTrue(DESCRIPTIONS[key].strip())
        for key in ANIMATION_CHART_KEYS:
            self.assertIn(f"{key}_timeline", DESCRIPTIONS)
            self.assertTrue(DESCRIPTIONS[f"{key}_timeline"].strip())
        self.assertIn("single-wi", DESCRIPTIONS)
        self.assertIn("single-agenda", DESCRIPTIONS)
        self.assertIn("timeline", DESCRIPTIONS)

    def test_sidecar_shares_the_image_stem(self):
        self.assertEqual(sidecar_path(Path("out/spec_timeline.gif")), Path("out/spec_timeline.txt"))
        self.assertEqual(
            sidecar_path(Path("out/unclean_contributions_per_WI_SA3#131.png")),
            Path("out/unclean_contributions_per_WI_SA3#131.txt"),
        )

    def test_sidecar_header_is_machine_readable(self):
        with TemporaryDirectory() as directory:
            txt = Path(directory) / "spec_timeline.txt"
            write_text_table(
                txt,
                pd.DataFrame({"Spec": ["33.501"], "BSI-Contributions": [3]}),
                chart_class="spec",
                kind="static_chart",
                settings={"variant": "clean", "dpi": 300},
                image_path=Path(directory) / "spec_timeline.png",
            )
            lines = txt.read_text().splitlines()
            self.assertTrue(lines[0].startswith("# chart_class: spec"))
            self.assertIn("# kind: static_chart", lines)
            self.assertTrue(any(line.startswith("# description: ") and len(line) > 20 for line in lines))
            self.assertIn("# variant: clean", lines)
            separator = lines.index("# ---")
            table = pd.read_csv(txt, comment="#")
            self.assertEqual(list(table.columns), ["Spec", "BSI-Contributions"])
            self.assertEqual(table.iloc[0]["BSI-Contributions"], 3)
            self.assertGreater(separator, 0)


if __name__ == "__main__":
    unittest.main()
