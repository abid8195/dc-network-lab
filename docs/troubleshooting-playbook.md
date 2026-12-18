# Troubleshooting playbook

Work **bottom-up through the OSI model**: if layer 1 is broken, nothing above it can work, so do not waste time on DNS when the cable is unplugged. Fix the lowest broken layer, then retest.

| OSI layer | What it is in this lab | Typical tools |
|-----------|------------------------|---------------|
| 1 Physical | cables, link lights, port up/down | link colour, `show interfaces status` |
| 2 Data link | VLANs, trunks, MAC addresses | `show vlan brief`, `show interfaces trunk`, `show mac address-table` |
| 3 Network | IP addresses, gateway, routing, DHCP | `ipconfig`, `ping`, `tracert`, `show ip interface brief` |
| 4 Transport | TCP/UDP ports | `netcheck.py`, `netstat`, `telnet host port` |
| 5-6 Session / presentation | (TLS, sessions) | browser errors, certificate warnings |
| 7 Application | DNS, DHCP, HTTP | `nslookup`, browser, `show ip dhcp binding` |

**Method:** 1) what exactly fails? 2) who is affected (one host, one VLAN, everyone)? 3) test from the bottom up 4) change **one** thing 5) retest 6) write down the cause and fix.

**Fast triage with the tool:** `python tool/netcheck.py --inventory tool/inventory.yaml` shows at a glance which hosts or ports are down, so you know where to start.

Commands marked *PC* are for the Packet Tracer PC **Desktop > Command Prompt**; *IOS* commands are for the router/switch CLI.

---

## 1. Host cannot reach its gateway
**Layers:** 1, 2, 3

**Symptoms**
- `ping 10.10.x.1` from the PC fails ("Request timed out" or "Destination host unreachable").
- The host can ping neighbours in its own VLAN but nothing else.

**Commands**
```
PC>   ipconfig /all                              # right IP, mask, gateway?
PC>   ping 10.10.10.1                            # the gateway
PC>   arp -a                                     # does the gateway have a MAC entry?
IOS:  show interfaces status                     # port connected? right VLAN?
IOS:  show interfaces trunk                      # is the uplink trunking?
R1#   show ip interface brief                    # sub-interface up/up with the right IP?
R1#   show running-config interface g0/0.10
```

**Likely causes**
1. Wrong gateway or mask on the host (for example a /24 mask in the /26 VLAN).
2. Cable in the wrong port or the port is shut down / `notconnect`.
3. Router sub-interface missing, shut down, or wrong `encapsulation dot1Q` ID.
4. The router's physical interface `Gi0/0` is `shutdown`.

**Fix**
- Correct the host IP/mask/gateway (or switch to DHCP).
- `interface <port>` > `no shutdown`; move the cable to the right port.
- On R1: `interface g0/0` > `no shutdown`; recreate the sub-interface with the right `encapsulation dot1Q <vlan>` and `ip address`.

---

## 2. Host is in the wrong VLAN
**Layer:** 2

**Symptoms**
- A PC gets an address from the wrong pool (for example `10.10.20.x` on a server port), or gets no address.
- It can talk to hosts in the wrong VLAN but not its intended neighbours.
- Servers "disappeared" after a cable was moved.

**Commands**
```
SW#  show vlan brief                             # which VLAN is each port in?
SW#  show interfaces fa0/3 switchport            # mode, access VLAN
SW#  show mac address-table                      # which port/VLAN learned the MAC?
SW#  show running-config interface fa0/3
```

**Likely causes**
- Port assigned to the wrong VLAN or left in VLAN 1/99.
- Port is still `shutdown` / parked as an unused port.
- Host moved to a different switch port.

**Fix**
```
SW(config)# interface fa0/3
SW(config-if)# description pc-app1 (VLAN 10)
SW(config-if)# switchport mode access
SW(config-if)# switchport access vlan 10
SW(config-if)# no shutdown
```
Renew the host's address afterwards (`ipconfig /renew` on the PC).

---

## 3. Trunk is not passing a VLAN
**Layer:** 2

**Symptoms**
- Hosts in one VLAN on **SW1** cannot reach hosts in the same VLAN on **SW2** (for example pc-app1 on SW2 cannot ping dns-srv on SW1), while other VLANs work.
- A whole VLAN has no DHCP or gateway access through the router.

**Commands**
```
SW#  show interfaces trunk                       # mode, native VLAN, allowed, forwarding
SW#  show interfaces gi0/1 switchport
SW#  show vlan brief                             # does the VLAN exist on BOTH switches?
SW#  show spanning-tree vlan 10                  # is the VLAN blocked or missing?
```

**Likely causes**
1. VLAN missing on one switch (a trunk only carries VLANs that exist on both ends).
2. VLAN not in the trunk's `allowed vlan` list.
3. Trunk not formed: one end is `access`, or the port is shut down.
4. **Native VLAN mismatch** (`99` on one end, `1` on the other) - often logged as a CDP/STP mismatch.

**Fix**
```
SW(config)# vlan 10
SW(config-vlan)# name SERVERS
SW(config)# interface gi0/2
SW(config-if)# switchport mode trunk
SW(config-if)# switchport trunk native vlan 99
SW(config-if)# switchport trunk allowed vlan 10,20,30,99
```
(Use `switchport trunk allowed vlan add 10` to add a VLAN without erasing the list.) Make both ends match, then recheck `show interfaces trunk`.

---

## 4. DHCP failure (169.254.x.x address)
**Layers:** 2, 3, 7

**Symptoms**
- `ipconfig` shows **169.254.x.x** (APIPA = "I asked for DHCP and nobody answered") and gateway `0.0.0.0`.
- Only DHCP clients are affected; static hosts work.

**Commands**
```
PC>   ipconfig /all                              # 169.254.x.x?
PC>   ipconfig /renew                            # ask again
R1#   show ip dhcp pool                          # pool exists, leases left?
R1#   show ip dhcp binding                       # is the client getting leases?
R1#   show ip dhcp conflict                      # addresses marked as conflicting
R1#   show running-config | section dhcp
R1#   show ip interface brief                    # gateway sub-interface up/up for that VLAN?
SW#   show vlan brief ; show interfaces trunk    # is the VLAN reaching the router?
```

**Likely causes**
1. Client is in a VLAN that is not trunked to the router, or the sub-interface is down (DHCP is requested by broadcast, so it only works if layer 2 and the sub-interface for that VLAN work).
2. **Pool is missing**, or its `network` line does not match the sub-interface subnet.
3. Pool exhausted (for example the small VLAN 30 pool has only 20 leases), or the excluded range swallowed it.
4. Address conflict.

**Fix**
- Fix layer 2 first (items 2 and 3 above), then:
```
R1(config)# ip dhcp pool SERVERS
R1(dhcp-config)# network 10.10.10.0 255.255.255.0
R1(dhcp-config)# default-router 10.10.10.1
R1(dhcp-config)# dns-server 10.10.10.10
R1# clear ip dhcp conflict *
R1# clear ip dhcp binding *       (frees leases in a lab)
PC> ipconfig /renew
```

---

## 5. DNS is not resolving
**Layer:** 7 (but it depends on 1-4)

**Symptoms**
- `ping 10.10.10.11` works but `ping web-srv.lab.local` says "Ping request could not find host".
- Browser shows a name-resolution error.

**Commands**
```
PC>   ipconfig /all                              # is the DNS server 10.10.10.10?
PC>   ping 10.10.10.10                           # can we even reach the DNS server?
PC>   nslookup web-srv.lab.local                 # does it answer?
PC>   nslookup web-srv.lab.local 10.10.10.10      # ask the server directly
dns-srv> Services > DNS                          # service ON? record exists, spelling?
python tool/netcheck.py                          # is dns-srv port 53 open?
```

**Likely causes**
1. Client has no / wrong DNS server (static config typo, or the DHCP pool lacks `dns-server`).
2. DNS server unreachable (routing, VLAN, gateway problem; fix layers 1-3 first).
3. DNS service switched **Off**, or the A record is missing or misspelt.
4. Used a short name instead of the full `name.lab.local` the record was created with.

**Fix**
- Add `dns-server 10.10.10.10` to the DHCP pool and renew, or correct the static DNS entry.
- On dns-srv: **Services > DNS > On**, add/fix the A record, **Add**/**Save**.
- Retest with the **exact** name from the record.

---

## 6. Port is closed (service unreachable)
**Layer:** 4 (and 7)

**Symptoms**
- Ping works but the web page does not load; `netcheck.py` shows `80:closed` and the host as **DEGRADED**.
- "Connection refused" or "connection timed out".

**Commands**
```
python tool/netcheck.py --inventory tool/inventory.yaml     # which port is closed?
PC>   ping 10.10.10.11                           # layer 3 is fine?
PC>   (Desktop > Web Browser) http://10.10.10.11 # by IP, rules out DNS
web-srv> Services > HTTP                         # is HTTP/HTTPS On?
# On a real Linux server:
ss -ltnp | grep :80                              # is anything listening?
sudo ufw status                                  # is a firewall blocking it?
```
- **Refused** (immediate failure) = host is reachable but nothing listens on that port, or the host actively rejects it.
- **Timed out** = a firewall/ACL is silently dropping packets, or routing is broken.

**Likely causes**
1. Service not started (HTTP **Off** in the server's Services tab).
2. Wrong port number tested.
3. An ACL or host firewall is blocking it.

**Fix**
- Turn the service on / start it, confirm the listening port, correct the port in `inventory.yaml`, or open it in the firewall.

---

## 7. High latency
**Layers:** 1, 2, 3 (and 4)

**Symptoms**
- Ping replies are slow or highly variable; `netcheck.py` shows `high latency` and the host is **DEGRADED**.
- Pages load slowly; occasional timeouts.

**Commands**
```
PC>   ping -n 20 10.10.20.10                     # (Linux/macOS: ping -c 20 ...) look at min/avg/max and loss
PC>   tracert 10.10.20.10                        # which hop is slow?
IOS:  show interfaces gi0/0                      # input/output errors, CRC, collisions, drops
IOS:  show interfaces status                     # speed/duplex mismatch? (half duplex = slow + collisions)
IOS:  show processes cpu | include CPU           # is the router/switch overloaded?
IOS:  show spanning-tree                         # a topology change or loop?
```

**Likely causes**
1. **Duplex or speed mismatch** (one end half, other full): errors and collisions.
2. Bad cable or port: CRC and input errors climbing.
3. A saturated link (router-on-a-stick means *all* inter-VLAN traffic shares one link on Gi0/0).
4. Layer 2 loop or broadcast storm; overloaded device CPU.

**Fix**
- Set speed/duplex to auto on both ends, or the same fixed values.
- Replace the cable or move to another port.
- For link saturation: use an EtherChannel or move to a Layer-3 switch with SVIs.
- Remove the loop (check STP; remove duplicate links).
- Raise `--latency-warn` only if the higher value is genuinely normal for that link.

---

## Quick reference: ping results

| Result | Meaning | Look at layer |
|--------|---------|---------------|
| Replies | Layers 1-3 fine | go up: 4 / 7 |
| `Request timed out` | Packet lost or reply blocked | routing/ACL/gateway (3), VLAN (2) |
| `Destination host unreachable` | No route / ARP failed | wrong gateway or VLAN (2-3) |
| Cannot ping gateway | Local problem | cable (1), VLAN (2), IP config (3) |
| Ping by IP ok, by name fails | Name resolution | DNS (7) |
| Name ok, web page fails | Service/port | transport 4 / application 7 |
