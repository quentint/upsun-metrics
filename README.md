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
- The tab icon and title show the worst current level, so you can keep an eye on it from a background tab (see [Tab icon](#tab-icon))

![Projects over the warning and critical levels, with badges and coloured borders](docs/alerts.png)

## Tab icon

The tab icon and title tell you how things stand, so you can leave the page in a background or pinned tab and still see trouble.

The icon is a ring filled to the highest current CPU or memory value across all projects.
Disk usage moves too slowly to share the ring, so it gets a dot in the top-right corner instead, shown only when a disk is over a level:

| Icon | Meaning |
|---|---|
| Green ring | CPU and memory are below the warning level everywhere |
| Amber ring | At least one CPU or memory value is at or above the warning level |
| Red ring | At least one CPU or memory value is at or above the critical level |
| Amber or red corner dot | At least one disk is at or above the warning or critical level |
| Grey dot in the middle | A project returned an error or no data |
| Grey ring with `!` | The last refresh failed: the numbers on the page are out of date |

![The tab icons, large and at actual size: green below warning, amber at warning, red at critical, a green ring with a red corner dot for a full disk, a grey centre dot for missing data, and grey with an exclamation mark when the refresh failed](docs/tab-icon-states.png)

The tab title shows how many projects are over a level, then ⚠ or 🔴 for the worst of them: `(2) ⚠ Upsun metrics` when two are at warning, `(2) 🔴 Upsun metrics` when at least one of them is critical.
It starts with `✕` when the last refresh failed.

![Simulated browser tab strips: the dashboard tab reads "(2) 🔴 Upsun metrics" with an amber ring and a red disk dot, then "✕ Upsun metrics" with a grey icon once the server stops answering](docs/tab-icon-tabs.png)

Both update after every refresh. Browsers slow down timers in background tabs, so the icon can be up to about a minute late there.
Safari mostly ignores icons that change; Chrome and Firefox show them.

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
- Disk shows the fuller of a service's persistent storage and instance disk; inodes likewise.
- The page has no authentication and listens on `127.0.0.1` only by default. Keep it that way, or put it behind something that checks who is asking.
