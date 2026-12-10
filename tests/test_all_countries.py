import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import stats


class AllIncludesCountriesTest(unittest.TestCase):
    def test_all_parser_has_skip_countries_flag(self):
        args = stats.build_parser().parse_args(["all"])
        self.assertFalse(args.skip_countries)
        args = stats.build_parser().parse_args(["all", "--skip-countries"])
        self.assertTrue(args.skip_countries)

    def test_render_countries_runs_every_country_image(self):
        with TemporaryDirectory() as directory:
            out = Path(directory)
            db = out / "3gpp.sqlite"
            db.touch()
            calls = []

            def fake_main(argv):
                calls.append(argv)
                return 0

            fake_contrib = mock.MagicMock()
            with mock.patch("gpp_stats.config.DEFAULT_DB", db), \
                    mock.patch("gpp_stats.cli.main", fake_main), \
                    mock.patch("gpp_stats.analytics.contributions.load_contributions", return_value=fake_contrib), \
                    mock.patch("gpp_stats.analytics.contributions.match_attendance_meetings", return_value={}), \
                    mock.patch("gpp_stats.db.connect"), \
                    mock.patch("gpp_stats.render.contributions.render_all") as render_all:
                stats._render_countries(out, quiet=True)

            flat = [arg for call in calls for arg in call]
            for expected in ("country_shares.png", "role_shares.png",
                             "country_attendance_timeline_f2f.png",
                             "country_attendance_timeline_f2f_remote.png",
                             "country_shares_timeline_f2f.gif",
                             "country_shares_timeline_f2f_remote.gif"):
                self.assertIn(str(out / expected), flat)
            commands = [" ".join(call[:2]) for call in calls]
            self.assertEqual(commands, [
                "report pies",
                "report timeline",
                "report timeline",
                "report animate",
                "report animate",
                "graph report",
            ])
            self.assertIn(str(out), calls[-1])
            render_all.assert_called_once()


if __name__ == "__main__":
    unittest.main()
