#!/usr/bin/env python3
"""netcheck - check host reachability, open ports and latency across a network.

For every host in an inventory file (YAML) it:
  1. pings the host (ICMP) several times and averages the latency,
  2. tries a TCP connection to each listed port,
  3. decides a status:  UP / DEGRADED / DOWN,
and then prints a colour table and writes report.json and report.md.

Only the Python standard library plus PyYAML is needed. No external services.

Example:
    python netcheck.py --inventory inventory.yaml --timeout 2 --output reports

Exit code: 0 = every host UP, 1 = at least one DEGRADED, 2 = at least one DOWN.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import math
import os
import platform
import re
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import yaml

# Status names used everywhere (table, JSON, Markdown).
UP = "UP"
DEGRADED = "DEGRADED"
DOWN = "DOWN"

# ANSI colour codes for the terminal table.
COLOURS = {UP: "\033[32m", DEGRADED: "\033[33m", DOWN: "\033[31m"}
RESET = "\033[0m"

DEFAULT_LATENCY_WARN_MS = 100.0


# --------------------------------------------------------------------------
# Data structures (plain "records" that hold results)
# --------------------------------------------------------------------------
class InventoryError(Exception):
    """Raised when inventory.yaml is missing or has bad content."""


class PingUnavailableError(Exception):
    """Raised when the operating system has no `ping` command."""


@dataclass
class Host:
    """One line of the inventory: a name, an IPv4 address and ports to test."""

    name: str
    ip: str
    ports: list[int] = field(default_factory=list)


@dataclass
class PortResult:
    """Result of one TCP port check."""

    port: int
    open: bool
    connect_ms: Optional[float] = None


@dataclass
class HostResult:
    """Everything we learned about one host."""

    name: str
    ip: str
    status: str
    reason: str
    ping_ok: bool
    avg_latency_ms: Optional[float]
    ports: list[PortResult] = field(default_factory=list)


# --------------------------------------------------------------------------
# Inventory loading
# --------------------------------------------------------------------------
def load_inventory(path: Path) -> list[Host]:
    """Read and validate the YAML inventory file."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except FileNotFoundError as exc:
        raise InventoryError(f"inventory file not found: {path}") from exc
    except yaml.YAMLError as exc:
        raise InventoryError(f"inventory is not valid YAML: {exc}") from exc

    if not isinstance(data, dict) or not isinstance(data.get("hosts"), list):
        raise InventoryError("inventory must contain a top-level 'hosts:' list")

    hosts: list[Host] = []
    seen: set[str] = set()
    for index, entry in enumerate(data["hosts"], start=1):
        where = f"host #{index}"
        if not isinstance(entry, dict):
            raise InventoryError(f"{where}: must be a mapping with name/ip/ports")
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            raise InventoryError(f"{where}: 'name' is required")
        if name in seen:
            raise InventoryError(f"{where}: duplicate name '{name}'")
        seen.add(name)

        # Validating the address matters: it is passed to the `ping` command,
        # so we only ever allow a real IPv4 address (never free text).
        try:
            ip = str(ipaddress.IPv4Address(str(entry.get("ip"))))
        except ipaddress.AddressValueError as exc:
            raise InventoryError(f"{name}: invalid IPv4 address '{entry.get('ip')}'") from exc

        ports = entry.get("ports") or []
        if not isinstance(ports, list):
            raise InventoryError(f"{name}: 'ports' must be a list of numbers")
        for port in ports:
            if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
                raise InventoryError(f"{name}: invalid port '{port}' (use 1-65535)")
        hosts.append(Host(name=name, ip=ip, ports=list(ports)))
    return hosts


# --------------------------------------------------------------------------
# Network checks
# --------------------------------------------------------------------------
def build_ping_command(ip: str, count: int, timeout: float, system: str) -> list[str]:
    """Return the ping command line for this OS.

    Windows, Linux and macOS use different flags for "how many" and "how long
    to wait", so we pick the right ones for each.
    """
    if system == "Windows":
        # -n = count, -w = wait time in milliseconds
        return ["ping", "-n", str(count), "-w", str(int(timeout * 1000)), ip]
    if system == "Darwin":
        # macOS: -c = count, -W = wait time in milliseconds
        return ["ping", "-c", str(count), "-W", str(int(timeout * 1000)), ip]
    # Linux: -c = count, -W = wait time in whole seconds
    return ["ping", "-c", str(count), "-W", str(max(1, math.ceil(timeout))), ip]


def parse_latencies(output: str) -> list[float]:
    """Pull every 'time=12.3 ms' value out of ping's text output.

    Windows prints 'time<1ms' for very fast replies; we count that as 1 ms.
    """
    pattern = re.compile(r"time\s*[=<]\s*([\d.]+)\s*ms", re.IGNORECASE)
    return [float(value) for value in pattern.findall(output)]


def ping_host(ip: str, count: int, timeout: float) -> tuple[bool, Optional[float]]:
    """Ping a host. Returns (reachable, average latency in ms or None)."""
    command = build_ping_command(ip, count, timeout, platform.system())
    try:
        # No shell=True: the arguments are passed as a list, so nothing in
        # `ip` can be interpreted as a shell command.
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=count * (timeout + 1) + 2,
            check=False,
        )
    except FileNotFoundError as exc:
        raise PingUnavailableError("the 'ping' command was not found on this system") from exc
    except subprocess.TimeoutExpired:
        return False, None

    # We decide success from the replies we can parse, not the exit code,
    # because Windows returns 0 even for "Destination host unreachable".
    latencies = parse_latencies(completed.stdout)
    if not latencies:
        return False, None
    return True, round(sum(latencies) / len(latencies), 2)


def check_port(ip: str, port: int, timeout: float) -> PortResult:
    """Try a TCP connection. A completed connection means the port is open."""
    start = time.perf_counter()
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            elapsed = (time.perf_counter() - start) * 1000
            return PortResult(port=port, open=True, connect_ms=round(elapsed, 2))
    except OSError:
        # Refused, timed out, unreachable... all mean "not usable".
        return PortResult(port=port, open=False)


def classify(
    ping_ok: bool,
    avg_latency: Optional[float],
    ports: list[PortResult],
    latency_warn_ms: float,
) -> tuple[str, str]:
    """Turn raw results into a status and a one-line reason.

    UP        reachable, every port open, latency below the warning level
    DEGRADED  something works but not everything (slow, a closed port, or
              ping blocked while ports still answer)
    DOWN      nothing answers at all
    """
    open_ports = [p for p in ports if p.open]
    closed_ports = [p for p in ports if not p.open]

    if not ping_ok and not open_ports:
        return DOWN, "no ping reply and no open ports"

    problems: list[str] = []
    if not ping_ok:
        problems.append("no ping reply (ICMP blocked?) but ports answer")
    if avg_latency is not None and avg_latency > latency_warn_ms:
        problems.append(f"high latency {avg_latency} ms (limit {latency_warn_ms:g} ms)")
    if closed_ports:
        listed = ", ".join(str(p.port) for p in closed_ports)
        problems.append(f"closed port(s): {listed}")

    if problems:
        return DEGRADED, "; ".join(problems)
    return UP, "all checks passed"


def check_host(host: Host, count: int, timeout: float, latency_warn_ms: float) -> HostResult:
    """Run all checks for one host."""
    ping_ok, avg = ping_host(host.ip, count, timeout)
    port_results = [check_port(host.ip, port, timeout) for port in host.ports]
    status, reason = classify(ping_ok, avg, port_results, latency_warn_ms)
    return HostResult(
        name=host.name,
        ip=host.ip,
        status=status,
        reason=reason,
        ping_ok=ping_ok,
        avg_latency_ms=avg,
        ports=port_results,
    )


def run_checks(
    hosts: list[Host],
    count: int,
    timeout: float,
    latency_warn_ms: float,
    workers: int,
) -> list[HostResult]:
    """Check all hosts at the same time using a pool of worker threads.

    Threads suit this job because each check mostly waits on the network.
    Results come back in the same order as the inventory.
    """
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        return list(pool.map(lambda h: check_host(h, count, timeout, latency_warn_ms), hosts))


# --------------------------------------------------------------------------
# Output: terminal table, JSON and Markdown reports
# --------------------------------------------------------------------------
def summarise(results: list[HostResult]) -> dict[str, int]:
    """Count how many hosts are in each status."""
    return {
        "total": len(results),
        "up": sum(r.status == UP for r in results),
        "degraded": sum(r.status == DEGRADED for r in results),
        "down": sum(r.status == DOWN for r in results),
    }


def format_ports(result: HostResult) -> str:
    """Short text like '80:open 443:closed' (or '-' when no ports are checked)."""
    if not result.ports:
        return "-"
    return " ".join(f"{p.port}:{'open' if p.open else 'closed'}" for p in result.ports)


def format_latency(result: HostResult) -> str:
    return "-" if result.avg_latency_ms is None else f"{result.avg_latency_ms:.1f} ms"


def render_table(results: list[HostResult], use_colour: bool) -> str:
    """Build the text table shown in the terminal."""
    headers = ["HOST", "IP", "STATUS", "LATENCY", "PORTS", "DETAIL"]
    rows = [
        [r.name, r.ip, r.status, format_latency(r), format_ports(r), r.reason] for r in results
    ]
    widths = [max(len(str(row[i])) for row in [headers] + rows) for i in range(len(headers))]

    def line(cells: list[str]) -> str:
        padded = []
        for i, cell in enumerate(cells):
            text = str(cell).ljust(widths[i])  # pad BEFORE colouring so columns line up
            if use_colour and i == 2 and cell in COLOURS:
                text = f"{COLOURS[cell]}{text}{RESET}"
            padded.append(text)
        return "  ".join(padded)

    separator = "  ".join("-" * w for w in widths)
    body = [line(headers), separator] + [line(row) for row in rows]
    counts = summarise(results)
    body.append(separator)
    body.append(
        f"{counts['total']} hosts: {counts['up']} UP, "
        f"{counts['degraded']} DEGRADED, {counts['down']} DOWN"
    )
    return "\n".join(body)


def write_json_report(results: list[HostResult], path: Path, generated_at: str) -> None:
    payload = {
        "generated_at": generated_at,
        "summary": summarise(results),
        "hosts": [asdict(r) for r in results],
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def write_markdown_report(results: list[HostResult], path: Path, generated_at: str) -> None:
    counts = summarise(results)
    lines = [
        "# Network status report",
        "",
        f"Generated: {generated_at}",
        "",
        f"**{counts['total']} hosts:** {counts['up']} UP, "
        f"{counts['degraded']} DEGRADED, {counts['down']} DOWN",
        "",
        "| Host | IP | Status | Avg latency | Ports | Detail |",
        "|------|----|--------|-------------|-------|--------|",
    ]
    for r in results:
        lines.append(
            f"| {r.name} | {r.ip} | {r.status} | {format_latency(r)} | "
            f"{format_ports(r)} | {r.reason} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------
def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check host reachability, open ports and latency; write a status report."
    )
    parser.add_argument("--inventory", default="inventory.yaml", help="YAML inventory file")
    parser.add_argument("--timeout", type=float, default=2.0, help="seconds to wait per check")
    parser.add_argument("--output", default=".", help="folder for report.json and report.md")
    parser.add_argument("--count", type=int, default=3, help="pings per host (default 3)")
    parser.add_argument(
        "--latency-warn",
        type=float,
        default=DEFAULT_LATENCY_WARN_MS,
        help="average latency (ms) above which a host is DEGRADED",
    )
    parser.add_argument("--workers", type=int, default=20, help="hosts checked at once")
    parser.add_argument("--no-colour", "--no-color", action="store_true", dest="no_colour")
    args = parser.parse_args(argv)
    if args.timeout <= 0 or args.count < 1 or args.workers < 1:
        parser.error("--timeout must be > 0, --count and --workers must be >= 1")
    return args


def colour_enabled(no_colour_flag: bool) -> bool:
    """Colour only when writing to a real terminal and nobody asked us not to."""
    if no_colour_flag or os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return False
    if platform.system() == "Windows":
        os.system("")  # tiny trick that switches on ANSI colours in Windows terminals
    return True


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    try:
        hosts = load_inventory(Path(args.inventory))
        results = run_checks(hosts, args.count, args.timeout, args.latency_warn, args.workers)
    except (InventoryError, PingUnavailableError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(render_table(results, colour_enabled(args.no_colour)))

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    write_json_report(results, out_dir / "report.json", generated_at)
    write_markdown_report(results, out_dir / "report.md", generated_at)
    print(f"\nWrote {out_dir / 'report.json'} and {out_dir / 'report.md'}")

    counts = summarise(results)
    if counts["down"]:
        return 2
    if counts["degraded"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
