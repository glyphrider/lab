#!/usr/bin/env python3
"""Prometheus exporter for Pi-hole v6 per-query data.

Polls /api/queries on every configured Pi-hole instance and counts each
query once, labelled by who asked (client) and what for (host, domain), so
Grafana can aggregate across the paired instances that serve each VLAN.

Configuration (environment):
  PIHOLE_TARGETS  JSON list of {"server", "vlan", "url", "password_env"}
  PORT            listen port (default 9718)
  POLL_INTERVAL   seconds between polls (default 15)
  SERIES_TTL      drop series not incremented for this many seconds
                  (default 86400), so one-off names don't pile up forever
  SKIP_CLIENTS    comma-separated client IPs to ignore
                  (default 127.0.0.1,::1: the containers' own healthchecks)
  LOCAL_DOMAIN    names under it get it as their domain, rather than its
                  registrable parent (optional)

Metric:
  pihole_dns_queries_total{server,vlan,client,client_name,host,domain,result}
    host   = queried name as asked (e.g. www.example.co.uk)
    domain = its registrable domain, approximated (example.co.uk)
    result = forwarded | cached | blocked | other
"""

import json
import os
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "9718"))
POLL_INTERVAL = float(os.environ.get("POLL_INTERVAL", "15"))
SERIES_TTL = float(os.environ.get("SERIES_TTL", "86400"))
SKIP_CLIENTS = {c.strip() for c in os.environ.get("SKIP_CLIENTS", "127.0.0.1,::1").split(",") if c.strip()}
LOCAL_DOMAIN = os.environ.get("LOCAL_DOMAIN", "").strip(".").lower()
PAGE = 5000
# Leave the newest few seconds for the next poll: a query still in progress
# would otherwise be counted before its final status is known.
SETTLE = 5
TIMEOUT = 10

BLOCKED = {
    "GRAVITY", "REGEX", "DENYLIST",
    "GRAVITY_CNAME", "REGEX_CNAME", "DENYLIST_CNAME",
    "EXTERNAL_BLOCKED_IP", "EXTERNAL_BLOCKED_NULL", "EXTERNAL_BLOCKED_NXRA",
    "EXTERNAL_BLOCKED_EDE15", "SPECIAL_DOMAIN",
}
CACHED = {"CACHE", "CACHE_STALE"}
FORWARDED = {"FORWARDED", "RETRIED", "RETRIED_DNSSEC"}

# Second-level labels under a ccTLD that act as public suffixes (co.uk,
# com.au, ...). Not the full Public Suffix List, but close enough for
# grouping a home network's traffic.
SLD_SUFFIXES = {"co", "com", "net", "org", "gov", "edu", "ac", "ne", "or", "go"}


def registrable_domain(host):
    host = host.rstrip(".").lower()
    if LOCAL_DOMAIN and (host == LOCAL_DOMAIN or host.endswith("." + LOCAL_DOMAIN)):
        return LOCAL_DOMAIN
    labels = host.split(".")
    if len(labels) <= 2:
        return ".".join(labels)
    if labels[-1] == "arpa":
        return ".".join(labels[-2:])
    if len(labels[-1]) == 2 and labels[-2] in SLD_SUFFIXES:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def result_of(status):
    if status in BLOCKED:
        return "blocked"
    if status in CACHED:
        return "cached"
    if status in FORWARDED:
        return "forwarded"
    return "other"


class Target:
    def __init__(self, server, vlan, url, password):
        self.server = server
        self.vlan = vlan
        self.url = url.rstrip("/")
        self.password = password
        self.sid = None
        self.last_id = None   # None until the first poll sets the baseline
        self.last_time = None
        self.up = 0
        self.errors = 0
        self.last_success = 0.0

    def _request(self, path, data=None, method=None):
        headers = {"Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(data).encode()
        if self.sid:
            headers["X-FTL-SID"] = self.sid
        req = urllib.request.Request(self.url + path, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            body = resp.read()
        return json.loads(body) if body else None

    def login(self):
        self.sid = None
        resp = self._request("/api/auth", {"password": self.password})
        session = resp.get("session", {})
        if not session.get("valid"):
            raise RuntimeError("authentication failed")
        self.sid = session.get("sid")

    def logout(self):
        if self.sid:
            try:
                self._request("/api/auth", method="DELETE")
            except Exception:
                pass
            self.sid = None

    def get(self, path):
        if not self.sid:
            self.login()
        try:
            return self._request(path)
        except urllib.error.HTTPError as e:
            if e.code != 401:
                raise
            self.login()  # session expired (FTL restart or timeout)
            return self._request(path)

    def fetch_new(self):
        """Return queries newer than last_id, oldest first."""
        until = int(time.time()) - SETTLE
        if self.last_id is None:
            # First poll: start counting from now rather than replaying the
            # last 24 hours into a fresh counter.
            page = self.get(f"/api/queries?until={until}&length=1")
            queries = page.get("queries", [])
            self.last_id = queries[0]["id"] if queries else 0
            self.last_time = queries[0]["time"] if queries else until
            return []

        # Overlap by a few seconds; ids below last_id are dropped below.
        since = int(self.last_time) - SETTLE
        new, start = [], 0
        while True:
            page = self.get(f"/api/queries?from={since}&until={until}&start={start}&length={PAGE}")
            queries = page.get("queries", [])
            if start == 0 and queries and queries[0]["id"] < self.last_id:
                # Ids went backwards: FTL's database was reset. Re-baseline.
                self.last_id = 0
            fresh = [q for q in queries if q["id"] > self.last_id]
            new.extend(fresh)
            if len(queries) < PAGE or len(fresh) < len(queries):
                break
            start += PAGE
        if new:
            newest = max(new, key=lambda q: q["id"])
            self.last_id = newest["id"]
            self.last_time = newest["time"]
        new.reverse()
        return new


class Registry:
    def __init__(self):
        self.lock = threading.Lock()
        self.counters = {}  # labels tuple -> [value, last_increment_time]

    def add(self, labels, now):
        with self.lock:
            entry = self.counters.get(labels)
            if entry is None:
                self.counters[labels] = [1, now]
            else:
                entry[0] += 1
                entry[1] = now

    def expire(self, now):
        with self.lock:
            stale = [k for k, (_, t) in self.counters.items() if now - t > SERIES_TTL]
            for k in stale:
                del self.counters[k]

    def snapshot(self):
        with self.lock:
            return [(k, v[0]) for k, v in self.counters.items()]


LABELS = ("server", "vlan", "client", "client_name", "host", "domain", "result")
registry = Registry()
targets = []


def short_name(name):
    """Strip the local domain off a PTR name: phone.home.example.com -> phone."""
    return name.split(".", 1)[0] if name else name


def poll_target(t):
    now = time.time()
    try:
        for q in t.fetch_new():
            client = q.get("client") or {}
            ip = client.get("ip") or ""
            if ip in SKIP_CLIENTS:
                continue
            host = (q.get("domain") or "").rstrip(".").lower()
            registry.add((
                t.server, t.vlan, ip, short_name(client.get("name")) or ip,
                host, registrable_domain(host) if host else "",
                result_of(q.get("status")),
            ), now)
        t.up = 1
        t.last_success = now
    except Exception as e:
        t.up = 0
        t.errors += 1
        print(f"{t.server}/{t.vlan}: {e}", file=sys.stderr, flush=True)


def poll_loop(t):
    # One thread per Pi-hole, so an unreachable one can't delay the others.
    while True:
        started = time.monotonic()
        poll_target(t)
        time.sleep(max(1.0, POLL_INTERVAL - (time.monotonic() - started)))


def expire_loop():
    while True:
        time.sleep(300)
        registry.expire(time.time())


def escape(value):
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def render():
    out = [
        "# HELP pihole_dns_queries_total DNS queries seen by Pi-hole, by client and queried name.",
        "# TYPE pihole_dns_queries_total counter",
    ]
    for labels, value in registry.snapshot():
        lbl = ",".join(f'{n}="{escape(v)}"' for n, v in zip(LABELS, labels))
        out.append(f"pihole_dns_queries_total{{{lbl}}} {value}")
    out += [
        "# HELP pihole_query_exporter_up Whether the last poll of this Pi-hole succeeded.",
        "# TYPE pihole_query_exporter_up gauge",
    ]
    for t in targets:
        out.append(f'pihole_query_exporter_up{{server="{escape(t.server)}",vlan="{escape(t.vlan)}"}} {t.up}')
    out += [
        "# HELP pihole_query_exporter_errors_total Failed polls of this Pi-hole.",
        "# TYPE pihole_query_exporter_errors_total counter",
    ]
    for t in targets:
        out.append(f'pihole_query_exporter_errors_total{{server="{escape(t.server)}",vlan="{escape(t.vlan)}"}} {t.errors}')
    out += [
        "# HELP pihole_query_exporter_last_success_timestamp_seconds Time of the last successful poll.",
        "# TYPE pihole_query_exporter_last_success_timestamp_seconds gauge",
    ]
    for t in targets:
        out.append(f'pihole_query_exporter_last_success_timestamp_seconds{{server="{escape(t.server)}",vlan="{escape(t.vlan)}"}} {t.last_success}')
    return ("\n".join(out) + "\n").encode()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/metrics":
            self.send_response(404)
            self.end_headers()
            return
        body = render()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def shutdown(*_):
    # Pi-hole caps concurrent API sessions; release ours instead of leaving
    # them to time out.
    for t in targets:
        t.logout()
    sys.exit(0)


def main():
    for spec in json.loads(os.environ["PIHOLE_TARGETS"]):
        password = os.environ[spec["password_env"]]
        targets.append(Target(spec["server"], spec["vlan"], spec["url"], password))
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    for t in targets:
        threading.Thread(target=poll_loop, args=(t,), daemon=True).start()
    threading.Thread(target=expire_loop, daemon=True).start()
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
