from prometheus_client import start_http_server, Gauge, Counter
import json
import time

from metrics.state import get_network_state_path

METRICS_FILE = get_network_state_path()

latency_ms = Gauge("sdn_latency_ms", "Estimated SDN latency in ms")
packet_loss_ratio = Gauge("sdn_packet_loss_ratio", "Estimated packet loss ratio")
queue_occupancy = Gauge("sdn_queue_occupancy", "Estimated queue occupancy")
congestion_level = Gauge("sdn_congestion_level", "Estimated congestion level")
throughput_utilization = Gauge("sdn_throughput_utilization", "Estimated throughput utilization")
background_load = Gauge("sdn_background_load", "Estimated background load ratio")
critical_flow_delay_ms = Gauge("sdn_critical_flow_delay_ms", "Estimated critical flow delay in ms")
routine_flow_delay_ms = Gauge("sdn_routine_flow_delay_ms", "Estimated routine flow delay in ms")
flow_count = Gauge("sdn_flow_count", "Installed flow count")
packet_in_count = Gauge("sdn_packet_in_count", "Packet-in events seen by controller")
port_tx_packets = Gauge("sdn_port_tx_packets", "Switch TX packets")
port_rx_packets = Gauge("sdn_port_rx_packets", "Switch RX packets")
connected_switches = Gauge("sdn_connected_switches", "Connected OVS switches")
critical_packets = Gauge("sdn_critical_packets", "Current critical traffic packet count")
routine_packets = Gauge("sdn_routine_packets", "Current routine traffic packet count")
background_packets = Gauge("sdn_background_packets", "Current background traffic packet count")

critical_packets_total = Counter(
    "sdn_critical_packets_seen_total",
    "Cumulative critical traffic packets observed",
)
routine_packets_total = Counter(
    "sdn_routine_packets_seen_total",
    "Cumulative routine traffic packets observed",
)
background_packets_total = Counter(
    "sdn_background_packets_seen_total",
    "Cumulative background traffic packets observed",
)


def load_metrics():
    if not METRICS_FILE.exists():
        return {
            "latency_ms": 0.0,
            "packet_loss": 0.0,
            "queue_occupancy": 0.0,
            "congestion_level": 0,
            "throughput_utilization": 0.0,
            "background_load": 0.0,
            "critical_flow_delay_ms": 0.0,
            "routine_flow_delay_ms": 0.0,
            "critical_packets": 0,
            "routine_packets": 0,
            "background_packets": 0,
            "flow_count": 0,
            "packet_in_count": 0,
            "port_tx_packets": 0,
            "port_rx_packets": 0,
            "connected_switches": 0,
        }

    try:
        with open(METRICS_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {
            "latency_ms": 0.0,
            "packet_loss": 0.0,
            "queue_occupancy": 0.0,
            "congestion_level": 0,
            "throughput_utilization": 0.0,
            "background_load": 0.0,
            "critical_flow_delay_ms": 0.0,
            "routine_flow_delay_ms": 0.0,
            "critical_packets": 0,
            "routine_packets": 0,
            "background_packets": 0,
            "flow_count": 0,
            "packet_in_count": 0,
            "port_tx_packets": 0,
            "port_rx_packets": 0,
            "connected_switches": 0,
        }


if __name__ == "__main__":
    start_http_server(8000)

    last_critical = 0
    last_routine = 0
    last_background = 0

    while True:
        m = load_metrics()

        latency_ms.set(float(m.get("latency_ms", 0.0)))
        packet_loss_ratio.set(float(m.get("packet_loss", 0.0)))
        queue_occupancy.set(float(m.get("queue_occupancy", 0.0)))
        congestion_level.set(float(m.get("congestion_level", 0.0)))
        throughput_utilization.set(float(m.get("throughput_utilization", 0.0)))
        background_load.set(float(m.get("background_load", 0.0)))
        critical_flow_delay_ms.set(float(m.get("critical_flow_delay_ms", 0.0)))
        routine_flow_delay_ms.set(float(m.get("routine_flow_delay_ms", 0.0)))
        flow_count.set(float(m.get("flow_count", 0.0)))
        packet_in_count.set(float(m.get("packet_in_count", 0.0)))
        port_tx_packets.set(float(m.get("port_tx_packets", 0.0)))
        port_rx_packets.set(float(m.get("port_rx_packets", 0.0)))
        connected_switches.set(float(m.get("connected_switches", 0.0)))

        critical_now = int(m.get("critical_packets", 0))
        routine_now = int(m.get("routine_packets", 0))
        background_now = int(m.get("background_packets", 0))

        critical_packets.set(float(critical_now))
        routine_packets.set(float(routine_now))
        background_packets.set(float(background_now))

        if critical_now > last_critical:
            critical_packets_total.inc(critical_now - last_critical)
        if routine_now > last_routine:
            routine_packets_total.inc(routine_now - last_routine)
        if background_now > last_background:
            background_packets_total.inc(background_now - last_background)

        last_critical = critical_now
        last_routine = routine_now
        last_background = background_now

        time.sleep(2)
