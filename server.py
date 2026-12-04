#!/usr/bin/env python3
"""Local dashboard for Upsun metrics of several projects.

Runs `upsun metrics` for each project and serves a single page with graphs.
Settings come from config.toml (see config.example.toml); command-line options override them.
Usage: python3 server.py [--config config.toml] [--port 8765] [--range 1h] [PROJECT_ID ...]
"""

import argparse
import csv
import errno
import io
import json
import re
import subprocess
import sys
import threading
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from urllib.request import urlopen

COLUMNS = ("timestamp,service,cpu_percent,mem_percent,storage_percent,instance_disk_percent,"
           "storage_inodes_percent,instance_inodes_percent")
RANGES = ("5m", "15m", "30m", "1h", "3h", "6h", "8h", "12h", "24h")  # shortest first
SORTS = ("mem", "cpu", "disk")
HERE = Path(__file__).resolve().parent
DEFAULTS = {
    "projects": [],
    "host": "127.0.0.1",
    "port": 8765,
    "range": "1h",
    "sort": "mem",
    "refresh_seconds": 30,
    "cache_seconds": 20,
    "thresholds": {"warning": 80, "critical": 90},
}

config: dict = {}

_titles: dict[str, str] = {}
# Longest range a project keeps, recorded once a longer one came back empty. Upsun keeps 8h
# or more depending on the project; asking for more returns no rows rather than an error.
_max_range: dict[str, str] = {}
_cache: dict[str, dict] = {}  # range -> {"at", "payload"}
_lock = threading.Lock()


def run(cmd: list[str], timeout: int = 90) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def project_title(project: str) -> str:
    if project not in _titles:
        try:
            res = run(["upsun", "project:info", "-p", project, "title", "-q"], timeout=30)
            _titles[project] = res.stdout.strip() or project
        except Exception:
            return project
    return _titles[project]


def pct(value: str) -> float | None:
    value = (value or "").strip().rstrip("%")
    return float(value) if value else None


def fetch_project(project: str, rng: str) -> dict:
    """Metrics for `rng`, or for the longest range the project keeps if that is shorter."""
    known_max = _max_range.get(project)
    if known_max and RANGES.index(known_max) < RANGES.index(rng):
        rng = known_max
    fell_back = False
    while True:
        site = fetch_range(project, rng)
        if site["points"] or site["error"] or RANGES.index(rng) <= RANGES.index("8h"):
            break
        rng = RANGES[RANGES.index(rng) - 1]  # nothing returned: try the next shorter range
        fell_back = True
    if fell_back and site["points"]:
        _max_range[project] = rng
    return site


def fetch_range(project: str, rng: str) -> dict:
    site = {"id": project, "title": project_title(project), "env": None, "range": rng, "points": [], "error": None}
    try:
        # "." selects the project's default environment (master/main), not the local git branch.
        res = run(["upsun", "metrics", "-p", project, "-e", ".", "--format", "csv",
                   "-r", rng, "-c", COLUMNS, "--no-interaction"])
    except subprocess.TimeoutExpired:
        site["error"] = "upsun metrics timed out"
        return site
    env = re.search(r"Selected environment: (\S+)", re.sub(r"\x1b\[[0-9;]*m", "", res.stderr))
    site["env"] = env.group(1) if env else None
    if res.returncode != 0:
        site["error"] = (res.stderr or res.stdout).strip()[-500:] or f"exit code {res.returncode}"
        return site
    reader = csv.reader(io.StringIO(res.stdout))
    next(reader, None)  # header
    for row in reader:
        if len(row) < 8:
            continue
        ts, service, cpu, mem, storage, inst_disk, storage_inodes, inst_inodes = row[:8]
        disks = [d for d in (pct(storage), pct(inst_disk)) if d is not None]
        inodes = [d for d in (pct(storage_inodes), pct(inst_inodes)) if d is not None]
        site["points"].append({
            "t": ts,
            "service": service,
            "cpu": pct(cpu),
            "mem": pct(mem),
            "disk": max(disks) if disks else None,
            "inodes": max(inodes) if inodes else None,
        })
    return site


def collect(rng: str) -> dict:
    with _lock:
        hit = _cache.get(rng)
        if hit and time.time() - hit["at"] < config["cache_seconds"]:
            return hit["payload"]
        projects = config["projects"]
        with ThreadPoolExecutor(max_workers=len(projects)) as pool:
            sites = list(pool.map(lambda p: fetch_project(p, rng), projects))
        payload = {"fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "range": rng, "sites": sites}
        _cache[rng] = {"at": time.time(), "payload": payload}
        return payload


def page() -> bytes:
    """index.html with the settings the page needs, injected in place of its placeholder."""
    settings = {k: config[k] for k in ("range", "sort", "refresh_seconds", "thresholds")}
    script = "<script>window.UPSUN_METRICS = " + json.dumps(settings).replace("</", "<\\/") + ";</script>"
    return (HERE / "index.html").read_text().replace("<!-- settings -->", script, 1).encode()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/api/metrics":
            rng = parse_qs(url.query).get("range", [config["range"]])[0]
            if rng not in RANGES:
                self.send_error(400, f"range must be one of {', '.join(RANGES)}")
                return
            body = json.dumps(collect(rng)).encode()
            ctype = "application/json"
        elif url.path in ("/", "/index.html"):
            body = page()
            ctype = "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


def load_config(path: Path, explicit: bool) -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))  # deep copy
    if path.exists():
        with path.open("rb") as f:
            data = tomllib.load(f)
        unknown = set(data) - set(DEFAULTS)
        if unknown:
            sys.exit(f"{path}: unknown setting(s): {', '.join(sorted(unknown))}")
        cfg["thresholds"].update(data.pop("thresholds", {}))
        cfg.update(data)
    elif explicit:
        sys.exit(f"Config file not found: {path}")
    return cfg


def validate(cfg: dict) -> None:
    errors = []
    if not cfg["projects"] or not all(isinstance(p, str) and p for p in cfg["projects"]):
        errors.append("projects: give at least one Upsun project ID (in config.toml or on the command line)")
    if cfg["range"] not in RANGES:
        errors.append(f"range: must be one of {', '.join(RANGES)}")
    if cfg["sort"] not in SORTS:
        errors.append(f"sort: must be one of {', '.join(SORTS)}")
    for key in ("port", "refresh_seconds", "cache_seconds"):
        if not isinstance(cfg[key], int) or cfg[key] <= 0:
            errors.append(f"{key}: must be a positive integer")
    th = cfg["thresholds"]
    if set(th) != {"warning", "critical"} or not all(isinstance(v, (int, float)) for v in th.values()) \
            or not 0 < th["warning"] <= th["critical"] <= 100:
        errors.append("thresholds: needs warning and critical, with 0 < warning <= critical <= 100")
    if errors:
        sys.exit("Invalid configuration:\n  " + "\n  ".join(errors))


def page_url(host, port):
    """Address to reach a server listening on host:port from this machine."""
    host = {"": "127.0.0.1", "0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host)
    return f"http://[{host}]:{port}" if ":" in host else f"http://{host}:{port}"


def is_dashboard(url):
    """True if url already serves this dashboard (another instance of this server)."""
    try:
        with urlopen(url + "/", timeout=2) as res:
            return b"<title>Upsun metrics</title>" in res.read(4096)
    except (OSError, ValueError):
        return False


def listen(host, port):
    try:
        return ThreadingHTTPServer((host, port), Handler)
    except OSError as e:
        url = page_url(host, port)
        if e.errno == errno.EADDRINUSE:
            if is_dashboard(url):
                sys.exit(f"The dashboard is already running on {url}: open that page, or stop the other instance first.\n"
                         f"To run a second one, pick another port: python3 server.py --port {port + 1}")
            sys.exit(f"Port {port} is already used by another program.\n"
                     f"Pick another port with --port (or `port` in config.toml), or find what uses it: "
                     f"lsof -i :{port}")
        if e.errno == errno.EACCES:
            sys.exit(f"Not allowed to listen on port {port}: ports below 1024 need extra rights. Pick a port above 1024 with --port.")
        if e.errno == errno.EADDRNOTAVAIL:
            sys.exit(f"Cannot listen on {host}: this machine has no such address. Check --host (or `host` in config.toml).")
        sys.exit(f"Cannot listen on {host}:{port}: {e.strerror or e}")


def main():
    parser = argparse.ArgumentParser(description="Dashboard of Upsun metrics for several projects.")
    parser.add_argument("projects", nargs="*", metavar="PROJECT_ID", help="Upsun project IDs (replace the configured ones)")
    parser.add_argument("-c", "--config", type=Path, help="config file (default: config.toml next to server.py)")
    parser.add_argument("--host", help="address to listen on")
    parser.add_argument("--port", type=int, help="port to listen on")
    parser.add_argument("--range", choices=RANGES, help="default range when the page does not pick one")
    parser.add_argument("--sort", choices=SORTS, help="default sort when the page does not pick one")
    args = parser.parse_args()

    config.update(load_config(args.config or HERE / "config.toml", explicit=args.config is not None))
    for key in ("host", "port", "range", "sort"):
        if getattr(args, key) is not None:
            config[key] = getattr(args, key)
    if args.projects:
        config["projects"] = args.projects
    validate(config)

    server = listen(config["host"], config["port"])
    print(f"Upsun metrics dashboard on http://{config['host']}:{config['port']} ({len(config['projects'])} projects)", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
