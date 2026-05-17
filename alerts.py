#!/usr/bin/env python3
import argparse
import json
import sqlite3
import datetime
import re
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich import box
from rich.text import Text


def load_config(path: str = "config.json") -> dict:
    defaults = {"db_file": "monitor.db"}
    try:
        with open(path) as f:
            return {**defaults, **json.load(f)}
    except (FileNotFoundError, json.JSONDecodeError):
        return defaults


def parse_duration(s: str) -> datetime.timedelta:
    """Parse strings like '24h', '7d', '30m', '2h30m'."""
    pattern = re.compile(r"(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$")
    m = pattern.match(s.strip())
    if not m or not any(m.groups()):
        raise ValueError(f"Cannot parse duration: {s!r}. Use e.g. 24h, 7d, 30m.")
    days    = int(m.group(1) or 0)
    hours   = int(m.group(2) or 0)
    minutes = int(m.group(3) or 0)
    seconds = int(m.group(4) or 0)
    return datetime.timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)


KIND_STYLE = {
    "cpu":  ("cyan",        "CPU"),
    "ram":  ("magenta",     "RAM"),
    "disk": ("bright_yellow", "Disk /"),
}


def show_alerts(db_file: str, since: datetime.datetime, console: Console) -> None:
    if not Path(db_file).exists():
        console.print(f"[red]Database not found:[/red] {db_file}")
        return

    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row

    rows = conn.execute(
        "SELECT ts, kind, value, threshold FROM alerts WHERE ts >= ? ORDER BY ts DESC",
        (since.isoformat(timespec="seconds"),),
    ).fetchall()

    conn.close()

    if not rows:
        console.print(
            f"[green]No alerts[/green] since [bold]{since.strftime('%Y-%m-%d %H:%M:%S')}[/bold]."
        )
        return

    table = Table(
        title=f"[bold red]PulseWatch Alerts[/bold red]  since {since.strftime('%Y-%m-%d %H:%M:%S')}",
        box=box.ROUNDED,
        show_header=True,
        header_style="bold magenta",
        expand=False,
    )
    table.add_column("Timestamp",       style="dim",          min_width=20)
    table.add_column("Type",            justify="center",     min_width=8)
    table.add_column("Value",           justify="right",      min_width=8)
    table.add_column("Threshold",       justify="right",      min_width=10)
    table.add_column("Excess",          justify="right",      min_width=8)

    for row in rows:
        style, label = KIND_STYLE.get(row["kind"], ("white", row["kind"].upper()))
        excess = row["value"] - row["threshold"]
        table.add_row(
            row["ts"],
            Text(label, style=f"bold {style}"),
            Text(f"{row['value']:.1f}%", style="bold red"),
            Text(f"{row['threshold']:.0f}%", style="dim"),
            Text(f"+{excess:.1f}%", style="bold red"),
        )

    console.print(table)
    console.print(f"[dim]Total: {len(rows)} alert(s)[/dim]")


def show_summary(db_file: str, since: datetime.datetime, console: Console) -> None:
    if not Path(db_file).exists():
        return

    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row

    rows = conn.execute(
        """SELECT kind, COUNT(*) as cnt, MAX(value) as peak, AVG(value) as avg_val
           FROM alerts WHERE ts >= ?
           GROUP BY kind ORDER BY cnt DESC""",
        (since.isoformat(timespec="seconds"),),
    ).fetchall()

    metrics_count = conn.execute(
        "SELECT COUNT(*) FROM metrics WHERE ts >= ?",
        (since.isoformat(timespec="seconds"),),
    ).fetchone()[0]

    conn.close()

    if not rows:
        return

    summary = Table(
        title="[bold]Alert Summary[/bold]",
        box=box.SIMPLE_HEAVY,
        show_header=True,
        header_style="bold blue",
    )
    summary.add_column("Type",       min_width=8)
    summary.add_column("Count",      justify="right", min_width=7)
    summary.add_column("Peak",       justify="right", min_width=8)
    summary.add_column("Avg (when triggered)", justify="right", min_width=22)

    for row in rows:
        style, label = KIND_STYLE.get(row["kind"], ("white", row["kind"].upper()))
        summary.add_row(
            Text(label, style=f"bold {style}"),
            str(row["cnt"]),
            f"{row['peak']:.1f}%",
            f"{row['avg_val']:.1f}%",
        )

    console.print(summary)
    console.print(f"[dim]Total metric snapshots logged in period: {metrics_count}[/dim]")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="alerts.py",
        description="PulseWatch — view recorded threshold alerts",
    )
    parser.add_argument(
        "--last", default="24h",
        metavar="DURATION",
        help="Show alerts from the last N duration (e.g. 24h, 7d, 30m). Default: 24h",
    )
    parser.add_argument(
        "--config", default="config.json",
        metavar="FILE",
        help="Path to config file (default: config.json)",
    )
    parser.add_argument(
        "--db", default=None,
        metavar="FILE",
        help="Override DB file path",
    )
    parser.add_argument(
        "--summary", action="store_true",
        help="Show aggregated summary instead of individual alerts",
    )
    args = parser.parse_args()

    cfg = load_config(args.config)
    db_file = args.db or cfg["db_file"]
    console = Console()

    try:
        delta = parse_duration(args.last)
    except ValueError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise SystemExit(1)

    since = datetime.datetime.now() - delta

    if args.summary:
        show_summary(db_file, since, console)
    else:
        show_alerts(db_file, since, console)
        show_summary(db_file, since, console)


if __name__ == "__main__":
    main()
