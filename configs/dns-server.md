# DNS server (dns-srv) configuration

Packet Tracer servers are configured in the GUI, not with IOS commands, so this file lists exactly what to enter.

## 1. Static IP (Desktop > IP Configuration)

| Field | Value |
|-------|-------|
| IP Configuration | **Static** |
| IPv4 Address | 10.10.10.10 |
| Subnet Mask | 255.255.255.0 |
| Default Gateway | 10.10.10.1 |
| DNS Server | 10.10.10.10 |

## 2. Turn the DNS service on (Services > DNS)

1. Set **DNS Service** to **On**.
2. Add each record below: type **A Record**, enter the *Name* and *Address*, click **Add**.

| Name | Type | Address |
|------|------|---------|
| dns-srv.lab.local | A Record | 10.10.10.10 |
| web-srv.lab.local | A Record | 10.10.10.11 |
| storage-srv.lab.local | A Record | 10.10.20.10 |
| gw-servers.lab.local | A Record | 10.10.10.1 |
| gw-storage.lab.local | A Record | 10.10.20.1 |
| r1.lab.local | A Record | 10.10.30.1 |
| sw1.lab.local | A Record | 10.10.30.2 |
| sw2.lab.local | A Record | 10.10.30.3 |

## 3. Other servers

**web-srv** (Services > HTTP: **On**, HTTPS: **On**; IP Configuration static)

| Field | Value |
|-------|-------|
| IPv4 Address | 10.10.10.11 |
| Subnet Mask | 255.255.255.0 |
| Default Gateway | 10.10.10.1 |
| DNS Server | 10.10.10.10 |

**storage-srv** (Services > HTTP: **On** to give it something to test on port 80)

| Field | Value |
|-------|-------|
| IPv4 Address | 10.10.20.10 |
| Subnet Mask | 255.255.255.192 |
| Default Gateway | 10.10.20.1 |
| DNS Server | 10.10.10.10 |

## 4. DHCP clients

`pc-app1`, `pc-stor1`, `mgmt-pc1`: Desktop > IP Configuration > **DHCP**. They do not need DNS records because their addresses are dynamic; the router hands them `10.10.10.10` as their DNS server and `lab.local` as the domain.
