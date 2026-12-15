import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import stats
from gpp_stats.cli import parser as country_parser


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


class CountriesCommandTest(unittest.TestCase):
    def test_countries_parser_defaults_and_period(self):
        args = stats.build_parser().parse_args(["countries"])
        self.assertEqual(
            (args.start, args.end, args.presence, args.grain, args.basis, args.version, args.weighted),
            ("2016-01-01", date.today().isoformat(),
             "confirmed_f2f", "quarter", "owner", 1, False),
        )
        # gpp_stats report/run recipes pre-fill the same default period.
        for argv in (["report", "pies"], ["report", "timeline"], ["run"]):
            cargs = country_parser().parse_args(argv)
            self.assertEqual((cargs.start, cargs.end),
                             ("2016-01-01", date.today().isoformat()))
        args = stats.build_parser().parse_args(
            ["countries", "--start", "2024-01-01", "--end", "2025-12-31", "--grain", "month"])
        self.assertEqual((args.start, args.end, args.grain), ("2024-01-01", "2025-12-31", "month"))

    def test_all_parser_has_countries_range_flags(self):
        args = stats.build_parser().parse_args(["all"])
        self.assertEqual((args.countries_start, args.countries_end),
                         ("2016-01-01", date.today().isoformat()))
        args = stats.build_parser().parse_args(
            ["all", "--countries-start", "2024-01-01", "--countries-end", "2025-12-31"])
        self.assertEqual((args.countries_start, args.countries_end), ("2024-01-01", "2025-12-31"))

    def test_render_countries_forwards_period_and_grain(self):
        with TemporaryDirectory() as directory:
            out = Path(directory)
            db = out / "3gpp.sqlite"
            db.touch()
            calls = []

            def fake_main(argv):
                calls.append(argv)
                return 0

            fake_contrib = mock.MagicMock()
            fake_contrib.meetings = []
            fake_contrib.parts = []
            with mock.patch("gpp_stats.config.DEFAULT_DB", db), \
                    mock.patch("gpp_stats.cli.main", fake_main), \
                    mock.patch("gpp_stats.analytics.contributions.load_contributions", return_value=fake_contrib), \
                    mock.patch("gpp_stats.analytics.contributions.match_attendance_meetings", return_value={}), \
                    mock.patch("gpp_stats.db.connect"), \
                    mock.patch("gpp_stats.render.contributions.render_all"):
                stats._render_countries(
                    out, quiet=True, period=("2024-01-01", "2025-12-31"),
                    presence="confirmed", grain="month")
            flat = [arg for call in calls for arg in call]
            self.assertIn("--start", flat)
            self.assertIn("2024-01-01", flat)
            self.assertIn("--end", flat)
            self.assertIn("2025-12-31", flat)
            self.assertIn("month", flat)
            self.assertIn("confirmed", flat)
