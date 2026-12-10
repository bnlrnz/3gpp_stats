import unittest

import pandas as pd

from gppstats.config import BSI_SOURCE_REGEX
from gppstats.metrics import compute_meeting, sum_dicts


class MetricsTest(unittest.TestCase):
    def setUp(self):
        self.df = pd.DataFrame(
            [
                {"Source": "BSI (DE)", "Spec": "33.501", "Type": "CR", "TDoc Status": "approved", "Related WIs": "SCAS_5G", "Agenda item description": "A", "Contact": "Ben Lorenz", "Title": "x"},
                {"Source": "BSI (DE)", "Spec": "33.501", "Type": "CR", "TDoc Status": "revised", "Related WIs": "SCAS_5G", "Agenda item description": "A", "Contact": "Ben Lorenz", "Title": "x"},
                {"Source": "Huawei", "Spec": "33.501", "Type": "CR", "TDoc Status": "agreed", "Related WIs": "SCAS_5G", "Agenda item description": "A", "Contact": "Other", "Title": "x"},
            ]
        )

    def test_revision_filter(self):
        clean = compute_meeting(self.df, False, BSI_SOURCE_REGEX)
        dirty = compute_meeting(self.df, True, BSI_SOURCE_REGEX)
        self.assertEqual(clean.bsi_total, 2)
        self.assertEqual(clean.bsi_clean, 1)
        self.assertEqual(clean.bsi_count, 1)
        self.assertEqual(dirty.bsi_count, 2)
        self.assertEqual(clean.bsi_positive, 1)

    def test_scas_counts_all_sources(self):
        metrics = compute_meeting(self.df, False, BSI_SOURCE_REGEX)
        self.assertEqual(metrics.scas["BSI (DE)"], 1)
        self.assertEqual(metrics.scas["Huawei"], 1)

    def test_agenda_counts_all_sources(self):
        clean = compute_meeting(self.df, False, BSI_SOURCE_REGEX)
        dirty = compute_meeting(self.df, True, BSI_SOURCE_REGEX)
        self.assertEqual(clean.agenda, {"A": 2})
        self.assertEqual(dirty.agenda, {"A": 3})

    def test_removed_roaming_and_status_metrics_absent(self):
        metrics = compute_meeting(self.df, False, BSI_SOURCE_REGEX)
        self.assertFalse(hasattr(metrics, "roaming"))
        self.assertFalse(hasattr(metrics, "status_bsi"))
        self.assertFalse(hasattr(metrics, "status_huawei"))
        self.assertFalse(hasattr(metrics, "type"))

    def test_coop_parsing_artifacts_absent(self):
        # Every BSI spelling is the selected source itself (no "(DE)"
        # partner); the ", Inc" legal fragment belongs to Rakuten Mobile.
        df = pd.DataFrame(
            [
                {"Source": "Rakuten Mobile, Inc, BSI(DE)", "Spec": "33.501", "Type": "CR", "TDoc Status": "approved", "Related WIs": "-", "Agenda item description": "A", "Contact": "x", "Title": "x"},
                {"Source": "Vaan Megam, BSI (DE)", "Spec": "33.501", "Type": "CR", "TDoc Status": "approved", "Related WIs": "-", "Agenda item description": "A", "Contact": "x", "Title": "x"},
                {"Source": "BSI, Vaan Megam", "Spec": "33.501", "Type": "CR", "TDoc Status": "approved", "Related WIs": "-", "Agenda item description": "A", "Contact": "x", "Title": "x"},
                {"Source": "Federal Office for Information Security (BSI), Vaan Megam", "Spec": "33.501", "Type": "CR", "TDoc Status": "approved", "Related WIs": "-", "Agenda item description": "A", "Contact": "x", "Title": "x"},
            ]
        )
        metrics = compute_meeting(df, False, BSI_SOURCE_REGEX)
        self.assertEqual(metrics.coop, {"Rakuten Mobile": 1, "Vaan Megam": 3})

    def test_coop_consolidates_duplicate_companies(self):
        rows = [
            {"Source": src, "Spec": "33.501", "Type": "CR", "TDoc Status": "approved", "Related WIs": "-", "Agenda item description": "A", "Contact": "x", "Title": "x"}
            for src in (
                ["BSI (DE), Vivo"] * 2 + ["BSI (DE), vivo"]
                + ["BSI (DE), Qualcomm"] * 2 + ["BSI (DE), Qualcomm Incorporated"]
                + ["BSI (DE), Telus"] * 2 + ["BSI (DE), TELUS"]
            )
        ]
        metrics = compute_meeting(pd.DataFrame(rows), False, BSI_SOURCE_REGEX)
        self.assertEqual(metrics.coop, {"Vivo": 3, "Qualcomm": 3, "Telus": 3})

    def test_sum_dicts(self):
        self.assertEqual(sum_dicts([{"a": 1}, {"a": 2, "b": 3}]), {"a": 3, "b": 3})


if __name__ == "__main__":
    unittest.main()
