# Build guide: build the lab in Cisco Packet Tracer

Tested design for **Cisco Packet Tracer 8.x** (free from Cisco Networking Academy). Follow the steps in order. Time: about 30-40 minutes.

The device configs are in [`../configs/`](../configs/); the addressing is in [subnetting-plan.md](subnetting-plan.md).

## 0. What you will build

```
                         [ R1 2911 ]
                          Gi0/0 (sub-interfaces .10 .20 .30 .99)
                              |  trunk
                          Gi0/1
        Fa0/1 dns-srv --- [ SW1 2960 ] --- Fa0/10 mgmt-pc1
        Fa0/2 web-srv         Gi0/2
                              |  trunk
                          Gi0/1
     Fa0/1 storage-srv --- [ SW2 2960 ] --- Fa0/3 pc-app1
     Fa0/2 pc-stor1
```

## 1. Place the devices

1. Open Packet Tracer and choose **File > New**.
2. Bottom-left device palette: click **Network Devices** (the router icon), then **Routers**, and drag a **2911** onto the canvas.
3. Click **Switches** and drag two **2960** (model 2960-24TT) onto the canvas, one on each side below the router.
4. Click **End Devices** and drag **3 PCs** onto the canvas.
5. In **End Devices**, open the **Server** group (or use the "Server-PT" icon) and drag **3 Server-PT** onto the canvas.

## 2. Rename every device

Click a device, open the **Config** tab, and type the name in **Display Name** (then press Enter). Use exactly:

| Device | Display name |
|--------|--------------|
| Router | R1 |
| Switch 1 | SW1 |
| Switch 2 | SW2 |
| PC | mgmt-pc1, pc-app1, pc-stor1 |
| Server | dns-srv, web-srv, storage-srv |

(The router and switch hostnames are also set by the configs you paste later.)

## 3. Cable it

Click **Connections** (the lightning icon, bottom-left) and choose **Copper Straight-Through** (the solid black line) unless noted. Click the first device, choose the port from the list, then click the second device and choose its port.

| # | From | To | Cable |
|---|------|----|-------|
| 1 | R1 GigabitEthernet0/0 | SW1 GigabitEthernet0/1 | Straight-through |
| 2 | SW1 GigabitEthernet0/2 | SW2 GigabitEthernet0/1 | **Copper Cross-Over** |
| 3 | SW1 FastEthernet0/1 | dns-srv FastEthernet0 | Straight-through |
| 4 | SW1 FastEthernet0/2 | web-srv FastEthernet0 | Straight-through |
| 5 | SW1 FastEthernet0/10 | mgmt-pc1 FastEthernet0 | Straight-through |
| 6 | SW2 FastEthernet0/1 | storage-srv FastEthernet0 | Straight-through |
| 7 | SW2 FastEthernet0/2 | pc-stor1 FastEthernet0 | Straight-through |
| 8 | SW2 FastEthernet0/3 | pc-app1 FastEthernet0 | Straight-through |

Links show **red triangles** at first. They turn **green** after the devices have booted and you have applied the configs. Wait about 30 seconds (or click the fast-forward button at the bottom of the screen).

## 4. Paste the configs

Do the switches first, then the router.

For **SW1**:

1. Click **SW1**, open the **CLI** tab, press **Enter** until you see `Switch>`.
2. Open [`configs/access-sw1.txt`](../configs/access-sw1.txt) on your computer, select all, copy.
3. Click in the CLI window and paste (Ctrl+V, or right-click > Paste). The text starts with `enable` and `configure terminal`, so it just runs.
4. Wait until the prompt returns. Press **Enter** once more if it asks for the `startup-config` file name.

Repeat for **SW2** with [`configs/access-sw2.txt`](../configs/access-sw2.txt), and for **R1** with [`configs/router-r1.txt`](../configs/router-r1.txt).

> If Packet Tracer drops lines from a big paste, paste the file in two or three chunks, and check with `show running-config` at the end.

## 5. Configure the servers

Click each server, then **Desktop > IP Configuration** and set it to **Static**. Values are in [`configs/dns-server.md`](../configs/dns-server.md).

| Server | IPv4 | Mask | Gateway | DNS |
|--------|------|------|---------|-----|
| dns-srv | 10.10.10.10 | 255.255.255.0 | 10.10.10.1 | 10.10.10.10 |
| web-srv | 10.10.10.11 | 255.255.255.0 | 10.10.10.1 | 10.10.10.10 |
| storage-srv | 10.10.20.10 | 255.255.255.192 | 10.10.20.1 | 10.10.10.10 |

Then, for each service:

1. **dns-srv:** **Services > DNS**, set **DNS Service = On**, add the 8 A records from [`configs/dns-server.md`](../configs/dns-server.md).
2. **web-srv:** **Services > HTTP**, make sure **HTTP** and **HTTPS** are **On**.
3. **storage-srv:** **Services > HTTP**, make sure **HTTP** is **On**.

## 6. Configure the clients (DHCP)

For `mgmt-pc1`, `pc-app1` and `pc-stor1`: click the PC, **Desktop > IP Configuration**, choose **DHCP**. Wait a few seconds: it should show an address, mask, gateway and DNS server for its VLAN.

Expected leases (the first free address after the excluded range):

| Client | VLAN | Expected address |
|--------|------|------------------|
| pc-app1 | 10 | 10.10.10.21 |
| pc-stor1 | 20 | 10.10.20.11 |
| mgmt-pc1 | 30 | 10.10.30.11 |

(The exact numbers depend on the order the PCs ask; anything inside the pool is correct.)

## 7. Verify

### On R1 (CLI tab, privileged mode `R1#`)

```
R1# show ip interface brief
```
Expected: `GigabitEthernet0/0`, `.10`, `.20`, `.30` all **up/up**; `.99` has no IP; Gi0/1 and Gi0/2 are administratively down.
```
Interface              IP-Address      OK? Method Status                Protocol
GigabitEthernet0/0     unassigned      YES manual up                    up
GigabitEthernet0/0.10  10.10.10.1      YES manual up                    up
GigabitEthernet0/0.20  10.10.20.1      YES manual up                    up
GigabitEthernet0/0.30  10.10.30.1      YES manual up                    up
GigabitEthernet0/0.99  unassigned      YES unset  up                    up
GigabitEthernet0/1     unassigned      YES unset  administratively down down
GigabitEthernet0/2     unassigned      YES unset  administratively down down
```

```
R1# show ip dhcp binding
```
Expected: one line per client, with an address from the right pool.
```
R1# show ip dhcp pool
R1# show ip route
```
`show ip route` should list `C` (connected) routes for 10.10.10.0/24, 10.10.20.0/26 and 10.10.30.0/27.

### On SW1 and SW2

```
SW1# show vlan brief
```
Expected: VLANs 10, 20, 30, 99 exist; access ports sit in their VLANs; the unused ports are in VLAN 99.
```
VLAN Name                             Status    Ports
---- -------------------------------- --------- -------------------------------
1    default                          active
10   SERVERS                          active    Fa0/1, Fa0/2
20   STORAGE                          active
30   MANAGEMENT                       active    Fa0/10
99   NATIVE-UNUSED                    active    Fa0/3, Fa0/4, ...
```
(Gi0/1 and Gi0/2 are trunks, so they do not appear in this list.)

```
SW1# show interfaces trunk
```
Expected: `Gig0/1` and `Gig0/2` are **trunking**, native VLAN **99**, allowed VLANs **10,20,30,99**, and the same four VLANs are "forwarding".
```
SW1# show ip interface brief
SW1# show interfaces status
SW1# show running-config | section interface
```

### From the PCs (Desktop > Command Prompt)

| Test | Command (from) | Expected |
|------|----------------|----------|
| Got an address | `ipconfig /all` (pc-app1) | 10.10.10.x, gateway 10.10.10.1, DNS 10.10.10.10 |
| Own gateway | `ping 10.10.10.1` (pc-app1) | replies |
| **Inter-VLAN routing** | `ping 10.10.20.10` (pc-app1 -> storage-srv) | replies (first packet may time out while ARP resolves) |
| Inter-VLAN, other way | `ping 10.10.10.11` (pc-stor1 -> web-srv) | replies |
| Management VLAN | `ping 10.10.30.2` (pc-app1 -> SW1) | replies |
| **DNS** | `nslookup web-srv.lab.local` (pc-app1) | `Address: 10.10.10.11` |
| DNS + routing | `ping storage-srv.lab.local` (pc-app1) | replies from 10.10.20.10 |
| **HTTP** | PC **Desktop > Web Browser**, URL `web-srv.lab.local` | web page |
| Trunk between switches | `ping 10.10.10.10` (pc-app1 on SW2 -> dns-srv on SW1, same VLAN) | replies |
| Path | `tracert 10.10.20.10` (pc-app1) | hop 1 = 10.10.10.1 (router), hop 2 = 10.10.20.10 |

If any test fails, go to the [troubleshooting playbook](troubleshooting-playbook.md).

## 8. Save and capture screenshots

1. **File > Save As**, and save as `lab/dc-network-lab.pkt` inside this repository.
2. Take the screenshots listed in the README (topology, `show vlan brief`, `show interfaces trunk`, DHCP binding, pings, DNS).
3. Optional: switch to **Simulation mode** (bottom-right) and capture one ICMP packet travelling pc-app1 -> router -> storage-srv to illustrate router-on-a-stick.
