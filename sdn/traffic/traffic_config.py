#!/usr/bin/env python3
"""Shared configuration for smart-agri traffic processes."""

# IP addresses
GW_IP = "10.0.0.10"
WS_IP = "10.0.0.20"
MON_IP = "10.0.0.30"
SUBNET_PREFIX = "10.0.0"

# Port assignments
SENSOR_PORT = 9000
WEATHER_PORT = 9001
MONITOR_PORT = 9100
VALVE_PORT = 9200
BACKGROUND_PORT = 9300

# Addressing scheme
SENSOR_IP_BASE = 100
VALVE_IP_BASE = 110

# Timing / update intervals
SENSOR_INTERVAL = 2.0
WEATHER_INTERVAL = 10.0
VALVE_COMMAND_INTERVAL = 15.0
BACKGROUND_INTERVAL = 3.0
BACKGROUND_BULK_KB = 64
GATEWAY_STARTUP_DELAY = 5.0
LAUNCHER_GATEWAY_WAIT = 1.5
WEATHER_STARTUP_DELAY = 2.0

# Traffic metadata
TRAFFIC_ROUTINE = "routine"
TRAFFIC_CRITICAL = "critical"
TRAFFIC_BACKGROUND = "background"

# Protocol keys
FIELD_TRAFFIC_TYPE = "traffic_type"
FIELD_TIMESTAMP = "timestamp"

# Valve commands
COMMAND_OPEN = "OPEN"
COMMAND_CLOSE = "CLOSE"
COMMAND_SET_FLOW = "SET_FLOW"
COMMANDS = [COMMAND_OPEN, COMMAND_CLOSE, COMMAND_SET_FLOW]


def sensor_ip(zone: int) -> str:
    return f"{SUBNET_PREFIX}.{SENSOR_IP_BASE + zone}"


def valve_ip(zone: int) -> str:
    return f"{SUBNET_PREFIX}.{VALVE_IP_BASE + zone}"
