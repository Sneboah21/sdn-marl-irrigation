# SDN Layer Explained for the Smart Precision Agriculture Project

This document explains the SDN layer of the project in very simple language, step by step. It is written for a beginner who wants to understand what has been built so far, why each part exists, and how the whole system currently works.

## Big picture

The project combines a farm simulation, a Software-Defined Networking (SDN) layer, and later a Reinforcement Learning (RL) layer. At the current stage, the SDN layer is the part that connects all farm devices, carries their messages, and exports live network information that the RL environment can read later.[cite:1]

A useful way to think about the system is this: the farm devices create traffic, the SDN layer moves that traffic through the virtual network, the controller observes what is happening, and the metrics file records the network condition in a form that other software can consume.[cite:1]

## What SDN means here

In a traditional network, switches mostly forward packets using built-in rules. In an SDN network, a separate controller decides how switches should behave, so control logic is moved out of the switches and into software.[cite:1]

In this project, Mininet creates the virtual farm network, Open vSwitch acts as the switches, and a Ryu controller provides the central control logic. This means the network can later be observed, classified, and adapted by software instead of remaining a fixed communication pipe.[cite:1]

## Main components

The SDN layer currently has four practical parts:

- **Topology**: builds the virtual farm network with hosts and switches.[cite:1]
- **Controller**: runs the network logic using Ryu and OpenFlow.[cite:1]
- **Traffic layer**: makes the hosts behave like farm devices that send real application messages.[cite:1]
- **Metrics output**: writes live network state into `metrics/network_state.json` for later use by the RL environment.[cite:1]

These parts work together, but each one has a different job. Keeping them separate makes the project easier to test and expand.[cite:1]

## The virtual farm network

The topology creates a small farm network inside Mininet. It includes a farm gateway, a weather station, a monitoring server, sensor nodes for each zone, valve controllers for each zone, a core switch, an aggregation switch, and one access switch per zone.[cite:1]

All hosts now live in the same `10.0.0.0/24` subnet, which is important because there is no router in this topology. Keeping everything in one flat subnet allows hosts to communicate directly without introducing routing complexity that is unrelated to the research goal.[cite:1]

## What each host represents

Each Mininet host stands for a meaningful farm-side device instead of a generic computer. The mapping is designed to match the real application domain.[cite:1]

| Mininet host | Meaning in the farm |
|---|---|
| `gw` | Farm Gateway that collects sensor data and sends valve commands.[cite:1] |
| `ws` | Weather Station that periodically reports weather conditions.[cite:1] |
| `mon` | Monitoring Server that stores or logs activity summaries.[cite:1] |
| `snN` | Sensor Node for zone `N`, representing one physical IoT node with multiple sensing functions.[cite:1] |
| `vlN` | Valve Controller for zone `N`, which waits for irrigation commands.[cite:1] |

A key design choice is that one sensor node is treated as one physical IoT device, even though it may internally represent soil moisture, soil temperature, and humidity sensing. That keeps the network model realistic and avoids inflating the topology with unnecessary hosts.[cite:1]

## What the traffic layer does

The hosts do not just “exist” anymore. Each host runs a Python process that behaves like a simple application-level farm device using TCP sockets and JSON messages.[cite:1]

This is important because the SDN layer becomes meaningful only when there is real traffic moving through the network. Ping tests prove connectivity, but application messages create the routine, critical, and background traffic that the project actually cares about.[cite:1]

## Sensor node behavior

Each `snN` host runs `sensor_node.py`. Right now it generates synthetic readings for soil moisture, soil temperature, and humidity, packages them into JSON, marks them as `traffic_type: routine`, and sends them to the gateway at regular intervals.[cite:1]

The current values are random-but-smooth simulation values, which is acceptable for Phase 2.1. The code has also been adjusted so that the reading-generation part is clearly replaceable later, which is where RL-provided state can eventually be injected without changing the network transport path.[cite:1]

## Gateway behavior

The `gw` host runs `gateway.py`, which is currently the central communication point of the farm-side application traffic. It listens for sensor traffic, weather traffic, and background bulk traffic, keeps the latest state in memory, forwards summaries to the monitoring server, and sends temporary irrigation commands to valves.[cite:1]

At the moment, valve commands are still chosen randomly as a temporary simulator, but that logic is now isolated in a dedicated function. This matters because later the RL-driven zone decision can replace only that decision function while leaving the socket communication architecture unchanged.[cite:1]

## Valve controller behavior

Each `vlN` host runs `valve_node.py`. A valve controller does not send periodic data on its own; instead, it waits for commands such as `OPEN`, `CLOSE`, or `SET_FLOW`, performs the simulated action, and returns an acknowledgment to the gateway.[cite:1]

These command messages are marked as `traffic_type: critical`, because irrigation control is the time-sensitive part of the system. This gives the project a realistic example of traffic that should eventually receive higher priority than routine telemetry or archive uploads.[cite:1]

## Weather station and monitor behavior

The weather station runs `weather_station.py` and periodically sends weather updates such as temperature, humidity, and wind. These messages are tagged as `traffic_type: background`, because they add useful context but are not treated as urgent control traffic.[cite:1]

The monitoring server runs `monitor.py` and acts as a sink for forwarded summaries. It logs incoming events so there is a simple record of what the gateway is seeing and what kinds of messages are crossing the network.[cite:1]

## Background traffic generator

A new `background_generator.py` process has been added to create extra non-critical network load using normal application-level TCP traffic instead of tools like `iperf`. It sends structured bulk JSON uploads that represent tasks such as monitoring sync, weather archive upload, or sensor history transfer.[cite:1]

This is useful because Phase 2.2 needs measurable load that can change network metrics such as packet counts, utilization, queue occupancy, and delay. In simple terms, this component gives the SDN layer something realistic to become “busy” with.[cite:1]

## Shared configuration and protocol

The traffic processes now share common constants through `traffic/traffic_config.py`, and common framing helpers through `traffic/common.py`. This avoids copying the same IPs, ports, timing values, and message helpers into every file.[cite:1]

The communication protocol itself remains the same: TCP sockets, length-prefixed framing, and JSON payloads. That is a good choice here because the devices are not web servers; they are simple processes that connect, send structured data, and disconnect or listen for commands.[cite:1]

## How the launcher fits in

`traffic_launcher.py` is now a helper that starts all simulated device processes after the Mininet network is up. The intended control flow is:

1. `agri_topology.py` creates the Mininet network.
2. `net.start()` starts the hosts and switches.
3. `launch_traffic(net, zones)` starts the farm device processes.
4. The Mininet CLI opens for inspection and testing.[cite:1]

This is easier than opening many terminals manually, and it keeps the traffic layer tied closely to the topology that it is supposed to run on.[cite:1]

## The controller’s role

The Ryu controller is the software brain of the SDN layer. It connects to the OpenFlow switches, installs forwarding behavior, handles packet-in events, and keeps track of network-level observations such as packet counts and flow counts.[cite:1]

This controller is not yet doing advanced optimization, but it already plays two important roles. First, it makes the virtual switches behave correctly so hosts can communicate. Second, it gathers network-side information that becomes the basis for SDN-aware decision-making later.[cite:1]

## Why the metrics file matters

One of the most important outputs of the SDN layer is `metrics/network_state.json`. This file acts like a live summary of the current network condition and includes values such as latency, packet loss estimate, throughput utilization, queue occupancy, congestion level, flow count, packet-in count, and packet totals.[cite:1]

The key architectural idea is that the RL environment should read this JSON file, not Grafana. Grafana is only a dashboard for viewing metrics, while the JSON file is the direct data bridge between the SDN layer and the future RL environment.[cite:1]

## Grafana and Prometheus in simple terms

Prometheus is the backend that collects and stores time-series metrics, and Grafana is the visualization layer that shows those metrics in dashboards.[cite:1] In this project, they are useful for humans who want to observe the system, but they are not the source the RL environment should directly depend on.[cite:1]

A beginner-friendly way to understand this is: Prometheus and Grafana help people look at the network, while `network_state.json` helps the code react to the network.[cite:1]

## Current traffic classes

The application layer now explicitly labels messages with semantic traffic types. This makes the protocol easier to understand and prepares the system for future controller-side classification improvements.[cite:1]

| Message source | Traffic type | Why it matters |
|---|---|---|
| Sensor node to gateway | `routine` | Regular telemetry should flow continuously but is not as urgent as actuator control.[cite:1] |
| Gateway to valve controller | `critical` | Irrigation control commands are time-sensitive and should be treated carefully.[cite:1] |
| Weather station and background generator | `background` | Useful data, but not urgent, and suitable for creating load.[cite:1] |

Even though the controller may still use heuristics for classification today, this metadata makes the application protocol more future-proof and easier to reason about.[cite:1]

## What has been achieved so far

Up to this point, the SDN layer has moved beyond a simple connectivity demo. The project now has a working Mininet topology, a functioning Ryu controller, application-level farm traffic, a device launcher, explicit traffic semantics, a background load generator, and exported network metrics for later integration.[cite:1]

That means the SDN side is already behaving like a small but meaningful smart-farm communication system. It is not just “switches and pings” anymore; it is a controllable network carrying realistic device messages.[cite:1]

## What Phase 2.2 means

The next phase is traffic classification and SDN metric validation. In plain language, this means checking whether routine, critical, and background traffic really produce different observable network behavior and whether the exported metrics change in useful ways under load.[cite:1]

This phase matters because the RL layer will only be useful if the network state it reads is meaningful. If the metrics react properly to changing traffic, then the SDN layer is doing its job as a live source of decision-relevant network information.[cite:1]

## How this prepares the RL project

The long-term architecture is designed so that the RL environment will eventually supply real sensor state to the sensor path and real irrigation decisions to the gateway-to-valve path. The network transport, controller, and metrics pipeline do not need to be rebuilt for that transition; they only need to receive smarter inputs.[cite:1]

This is a strong design because it separates concerns clearly. The RL layer decides **what** should happen, while the SDN layer helps determine **how well the communication network can support it** at a given moment.[cite:1]

## Beginner summary

If this project is viewed as a story, the current SDN layer works like this:

- The topology creates a virtual farm network.[cite:1]
- Each host behaves like a small farm device using Python.[cite:1]
- Sensor nodes and weather stations send data to the gateway.[cite:1]
- The gateway sends commands to valve controllers.[cite:1]
- The monitor records what is happening.[cite:1]
- The controller watches the network and updates live metrics.[cite:1]
- The metrics file becomes the bridge from the SDN world to the future RL world.[cite:1]

That is the SDN layer up to now: a software-defined communication system for a smart farm, already capable of carrying meaningful traffic and exposing its network condition in a way that later intelligent agents can use.[cite:1]
