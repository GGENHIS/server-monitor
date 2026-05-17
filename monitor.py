#!/usr/bin/env python3
import argparse
import json
import sqlite3
import time
import datetime
import os
import sys
from pathlib import Path

import psutil
from rich.console import Console
from rich.live import Live
from rich.table import Table
from rich.text import Text
from rich.panel import Panel
from rich.columns import Columns
from rich import box


def load_config(path: str = "config.json") -> dict:
    defaults = {
        "cpu_threshold": 85,
        "ram_threshold": 90,
        "disk_threshold": 95,
        "interval": 5,
        "db_file": "monitor.db",
    }
    try:
        with open(path) as f:
            return {**defaults, **json.load(f)}
    except (FileNotFoundError, json.JSONDecodeError):
        return defaults


def init_db(db_file: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_file, check_same_thread=False)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS metrics (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            ts        TEXT NOT NULL,
            cpu_total REAL,
            ram_used  INTEGER,
            ram_total INTEGER,
            ram_pct   REAL,
            disk_used INTEGER,
            disk_total INTEGER,
            disk_pct  REAL,
            uptime_s  INTEGER,
            temps_json TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            ts        TEXT NOT NULL,
            kind      TEXT NOT NULL,
            value     REAL NOT NULL,
            threshold REAL NOT NULL
        )
    """)
    conn.commit()
    return conn


def collect_metrics() -> dict:
    cpu_per_core = psutil.cpu_percent(percpu=True)
    cpu_total = psutil.cpu_percent()

    vm = psutil.virtual_memory()

    disk = psutil.disk_usage("/")

    boot_ts = psutil.boot_time()
    uptime_s = int(time.time() - boot_ts)

    temps: dict[str, list] = {}
    try:
        raw = psutil.sensors_temperatures()
        if raw:
            for sensor, entries in raw.items():
                temps[sensor] = [
                    {"label": e.label or f"core{i}", "current": e.current, "high": e.high, "critical": e.critical}
                    for i, e in enumerate(entries)
                ]
    except (AttributeError, NotImplementedError):
        pass

    return {
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "cpu_per_core": cpu_per_core,
        "cpu_total": cpu_total,
        "ram_used": vm.used,
        "ram_total": vm.total,
        "ram_pct": vm.percent,
        "disk_used": disk.used,
        "disk_total": disk.total,
        "disk_pct": disk.percent,
        "uptime_s": uptime_s,
        "temps": temps,
    }


def log_metrics(conn: sqlite3.Connection, m: dict, cfg: dict) -> list[dict]:
    import json as _json

    conn.execute(
        """INSERT INTO metrics
           (ts, cpu_total, ram_used, ram_total, ram_pct, disk_used, disk_total, disk_pct, uptime_s, temps_json)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            m["ts"], m["cpu_total"],
            m["ram_used"], m["ram_total"], m["ram_pct"],
            m["disk_used"], m["disk_total"], m["disk_pct"],
            m["uptime_s"],
            _json.dumps(m["temps"]) if m["temps"] else None,
        ),
    )

    fired: list[dict] = []
    checks = [
        ("cpu",  m["cpu_total"],  cfg["cpu_threshold"]),
        ("ram",  m["ram_pct"],    cfg["ram_threshold"]),
        ("disk", m["disk_pct"],   cfg["disk_threshold"]),
    ]
    for kind, value, threshold in checks:
        if value > threshold:
            conn.execute(
                "INSERT INTO alerts (ts, kind, value, threshold) VALUES (?,?,?,?)",
                (m["ts"], kind, value, threshold),
            )
            fired.append({"kind": kind, "value": value, "threshold": threshold})

    conn.commit()
    return fired


def fmt_bytes(b: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if b < 1024:
            return f"{b:.1f} {unit}"
        b //= 1024
    return f"{b:.1f} PB"


def fmt_uptime(seconds: int) -> str:
    d, r = divmod(seconds, 86400)
    h, r = divmod(r, 3600)
    m, s = divmod(r, 60)
    parts = []
    if d:
        parts.append(f"{d}d")
    if h:
        parts.append(f"{h}h")
    parts.append(f"{m:02d}m {s:02d}s")
    return " ".join(parts)


def pct_color(pct: float, warn: float, crit: float) -> str:
    if pct >= crit:
        return "bold red"
    if pct >= warn:
        return "yellow"
    return "green"


def build_table(m: dict, cfg: dict, fired_alerts: list[dict]) -> Table:
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    table = Table(
        title=f"[bold cyan]PulseWatch[/bold cyan]  [dim]{now_str}[/dim]",
        box=box.ROUNDED,
        expand=True,
        show_header=True,
        header_style="bold magenta",
    )
    table.add_column("Metric", style="bold", min_width=22)
    table.add_column("Value", justify="right", min_width=18)
    table.add_column("Bar / Details", min_width=36)

    def bar(pct: float, width: int = 30) -> Text:
        filled = int(pct / 100 * width)
        color = pct_color(pct, 70, 90)
        b = Text()
        b.append("[", style="dim")
        b.append("█" * filled, style=color)
        b.append("░" * (width - filled), style="dim")
        b.append("]", style="dim")
        return b

    # CPU total
    cpu_style = pct_color(m["cpu_total"], cfg["cpu_threshold"] - 10, cfg["cpu_threshold"])
    table.add_row(
        "CPU (total)",
        Text(f"{m['cpu_total']:>5.1f}%", style=cpu_style),
        bar(m["cpu_total"]),
    )

    # CPU per core
    cores = m["cpu_per_core"]
    cols_per_row = 4
    for chunk_start in range(0, len(cores), cols_per_row):
        chunk = cores[chunk_start: chunk_start + cols_per_row]
        labels = "  ".join(f"C{chunk_start + i}" for i in range(len(chunk)))
        values = "  ".join(
            Text(f"{v:>5.1f}%", style=pct_color(v, cfg["cpu_threshold"] - 10, cfg["cpu_threshold"])).plain
            for v in chunk
        )
        styled = Text()
        for i, v in enumerate(chunk):
            if i:
                styled.append("  ")
            styled.append(f"C{chunk_start+i}:", style="dim")
            styled.append(f"{v:>5.1f}%", style=pct_color(v, cfg["cpu_threshold"] - 10, cfg["cpu_threshold"]))
        table.add_row(f"  [dim]cores {chunk_start}–{chunk_start+len(chunk)-1}[/dim]", "", styled)

    table.add_section()

    # RAM
    ram_style = pct_color(m["ram_pct"], cfg["ram_threshold"] - 10, cfg["ram_threshold"])
    table.add_row(
        "RAM",
        Text(f"{m['ram_pct']:>5.1f}%", style=ram_style),
        Text(
            f"{fmt_bytes(m['ram_used'])} / {fmt_bytes(m['ram_total'])}",
            style="cyan",
        ),
    )
    table.add_row("", "", bar(m["ram_pct"]))

    table.add_section()

    # Disk /
    disk_style = pct_color(m["disk_pct"], cfg["disk_threshold"] - 10, cfg["disk_threshold"])
    table.add_row(
        "Disk  /",
        Text(f"{m['disk_pct']:>5.1f}%", style=disk_style),
        Text(
            f"{fmt_bytes(m['disk_used'])} / {fmt_bytes(m['disk_total'])}",
            style="cyan",
        ),
    )
    table.add_row("", "", bar(m["disk_pct"]))

    table.add_section()

    # Uptime
    table.add_row(
        "Uptime",
        Text(fmt_uptime(m["uptime_s"]), style="bright_white"),
        "",
    )

    # Temperatures
    if m["temps"]:
        table.add_section()
        for sensor, entries in m["temps"].items():
            for e in entries:
                t = e["current"]
                crit = e.get("critical") or 100
                high = e.get("high") or 80
                t_style = pct_color(t, high, crit)
                suffix = ""
                if e.get("critical") and t >= e["critical"]:
                    suffix = " [bold red]CRITICAL[/bold red]"
                elif e.get("high") and t >= e["high"]:
                    suffix = " [yellow]HIGH[/yellow]"
                table.add_row(
                    f"Temp [{sensor}] {e['label']}",
                    Text(f"{t:>6.1f}°C", style=t_style),
                    Text(f"high={e.get('high') or '?'}°C  crit={e.get('critical') or '?'}°C") if (e.get("high") or e.get("critical")) else Text(""),
                )

    # Active alerts
    if fired_alerts:
        table.add_section()
        for a in fired_alerts:
            msg = f"[bold red]⚠ ALERT[/bold red]  {a['kind'].upper()} {a['value']:.1f}% > {a['threshold']}%"
            table.add_row("[bold red]THRESHOLD EXCEEDED[/bold red]", "", Text.from_markup(msg))

    return table


def run_ui(cfg: dict, conn: sqlite3.Connection, interval: float, no_color: bool) -> None:
    console = Console(no_color=no_color)
    last_log_time = 0.0
    fired_alerts: list[dict] = []

    with Live(console=console, refresh_per_second=2, screen=False) as live:
        while True:
            m = collect_metrics()
            now = time.time()

            if now - last_log_time >= 60:
                fired_alerts = log_metrics(conn, m, cfg)
                last_log_time = now

            live.update(build_table(m, cfg, fired_alerts))
            time.sleep(interval)


def run_log_only(cfg: dict, conn: sqlite3.Connection, interval: float) -> None:
    console = Console()
    last_log_time = 0.0
    console.print("[cyan]PulseWatch[/cyan] running in log-only mode. Press Ctrl+C to stop.")

    while True:
        m = collect_metrics()
        now = time.time()

        if now - last_log_time >= 60:
            fired = log_metrics(conn, m, cfg)
            ts = datetime.datetime.now().strftime("%H:%M:%S")
            console.print(
                f"[dim]{ts}[/dim] logged — "
                f"CPU [cyan]{m['cpu_total']:.1f}%[/cyan]  "
                f"RAM [cyan]{m['ram_pct']:.1f}%[/cyan]  "
                f"Disk [cyan]{m['disk_pct']:.1f}%[/cyan]"
                + ("  [bold red]ALERTS: " + ", ".join(a["kind"].upper() for a in fired) + "[/bold red]" if fired else "")
            )
            last_log_time = now

        time.sleep(interval)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="monitor.py",
        description="PulseWatch — real-time server/system monitor",
    )
    parser.add_argument(
        "--interval", type=float, default=None,
        metavar="SECONDS",
        help="Data collection interval in seconds (default: from config.json or 5)",
    )
    parser.add_argument(
        "--no-color", action="store_true",
        help="Disable colored output",
    )
    parser.add_argument(
        "--log-only", action="store_true",
        help="Log to DB only, no live UI",
    )
    parser.add_argument(
        "--config", default="config.json",
        metavar="FILE",
        help="Path to config file (default: config.json)",
    )
    args = parser.parse_args()

    cfg = load_config(args.config)
    interval = args.interval if args.interval is not None else cfg["interval"]
    conn = init_db(cfg["db_file"])

    try:
        if args.log_only:
            run_log_only(cfg, conn, interval)
        else:
            run_ui(cfg, conn, interval, args.no_color)
    except KeyboardInterrupt:
        Console().print("\n[dim]PulseWatch stopped.[/dim]")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
