#!/usr/bin/env python3
import argparse

from mininet.net import Mininet
from mininet.node import RemoteController, OVSKernelSwitch
from mininet.cli import CLI
from mininet.log import setLogLevel, info
from mininet.link import TCLink
from mininet.topo import Topo

from integration.integration_config import (
    DEFAULT_RUNTIME_CONFIG_PATH,
    DEFAULT_ZONE_COUNT,
    resolve_zone_count,
)
from sdn.traffic.traffic_launcher import launch_traffic

# ── Link parameters ───────────────────────────────────────────────────────────
CORE_BW      = 50
AGGR_BW      = 20
INFRA_BW     = 10
GATEWAY_BW   = 20
ACCESS_BW    = 5

CORE_DELAY    = "2ms"
AGGR_DELAY    = "3ms"
INFRA_DELAY   = "2ms"
GATEWAY_DELAY = "1ms"
ZONE_DELAY    = "5ms"

# ── Defaults ──────────────────────────────────────────────────────────────────
DEFAULT_CONTROLLER_IP   = "127.0.0.1"
DEFAULT_CONTROLLER_PORT = 6653
DEFAULT_ZONES           = DEFAULT_ZONE_COUNT

# ── IP allocation (all in 10.0.0.0/24 — no inter-subnet routing needed) ──────
# Shared infrastructure
IP_GATEWAY         = "10.0.0.10/24"
IP_WEATHER_STATION = "10.0.0.20/24"
IP_MONITOR         = "10.0.0.30/24"

# Per-zone formula
# sensor node Z : 10.0.0.(100 + Z)/24   e.g. Z=1 → 10.0.0.101
# valve node  Z : 10.0.0.(110 + Z)/24   e.g. Z=1 → 10.0.0.111
SENSOR_IP_BASE = 100
VALVE_IP_BASE  = 110


def sensor_ip(zone: int) -> str:
    return f"10.0.0.{SENSOR_IP_BASE + zone}/24"


def valve_ip(zone: int) -> str:
    return f"10.0.0.{VALVE_IP_BASE + zone}/24"


def int_to_dpid(value: int) -> str:
    return format(value, "016x")


# ── Topology ──────────────────────────────────────────────────────────────────

class AgriTopo(Topo):
    def __init__(self, zones=DEFAULT_ZONES, **opts):
        self.zones = zones
        super().__init__(**opts)

    def build(self):
        zones = self.zones

        # Core and aggregation switches
        sc = self.addSwitch("sc", protocols="OpenFlow13", dpid=int_to_dpid(1))
        sa = self.addSwitch("sa", protocols="OpenFlow13", dpid=int_to_dpid(2))
        self.addLink(sc, sa, cls=TCLink, bw=CORE_BW, delay=CORE_DELAY, loss=0)

        # Shared infrastructure hosts — all in 10.0.0.0/24
        gw  = self.addHost("gw",  ip=IP_GATEWAY)
        ws  = self.addHost("ws",  ip=IP_WEATHER_STATION)
        mon = self.addHost("mon", ip=IP_MONITOR)

        self.addLink(gw,  sc, cls=TCLink, bw=GATEWAY_BW, delay=GATEWAY_DELAY, loss=0)
        self.addLink(ws,  sc, cls=TCLink, bw=INFRA_BW,   delay=INFRA_DELAY,   loss=0)
        self.addLink(mon, sc, cls=TCLink, bw=INFRA_BW,   delay=INFRA_DELAY,   loss=0)

        # Per-zone access switches and hosts
        for zone in range(1, zones + 1):
            sz = self.addSwitch(
                f"sz{zone}",
                protocols="OpenFlow13",
                dpid=int_to_dpid(100 + zone)
            )
            self.addLink(sz, sa, cls=TCLink, bw=AGGR_BW, delay=AGGR_DELAY, loss=0)

            # IPs generated programmatically — same /24 for every zone
            sn = self.addHost(f"sn{zone}", ip=sensor_ip(zone))
            vl = self.addHost(f"vl{zone}", ip=valve_ip(zone))

            self.addLink(sn, sz, cls=TCLink, bw=ACCESS_BW, delay=ZONE_DELAY, loss=0)
            self.addLink(vl, sz, cls=TCLink, bw=ACCESS_BW, delay=ZONE_DELAY, loss=0)


# ── Name mapping (Mininet short name → semantic RL role) ─────────────────────

def semantic_name_map(zones):
    mapping = {
        "gw":  "gateway",
        "ws":  "weather_station",
        "mon": "monitor",
        "sc":  "s_core",
        "sa":  "s_aggr",
    }
    for zone in range(1, zones + 1):
        mapping[f"sz{zone}"] = f"s_z{zone}"
        mapping[f"sn{zone}"] = f"soil_node_z{zone}"
        mapping[f"vl{zone}"] = f"valve_z{zone}"
    return mapping


# ── IP reference table (printed at startup for quick reference) ───────────────

def ip_reference_table(zones):
    lines = [
        "\n*** IP reference table (all hosts in 10.0.0.0/24)\n",
        f"  gw  (gateway)          : {IP_GATEWAY}\n",
        f"  ws  (weather_station)  : {IP_WEATHER_STATION}\n",
        f"  mon (monitor)          : {IP_MONITOR}\n",
    ]
    for zone in range(1, zones + 1):
        lines.append(
            f"  sn{zone} (soil_node_z{zone})    : {sensor_ip(zone)}\n"
        )
        lines.append(
            f"  vl{zone} (valve_z{zone})        : {valve_ip(zone)}\n"
        )
    return "".join(lines)


# ── Runner ────────────────────────────────────────────────────────────────────

def run(zones=None,
        controller_ip=DEFAULT_CONTROLLER_IP,
        controller_port=DEFAULT_CONTROLLER_PORT):
    zones = resolve_zone_count(
        zones,
        prefer_persisted=False,
        persist_resolved=True,
    )

    topo = AgriTopo(zones=zones)

    net = Mininet(
        topo=topo,
        controller=None,
        switch=OVSKernelSwitch,
        link=TCLink,
        autoSetMacs=True,
        autoStaticArp=True,
    )

    net.addController(
        "c0",
        controller=RemoteController,
        ip=controller_ip,
        port=controller_port,
    )

    net.start()
    launch_traffic(net, zones)
    name_map = semantic_name_map(zones)

    info("\n*** Smart Agriculture SDN topology started\n")
    info(f"*** Zones configured: {zones}\n")
    info(f"*** Shared runtime config: {DEFAULT_RUNTIME_CONFIG_PATH}\n")

    info("\n*** Host mapping (Mininet name -> semantic role -> IP)\n")
    for host in net.hosts:
        info(
            f"  {host.name:5s} -> "
            f"{name_map.get(host.name, host.name):20s} : {host.IP()}\n"
        )

    info("\n*** Switch mapping (Mininet name -> semantic role -> dpid)\n")
    for sw in net.switches:
        info(
            f"  {sw.name:5s} -> "
            f"{name_map.get(sw.name, sw.name):12s} : dpid={sw.dpid}\n"
        )

    info(ip_reference_table(zones))

    info("\n*** Phase 1 validation commands:\n")
    info("  mininet> nodes\n")
    info("  mininet> net\n")
    info("  mininet> dump\n")
    info("  mininet> pingall\n")
    info("  mininet> py net.getNodeByName('sn1').IP()\n")
    info("  mininet> py net.getNodeByName('vl1').IP()\n")
    info("  mininet> sh ovs-ofctl dump-flows sc\n")
    info("  mininet> sh ovs-ofctl dump-flows sz1\n")
    info("\n")

    CLI(net)
    net.stop()


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Smart Precision Agriculture Mininet Topology"
    )
    parser.add_argument(
        "--zones",
        type=int,
        default=None,
        help=(
            "Number of farm zones. If omitted, the topology uses the shared "
            f"default ({DEFAULT_ZONES}) and persists it to the integration "
            "runtime config for other components."
        ),
    )
    parser.add_argument(
        "--controller-ip",
        type=str,
        default=DEFAULT_CONTROLLER_IP,
        help="Ryu controller IP address",
    )
    parser.add_argument(
        "--controller-port",
        type=int,
        default=DEFAULT_CONTROLLER_PORT,
        help="Ryu controller port",
    )
    args = parser.parse_args()

    setLogLevel("info")
    run(
        zones=args.zones,
        controller_ip=args.controller_ip,
        controller_port=args.controller_port,
    )
