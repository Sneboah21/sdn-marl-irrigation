from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import (
    CONFIG_DISPATCHER, MAIN_DISPATCHER, DEAD_DISPATCHER, set_ev_cls
)
from ryu.ofproto import ofproto_v1_3
from ryu.lib.packet import packet, ethernet, ether_types, ipv4
from ryu.lib import hub

import json
import time
from pathlib import Path


# ── IP conventions that mirror the topology ──────────────────────────────────
# 10.0.0.10   = gw   (gateway)
# 10.0.0.20   = ws   (weather_station)
# 10.0.0.30   = mon  (monitor)
# 10.0.Z.11   = snZ  (soil sensor, zone Z)   → ROUTINE source
# 10.0.Z.21   = vlZ  (valve, zone Z)         → CRITICAL destination
# -----------------------------------------------------------------------------

GATEWAY_IP   = "10.0.0.10"
SENSOR_SUFFIX = ".11"     # last octet of every soil sensor node
VALVE_SUFFIX  = ".21"     # last octet of every valve node


class AgriController(app_manager.RyuApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super(AgriController, self).__init__(*args, **kwargs)

        self.mac_to_port = {}
        self.datapaths = {}
        self.start_time = time.time()

        self.metrics_path = (
            Path.home() / "smart-agri-sdn" / "metrics" / "network_state.json"
        )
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
        }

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
        packet_in = self.metrics["packet_in_count"]
        flows = self.metrics["flow_count"]

        self.metrics["throughput_utilization"] = min(1.0, packet_in / 200.0)
        self.metrics["queue_occupancy"] = min(1.0, packet_in / 300.0)
        self.metrics["congestion_level"] = min(
            4, int(self.metrics["queue_occupancy"] * 5)
        )
        self.metrics["packet_loss"] = min(
            0.25, 0.01 * self.metrics["congestion_level"]
        )

        base_latency = 4.0 + 0.15 * flows
        self.metrics["latency_ms"] = round(
            base_latency + 8.0 * self.metrics["queue_occupancy"], 3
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

    # ── Traffic classification ────────────────────────────────────────────────
    # Updated to match the new IP scheme:
    #   ROUTINE   : packets from soil sensor nodes (src ends in .11)
    #   CRITICAL  : packets to valve nodes (dst ends in .21)
    #   BACKGROUND: everything else (monitor, weather_station, ARP, etc.)

    def _classify_traffic(self, src_ip, dst_ip):
        if dst_ip and dst_ip.endswith(VALVE_SUFFIX):
            return "critical"
        if src_ip and src_ip.endswith(SENSOR_SUFFIX):
            return "routine"
        return "background"

    # ── OpenFlow helpers ──────────────────────────────────────────────────────

    def add_flow(self, datapath, priority, match, actions, buffer_id=None):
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
        ipv4_pkt = pkt.get_protocol(ipv4.ipv4)
        src_ip = ipv4_pkt.src if ipv4_pkt else None
        dst_ip = ipv4_pkt.dst if ipv4_pkt else None
        traffic_class = self._classify_traffic(src_ip, dst_ip)

        self.metrics["packet_in_count"] += 1
        if traffic_class == "critical":
            self.metrics["critical_packets"] += 1
        elif traffic_class == "routine":
            self.metrics["routine_packets"] += 1
        else:
            self.metrics["background_packets"] += 1

        # ── Install a forwarding rule when we know the destination port ───
        if out_port != ofproto.OFPP_FLOOD:
            match = parser.OFPMatch(in_port=in_port, eth_dst=dst, eth_src=src)
            self.add_flow(datapath, 1, match, actions, msg.buffer_id)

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