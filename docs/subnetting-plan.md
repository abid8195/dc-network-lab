# Subnetting plan

The whole lab lives inside **10.10.0.0/16** (65,534 usable addresses). Instead of one big flat network, it is cut into four VLAN-sized blocks, each sized for what it holds. The third octet matches the VLAN ID (`10.10.<VLAN>.0`), so you can read the VLAN straight from an address.

## Summary

| VLAN | Name | Purpose | Network | Mask | Prefix | Gateway | Usable range | Broadcast | Usable hosts |
|------|------|---------|---------|------|--------|---------|--------------|-----------|--------------|
| 10 | SERVERS | DNS, web, app clients | 10.10.10.0 | 255.255.255.0 | /24 | 10.10.10.1 | 10.10.10.1 - 10.10.10.254 | 10.10.10.255 | 254 |
| 20 | STORAGE | Storage servers and clients | 10.10.20.0 | 255.255.255.192 | /26 | 10.10.20.1 | 10.10.20.1 - 10.10.20.62 | 10.10.20.63 | 62 |
| 30 | MANAGEMENT | Switch management, admin PC | 10.10.30.0 | 255.255.255.224 | /27 | 10.10.30.1 | 10.10.30.1 - 10.10.30.30 | 10.10.30.31 | 30 |
| 99 | NATIVE-UNUSED | Native VLAN on trunks, parking VLAN for unused ports | 10.10.99.0 (reserved) | 255.255.255.0 | /24 | none (no L3 interface) | no hosts | n/a | 0 |

VLAN 99 carries **no IP traffic**. It is the trunk's native VLAN and the place unused (shut down) ports are parked, so an untagged frame or a rogue device plugged into an idle port can never land in VLAN 1 or in a real VLAN. The `/24` is only a reserved block so nothing else is ever planned there.

## The working

Method for every subnet: **host bits = 32 - prefix**, **block size = 2^host bits**, **usable hosts = block size - 2** (minus the network and broadcast addresses). The network address is the first address in the block, the broadcast is the last.

### VLAN 10: /24
- Prefix 24 -> mask bits `11111111.11111111.11111111.00000000` = **255.255.255.0**
- Host bits = 32 - 24 = 8 -> block size = 2^8 = **256**
- Usable hosts = 256 - 2 = **254**
- Network = 10.10.10.**0**; broadcast = 10.10.10.0 + 255 = 10.10.10.**255**
- Usable range = 10.10.10.**1** to 10.10.10.**254**; gateway = first usable (.1)

### VLAN 20: /26
- Prefix 26 -> `11111111.11111111.11111111.11000000`; last octet = 128 + 64 = 192 -> **255.255.255.192**
- Host bits = 32 - 26 = 6 -> block size = 2^6 = **64**
- Usable hosts = 64 - 2 = **62**
- Network = 10.10.20.**0**; broadcast = 0 + 64 - 1 = 10.10.20.**63**
- Usable range = 10.10.20.**1** to 10.10.20.**62**; gateway = .1
- The next /26 in this /24 would start at 10.10.20.64 (room to grow: .64, .128, .192).

### VLAN 30: /27
- Prefix 27 -> `11111111.11111111.11111111.11100000`; last octet = 128 + 64 + 32 = 224 -> **255.255.255.224**
- Host bits = 32 - 27 = 5 -> block size = 2^5 = **32**
- Usable hosts = 32 - 2 = **30**
- Network = 10.10.30.**0**; broadcast = 0 + 32 - 1 = 10.10.30.**31**
- Usable range = 10.10.30.**1** to 10.10.30.**30**; gateway = .1

### Why these sizes?
| VLAN | Need | Choice |
|------|------|--------|
| Servers | up to ~200 servers and clients, room to grow | /24 (254) |
| Storage | a handful of storage nodes plus clients | /26 (62) - 4x smaller than a /24 and still plenty |
| Management | a few switches, routers and admin PCs | /27 (30) - small on purpose, a small attack surface |

Right-sizing keeps broadcast domains small and makes firewall/ACL rules tidy. Everything above 10.10.99.0 and the unused parts of 10.10.0.0/16 stay free for future VLANs.

## Address allocation inside each VLAN

The first addresses are kept out of the DHCP pool for **static** devices (gateway, servers, switches). DHCP hands out the rest. The router enforces this with `ip dhcp excluded-address`.

| VLAN | Static / excluded from DHCP | DHCP pool (leases) | Pool size |
|------|------------------------------|--------------------|-----------|
| 10 | 10.10.10.1 - 10.10.10.20 | 10.10.10.21 - 10.10.10.254 | 234 |
| 20 | 10.10.20.1 - 10.10.20.10 | 10.10.20.11 - 10.10.20.62 | 52 |
| 30 | 10.10.30.1 - 10.10.30.10 | 10.10.30.11 - 10.10.30.30 | 20 |

### Static assignments

| Device | Role | VLAN | Address | DNS name |
|--------|------|------|---------|----------|
| R1 (Gi0/0.10) | Gateway for VLAN 10 | 10 | 10.10.10.1 | gw-servers.lab.local |
| R1 (Gi0/0.20) | Gateway for VLAN 20 | 20 | 10.10.20.1 | gw-storage.lab.local |
| R1 (Gi0/0.30) | Gateway for VLAN 30 | 30 | 10.10.30.1 | r1.lab.local |
| dns-srv | DNS server | 10 | 10.10.10.10 | dns-srv.lab.local |
| web-srv | Web server | 10 | 10.10.10.11 | web-srv.lab.local |
| storage-srv | Storage server | 20 | 10.10.20.10 | storage-srv.lab.local |
| SW1 (SVI VLAN 30) | Switch management | 30 | 10.10.30.2 | sw1.lab.local |
| SW2 (SVI VLAN 30) | Switch management | 30 | 10.10.30.3 | sw2.lab.local |

DHCP clients (`pc-app1`, `pc-stor1`, `mgmt-pc1`) get addresses from the pools above.

## Quick self-check
- Do the blocks overlap? 10.10.10.0/24, 10.10.20.0/26, 10.10.30.0/27 and 10.10.99.0/24 - no, each sits in its own third octet.
- Is every gateway inside its own block and outside the DHCP pool? Yes (.1, excluded).
- Is the largest address in each block the broadcast? .255, .63, .31 - yes.
