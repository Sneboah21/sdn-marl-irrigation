from __future__ import annotations

from dataclasses import dataclass, field, asdict, replace
from typing import Dict, List, Tuple, Optional, Any
import math
import random
import json
import numpy as np

from sdn.metrics.state import get_network_state_path


# =========================================================
# CONSTANTS & ARCHETYPES
# =========================================================

SOIL_SANDY = "sandy"
SOIL_LOAM = "loam"
SOIL_CLAY = "clay"

CLIMATE_DRY = "dry"
CLIMATE_MODERATE = "moderate"
CLIMATE_HUMID = "humid"

FARM_ARCHETYPES: Dict[str, Tuple[str, str]] = {
    "sandy_dry":     (SOIL_SANDY, CLIMATE_DRY),
    "sandy_humid":   (SOIL_SANDY, CLIMATE_HUMID),
    "loam_dry":      (SOIL_LOAM,  CLIMATE_DRY),
    "loam_moderate": (SOIL_LOAM,  CLIMATE_MODERATE),
    "loam_humid":    (SOIL_LOAM,  CLIMATE_HUMID),
    "clay_moderate": (SOIL_CLAY,  CLIMATE_MODERATE),
    "clay_humid":    (SOIL_CLAY,  CLIMATE_HUMID),
}


# =========================================================
# CONFIGURATION DATACLASSES
# =========================================================

@dataclass
class WeatherConfig:
    base_temperature_c: float = 28.0
    daily_temp_amplitude_c: float = 6.0
    seasonal_temp_amplitude_c: float = 4.0
    base_humidity: float = 0.60
    daily_humidity_amplitude: float = 0.12
    wind_base_mps: float = 2.2
    wind_amp_mps: float = 1.2
    rainfall_event_prob: float = 0.05
    rainfall_mm_min: float = 1.0
    rainfall_mm_max: float = 12.0
    solar_radiation_base: float = 0.55
    solar_radiation_amp: float = 0.35


@dataclass
class CropConfig:
    moisture_target: float = 0.58
    moisture_min: float = 0.38
    moisture_max: float = 0.78
    wilting_point: float = 0.22
    saturation_point: float = 0.92
    root_uptake_base: float = 0.004
    growth_stage_days: Tuple[int, int, int, int] = (15, 25, 30, 20)
    stage_uptake_multipliers: Tuple[float, float, float, float] = (0.7, 1.0, 1.25, 0.8)


@dataclass
class IrrigationConfig:
    action_levels_mm: Tuple[float, ...] = (0.0, 2.0, 4.0, 6.0)
    pump_efficiency: float = 0.82
    pressure_head_m: float = 15.0
    water_density_kg_m3: float = 1000.0
    gravity_m_s2: float = 9.81
    pump_energy_cost_per_kwh: float = 0.0
    runoff_threshold: float = 0.86
    runoff_penalty_factor: float = 0.3
    infiltration_efficiency_base: float = 0.92


@dataclass
class SoilConfig:
    field_capacity: float = 0.70
    percolation_rate_base: float = 0.003
    evap_base: float = 0.002
    soil_temp_coupling: float = 0.0008
    humidity_evap_coupling: float = 0.0012
    wind_evap_coupling: float = 0.0008
    solar_evap_coupling: float = 0.0010
    retention_variability_std: float = 0.03
    infiltration_variability_std: float = 0.05


@dataclass
class SensorConfig:
    battery_capacity_j: float = 20000.0
    idle_energy_per_step_j: float = 0.02
    sample_energy_j: float = 0.35
    tx_energy_j: float = 0.60
    noise_std: float = 0.01
    dropout_prob: float = 0.01
    failure_battery_threshold_j: float = 50.0
    stale_penalty_age: int = 8
    max_staleness_steps: int = 30


@dataclass
class NetworkConfig:
    base_latency_ms: float = 25.0
    congestion_latency_ms: float = 12.0
    packet_loss_base: float = 0.005
    packet_loss_congestion_scale: float = 0.015
    bandwidth_packets_per_step: int = 4
    background_load_mean: float = 1.5
    critical_priority_boost: float = 0.7
    routine_priority_boost: float = 0.3
    max_congestion_level: int = 4
    use_external_network_metrics: bool = False


@dataclass
class RewardConfig:
    water_weight: float = 1.0
    energy_weight: float = 0.12
    network_weight: float = 0.08
    crop_stress_weight: float = 8.0
    over_irrigation_weight: float = 2.0
    sensor_staleness_weight: float = 0.7
    packet_loss_weight: float = 0.8
    battery_depletion_weight: float = 2.5
    irrigation_smoothness_weight: float = 0.15
    fairness_weight: float = 0.5


@dataclass
class EnvConfig:
    num_zones: int = 6
    step_minutes: int = 30
    max_episode_days: int = 10
    seed: int = 42

    weather: WeatherConfig = field(default_factory=WeatherConfig)
    crop: CropConfig = field(default_factory=CropConfig)
    irrigation: IrrigationConfig = field(default_factory=IrrigationConfig)
    soil: SoilConfig = field(default_factory=SoilConfig)
    sensor: SensorConfig = field(default_factory=SensorConfig)
    network: NetworkConfig = field(default_factory=NetworkConfig)
    reward: RewardConfig = field(default_factory=RewardConfig)

    # Domain randomization controls
    domain_randomization: bool = True
    fixed_farm_archetype: Optional[str] = None  # e.g. "loam_moderate"


@dataclass
class FarmProfile:
    name: str
    soil_type: str
    climate_type: str

    weather: WeatherConfig
    crop: CropConfig
    soil: SoilConfig
    irrigation: IrrigationConfig


# =========================================================
# ZONE / SENSOR INTERNAL STATE
# =========================================================

@dataclass
class ZoneState:
    zone_id: int
    area_m2: float
    soil_moisture: float
    soil_temperature_c: float
    humidity_local: float
    crop_health: float
    crop_stage_idx: int
    retention_factor: float
    infiltration_factor: float
    last_irrigation_action: int = 0
    cumulative_water_mm: float = 0.0
    cumulative_runoff_mm: float = 0.0
    stress_dry: float = 0.0
    stress_wet: float = 0.0


@dataclass
class SensorState:
    zone_id: int
    battery_j: float
    alive: bool = True
    last_measured_moisture: float = 0.0
    last_measured_temp_c: float = 0.0
    last_measured_humidity: float = 0.0
    last_poll_age: int = 0
    total_polls: int = 0
    failed_transmissions: int = 0
    successful_transmissions: int = 0


# =========================================================
# DOMAIN RANDOMIZATION HELPERS
# =========================================================

def _sample_soil_params(soil_type: str, rng: np.random.Generator) -> Dict[str, float]:
    """
    Soil-texture ranges grounded in standard sand/loam/clay behavior:
      - sandy: low FC, low WP, high percolation
      - loam: intermediate FC/WP, moderate percolation
      - clay: high FC/WP, low percolation
    Returns soil overrides plus anchors 'wp_anchor' and 'fc_anchor'.
    """
    if soil_type == SOIL_SANDY:
        wp = float(rng.uniform(0.03, 0.07))
        fc = float(rng.uniform(0.09, 0.18))
        percolation = float(rng.uniform(0.004, 0.008))
        evap_base = float(rng.uniform(0.003, 0.006))
        retention_var = float(rng.uniform(0.01, 0.03))
        infil_var = float(rng.uniform(0.02, 0.05))
    elif soil_type == SOIL_LOAM:
        wp = float(rng.uniform(0.10, 0.18))
        fc = float(rng.uniform(0.27, 0.37))
        percolation = float(rng.uniform(0.002, 0.005))
        evap_base = float(rng.uniform(0.002, 0.004))
        retention_var = float(rng.uniform(0.02, 0.05))
        infil_var = float(rng.uniform(0.03, 0.06))
    elif soil_type == SOIL_CLAY:
        wp = float(rng.uniform(0.18, 0.28))
        fc = float(rng.uniform(0.35, 0.48))
        percolation = float(rng.uniform(0.001, 0.003))
        evap_base = float(rng.uniform(0.0015, 0.003))
        retention_var = float(rng.uniform(0.03, 0.08))
        infil_var = float(rng.uniform(0.04, 0.08))
    else:
        raise ValueError(f"Unknown soil type: {soil_type}")

    return {
        "field_capacity": fc,
        "percolation_rate_base": percolation,
        "evap_base": evap_base,
        "retention_variability_std": retention_var,
        "infiltration_variability_std": infil_var,
        "wp_anchor": wp,
        "fc_anchor": fc,
    }


def _sample_weather_params(climate_type: str, rng: np.random.Generator) -> Dict[str, float]:
    if climate_type == CLIMATE_DRY:
        base_temp = float(rng.uniform(26.0, 34.0))
        temp_amp = float(rng.uniform(6.0, 10.0))
        base_humidity = float(rng.uniform(0.25, 0.40))
        humidity_amp = float(rng.uniform(0.08, 0.15))
        wind_base = float(rng.uniform(2.5, 4.5))
        wind_amp = float(rng.uniform(1.0, 2.5))
        rain_prob = float(rng.uniform(0.02, 0.08))
        rain_min = float(rng.uniform(0.5, 3.0))
        rain_max = float(rng.uniform(4.0, 15.0))
    elif climate_type == CLIMATE_MODERATE:
        base_temp = float(rng.uniform(20.0, 28.0))
        temp_amp = float(rng.uniform(5.0, 8.0))
        base_humidity = float(rng.uniform(0.40, 0.65))
        humidity_amp = float(rng.uniform(0.08, 0.14))
        wind_base = float(rng.uniform(1.5, 3.5))
        wind_amp = float(rng.uniform(0.8, 2.0))
        rain_prob = float(rng.uniform(0.05, 0.15))
        rain_min = float(rng.uniform(1.0, 4.0))
        rain_max = float(rng.uniform(6.0, 20.0))
    elif climate_type == CLIMATE_HUMID:
        base_temp = float(rng.uniform(24.0, 32.0))
        temp_amp = float(rng.uniform(4.0, 7.0))
        base_humidity = float(rng.uniform(0.65, 0.90))
        humidity_amp = float(rng.uniform(0.06, 0.12))
        wind_base = float(rng.uniform(1.0, 3.0))
        wind_amp = float(rng.uniform(0.5, 1.8))
        rain_prob = float(rng.uniform(0.10, 0.30))
        rain_min = float(rng.uniform(2.0, 6.0))
        rain_max = float(rng.uniform(10.0, 30.0))
    else:
        raise ValueError(f"Unknown climate type: {climate_type}")

    return {
        "base_temperature_c": base_temp,
        "daily_temp_amplitude_c": temp_amp,
        "base_humidity": base_humidity,
        "daily_humidity_amplitude": humidity_amp,
        "wind_base_mps": wind_base,
        "wind_amp_mps": wind_amp,
        "rainfall_event_prob": rain_prob,
        "rainfall_mm_min": rain_min,
        "rainfall_mm_max": rain_max,
        "solar_radiation_base": float(rng.uniform(0.50, 0.70)),
        "solar_radiation_amp": float(rng.uniform(0.25, 0.40)),
    }


def _sample_crop_params(
    wp: float,
    fc: float,
    base_crop: CropConfig,
    rng: np.random.Generator,
) -> Dict[str, Any]:
    assert 0.0 < wp < fc < 1.0

    moisture_min = wp + 0.10 * (fc - wp)
    moisture_target = wp + 0.60 * (fc - wp)
    moisture_max = wp + 0.90 * (fc - wp)
    saturation_point = min(0.99, fc + 0.20)

    return {
        "moisture_target": float(moisture_target),
        "moisture_min": float(moisture_min),
        "moisture_max": float(moisture_max),
        "wilting_point": float(wp),
        "saturation_point": float(saturation_point),
        "root_uptake_base": float(rng.uniform(0.003, 0.006)),
        "growth_stage_days": base_crop.growth_stage_days,
        "stage_uptake_multipliers": base_crop.stage_uptake_multipliers,
    }


def _sample_irrigation_params(
    soil_type: str,
    base_irrig: IrrigationConfig,
    rng: np.random.Generator,
) -> Dict[str, Any]:
    if soil_type == SOIL_SANDY:
        infil_eff = float(rng.uniform(0.85, 0.98))
        runoff_threshold = float(rng.uniform(0.80, 0.88))
    elif soil_type == SOIL_LOAM:
        infil_eff = float(rng.uniform(0.78, 0.92))
        runoff_threshold = float(rng.uniform(0.82, 0.90))
    elif soil_type == SOIL_CLAY:
        infil_eff = float(rng.uniform(0.60, 0.80))
        runoff_threshold = float(rng.uniform(0.78, 0.88))
    else:
        raise ValueError(f"Unknown soil type: {soil_type}")

    return {
        "action_levels_mm": base_irrig.action_levels_mm,
        "pump_efficiency": base_irrig.pump_efficiency,
        "pressure_head_m": base_irrig.pressure_head_m,
        "water_density_kg_m3": base_irrig.water_density_kg_m3,
        "gravity_m_s2": base_irrig.gravity_m_s2,
        "pump_energy_cost_per_kwh": base_irrig.pump_energy_cost_per_kwh,
        "runoff_threshold": runoff_threshold,
        "runoff_penalty_factor": base_irrig.runoff_penalty_factor,
        "infiltration_efficiency_base": infil_eff,
    }


def sample_farm_profile(
    rng: np.random.Generator,
    base_cfg: EnvConfig,
) -> FarmProfile:
    if base_cfg.fixed_farm_archetype is not None:
        name = base_cfg.fixed_farm_archetype
    else:
        name = rng.choice(list(FARM_ARCHETYPES.keys()))

    soil_type, climate_type = FARM_ARCHETYPES[name]

    soil_sample = _sample_soil_params(soil_type, rng)
    wp = soil_sample.pop("wp_anchor")
    fc = soil_sample.pop("fc_anchor")

    weather_overrides = _sample_weather_params(climate_type, rng)
    crop_overrides = _sample_crop_params(wp, fc, base_cfg.crop, rng)
    irrig_overrides = _sample_irrigation_params(soil_type, base_cfg.irrigation, rng)

    weather = replace(base_cfg.weather, **weather_overrides)
    soil = replace(base_cfg.soil, **soil_sample)
    crop = replace(base_cfg.crop, **crop_overrides)
    irrigation = replace(base_cfg.irrigation, **irrig_overrides)

    return FarmProfile(
        name=name,
        soil_type=soil_type,
        climate_type=climate_type,
        weather=weather,
        crop=crop,
        soil=soil,
        irrigation=irrigation,
    )


def apply_farm_profile(cfg: EnvConfig, profile: FarmProfile) -> None:
    cfg.weather = profile.weather
    cfg.crop = profile.crop
    cfg.soil = profile.soil
    cfg.irrigation = profile.irrigation


# =========================================================
# MAIN ENVIRONMENT
# =========================================================

class PrecisionAgricultureMARLEnv:
    """
    Rich multi-agent environment with SDN-aware irrigation and sensing,
    now with per-episode domain-randomized farm profiles (soil + climate).
    """

    def __init__(self, config: EnvConfig):
        self.cfg = config
        self.num_zones = config.num_zones
        self.rng = np.random.default_rng(config.seed)
        random.seed(config.seed)

        self.steps_per_day = int((24 * 60) / config.step_minutes)
        self.max_steps = self.steps_per_day * config.max_episode_days
        self.current_step = 0
        self.current_day = 0

        self.zones: List[ZoneState] = []
        self.sensors: List[SensorState] = []

        self.network_state: Dict[str, float] = {}
        self.weather_state: Dict[str, float] = {}
        self.sdn_metrics_path = get_network_state_path()

        self.global_metrics = {
            "total_water_mm": 0.0,
            "total_energy_j": 0.0,
            "total_network_cost": 0.0,
            "total_packet_loss": 0.0,
            "total_crop_stress": 0.0,
            "total_reward": 0.0,
        }

        self.farm_profile: Optional[FarmProfile] = None

        self.reset()

    def _load_sdn_metrics(self) -> dict:
        """
        Load SDN metrics from the JSON file written by the Ryu controller.

        Expected keys include:
          - latency_ms
          - packet_loss
          - queue_occupancy
          - congestion_level
          - throughput_utilization
          - critical_packets
          - routine_packets
          - background_packets
          - flow_count
          - packet_in_count
          - connected_switches
        """
        if self.sdn_metrics_path.exists():
            try:
                return json.loads(self.sdn_metrics_path.read_text())
            except Exception:
                return {}
        return {}

    # -----------------------------------------------------
    # RESET WITH DOMAIN RANDOMIZATION
    # -----------------------------------------------------
    def reset(self) -> Dict[str, Any]:
        self.current_step = 0
        self.current_day = 0
        self.global_metrics = {
            "total_water_mm": 0.0,
            "total_energy_j": 0.0,
            "total_network_cost": 0.0,
            "total_packet_loss": 0.0,
            "total_crop_stress": 0.0,
            "total_reward": 0.0,
        }

        if self.cfg.domain_randomization:
            self.farm_profile = sample_farm_profile(self.rng, self.cfg)
            apply_farm_profile(self.cfg, self.farm_profile)
        else:
            self.farm_profile = None

        self.zones = []
        self.sensors = []

        for i in range(self.num_zones):
            init_m = float(self.rng.uniform(
                self.cfg.crop.moisture_min,
                self.cfg.crop.moisture_max,
            ))
            zone = ZoneState(
                zone_id=i,
                area_m2=float(self.rng.uniform(800.0, 1600.0)),
                soil_moisture=init_m,
                soil_temperature_c=float(self.rng.uniform(
                    self.cfg.weather.base_temperature_c - 3.0,
                    self.cfg.weather.base_temperature_c + 3.0,
                )),
                humidity_local=float(self.rng.uniform(
                    max(0.2, self.cfg.weather.base_humidity - 0.10),
                    min(0.98, self.cfg.weather.base_humidity + 0.10),
                )),
                crop_health=1.0,
                crop_stage_idx=0,
                retention_factor=float(
                    np.clip(
                        1.0 + self.rng.normal(0, self.cfg.soil.retention_variability_std),
                        0.85,
                        1.15,
                    )
                ),
                infiltration_factor=float(
                    np.clip(
                        self.cfg.irrigation.infiltration_efficiency_base
                        + self.rng.normal(0, self.cfg.soil.infiltration_variability_std),
                        0.60,
                        1.0,
                    )
                ),
            )
            self.zones.append(zone)

            sensor = SensorState(
                zone_id=i,
                battery_j=self.cfg.sensor.battery_capacity_j,
                alive=True,
                last_measured_moisture=init_m,
                last_measured_temp_c=zone.soil_temperature_c,
                last_measured_humidity=zone.humidity_local,
                last_poll_age=0,
            )
            self.sensors.append(sensor)

        self.weather_state = self._compute_weather()
        self.network_state = self._compute_network_state(num_packets=0, critical_packets=0)

        return self.get_all_observations()

    # -----------------------------------------------------
    # TIME / WEATHER / CROP STAGE
    # -----------------------------------------------------
    def _fraction_of_day(self) -> float:
        return (self.current_step % self.steps_per_day) / self.steps_per_day

    def _fraction_of_season(self) -> float:
        return self.current_step / max(1, self.max_steps)

    def _compute_weather(self) -> Dict[str, float]:
        fd = self._fraction_of_day()
        fs = self._fraction_of_season()
        wc = self.cfg.weather

        temp = (
            wc.base_temperature_c
            + wc.daily_temp_amplitude_c * math.sin(2 * math.pi * fd - math.pi / 2)
            + wc.seasonal_temp_amplitude_c * math.sin(2 * math.pi * fs)
            + float(self.rng.normal(0, 0.8))
        )

        humidity = (
            wc.base_humidity
            - wc.daily_humidity_amplitude * math.sin(2 * math.pi * fd - math.pi / 2)
            + float(self.rng.normal(0, 0.03))
        )
        humidity = float(np.clip(humidity, 0.25, 0.95))

        wind = wc.wind_base_mps + wc.wind_amp_mps * abs(math.sin(2 * math.pi * fd)) + float(self.rng.normal(0, 0.2))
        wind = float(np.clip(wind, 0.2, 8.0))

        solar = wc.solar_radiation_base + wc.solar_radiation_amp * max(0.0, math.sin(2 * math.pi * fd))
        solar = float(np.clip(solar, 0.0, 1.2))

        rainfall_mm = 0.0
        if self.rng.random() < wc.rainfall_event_prob:
            rainfall_mm = float(self.rng.uniform(wc.rainfall_mm_min, wc.rainfall_mm_max))

        return {
            "temperature_c": temp,
            "humidity": humidity,
            "wind_mps": wind,
            "solar_radiation": solar,
            "rainfall_mm": rainfall_mm,
        }

    def _update_crop_stage(self) -> None:
        day_idx = self.current_step // self.steps_per_day
        stage_days = self.cfg.crop.growth_stage_days
        cumulative = np.cumsum(stage_days)
        for zone in self.zones:
            if day_idx < cumulative[0]:
                zone.crop_stage_idx = 0
            elif day_idx < cumulative[1]:
                zone.crop_stage_idx = 1
            elif day_idx < cumulative[2]:
                zone.crop_stage_idx = 2
            else:
                zone.crop_stage_idx = 3

    # -----------------------------------------------------
    # NETWORK
    # -----------------------------------------------------
    def set_external_network_metrics(self, metrics: Dict[str, float]) -> None:
        self.network_state.update(metrics)

    def _compute_network_state(self, num_packets: int, critical_packets: int) -> Dict[str, float]:
        nc = self.cfg.network

        if nc.use_external_network_metrics and self.network_state:
            return self.network_state

        background_load = max(0.0, float(self.rng.poisson(nc.background_load_mean)))
        offered_load = num_packets + background_load

        congestion_level = int(min(nc.max_congestion_level, offered_load // max(1, nc.bandwidth_packets_per_step)))
        latency_ms = (
            nc.base_latency_ms
            + congestion_level * nc.congestion_latency_ms
            - critical_packets * nc.critical_priority_boost
        )
        latency_ms = float(max(5.0, latency_ms))

        packet_loss = nc.packet_loss_base + congestion_level * nc.packet_loss_congestion_scale
        packet_loss = float(np.clip(packet_loss, 0.0, 0.35))

        queue_occupancy = float(
            np.clip(offered_load / max(1.0, nc.bandwidth_packets_per_step * 2.0), 0.0, 1.0)
        )
        throughput_utilization = float(
            np.clip(offered_load / max(1.0, nc.bandwidth_packets_per_step), 0.0, 2.0)
        )

        return {
            "background_load": background_load,
            "offered_load": offered_load,
            "congestion_level": congestion_level,
            "latency_ms": latency_ms,
            "packet_loss": packet_loss,
            "queue_occupancy": queue_occupancy,
            "throughput_utilization": throughput_utilization,
        }

    # -----------------------------------------------------
    # SOIL / IRRIGATION
    # -----------------------------------------------------
    def _mm_to_moisture_delta(self, water_mm: float, zone: ZoneState) -> float:
        return 0.012 * water_mm * zone.retention_factor * zone.infiltration_factor

    def _compute_evapotranspiration(self, zone: ZoneState) -> float:
        sc = self.cfg.soil
        w = self.weather_state

        evap = (
            sc.evap_base
            + sc.soil_temp_coupling * max(0.0, w["temperature_c"] - 20.0)
            + sc.wind_evap_coupling * w["wind_mps"]
            + sc.solar_evap_coupling * w["solar_radiation"]
            - sc.humidity_evap_coupling * w["humidity"]
        )
        evap = max(0.0005, evap)

        crop_mult = self.cfg.crop.stage_uptake_multipliers[zone.crop_stage_idx]
        root_uptake = self.cfg.crop.root_uptake_base * crop_mult

        return float(evap + root_uptake)

    def _apply_irrigation(self, zone: ZoneState, action_idx: int) -> Tuple[float, float, float]:
        water_mm = self.cfg.irrigation.action_levels_mm[action_idx]
        raw_delta = self._mm_to_moisture_delta(water_mm, zone)

        runoff = 0.0
        if zone.soil_moisture > self.cfg.irrigation.runoff_threshold:
            runoff = water_mm * self.cfg.irrigation.runoff_penalty_factor

        effective_mm = max(0.0, water_mm - runoff)
        effective_delta = self._mm_to_moisture_delta(effective_mm, zone)

        zone.soil_moisture += effective_delta
        zone.cumulative_water_mm += water_mm
        zone.cumulative_runoff_mm += runoff
        zone.last_irrigation_action = action_idx

        pump_energy_kwh = self._estimate_pump_energy_kwh(zone.area_m2, water_mm)
        return water_mm, runoff, pump_energy_kwh

    def _estimate_pump_energy_kwh(self, area_m2: float, water_mm: float) -> float:
        if water_mm <= 0.0:
            return 0.0
        ic = self.cfg.irrigation
        volume_m3 = area_m2 * (water_mm / 1000.0)
        energy_j = (
            ic.water_density_kg_m3 * ic.gravity_m_s2 * ic.pressure_head_m * volume_m3
        ) / max(0.1, ic.pump_efficiency)
        return energy_j / 3_600_000.0

    def _update_zone_dynamics(self) -> None:
        self.weather_state = self._compute_weather()
        self._update_crop_stage()

        rainfall_mm = self.weather_state["rainfall_mm"]

        for zone in self.zones:
            rainfall_delta = self._mm_to_moisture_delta(rainfall_mm, zone)
            zone.soil_moisture += rainfall_delta

            et = self._compute_evapotranspiration(zone)
            percolation = self.cfg.soil.percolation_rate_base * max(0.0, zone.soil_moisture - self.cfg.soil.field_capacity)
            zone.soil_moisture -= (et + percolation)

            zone.soil_temperature_c = (
                0.7 * zone.soil_temperature_c
                + 0.3 * self.weather_state["temperature_c"]
                + float(self.rng.normal(0, 0.15))
            )
            zone.humidity_local = float(
                np.clip(
                    0.6 * zone.humidity_local + 0.4 * self.weather_state["humidity"] + self.rng.normal(0, 0.01),
                    0.2,
                    0.98,
                )
            )
            zone.soil_moisture = float(np.clip(zone.soil_moisture, 0.0, 1.0))
            self._update_crop_health(zone)

    def _update_crop_health(self, zone: ZoneState) -> None:
        cc = self.cfg.crop

        dry_stress = max(0.0, cc.moisture_min - zone.soil_moisture)
        wet_stress = max(0.0, zone.soil_moisture - cc.moisture_max)

        zone.stress_dry = dry_stress
        zone.stress_wet = wet_stress

        health_penalty = 0.03 * dry_stress + 0.02 * wet_stress
        if zone.soil_moisture < cc.wilting_point:
            health_penalty += 0.08
        if zone.soil_moisture > cc.saturation_point:
            health_penalty += 0.05

        zone.crop_health = float(np.clip(zone.crop_health - health_penalty + 0.005, 0.0, 1.0))

    # -----------------------------------------------------
    # SENSOR DYNAMICS
    # -----------------------------------------------------
    def _sensor_idle_cost(self) -> float:
        return self.cfg.sensor.idle_energy_per_step_j

    def _poll_sensor(self, zone: ZoneState, sensor: SensorState) -> Tuple[bool, Dict[str, float]]:
        sc = self.cfg.sensor
        net = self.network_state

        if not sensor.alive:
            return False, {}

        sensor.battery_j -= (sc.sample_energy_j + sc.tx_energy_j)
        if sensor.battery_j <= sc.failure_battery_threshold_j:
            sensor.alive = False
            return False, {}

        transmission_failed = self.rng.random() < (
            sc.dropout_prob + net.get("packet_loss", 0.0)
        )

        noisy_m = float(np.clip(zone.soil_moisture + self.rng.normal(0, sc.noise_std), 0.0, 1.0))
        noisy_t = float(zone.soil_temperature_c + self.rng.normal(0, 0.2))
        noisy_h = float(np.clip(zone.humidity_local + self.rng.normal(0, 0.02), 0.0, 1.0))

        if transmission_failed:
            sensor.failed_transmissions += 1
            sensor.last_poll_age += 1
            return False, {}

        sensor.last_measured_moisture = noisy_m
        sensor.last_measured_temp_c = noisy_t
        sensor.last_measured_humidity = noisy_h
        sensor.last_poll_age = 0
        sensor.total_polls += 1
        sensor.successful_transmissions += 1

        return True, {
            "moisture": noisy_m,
            "temperature_c": noisy_t,
            "humidity": noisy_h,
        }

    def _advance_sensor_ages_and_idle(self):
        total_idle = 0.0
        for sensor in self.sensors:
            if not sensor.alive:
                continue
            sensor.battery_j -= self._sensor_idle_cost()
            total_idle += self._sensor_idle_cost()
            if sensor.battery_j <= self.cfg.sensor.failure_battery_threshold_j:
                sensor.alive = False
            sensor.last_poll_age = min(sensor.last_poll_age + 1, self.cfg.sensor.max_staleness_steps)
        return total_idle

    # -----------------------------------------------------
    # OBSERVATIONS
    # -----------------------------------------------------
    def get_zone_observation(self, zone_id: int) -> np.ndarray:
        zone = self.zones[zone_id]
        sensor = self.sensors[zone_id]
        net = self.network_state
        w = self.weather_state

        obs = np.array([
            zone.soil_moisture,
            sensor.last_measured_moisture,
            sensor.last_poll_age / max(1, self.cfg.sensor.max_staleness_steps),
            zone.soil_temperature_c / 50.0,
            zone.humidity_local,
            zone.crop_health,
            zone.crop_stage_idx / 3.0,
            zone.last_irrigation_action / max(1, len(self.cfg.irrigation.action_levels_mm) - 1),
            net.get("congestion_level", 0) / max(1, self.cfg.network.max_congestion_level),
            net.get("latency_ms", self.cfg.network.base_latency_ms) / 200.0,
            net.get("packet_loss", 0.0),
            net.get("queue_occupancy", 0.0),
            net.get("throughput_utilization", 0.0),
            w["temperature_c"] / 50.0,
            w["humidity"],
            w["rainfall_mm"] / 20.0,
            self.cfg.crop.moisture_target,
        ], dtype=np.float32)
        return obs

    def get_sensor_observation(self, zone_id: int) -> np.ndarray:
        zone = self.zones[zone_id]
        sensor = self.sensors[zone_id]
        net = self.network_state

        obs = np.array([
            sensor.last_measured_moisture,
            sensor.last_measured_temp_c / 50.0,
            sensor.last_measured_humidity,
            sensor.battery_j / self.cfg.sensor.battery_capacity_j,
            float(sensor.alive),
            sensor.last_poll_age / max(1, self.cfg.sensor.max_staleness_steps),
            zone.crop_health,
            net.get("congestion_level", 0) / max(1, self.cfg.network.max_congestion_level),
            net.get("latency_ms", self.cfg.network.base_latency_ms) / 200.0,
            net.get("packet_loss", 0.0),
            net.get("queue_occupancy", 0.0),
            net.get("throughput_utilization", 0.0),
        ], dtype=np.float32)
        return obs

    def get_global_state(self) -> np.ndarray:
        features = []
        for z, s in zip(self.zones, self.sensors):
            features.extend([
                z.soil_moisture,
                z.soil_temperature_c / 50.0,
                z.humidity_local,
                z.crop_health,
                z.crop_stage_idx / 3.0,
                z.last_irrigation_action / max(1, len(self.cfg.irrigation.action_levels_mm) - 1),
                s.last_measured_moisture,
                s.battery_j / self.cfg.sensor.battery_capacity_j,
                float(s.alive),
                s.last_poll_age / max(1, self.cfg.sensor.max_staleness_steps),
            ])

        features.extend([
            self.weather_state["temperature_c"] / 50.0,
            self.weather_state["humidity"],
            self.weather_state["wind_mps"] / 10.0,
            self.weather_state["solar_radiation"],
            self.weather_state["rainfall_mm"] / 20.0,
            self.network_state.get("congestion_level", 0) / max(1, self.cfg.network.max_congestion_level),
            self.network_state.get("latency_ms", self.cfg.network.base_latency_ms) / 200.0,
            self.network_state.get("packet_loss", 0.0),
            self.network_state.get("queue_occupancy", 0.0),
            self.current_step / max(1, self.max_steps),
        ])
        return np.array(features, dtype=np.float32)

    def get_all_observations(self) -> Dict[str, Any]:
        return {
            "zone_observations": [self.get_zone_observation(i) for i in range(self.num_zones)],
            "sensor_observations": [self.get_sensor_observation(i) for i in range(self.num_zones)],
            "global_state": self.get_global_state(),
            "action_masks": self.get_action_masks(),
        }

    def get_action_masks(self) -> Dict[str, List[np.ndarray]]:
        zone_masks = []
        sensor_masks = []
        for i in range(self.num_zones):
            sensor_alive = self.sensors[i].alive
            zone_masks.append(np.ones(len(self.cfg.irrigation.action_levels_mm), dtype=np.int32))
            sensor_masks.append(np.array([1, 1 if sensor_alive else 0], dtype=np.int32))
        return {
            "zone_masks": zone_masks,
            "sensor_masks": sensor_masks,
        }

    # -----------------------------------------------------
    # REWARD
    # -----------------------------------------------------
    def _compute_fairness_penalty(self) -> float:
        moisture_vals = np.array([z.soil_moisture for z in self.zones], dtype=np.float32)
        if len(moisture_vals) <= 1:
            return 0.0
        return float(np.std(moisture_vals))

    def _compute_crop_stress(self) -> float:
        return float(sum(z.stress_dry + 0.6 * z.stress_wet for z in self.zones))

    def _compute_staleness_penalty(self) -> float:
        penalty = 0.0
        for s in self.sensors:
            if not s.alive:
                penalty += 1.0
            elif s.last_poll_age > self.cfg.sensor.stale_penalty_age:
                penalty += (s.last_poll_age - self.cfg.sensor.stale_penalty_age) / self.cfg.sensor.max_staleness_steps
        return float(penalty)

    def _compute_battery_penalty(self) -> float:
        penalty = 0.0
        for s in self.sensors:
            frac = s.battery_j / self.cfg.sensor.battery_capacity_j
            if frac < 0.15:
                penalty += (0.15 - frac)
            if not s.alive:
                penalty += 1.0
        return float(penalty)

    def _compute_irrigation_smoothness_penalty(self, prev_actions: List[int], new_actions: List[int]) -> float:
        if not prev_actions:
            return 0.0
        return float(np.mean(np.abs(np.array(prev_actions) - np.array(new_actions))))

    # -----------------------------------------------------
    # STEP
    # -----------------------------------------------------
    def step(
        self,
        zone_actions: List[int],
        sensor_actions: List[int],
        external_network_metrics: Optional[Dict[str, float]] = None,
    ) -> Tuple[Dict[str, Any], float, bool, Dict[str, Any]]:
        assert len(zone_actions) == self.num_zones, "zone_actions length mismatch"
        assert len(sensor_actions) == self.num_zones, "sensor_actions length mismatch"

        if external_network_metrics is not None:
            self.set_external_network_metrics(external_network_metrics)

        prev_actions = [z.last_irrigation_action for z in self.zones]

        water_used_total = 0.0
        runoff_total = 0.0
        pump_energy_kwh_total = 0.0

        for i, action_idx in enumerate(zone_actions):
            if action_idx < 0 or action_idx >= len(self.cfg.irrigation.action_levels_mm):
                raise ValueError(f"Invalid zone action {action_idx} for zone {i}")
            w_mm, runoff_mm, pump_kwh = self._apply_irrigation(self.zones[i], action_idx)
            water_used_total += w_mm
            runoff_total += runoff_mm
            pump_energy_kwh_total += pump_kwh

        num_poll_packets = int(sum(1 for a in sensor_actions if a == 1))
        num_control_packets = int(sum(1 for a in zone_actions if a > 0))
        total_packets = num_poll_packets + num_control_packets
        critical_packets = num_control_packets
        self.network_state = self._compute_network_state(total_packets, critical_packets)

        idle_energy_j = self._advance_sensor_ages_and_idle()

        poll_energy_j = 0.0
        successful_polls = 0
        failed_polls = 0

        for i, action in enumerate(sensor_actions):
            if action not in (0, 1):
                raise ValueError(f"Invalid sensor action {action} for zone {i}")

            if action == 1 and self.sensors[i].alive:
                poll_energy_j += (self.cfg.sensor.sample_energy_j + self.cfg.sensor.tx_energy_j)
                success, _ = self._poll_sensor(self.zones[i], self.sensors[i])
                if success:
                    successful_polls += 1
                else:
                    failed_polls += 1

        self._update_zone_dynamics()

        sdn = self._load_sdn_metrics()
        if sdn:
            self.network_state.update({
                "latency_ms": sdn.get("latency_ms", self.network_state.get("latency_ms", 0.0)),
                "packet_loss": sdn.get("packet_loss", self.network_state.get("packet_loss", 0.0)),
                "queue_occupancy": sdn.get("queue_occupancy", self.network_state.get("queue_occupancy", 0.0)),
                "congestion_level": sdn.get("congestion_level", self.network_state.get("congestion_level", 0)),
                "throughput_utilization": sdn.get("throughput_utilization", self.network_state.get("throughput_utilization", 0.0)),
                "critical_packets": sdn.get("critical_packets", self.network_state.get("critical_packets", 0)),
                "routine_packets": sdn.get("routine_packets", self.network_state.get("routine_packets", 0)),
                "background_packets": sdn.get("background_packets", self.network_state.get("background_packets", 0)),
                "flow_count": sdn.get("flow_count", self.network_state.get("flow_count", 0)),
                "packet_in_count": sdn.get("packet_in_count", self.network_state.get("packet_in_count", 0)),
                "connected_switches": sdn.get("connected_switches", self.network_state.get("connected_switches", 0)),
            })

        crop_stress = self._compute_crop_stress()
        staleness_pen = self._compute_staleness_penalty()
        battery_pen = self._compute_battery_penalty()
        fairness_pen = self._compute_fairness_penalty()
        smoothness_pen = self._compute_irrigation_smoothness_penalty(prev_actions, zone_actions)

        network_cost = (
            self.network_state.get("latency_ms", 0.0) / 100.0
            + self.network_state.get("queue_occupancy", 0.0)
            + self.network_state.get("packet_loss", 0.0) * 10.0
        )

        rc = self.cfg.reward
        reward = -(
            rc.water_weight * water_used_total
            + rc.energy_weight * (idle_energy_j + poll_energy_j + pump_energy_kwh_total * 3600.0)
            + rc.network_weight * network_cost
            + rc.crop_stress_weight * crop_stress
            + rc.over_irrigation_weight * runoff_total
            + rc.sensor_staleness_weight * staleness_pen
            + rc.packet_loss_weight * failed_polls
            + rc.battery_depletion_weight * battery_pen
            + rc.irrigation_smoothness_weight * smoothness_pen
            + rc.fairness_weight * fairness_pen
        )

        self.current_step += 1
        self.current_day = self.current_step // self.steps_per_day
        done = self.current_step >= self.max_steps

        self.global_metrics["total_water_mm"] += water_used_total
        self.global_metrics["total_energy_j"] += (idle_energy_j + poll_energy_j)
        self.global_metrics["total_network_cost"] += network_cost
        self.global_metrics["total_packet_loss"] += failed_polls
        self.global_metrics["total_crop_stress"] += crop_stress
        self.global_metrics["total_reward"] += reward

        obs = self.get_all_observations()

        info = {
            "step": self.current_step,
            "day": self.current_day,
            "weather": dict(self.weather_state),
            "network": dict(self.network_state),
            "metrics_step": {
                "water_used_mm": water_used_total,
                "runoff_mm": runoff_total,
                "pump_energy_kwh": pump_energy_kwh_total,
                "sensor_energy_j": idle_energy_j + poll_energy_j,
                "successful_polls": successful_polls,
                "failed_polls": failed_polls,
                "crop_stress": crop_stress,
                "staleness_penalty": staleness_pen,
                "battery_penalty": battery_pen,
                "fairness_penalty": fairness_pen,
                "smoothness_penalty": smoothness_pen,
                "network_cost": network_cost,
                "reward": reward,
            },
            "global_metrics": dict(self.global_metrics),
            "zone_snapshot": [asdict(z) for z in self.zones],
            "sensor_snapshot": [asdict(s) for s in self.sensors],
            "farm_profile": asdict(self.farm_profile) if self.farm_profile is not None else None,
        }

        return obs, float(reward), done, info

    # -----------------------------------------------------
    # SPACES / SUMMARY
    # -----------------------------------------------------
    @property
    def zone_action_size(self) -> int:
        return len(self.cfg.irrigation.action_levels_mm)

    @property
    def sensor_action_size(self) -> int:
        return 2

    @property
    def num_zone_agents(self) -> int:
        return self.num_zones

    @property
    def num_sensor_agents(self) -> int:
        return self.num_zones
    # =========================================================
    # Integration Export Helpers
    # =========================================================

    def export_zone_state(self, zone_index: int, timestamp: float):
        """
        Export one zone into the Integration Layer format.

        This method intentionally returns only data that
        the SDN layer is allowed to observe.
        """

        from integration.contracts import (
            ZoneState,
            env_to_network_zone,
        )

        zone = self.zones[zone_index]

        return ZoneState(
            zone_id=env_to_network_zone(zone_index),

            soil_moisture=zone.soil_moisture,
            soil_temperature_c=zone.soil_temperature_c,
            humidity_local=zone.humidity_local,

            crop_health=zone.crop_health,
            crop_stage_idx=zone.crop_stage_idx,

            timestamp=timestamp,
        )


    def export_weather_state(self):
        """
        Export current global weather.
        """

        from integration.contracts import WeatherState

        return WeatherState(
            temperature_c=self.weather_state["temperature_c"],
            humidity=self.weather_state["humidity"],
            wind_mps=self.weather_state["wind_mps"],
            rainfall_mm=self.weather_state["rainfall_mm"],
            solar_radiation=self.weather_state["solar_radiation"],
        )


    def export_network_state(self):
        """
        Export current SDN metrics.
        """

        from integration.contracts import NetworkState

        return NetworkState(
            latency_ms=self.network_state.get("latency_ms", 0.0),
            packet_loss=self.network_state.get("packet_loss", 0.0),
            queue_occupancy=self.network_state.get("queue_occupancy", 0.0),
            throughput_utilization=self.network_state.get(
                "throughput_utilization",
                0.0,
            ),
            congestion_level=self.network_state.get(
                "congestion_level",
                0,
            ),
        )

    def summary(self) -> Dict[str, Any]:
        return {
            "config": asdict(self.cfg),
            "num_zones": self.num_zones,
            "steps_per_day": self.steps_per_day,
            "max_steps": self.max_steps,
            "zone_obs_dim": int(self.get_zone_observation(0).shape[0]),
            "sensor_obs_dim": int(self.get_sensor_observation(0).shape[0]),
            "global_state_dim": int(self.get_global_state().shape[0]),
            "zone_action_size": self.zone_action_size,
            "sensor_action_size": self.sensor_action_size,
        }


# =========================================================
# OPTIONAL SMOKE TEST
# =========================================================

if __name__ == "__main__":
    cfg = EnvConfig(num_zones=4, max_episode_days=2, step_minutes=30, seed=7)
    env = PrecisionAgricultureMARLEnv(cfg)

    print("ENV SUMMARY")
    print(env.summary())
    if env.farm_profile is not None:
        print("Farm profile:", env.farm_profile.name, env.farm_profile.soil_type, env.farm_profile.climate_type)

    obs = env.reset()
    done = False

    while not done:
        zone_actions = [np.random.randint(0, env.zone_action_size) for _ in range(env.num_zone_agents)]
        sensor_actions = [np.random.randint(0, env.sensor_action_size) for _ in range(env.num_sensor_agents)]

        obs, reward, done, info = env.step(zone_actions, sensor_actions)
        if info["step"] % 10 == 0 or done:
            print(
                f"step={info['step']:3d} "
                f"reward={reward:8.3f} "
                f"water={info['metrics_step']['water_used_mm']:.2f} "
                f"stress={info['metrics_step']['crop_stress']:.3f} "
                f"lat={info['network']['latency_ms']:.1f}ms "
                f"loss={info['network']['packet_loss']:.3f}"
            )

    print("FINAL METRICS")
    print(info["global_metrics"])
