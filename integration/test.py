from integration.contracts import *
from integration.file_state_store import FileZoneStateStore
import time

store = FileZoneStateStore("/tmp/farm_snapshot.json")

zone = ZoneState(
    zone_id=1,
    soil_moisture=0.45,
    soil_temperature_c=28.5,
    humidity_local=62.0,
    crop_health=0.92,
    crop_stage_idx=2,
    timestamp=time.time(),
)

snapshot = create_snapshot(
    step=1,
    farm_profile="demo",
    weather=WeatherState(
        temperature_c=30,
        humidity=60,
        wind_mps=2,
        rainfall_mm=0,
        solar_radiation=750,
    ),
    network=NetworkState(
        latency_ms=12,
        packet_loss=0,
        queue_occupancy=0.1,
        throughput_utilization=0.2,
        congestion_level=0,
    ),
    zones={1: zone},
)

store.publish(snapshot)

loaded = store.read_snapshot()

print(loaded)

print(store.read_zone(1))