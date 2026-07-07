from env.precision_agri_env import PrecisionAgricultureMARLEnv, EnvConfig

cfg = EnvConfig(
    num_zones=4,          # pick what matches your config
    max_episode_days=3,
    step_minutes=30,
)

env = PrecisionAgricultureMARLEnv(cfg)

print("Resetting env...")
obs = env.reset()
print("Initial zone obs shape:", obs["zones"].shape)
print("Initial sensor obs shape:", obs["sensors"].shape)

# Example dummy actions: one action per zone/sensor
zone_actions = [0] * cfg.num_zones      # e.g. keep irrigation off
sensor_actions = [1] * cfg.num_zones    # e.g. poll sensors

print("Stepping env...")
obs, reward, done, info = env.step(zone_actions, sensor_actions)

print("Reward:", reward)
print("Done:", done)
print("Network state from info:", info.get("network"))
print("Zone obs sample:", obs["zones"][0])
print("Sensor obs sample:", obs["sensors"][0])