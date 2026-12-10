from __future__ import annotations

import re
import time
import tomllib
import warnings
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

warnings.filterwarnings("ignore", module="openpyxl")


@dataclass
class Meeting:
    file: str
    label: str
    date: str | None = None
    number: int | None = None
    df: pd.DataFrame | None = None


def _number(name: str) -> int | None:
    match = re.search(r"#(\d+)", name)
    return int(match.group(1)) if match else None


def _label_from_file(name: str) -> str:
    return Path(name).stem.removeprefix("TDoc_List_Meeting_")


def read_registry(data_dir: Path, registry: Path | None) -> list[Meeting]:
    registry = registry or data_dir / "meetings.toml"
    if registry.exists():
        entries = tomllib.loads(registry.read_text())["meetings"]
        return [
            Meeting(
                file=entry["file"],
                label=entry.get("label", _label_from_file(entry["file"])),
                date=entry.get("date"),
                number=_number(entry["file"]),
            )
            for entry in entries
        ]

    files = sorted(data_dir.glob("TDoc_List_Meeting_SA3#*.xlsx"), key=lambda p: (_number(p.name) or 0, p.name))
    if not files:
        raise FileNotFoundError(f"No TDoc_List_Meeting_SA3#*.xlsx files in {data_dir}")
    return [Meeting(file=p.name, label=_label_from_file(p.name), number=_number(p.name)) for p in files]


def load_meetings(meetings: list[Meeting], data_dir: Path, quiet: bool = False) -> list[Meeting]:
    started = time.perf_counter()
    for index, meeting in enumerate(meetings, 1):
        path = data_dir / meeting.file
        if not path.exists():
            raise FileNotFoundError(f"Meeting file not found: {path}")
        if not quiet:
            print(f"Reading {index}/{len(meetings)}: {meeting.label} ...", end=" ", flush=True)
        file_started = time.perf_counter()
        meeting.df = pd.read_excel(path, header=0, dtype={"Spec": str})
        if not quiet:
            print(f"{len(meeting.df)} rows ({time.perf_counter() - file_started:.1f}s)")
    if not quiet:
        print(f"Loaded {len(meetings)} meetings in {time.perf_counter() - started:.1f}s")
    return meetings
