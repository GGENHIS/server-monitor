# ⚡ PulseWatch

[![Python](https://img.shields.io/badge/Python-3.8%2B-blue?logo=python&logoColor=white)](https://python.org)
[![psutil](https://img.shields.io/badge/psutil-7.x-orange)](https://github.com/giampaolo/psutil)
[![rich](https://img.shields.io/badge/rich-15.x-blueviolet)](https://github.com/Textualize/rich)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**PulseWatch** is a lightweight, real-time server and workstation monitor that runs in your terminal. It displays live system metrics in a beautiful auto-refreshing table powered by [Rich](https://github.com/Textualize/rich), logs all data to a local SQLite database, and fires threshold-based alerts when your hardware is under stress.

---

## Features

- Live-updating terminal UI — no browser, no daemon, no setup overhead
- Per-core CPU breakdown with visual progress bars
- RAM, disk, and temperature readings with color-coded severity
- Threshold alerts written to SQLite for historical analysis
- `alerts.py` companion tool to query past alert history
- Fully configurable via `config.json` and CLI flags

---

## Metrics collected

| Metric | Details |
|---|---|
| **CPU** | Overall % + per-core breakdown, color bar (green → yellow → red) |
| **RAM** | Used / Total / %, color bar |
| **Disk** | Used / Total / % for `/`, color bar |
| **Temperature** | All sensors via `psutil.sensors_temperatures()` — CPU, GPU, NVMe, NIC, RAM SPD |
| **Uptime** | System uptime in `Xd Xh XXm XXs` format |

Thresholds (configurable): CPU > 85 % · RAM > 90 % · Disk > 95 %

---

## Installation

```bash
# Clone the repo
git clone https://github.com/GGENHIS/server-monitor.git
cd server-monitor

# Create a virtual environment and install dependencies
uv venv .venv
uv pip install --python .venv/bin/python psutil rich

# Or with plain pip
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

---

## Usage

### Live monitor

```bash
.venv/bin/python monitor.py
```

The table refreshes every 5 seconds (default). Press `Ctrl+C` to exit.

### All flags

| Flag | Default | Description |
|---|---|---|
| `--interval SECONDS` | `5` | Data collection interval in seconds |
| `--no-color` | off | Disable colors (useful for log redirection) |
| `--log-only` | off | Log to DB only — no live UI, just a status line per cycle |
| `--config FILE` | `config.json` | Path to a custom config file |

```bash
# Refresh every 2 seconds
.venv/bin/python monitor.py --interval 2

# Log silently in background without UI
.venv/bin/python monitor.py --log-only

# Pipe plain output to a file
.venv/bin/python monitor.py --no-color >> monitor.txt

# Use a custom config
.venv/bin/python monitor.py --config /etc/pulsewatch/prod.json
```

---

## Configuration

Edit `config.json` to change alert thresholds and defaults:

```json
{
    "cpu_threshold":  85,
    "ram_threshold":  90,
    "disk_threshold": 95,
    "interval":       5,
    "db_file":        "monitor.db"
}
```

---

## Alert viewer

`alerts.py` reads the SQLite database and displays when and which thresholds were exceeded.

```bash
# Alerts from the last 24 hours (default)
.venv/bin/python alerts.py --last 24h

# Last 7 days
.venv/bin/python alerts.py --last 7d

# Last 30 minutes, summary table only
.venv/bin/python alerts.py --last 30m --summary

# Use a different database file
.venv/bin/python alerts.py --db /var/log/pulsewatch.db --last 48h
```

### Example alert output

```
╭──────────────────────────────────────────────────────────────────────╮
│       PulseWatch Alerts  since 2026-05-16 17:00:00                   │
├──────────────────────┬──────────┬─────────┬───────────┬─────────────┤
│ Timestamp            │   Type   │   Value │ Threshold │      Excess │
├──────────────────────┼──────────┼─────────┼───────────┼─────────────┤
│ 2026-05-17T14:32:01  │   CPU    │  91.3%  │    85%    │     +6.3%   │
│ 2026-05-17T09:15:44  │   RAM    │  92.1%  │    90%    │     +2.1%   │
╰──────────────────────┴──────────┴─────────┴───────────┴─────────────╯
Total: 2 alert(s)

  Type    Count    Peak    Avg (when triggered)
 ──────────────────────────────────────────────
  CPU        1   91.3%                  91.3%
  RAM        1   92.1%                  92.1%
```

---

## Live UI preview

```
╭────────────────────────── PulseWatch  2026-05-17 17:45:12 ──────────────────────────╮
│ Metric                    Value        Bar / Details                                 │
│──────────────────────────────────────────────────────────────────────────────────────│
│ CPU (total)               10.4%        [████░░░░░░░░░░░░░░░░░░░░░░░░░░]             │
│   cores 0–3                            C0:  8.2%  C1: 12.1%  C2:  9.0%  C3: 11.6%  │
│                                                                                      │
│ RAM                       16.6%        5.1 GB / 30.6 GB                             │
│                                        [█████░░░░░░░░░░░░░░░░░░░░░░░░░]             │
│                                                                                      │
│ Disk  /                    5.6%        13.1 GB / 234.5 GB                           │
│                                        [██░░░░░░░░░░░░░░░░░░░░░░░░░░░░]             │
│                                                                                      │
│ Uptime                    38m 08s                                                    │
│                                                                                      │
│ Temp [k10temp] Tctl        61.6°C      high=?°C  crit=?°C                           │
│ Temp [nvme] Composite      41.9°C      high=74.9°C  crit=79.9°C                     │
│ Temp [amdgpu] edge         58.0°C                                                   │
╰──────────────────────────────────────────────────────────────────────────────────────╯
```

---

## Project structure

```
server-monitor/
├── monitor.py        # Main script — live UI, metric collection, SQLite logging
├── alerts.py         # Alert history viewer
├── config.json       # Threshold and interval configuration
├── requirements.txt  # psutil, rich
└── .venv/            # Virtual environment (not tracked in git)
```

### Database schema

```sql
-- Logged every 60 seconds
CREATE TABLE metrics (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT,       -- ISO-8601 timestamp
    cpu_total   REAL,       -- overall CPU %
    ram_used    INTEGER,    -- bytes
    ram_total   INTEGER,    -- bytes
    ram_pct     REAL,
    disk_used   INTEGER,    -- bytes
    disk_total  INTEGER,    -- bytes
    disk_pct    REAL,
    uptime_s    INTEGER,    -- seconds
    temps_json  TEXT        -- JSON blob of all sensor readings
);

-- Written whenever a threshold is crossed
CREATE TABLE alerts (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        TEXT,
    kind      TEXT,         -- 'cpu' | 'ram' | 'disk'
    value     REAL,
    threshold REAL
);
```

---

## Requirements

- Python 3.8+
- `psutil` — system metrics
- `rich` — terminal UI

Temperature readings require kernel sensor drivers to be loaded (e.g. `lm-sensors`, `k10temp`, `coretemp`). On systems where sensors are unavailable, the temperature section is simply omitted.

---

## License

[MIT](LICENSE) — free to use, modify, and distribute.
