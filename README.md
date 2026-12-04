# Upsun metrics

One page to watch the CPU, memory and disk usage of several [Upsun](https://upsun.com) projects at once.

![Dashboard showing CPU, memory and disk graphs for several projects](docs/overview.png)

It runs `upsun metrics` for each project on your machine and serves a single page that refreshes itself.
No dependencies, no database, no extra service: just Python and the Upsun CLI you already use.

## Features

- CPU, memory and disk graphs per project, one line per service; inodes as dashed lines on the disk graph
- Projects sorted by their current memory, CPU or disk usage, highest first
- Time range from 5 minutes to 24 hours (or the longest a project keeps)
- Warning and critical levels (80% and 90% by default) drawn on every graph
- Projects above a level get a coloured border and a badge at the top of the page; click the badge to jump to the project

![Projects over the warning and critical levels, with badges and coloured borders](docs/alerts.png)

## Requirements

- Python 3.11 or later
- The [Upsun CLI](https://developer.upsun.com/cli), logged in (`upsun login`) with access to the projects

## Quick start

```bash
git clone <this repository> upsun-metrics
cd upsun-metrics
cp config.example.toml config.toml   # then put your project IDs in it
python3 server.py
```

Open <http://127.0.0.1:8765>.

To try it without a config file, pass the project IDs directly:

```bash
python3 server.py abcdefgh12345 ijklmnop67890
```

## Configuration

Settings live in `config.toml`, which is not versioned. [`config.example.toml`](config.example.toml) lists them all:

| Setting | Default | |
|---|---|---|
| `projects` | | Upsun project IDs (required) |
| `host`, `port` | `127.0.0.1`, `8765` | Where the page is served |
| `range` | `1h` | Default time range: `5m` to `24h` |
| `sort` | `mem` | Default sort: `mem`, `cpu` or `disk` |
| `refresh_seconds` | `30` | How often the page reloads the metrics |
| `cache_seconds` | `20` | How long fetched metrics are reused |
| `thresholds.warning`, `thresholds.critical` | `80`, `90` | Alert levels, in percent |

Command-line options override the file: see `python3 server.py --help`.
The range and sort you pick on the page are remembered by your browser and kept in the URL, so you can bookmark a view.

## Good to know

- Metrics come from each project's **default environment** (usually `main` or `master`).
- Upsun records metrics once a minute, so a new point appears about every other refresh.
- Disk shows the fuller of a service's persistent storage and instance disk; inodes likewise.
- The page has no authentication and listens on `127.0.0.1` only by default. Keep it that way, or put it behind something that checks who is asking.
