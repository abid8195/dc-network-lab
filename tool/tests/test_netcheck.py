"""Unit tests for netcheck. Every network call is mocked: no packets are sent."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

import netcheck
from netcheck import DEGRADED, DOWN, UP, Host, HostResult, PortResult

LINUX_PING_OK = """PING 10.0.0.1 (10.0.0.1) 56(84) bytes of data.
64 bytes from 10.0.0.1: icmp_seq=1 ttl=64 time=1.50 ms
64 bytes from 10.0.0.1: icmp_seq=2 ttl=64 time=2.50 ms
"""
WINDOWS_PING_OK = (
    "Reply from 10.0.0.1: bytes=32 time<1ms TTL=64\n"
    "Reply from 10.0.0.1: bytes=32 time=3ms TTL=64\n"
)
WINDOWS_UNREACHABLE = "Reply from 10.0.0.9: Destination host unreachable.\n"


def write_inventory(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "inv.yaml"
    path.write_text(text, encoding="utf-8")
    return path


# ---------------------------------------------------------------- inventory
def test_load_inventory_valid(tmp_path):
    path = write_inventory(
        tmp_path,
        "hosts:\n  - {name: a, ip: 10.0.0.1, ports: [80, 443]}\n  - {name: b, ip: 10.0.0.2}\n",
    )
    hosts = netcheck.load_inventory(path)
    assert hosts == [Host("a", "10.0.0.1", [80, 443]), Host("b", "10.0.0.2", [])]


@pytest.mark.parametrize(
    "text, message",
    [
        ("hosts: nope\n", "top-level 'hosts:'"),
        ("hosts:\n  - {ip: 10.0.0.1}\n", "'name' is required"),
        ("hosts:\n  - {name: a, ip: not-an-ip}\n", "invalid IPv4"),
        ("hosts:\n  - {name: a, ip: '-c 1000 8.8.8.8'}\n", "invalid IPv4"),  # injection attempt
        ("hosts:\n  - {name: a, ip: 10.0.0.1, ports: [70000]}\n", "invalid port"),
        ("hosts:\n  - {name: a, ip: 10.0.0.1, ports: 80}\n", "must be a list"),
        ("hosts:\n  - {name: a, ip: 10.0.0.1}\n  - {name: a, ip: 10.0.0.2}\n", "duplicate"),
    ],
)
def test_load_inventory_rejects_bad_input(tmp_path, text, message):
    with pytest.raises(netcheck.InventoryError, match=message):
        netcheck.load_inventory(write_inventory(tmp_path, text))


def test_load_inventory_missing_file(tmp_path):
    with pytest.raises(netcheck.InventoryError, match="not found"):
        netcheck.load_inventory(tmp_path / "missing.yaml")


# ------------------------------------------------------------------- ping
@pytest.mark.parametrize(
    "system, expected",
    [
        ("Windows", ["ping", "-n", "3", "-w", "2000", "10.0.0.1"]),
        ("Darwin", ["ping", "-c", "3", "-W", "2000", "10.0.0.1"]),
        ("Linux", ["ping", "-c", "3", "-W", "2", "10.0.0.1"]),
    ],
)
def test_build_ping_command_per_os(system, expected):
    assert netcheck.build_ping_command("10.0.0.1", 3, 2.0, system) == expected


def test_parse_latencies_linux_and_windows():
    assert netcheck.parse_latencies(LINUX_PING_OK) == [1.5, 2.5]
    assert netcheck.parse_latencies(WINDOWS_PING_OK) == [1.0, 3.0]
    assert netcheck.parse_latencies(WINDOWS_UNREACHABLE) == []


def test_ping_host_success_averages_latency():
    fake = SimpleNamespace(stdout=LINUX_PING_OK, returncode=0)
    with mock.patch("netcheck.subprocess.run", return_value=fake):
        assert netcheck.ping_host("10.0.0.1", 2, 1.0) == (True, 2.0)


def test_ping_host_unreachable_even_with_exit_code_zero():
    """Windows exits 0 on 'unreachable', so we must rely on parsed replies."""
    fake = SimpleNamespace(stdout=WINDOWS_UNREACHABLE, returncode=0)
    with mock.patch("netcheck.subprocess.run", return_value=fake):
        assert netcheck.ping_host("10.0.0.9", 1, 1.0) == (False, None)


def test_ping_host_timeout():
    with mock.patch("netcheck.subprocess.run", side_effect=subprocess.TimeoutExpired("ping", 1)):
        assert netcheck.ping_host("10.0.0.1", 1, 1.0) == (False, None)


def test_ping_host_missing_command():
    with mock.patch("netcheck.subprocess.run", side_effect=FileNotFoundError):
        with pytest.raises(netcheck.PingUnavailableError):
            netcheck.ping_host("10.0.0.1", 1, 1.0)


def test_ping_never_uses_a_shell():
    fake = SimpleNamespace(stdout=LINUX_PING_OK, returncode=0)
    with mock.patch("netcheck.subprocess.run", return_value=fake) as run:
        netcheck.ping_host("10.0.0.1", 1, 1.0)
    assert isinstance(run.call_args.args[0], list)
    assert not run.call_args.kwargs.get("shell", False)


# ------------------------------------------------------------------ ports
def test_check_port_open():
    with mock.patch("netcheck.socket.create_connection") as conn:
        result = netcheck.check_port("10.0.0.1", 80, 1.0)
    conn.assert_called_once_with(("10.0.0.1", 80), timeout=1.0)
    assert result.open is True and result.connect_ms is not None


@pytest.mark.parametrize("error", [ConnectionRefusedError, TimeoutError, OSError])
def test_check_port_closed(error):
    with mock.patch("netcheck.socket.create_connection", side_effect=error):
        assert netcheck.check_port("10.0.0.1", 80, 1.0) == PortResult(80, False)


# --------------------------------------------------------------- classify
OPEN = PortResult(80, True, 1.0)
CLOSED = PortResult(81, False)


@pytest.mark.parametrize(
    "ping_ok, latency, ports, expected",
    [
        (True, 5.0, [OPEN], UP),
        (True, 5.0, [], UP),
        (True, 250.0, [OPEN], DEGRADED),   # slow
        (True, 5.0, [OPEN, CLOSED], DEGRADED),  # one port closed
        (False, None, [OPEN], DEGRADED),   # ping blocked but service answers
        (False, None, [CLOSED], DOWN),
        (False, None, [], DOWN),
    ],
)
def test_classify(ping_ok, latency, ports, expected):
    status, reason = netcheck.classify(ping_ok, latency, ports, 100.0)
    assert status == expected
    assert reason


def test_classify_reason_names_closed_ports():
    _, reason = netcheck.classify(True, 5.0, [OPEN, CLOSED], 100.0)
    assert "81" in reason


# ------------------------------------------------------------- run_checks
def fake_ping(ip, count, timeout):
    return (False, None) if ip == "10.0.0.2" else (True, 5.0)


def test_run_checks_keeps_inventory_order_and_statuses():
    hosts = [Host("a", "10.0.0.1", [80]), Host("b", "10.0.0.2", []), Host("c", "10.0.0.3", [])]
    with mock.patch("netcheck.ping_host", side_effect=fake_ping), mock.patch(
        "netcheck.check_port", side_effect=lambda ip, port, t: PortResult(port, True, 1.0)
    ):
        results = netcheck.run_checks(hosts, 1, 1.0, 100.0, workers=3)
    assert [r.name for r in results] == ["a", "b", "c"]
    assert [r.status for r in results] == [UP, DOWN, UP]


# ---------------------------------------------------------------- reports
def sample_results() -> list[HostResult]:
    return [
        HostResult(
            "web", "10.0.0.1", UP, "all checks passed", True, 1.2, [PortResult(80, True, 1.0)]
        ),
        HostResult("old", "10.0.0.9", DOWN, "no ping reply and no open ports", False, None, []),
    ]


def test_summarise():
    assert netcheck.summarise(sample_results()) == {"total": 2, "up": 1, "degraded": 0, "down": 1}


def test_render_table_plain_and_coloured():
    plain = netcheck.render_table(sample_results(), use_colour=False)
    assert "\033[" not in plain
    assert "web" in plain and "80:open" in plain and "2 hosts: 1 UP, 0 DEGRADED, 1 DOWN" in plain
    coloured = netcheck.render_table(sample_results(), use_colour=True)
    assert netcheck.COLOURS[UP] in coloured and netcheck.COLOURS[DOWN] in coloured


def test_write_reports(tmp_path):
    results = sample_results()
    netcheck.write_json_report(results, tmp_path / "r.json", "now")
    netcheck.write_markdown_report(results, tmp_path / "r.md", "now")
    data = json.loads((tmp_path / "r.json").read_text())
    assert data["summary"]["down"] == 1 and data["hosts"][0]["name"] == "web"
    markdown = (tmp_path / "r.md").read_text()
    assert "| web | 10.0.0.1 | UP |" in markdown and "# Network status report" in markdown


# -------------------------------------------------------------------- CLI
@pytest.mark.parametrize(
    "ping_result, port_open, code",
    [((True, 1.0), True, 0), ((True, 1.0), False, 1), ((False, None), False, 2)],
)
def test_main_exit_codes_and_files(tmp_path, capsys, ping_result, port_open, code):
    inventory = write_inventory(tmp_path, "hosts:\n  - {name: a, ip: 10.0.0.1, ports: [80]}\n")
    out = tmp_path / "out"
    with mock.patch("netcheck.ping_host", return_value=ping_result), mock.patch(
        "netcheck.check_port", return_value=PortResult(80, port_open, 1.0 if port_open else None)
    ):
        exit_code = netcheck.main(
            ["--inventory", str(inventory), "--output", str(out), "--no-colour"]
        )
    assert exit_code == code
    assert (out / "report.json").exists() and (out / "report.md").exists()
    assert "1 hosts" in capsys.readouterr().out


def test_main_bad_inventory_returns_2(tmp_path, capsys):
    assert netcheck.main(["--inventory", str(tmp_path / "nope.yaml")]) == 2
    assert "error:" in capsys.readouterr().err


def test_main_rejects_bad_flags():
    with pytest.raises(SystemExit):
        netcheck.main(["--timeout", "0"])
