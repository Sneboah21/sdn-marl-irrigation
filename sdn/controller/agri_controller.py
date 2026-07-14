from pathlib import Path
import sys


def _ensure_repo_root_on_path():
    current_file = Path(__file__).resolve()
    for candidate in current_file.parents:
        if (candidate / "sdn" / "metrics" / "state.py").exists():
            repo_root = candidate
            break
    else:
        repo_root = current_file.parents[2]

    repo_root_str = str(repo_root)
    if repo_root_str not in sys.path:
        sys.path.insert(0, repo_root_str)


_ensure_repo_root_on_path()

from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import (
    CONFIG_DISPATCHER, MAIN_DISPATCHER, DEAD_DISPATCHER, set_ev_cls
)
from ryu.ofproto import ofproto_v1_3
from ryu.lib.packet import packet, ethernet, ether_types, ipv4, tcp, udp, icmp
from ryu.lib import hub

import json
import time

from sdn.metrics.state import get_network_state_path

# ── IP conventions that mirror the topology ──────────────────────────────────
# 10.0.0.10   = gw   (gateway)
# 10.0.0.20   = ws   (weather_station)
# 10.0.0.30   = mon  (monitor)
# 10.0.0.101+ = snZ  (soil sensor, zone Z)   → ROUTINE source
# 10.0.0.111+ = vlZ  (valve, zone Z)         → CRITICAL destination
# -----------------------------------------------------------------------------

GATEWAY_IP = "10.0.0.10"
WEATHER_IP = "10.0.0.20"
MONITOR_IP = "10.0.0.30"
IPV4_BROADCAST = "255.255.255.255"
FARM_SUBNET_PREFIX = "10.0.0."
SENSOR_IP_LOW = 101
SENSOR_IP_HIGH = 109
VALVE_IP_LOW = 111
VALVE_IP_HIGH = 199
SENSOR_PORT = 9000
WEATHER_PORT = 9001
MONITOR_PORT = 9100
VALVE_PORT = 9200
BACKGROUND_PORT = 9300
FLOW_IDLE_TIMEOUT = 2
FLOW_HARD_TIMEOUT = 15
CLASS_LOG_INTERVAL = 25
IGNORE_LOG_INTERVAL = 50


class AgriController(app_manager.RyuApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super(AgriController, self).__init__(*args, **kwargs)

        self.mac_to_port = {}
        self.datapaths = {}
        self.start_time = time.time()

        self.metrics_path = get_network_state_path()
        self.metrics_path.parent.mkdir(parents=True, exist_ok=True)

        self.metrics = {
            "timestamp": time.time(),
            "latency_ms": 5.0,
            "packet_loss": 0.0,
            "queue_occupancy": 0.0,
            "congestion_level": 0,
            "throughput_utilization": 0.0,
            "background_load": 0.0,
            "critical_flow_delay_ms": 5.0,
            "routine_flow_delay_ms": 8.0,
            "critical_packets": 0,
            "routine_packets": 0,
            "background_packets": 0,
            "flow_count": 0,
            "packet_in_count": 0,
            "port_tx_packets": 0,
            "port_rx_packets": 0,
            "connected_switches": 0,
            "observed_packet_rate_pps": 0.0,
        }
        self._last_traffic_total = 0
        self._last_rate_update = time.time()
        self._smoothed_packet_rate = 0.0
        self._ignored_packet_counts = {}

        self.monitor_thread = hub.spawn(self._monitor)
        self._write_metrics()

    # ── Metrics helpers ───────────────────────────────────────────────────────

    def _write_metrics(self):
        self.metrics["timestamp"] = time.time()
        tmp = self.metrics_path.with_suffix(".tmp")
        with open(tmp, "w") as f:
            json.dump(self.metrics, f, indent=2)
        tmp.replace(self.metrics_path)

    def _update_derived_metrics(self):
        now = time.time()
        packet_in = self.metrics["packet_in_count"]
        flows = self.metrics["flow_count"]
        total_classified = (
            self.metrics["routine_packets"]
            + self.metrics["critical_packets"]
            + self.metrics["background_packets"]
        )
        delta_packets = total_classified - self._last_traffic_total
        delta_t = max(0.5, now - self._last_rate_update)
        instant_packet_rate = delta_packets / delta_t
        self._smoothed_packet_rate = (
            0.65 * self._smoothed_packet_rate + 0.35 * instant_packet_rate
        )
        self.metrics["observed_packet_rate_pps"] = round(
            self._smoothed_packet_rate, 3
        )

        recent_routine = (
            self.metrics["routine_packets"] / max(1, total_classified)
            if delta_packets > 0
            else 0.0
        )
        recent_critical = (
            self.metrics["critical_packets"] / max(1, total_classified)
            if delta_packets > 0
            else 0.0
        )
        recent_background = (
            self.metrics["background_packets"] / max(1, total_classified)
            if delta_packets > 0
            else 0.0
        )
        traffic_pressure = (
            self._smoothed_packet_rate
            * (1.0 + 0.35 * recent_background + 0.20 * recent_critical)
        )

        self.metrics["throughput_utilization"] = round(
            min(1.0, max(packet_in / 200.0, traffic_pressure / 12.0)), 3
        )
        self.metrics["queue_occupancy"] = round(
            min(
                1.0,
                max(
                    packet_in / 300.0,
                    self.metrics["throughput_utilization"] * (0.75 + 0.25 * recent_background),
                ),
            ),
            3,
        )
        self.metrics["congestion_level"] = min(
            4, int(self.metrics["queue_occupancy"] * 5)
        )
        self.metrics["packet_loss"] = round(
            min(
                0.25,
                0.01 * self.metrics["congestion_level"]
                + 0.03 * recent_background
                + 0.01 * recent_routine,
            ),
            4,
        )

        base_latency = 4.0 + 0.15 * flows
        self.metrics["latency_ms"] = round(
            base_latency
            + 8.0 * self.metrics["queue_occupancy"]
            + 2.0 * recent_background
            - 1.0 * recent_critical,
            3,
        )
        self.metrics["critical_flow_delay_ms"] = round(
            max(2.0, self.metrics["latency_ms"] * 0.85), 3
        )
        self.metrics["routine_flow_delay_ms"] = round(
            self.metrics["latency_ms"] * 1.15, 3
        )
        self.metrics["background_load"] = round(
            self.metrics["background_packets"] / max(1, packet_in), 3
        )
        self._last_traffic_total = total_classified
        self._last_rate_update = now

    # ── Traffic classification ────────────────────────────────────────────────
    # Phase 2.2 application traffic only:
    #   ROUTINE   : sensor nodes        -> gateway (:9000)
    #   CRITICAL  : gateway             -> valve nodes (:9200)
    #   BACKGROUND: weather/bg uploads  -> gateway (:9001/:9300)
    #               gateway             -> monitor (:9100)

    def _classify_packet(self, src_ip, dst_ip, l4_pkt):
        if not self._is_farm_ipv4(src_ip) or not self._is_farm_ipv4(dst_ip):
            return None, "NonFarmIPv4"

        dst_port = l4_pkt.dst_port if l4_pkt else None

        if (
            self._is_sensor_ip(src_ip)
            and dst_ip == GATEWAY_IP
            and (dst_port is None or dst_port == SENSOR_PORT)
        ):
            return "routine", None

        if (
            src_ip == GATEWAY_IP
            and self._is_valve_ip(dst_ip)
            and (dst_port is None or dst_port == VALVE_PORT)
        ):
            return "critical", None

        if (
            src_ip == WEATHER_IP
            and dst_ip == GATEWAY_IP
            and (dst_port is None or dst_port in (WEATHER_PORT, BACKGROUND_PORT))
        ):
            return "background", None

        if (
            src_ip == MONITOR_IP
            and dst_ip == GATEWAY_IP
            and (dst_port is None or dst_port == BACKGROUND_PORT)
        ):
            return "background", None

        if (
            src_ip == GATEWAY_IP
            and dst_ip == MONITOR_IP
            and (dst_port is None or dst_port == MONITOR_PORT)
        ):
            return "background", None

        if src_ip == GATEWAY_IP and self._is_valve_ip(dst_ip) and dst_port is not None:
            return None, "CriticalPortMismatch"
        if self._is_sensor_ip(src_ip) and dst_ip == GATEWAY_IP and dst_port is not None:
            return None, "RoutinePortMismatch"
        if src_ip == WEATHER_IP and dst_ip == GATEWAY_IP and dst_port is not None:
            return None, "WeatherPortMismatch"
        if src_ip == MONITOR_IP and dst_ip == GATEWAY_IP and dst_port is not None:
            return None, "BackgroundPortMismatch"
        if src_ip == GATEWAY_IP and dst_ip == MONITOR_IP and dst_port is not None:
            return None, "MonitorPortMismatch"

        return None, "Unknown"

    def _is_farm_ipv4(self, ip_addr):
        return bool(ip_addr) and ip_addr.startswith(FARM_SUBNET_PREFIX)

    def _extract_last_octet(self, ip_addr):
        if not self._is_farm_ipv4(ip_addr):
            return None
        try:
            return int(ip_addr.split(".")[-1])
        except (TypeError, ValueError):
            return None

    def _is_sensor_ip(self, ip_addr):
        last_octet = self._extract_last_octet(ip_addr)
        return last_octet is not None and SENSOR_IP_LOW <= last_octet <= SENSOR_IP_HIGH

    def _is_valve_ip(self, ip_addr):
        last_octet = self._extract_last_octet(ip_addr)
        return last_octet is not None and VALVE_IP_LOW <= last_octet <= VALVE_IP_HIGH

    def _mac_destination_scope(self, mac_addr):
        if not mac_addr:
            return None
        if mac_addr.lower() == "ff:ff:ff:ff:ff:ff":
            return "Broadcast"
        try:
            if int(mac_addr.split(":")[0], 16) & 0x01:
                return "Multicast"
        except (ValueError, IndexError):
            return None
        return None

    def _is_ipv4_broadcast_or_multicast(self, ip_addr):
        if not ip_addr:
            return None
        if ip_addr == IPV4_BROADCAST:
            return "Broadcast"
        try:
            first_octet = int(ip_addr.split(".")[0])
        except (TypeError, ValueError):
            return None
        if 224 <= first_octet <= 239:
            return "Multicast"
        return None

    def _maybe_log_ignored_packet(
        self, reason, src_ip=None, dst_ip=None, l4_pkt=None, eth_type=None
    ):
        total = self._ignored_packet_counts.get(reason, 0) + 1
        self._ignored_packet_counts[reason] = total
        if total <= 3 or total % IGNORE_LOG_INTERVAL == 0:
            dst_port = l4_pkt.dst_port if l4_pkt else "-"
            if eth_type is None:
                eth_type_repr = "-"
            else:
                eth_type_repr = f"0x{eth_type:04x}"
            self.logger.info(
                "Ignored packet: reason=%s src=%s dst=%s dst_port=%s ethertype=%s total=%d",
                reason,
                src_ip or "-",
                dst_ip or "-",
                dst_port,
                eth_type_repr,
                total,
            )

    def _inspect_application_packet(self, pkt, eth):
        if eth.ethertype == ether_types.ETH_TYPE_LLDP:
            return None, "LLDP", None, None, None
        if eth.ethertype == ether_types.ETH_TYPE_ARP:
            return None, "ARP", None, None, None
        if eth.ethertype == ether_types.ETH_TYPE_IPV6:
            return None, "IPv6", None, None, None
        mac_scope = self._mac_destination_scope(eth.dst)
        if mac_scope:
            return None, mac_scope, None, None, None

        ipv4_pkt = pkt.get_protocol(ipv4.ipv4)
        if not ipv4_pkt:
            return None, "NonIPv4", None, None, None

        src_ip = ipv4_pkt.src
        dst_ip = ipv4_pkt.dst
        ip_scope = self._is_ipv4_broadcast_or_multicast(dst_ip)
        if ip_scope:
            return None, ip_scope, src_ip, dst_ip, None

        icmp_pkt = pkt.get_protocol(icmp.icmp)
        if icmp_pkt:
            icmp_reason = "ICMPPing" if icmp_pkt.type in (8, 0) else "ICMP"
            return None, icmp_reason, src_ip, dst_ip, None

        tcp_pkt = pkt.get_protocol(tcp.tcp)
        udp_pkt = pkt.get_protocol(udp.udp)
        l4_pkt = tcp_pkt or udp_pkt

        traffic_class, ignore_reason = self._classify_packet(src_ip, dst_ip, l4_pkt)
        if traffic_class is None:
            return None, ignore_reason, src_ip, dst_ip, l4_pkt

        return traffic_class, None, src_ip, dst_ip, l4_pkt

    def _maybe_log_classification(self, traffic_class, src_ip, dst_ip, l4_pkt):
        class_key = f"{traffic_class}_packets"
        class_total = self.metrics[class_key]
        if class_total <= 3 or class_total % CLASS_LOG_INTERVAL == 0:
            dst_port = l4_pkt.dst_port if l4_pkt else "-"
            self.logger.info(
                "Traffic classified: class=%s src=%s dst=%s dst_port=%s total=%d",
                traffic_class,
                src_ip or "-",
                dst_ip or "-",
                dst_port,
                class_total,
            )

    # ── OpenFlow helpers ──────────────────────────────────────────────────────

    def add_flow(
        self,
        datapath,
        priority,
        match,
        actions,
        buffer_id=None,
        idle_timeout=0,
        hard_timeout=0,
    ):
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser

        inst = [
            parser.OFPInstructionActions(ofproto.OFPIT_APPLY_ACTIONS, actions)
        ]

        kwargs = dict(
            datapath=datapath,
            priority=priority,
            match=match,
            instructions=inst,
            idle_timeout=idle_timeout,
            hard_timeout=hard_timeout,
        )
        if buffer_id is not None and buffer_id != ofproto.OFP_NO_BUFFER:
            kwargs["buffer_id"] = buffer_id

        datapath.send_msg(parser.OFPFlowMod(**kwargs))
        self.metrics["flow_count"] += 1

    # ── Switch lifecycle ──────────────────────────────────────────────────────

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):
        datapath = ev.msg.datapath
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser

        self.datapaths[datapath.id] = datapath
        self.metrics["connected_switches"] = len(self.datapaths)

        # Table-miss rule: send all unmatched packets to controller
        match = parser.OFPMatch()
        actions = [
            parser.OFPActionOutput(
                ofproto.OFPP_CONTROLLER, ofproto.OFPCML_NO_BUFFER
            )
        ]
        self.add_flow(datapath, 0, match, actions)

        self.logger.info("Switch connected: dpid=%016x", datapath.id)
        self._update_derived_metrics()
        self._write_metrics()

    @set_ev_cls(
        ofp_event.EventOFPStateChange, [MAIN_DISPATCHER, DEAD_DISPATCHER]
    )
    def state_change_handler(self, ev):
        datapath = ev.datapath
        if ev.state == MAIN_DISPATCHER:
            self.datapaths.setdefault(datapath.id, datapath)
        elif ev.state == DEAD_DISPATCHER:
            self.datapaths.pop(datapath.id, None)

        self.metrics["connected_switches"] = len(self.datapaths)
        self._write_metrics()

    # ── Packet-in handler ─────────────────────────────────────────────────────

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def packet_in_handler(self, ev):
        msg = ev.msg
        datapath = msg.datapath
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        in_port = msg.match["in_port"]

        pkt = packet.Packet(msg.data)
        eth = pkt.get_protocols(ethernet.ethernet)[0]
        if eth.ethertype == ether_types.ETH_TYPE_LLDP:
            self._maybe_log_ignored_packet("LLDP", eth_type=eth.ethertype)
            return

        dst = eth.dst
        src = eth.src
        dpid = datapath.id

        self.mac_to_port.setdefault(dpid, {})
        self.mac_to_port[dpid][src] = in_port

        if dst in self.mac_to_port[dpid]:
            out_port = self.mac_to_port[dpid][dst]
        else:
            out_port = ofproto.OFPP_FLOOD

        actions = [parser.OFPActionOutput(out_port)]

        # ── Traffic classification using IP layer ─────────────────────────
        self.metrics["packet_in_count"] += 1
        traffic_class, ignore_reason, src_ip, dst_ip, l4_pkt = (
            self._inspect_application_packet(pkt, eth)
        )
        if traffic_class == "critical":
            self.metrics["critical_packets"] += 1
            self._maybe_log_classification(traffic_class, src_ip, dst_ip, l4_pkt)
        elif traffic_class == "routine":
            self.metrics["routine_packets"] += 1
            self._maybe_log_classification(traffic_class, src_ip, dst_ip, l4_pkt)
        elif traffic_class == "background":
            self.metrics["background_packets"] += 1
            self._maybe_log_classification(traffic_class, src_ip, dst_ip, l4_pkt)
        else:
            self._maybe_log_ignored_packet(
                ignore_reason, src_ip, dst_ip, l4_pkt, eth.ethertype
            )

        # ── Install a forwarding rule when we know the destination port ───
        if out_port != ofproto.OFPP_FLOOD:
            match = parser.OFPMatch(in_port=in_port, eth_dst=dst, eth_src=src)
            self.add_flow(
                datapath,
                1,
                match,
                actions,
                msg.buffer_id,
                idle_timeout=FLOW_IDLE_TIMEOUT,
                hard_timeout=FLOW_HARD_TIMEOUT,
            )

            # FIX: if the packet is already buffered in the switch we only
            # need to send a PacketOut with buffer_id (no raw data needed).
            # If it is NOT buffered we must include msg.data.
            # Either way we MUST send PacketOut — never return early here.

        data = msg.data if msg.buffer_id == ofproto.OFP_NO_BUFFER else None

        out = parser.OFPPacketOut(
            datapath=datapath,
            buffer_id=msg.buffer_id,
            in_port=in_port,
            actions=actions,
            data=data,
        )
        datapath.send_msg(out)

        self._update_derived_metrics()
        self._write_metrics()

    # ── Periodic stats polling ────────────────────────────────────────────────

    def _request_stats(self, datapath):
        parser = datapath.ofproto_parser
        ofproto = datapath.ofproto

        datapath.send_msg(parser.OFPFlowStatsRequest(datapath))
        datapath.send_msg(
            parser.OFPPortStatsRequest(datapath, 0, ofproto.OFPP_ANY)
        )

    def _monitor(self):
        while True:
            for dp in list(self.datapaths.values()):
                self._request_stats(dp)
            self._update_derived_metrics()
            self._write_metrics()
            hub.sleep(5)

    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def flow_stats_reply_handler(self, ev):
        total = sum(
            1 for s in ev.msg.body if s.priority > 0
        )
        self.metrics["flow_count"] = max(self.metrics["flow_count"], total)
        self._update_derived_metrics()
        self._write_metrics()

    @set_ev_cls(ofp_event.EventOFPPortStatsReply, MAIN_DISPATCHER)
    def port_stats_reply_handler(self, ev):
        rx = sum(s.rx_packets for s in ev.msg.body)
        tx = sum(s.tx_packets for s in ev.msg.body)
        self.metrics["port_rx_packets"] = rx
        self.metrics["port_tx_packets"] = tx
        self._update_derived_metrics()
        self._write_metrics()
