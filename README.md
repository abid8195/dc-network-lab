# dc-network-lab

[![CI](https://github.com/abid8195/dc-network-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/abid8195/dc-network-lab/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.9%2B-3776AB)
![Cisco Packet Tracer](https://img.shields.io/badge/Cisco-Packet%20Tracer%208-1BA0D7)
![License](https://img.shields.io/badge/license-MIT-blue)

A small **data-centre-style network** designed and simulated in **Cisco Packet Tracer** (VLANs, inter-VLAN routing, a documented subnetting plan, DHCP and DNS), plus a **Python monitoring tool** that checks host reachability, open ports and latency and outputs a status report, and a **troubleshooting playbook**.

## Contents

- [Topology](#topology)
- [Design decisions](#design-decisions)
- [Repository layout](#repository-layout)
- [How to open and test the lab](#how-to-open-and-test-the-lab)
- [The netcheck tool](#the-netcheck-tool)
- [Sample output](#sample-output)
- [Troubleshooting playbook](#troubleshooting-playbook)
- [What I learned](#what-i-learned)

## Topology

```mermaid
flowchart TB
    R1["R1 - Cisco 2911<br/>router-on-a-stick<br/>Gi0/0.10 10.10.10.1/24<br/>Gi0/0.20 10.10.20.1/26<br/>Gi0/0.30 10.10.30.1/27<br/>DHCP for all VLANs"]

    SW1["SW1 - 2960<br/>mgmt 10.10.30.2"]
    SW2["SW2 - 2960<br/>mgmt 10.10.30.3"]

    R1 ---|"Gi0/0 - Gi0/1<br/>802.1Q trunk, native 99"| SW1
    SW1 ---|"Gi0/2 - Gi0/1<br/>802.1Q trunk, native 99"| SW2

    DNS["dns-srv<br/>VLAN 10<br/>10.10.10.10<br/>DNS"]
    WEB["web-srv<br/>VLAN 10<br/>10.10.10.11<br/>HTTP/HTTPS"]
    MGMT["mgmt-pc1<br/>VLAN 30<br/>DHCP"]
    STO["storage-srv<br/>VLAN 20<br/>10.10.20.10<br/>HTTP"]
    PCS["pc-stor1<br/>VLAN 20<br/>DHCP"]
    PCA["pc-app1<br/>VLAN 10<br/>DHCP"]

    SW1 --- DNS
    SW1 --- WEB
    SW1 --- MGMT
    SW2 --- STO
    SW2 --- PCS
    SW2 --- PCA
```

| VLAN | Name | Subnet | Gateway |
|------|------|--------|---------|
| 10 | SERVERS | 10.10.10.0/24 | 10.10.10.1 |
| 20 | STORAGE | 10.10.20.0/26 | 10.10.20.1 |
| 30 | MANAGEMENT | 10.10.30.0/27 | 10.10.30.1 |
| 99 | NATIVE-UNUSED | 10.10.99.0/24 reserved, no IP traffic | none |

Full tables and the working: [docs/subnetting-plan.md](docs/subnetting-plan.md).

## Design decisions

| Decision | Why |
|----------|-----|
| **One /16 split into right-sized subnets** (/24, /26, /27) | Small broadcast domains, no wasted space, and room to add VLANs later. The third octet equals the VLAN ID so an address tells you its VLAN. |
| **Separate VLANs for servers, storage and management** | Isolation: traffic between them must cross the router, where it can be filtered later (ACLs). Management is the smallest and most restricted. |
| **Router-on-a-stick** | One router link carries all VLANs through sub-interfaces. Cheap and perfect for a small lab. The trade-off is that the single link is a bottleneck; a Layer-3 switch would remove it. |
| **VLAN 99 as native VLAN and parking VLAN** | Untagged traffic and idle ports never touch a real VLAN or VLAN 1. |
| **Trunks allow only VLANs 10, 20, 30, 99** | Limits what can cross a trunk (least privilege). |
| **Unused ports shut down and described `UNUSED`** | Nobody can plug in and get network access. |
| **DHCP on the router with excluded ranges** | The first addresses of each subnet are reserved for gateways, servers and switches, so they never collide with leases. |
| **DNS server in the Servers VLAN** | Every VLAN reaches it through the router; DHCP hands out `10.10.10.10` and `lab.local`. |
| **Static IPs for infrastructure, DHCP for clients** | Servers and switches must be predictable; clients are interchangeable. |
| **No passwords in the configs** | This is a lab; add `enable secret` and SSH yourself on anything real. |

## Repository layout

```
dc-network-lab/
├── README.md
├── LICENSE                     # MIT
├── lab/
│   └── dc-network-lab.pkt      # the Packet Tracer file (see "How to open")
├── configs/
│   ├── access-sw1.txt          # SW1: VLANs, access ports, trunks, unused ports shut
│   ├── access-sw2.txt          # SW2: same
│   ├── router-r1.txt           # R1: sub-interfaces + DHCP pools
│   └── dns-server.md           # DNS A records + server settings (GUI-configured)
├── docs/
│   ├── subnetting-plan.md      # addressing plan with the working shown
│   ├── build-guide.md          # click-by-click build + verification commands
│   └── troubleshooting-playbook.md
├── tool/
│   ├── netcheck.py             # the monitoring tool
│   ├── inventory.yaml          # the lab's hosts
│   ├── inventory.localhost.yaml# demo that needs no Packet Tracer
│   ├── requirements.txt
│   └── tests/test_netcheck.py  # pytest, all network calls mocked
└── .github/workflows/ci.yml    # flake8 + pytest
```

## How to open and test the lab

1. Install **Cisco Packet Tracer 8.x** (free with a Cisco Networking Academy account).
2. Open `lab/dc-network-lab.pkt`. If you want to rebuild it yourself, follow [docs/build-guide.md](docs/build-guide.md) (about 30-40 minutes; all configs are copy-paste).
3. Wait for the links to turn green, then run the checks. Key ones:

| What | Where / command | Expected |
|------|-----------------|----------|
| VLANs exist | `SW1# show vlan brief` | VLANs 10, 20, 30, 99; ports in the right VLAN |
| Trunks | `SW1# show interfaces trunk` | Gi0/1, Gi0/2 trunking, native 99, allowed 10,20,30,99 |
| Router interfaces | `R1# show ip interface brief` | `Gi0/0.10`, `.20`, `.30` up/up with the gateway IPs |
| DHCP | `R1# show ip dhcp binding` | a lease for each DHCP client |
| Inter-VLAN routing | `pc-app1> ping 10.10.20.10` | replies (VLAN 10 to VLAN 20) |
| DNS | `pc-app1> nslookup web-srv.lab.local` | `10.10.10.11` |
| Web | PC Web Browser: `web-srv.lab.local` | page loads |

All verification commands with expected output are in the build guide.

> **Packet Tracer limits what Python can do:** Packet Tracer devices live inside its simulator, so a program on your computer cannot ping them. The tool is meant for real or virtual networks that use this addressing plan (for example the same design in GNS3, EVE-NG or physical gear), and it has a localhost demo so you can run it anywhere right now.

## The netcheck tool

`tool/netcheck.py` reads `inventory.yaml` (name, IP, ports) and, for every host **at the same time** (thread pool):

- pings it with the system `ping` command (works on Linux, macOS and Windows) and averages the latency,
- opens a TCP connection to each listed port, with a timeout,
- decides a status: **UP** (everything fine), **DEGRADED** (reachable but a port is closed, latency is high, or ping is blocked), or **DOWN** (nothing answers),
- prints a colour table and writes `report.json` and `report.md`.

```bash
cd tool
python3 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Demo that needs no Packet Tracer: start a test web server in a second terminal first
python3 -m http.server 8000 --bind 127.0.0.1
python netcheck.py --inventory inventory.localhost.yaml --output demo-report

# Check the lab network (from a machine that can reach it)
python netcheck.py --inventory inventory.yaml --timeout 2 --output reports

# Tests and style
pytest -q
flake8 .
```

| Flag | Default | Meaning |
|------|---------|---------|
| `--inventory` | `inventory.yaml` | hosts file |
| `--timeout` | `2` | seconds to wait per ping / port |
| `--output` | `.` | folder for `report.json` and `report.md` |
| `--count` | `3` | pings per host (averaged) |
| `--latency-warn` | `100` | average ms above which a host is DEGRADED |
| `--workers` | `20` | hosts checked at once |
| `--no-colour` | off | plain text (also automatic when piped or `NO_COLOR` is set) |

Exit code: `0` all UP, `1` something DEGRADED, `2` something DOWN or a configuration error, so it can be used in scripts and cron jobs.

Inventory format:

```yaml
hosts:
  - name: web-srv
    ip: 10.10.10.11
    ports: [80, 443]
```

The IP must be a valid IPv4 address (it is validated before it is ever passed to `ping`), and the tests mock every network call so no packets are sent in CI.

## Sample output

### Real run of the localhost demo

Captured on Linux with `python3 -m http.server 8000` running. *Note: the network this was captured on answered pings for the reserved test address `192.0.2.1`, so the last row shows DEGRADED. On a normal network that row is DOWN.*

```text
$ python netcheck.py --inventory inventory.localhost.yaml --output demo-report --timeout 1 --count 2
HOST                 IP         STATUS    LATENCY  PORTS               DETAIL
-------------------  ---------  --------  -------  ------------------  ------------------
localhost-web        127.0.0.1  UP        0.0 ms   8000:open           all checks passed
localhost-closed     127.0.0.1  DEGRADED  0.1 ms   8000:open 9:closed  closed port(s): 9
unreachable-example  192.0.2.1  DEGRADED  0.3 ms   80:closed           closed port(s): 80
-------------------  ---------  --------  -------  ------------------  ------------------
3 hosts: 1 UP, 2 DEGRADED, 0 DOWN

Wrote demo-report/report.json and demo-report/report.md
```

`report.md`:

```markdown
# Network status report

**3 hosts:** 1 UP, 2 DEGRADED, 0 DOWN

| Host | IP | Status | Avg latency | Ports | Detail |
|------|----|--------|-------------|-------|--------|
| localhost-web | 127.0.0.1 | UP | 0.0 ms | 8000:open | all checks passed |
| localhost-closed | 127.0.0.1 | DEGRADED | 0.1 ms | 8000:open 9:closed | closed port(s): 9 |
| unreachable-example | 192.0.2.1 | DEGRADED | 0.3 ms | 80:closed | closed port(s): 80 |
```

### Illustrative output for the lab inventory (formatted by hand, not a captured run)

```text
HOST                IP           STATUS    LATENCY  PORTS               DETAIL
------------------  -----------  --------  -------  ------------------  -----------------------------------
r1-gateway-servers  10.10.10.1   UP        1.2 ms   -                   all checks passed
dns-srv             10.10.10.10  UP        1.8 ms   53:open             all checks passed
web-srv             10.10.10.11  DEGRADED  1.9 ms   80:open 443:closed  closed port(s): 443
storage-srv         10.10.20.10  DOWN      -        80:closed           no ping reply and no open ports
```

## Troubleshooting playbook

[docs/troubleshooting-playbook.md](docs/troubleshooting-playbook.md) works up the OSI model (layers 1-7) for: host cannot reach gateway, wrong VLAN, trunk not passing a VLAN, DHCP failure (169.254 address), DNS not resolving, port closed, high latency. Each has symptoms, commands, likely cause and fix.

## What I learned

> Draft notes: edit these so they describe what *you* actually ran into.

- **Subnetting is arithmetic you can show.** Host bits, block size and the `-2` for network and broadcast turn "/26" into a number you can defend. Writing the working out made mistakes obvious.
- **A trunk only carries VLANs that exist and are allowed on both ends.** Most "one VLAN is broken across switches" problems are a missing VLAN, an allowed-list gap or a native VLAN mismatch.
- **Router-on-a-stick is simple but shares one link.** All inter-VLAN traffic crosses Gi0/0 twice, which is why a Layer-3 switch is the next step.
- **DHCP depends on layers 1 and 2.** A `169.254` address usually means the broadcast never reached the router, not that DHCP is misconfigured.
- **Exclude addresses before you create pools,** otherwise DHCP can hand out the gateway or a server's address.
- **Troubleshoot bottom-up.** Checking the cable and VLAN before DNS saves time.
- **Refused vs timed out** tell you different things: a refused port means a reachable host with nothing listening; a timeout points to a firewall or routing.
- **Testing network code without a network:** mocking `subprocess` and `socket` made the tool testable and let CI run without sending packets. Windows `ping` returns exit code 0 even for "unreachable", so I judge success from the replies, not the exit code.
- **Validate inputs before they reach a command.** IPs from the inventory are parsed as IPv4 addresses and `ping` runs without a shell.

## License

[MIT](LICENSE)
