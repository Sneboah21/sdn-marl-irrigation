from __future__ import annotations

from typing import Dict, Any, Optional, List
import functools
import numpy as np

try:
    from gymnasium import spaces
except ImportError as e:
    raise ImportError(
        "gymnasium is required. Install with: pip install gymnasium"
    ) from e

try:
    from pettingzoo import ParallelEnv
except ImportError as e:
    raise ImportError(
        "pettingzoo is required. Install with: pip install pettingzoo"
    ) from e

from env.precision_agri_env import PrecisionAgricultureMARLEnv, EnvConfig


class PrecisionAgriParallelEnv(ParallelEnv):
    """
    PettingZoo ParallelEnv wrapper for the PrecisionAgricultureMARLEnv.

    Agent types:
        - zone_i   : irrigation control agent for zone i
        - sensor_i : polling control agent for zone i

    Each environment step expects a dictionary:
        {
            "zone_0": int,
            "zone_1": int,
            ...
            "sensor_0": int,
            "sensor_1": int,
            ...
        }

    Returns observations in the form:
        {
            agent_name: {
                "observation": np.ndarray,
                "action_mask": np.ndarray
            }
        }

    Reward:
        Shared cooperative reward assigned to all currently active agents.
    """

    metadata = {
        "name": "precision_agri_parallel_v0",
        "render_modes": [],
        "is_parallelizable": True,
    }

    def __init__(self, config: EnvConfig):
        super().__init__()

        self.config = config
        self.base_env = PrecisionAgricultureMARLEnv(config)
        self.num_zones = self.base_env.num_zones

        self.zone_agents: List[str] = [f"zone_{i}" for i in range(self.num_zones)]
        self.sensor_agents: List[str] = [f"sensor_{i}" for i in range(self.num_zones)]

        self.possible_agents: List[str] = self.zone_agents + self.sensor_agents
        self.agents: List[str] = self.possible_agents[:]

        self._zone_obs_dim = int(self.base_env.get_zone_observation(0).shape[0])
        self._sensor_obs_dim = int(self.base_env.get_sensor_observation(0).shape[0])
        self._zone_action_dim = int(self.base_env.zone_action_size)
        self._sensor_action_dim = int(self.base_env.sensor_action_size)

        self._observation_spaces = {
            **{
                agent: spaces.Dict(
                    {
                        "observation": spaces.Box(
                            low=-np.inf,
                            high=np.inf,
                            shape=(self._zone_obs_dim,),
                            dtype=np.float32,
                        ),
                        "action_mask": spaces.Box(
                            low=0,
                            high=1,
                            shape=(self._zone_action_dim,),
                            dtype=np.int8,
                        ),
                    }
                )
                for agent in self.zone_agents
            },
            **{
                agent: spaces.Dict(
                    {
                        "observation": spaces.Box(
                            low=-np.inf,
                            high=np.inf,
                            shape=(self._sensor_obs_dim,),
                            dtype=np.float32,
                        ),
                        "action_mask": spaces.Box(
                            low=0,
                            high=1,
                            shape=(self._sensor_action_dim,),
                            dtype=np.int8,
                        ),
                    }
                )
                for agent in self.sensor_agents
            },
        }

        self._action_spaces = {
            **{agent: spaces.Discrete(self._zone_action_dim) for agent in self.zone_agents},
            **{agent: spaces.Discrete(self._sensor_action_dim) for agent in self.sensor_agents},
        }

    @functools.lru_cache(maxsize=None)
    def observation_space(self, agent: str):
        return self._observation_spaces[agent]

    @functools.lru_cache(maxsize=None)
    def action_space(self, agent: str):
        return self._action_spaces[agent]

    def _build_observations(self, raw_obs: Dict[str, Any]) -> Dict[str, Dict[str, np.ndarray]]:
        observations: Dict[str, Dict[str, np.ndarray]] = {}

        zone_obs_list = raw_obs["zone_observations"]
        sensor_obs_list = raw_obs["sensor_observations"]
        zone_masks = raw_obs["action_masks"]["zone_masks"]
        sensor_masks = raw_obs["action_masks"]["sensor_masks"]

        for i, agent in enumerate(self.zone_agents):
            observations[agent] = {
                "observation": np.asarray(zone_obs_list[i], dtype=np.float32),
                "action_mask": np.asarray(zone_masks[i], dtype=np.int8),
            }

        for i, agent in enumerate(self.sensor_agents):
            observations[agent] = {
                "observation": np.asarray(sensor_obs_list[i], dtype=np.float32),
                "action_mask": np.asarray(sensor_masks[i], dtype=np.int8),
            }

        return observations

    def _extract_actions(self, actions: Dict[str, int]) -> tuple[list[int], list[int]]:
        zone_actions = []
        sensor_actions = []

        for i, agent in enumerate(self.zone_agents):
            if agent not in actions:
                raise KeyError(f"Missing action for required agent: {agent}")
            action = int(actions[agent])
            if action < 0 or action >= self._zone_action_dim:
                raise ValueError(f"Invalid action {action} for {agent}")
            zone_actions.append(action)

        for i, agent in enumerate(self.sensor_agents):
            if agent not in actions:
                raise KeyError(f"Missing action for required agent: {agent}")
            action = int(actions[agent])
            if action < 0 or action >= self._sensor_action_dim:
                raise ValueError(f"Invalid action {action} for {agent}")
            sensor_actions.append(action)

        return zone_actions, sensor_actions

    def reset(self, seed: Optional[int] = None, options: Optional[dict] = None):
        if seed is not None:
            np.random.seed(seed)

        self.agents = self.possible_agents[:]
        raw_obs = self.base_env.reset()
        observations = self._build_observations(raw_obs)

        infos = {
            agent: {
                "agent_type": "zone" if agent.startswith("zone_") else "sensor",
                "reset": True,
            }
            for agent in self.agents
        }
        return observations, infos

    def step(self, actions: Dict[str, int]):
        if len(self.agents) == 0:
            return {}, {}, {}, {}, {}

        if actions is None:
            raise ValueError("Actions dictionary cannot be None.")

        zone_actions, sensor_actions = self._extract_actions(actions)

        raw_obs, shared_reward, done, info = self.base_env.step(
            zone_actions=zone_actions,
            sensor_actions=sensor_actions,
        )

        observations = self._build_observations(raw_obs)

        rewards = {}
        terminations = {}
        truncations = {}
        infos = {}

        for agent in self.agents:
            rewards[agent] = float(shared_reward)
            terminations[agent] = bool(done)
            truncations[agent] = False
            infos[agent] = {
                "agent_type": "zone" if agent.startswith("zone_") else "sensor",
                "shared_reward": float(shared_reward),
                "step": info["step"],
                "day": info["day"],
                "network": info["network"],
                "metrics_step": info["metrics_step"],
            }

        if done:
            self.agents = []

        return observations, rewards, terminations, truncations, infos

    def render(self):
        pass

    def close(self):
        pass


def env(config: Optional[EnvConfig] = None) -> PrecisionAgriParallelEnv:
    """
    Convenience constructor.
    """
    if config is None:
        config = EnvConfig()
    return PrecisionAgriParallelEnv(config)


if __name__ == "__main__":
    cfg = EnvConfig(num_zones=4, max_episode_days=2, step_minutes=30, seed=123)
    parallel_env = PrecisionAgriParallelEnv(cfg)

    observations, infos = parallel_env.reset(seed=123)
    print("Agents:", parallel_env.agents)
    print("Zone obs shape:", observations["zone_0"]["observation"].shape)
    print("Sensor obs shape:", observations["sensor_0"]["observation"].shape)

    while parallel_env.agents:
        actions = {
            agent: parallel_env.action_space(agent).sample()
            for agent in parallel_env.agents
        }
        observations, rewards, terminations, truncations, infos = parallel_env.step(actions)

        sample_agent = list(rewards.keys())[0]
        print(
            f"step={infos[sample_agent]['step']} "
            f"reward={rewards[sample_agent]:.3f} "
            f"latency={infos[sample_agent]['network']['latency_ms']:.2f}ms "
            f"stress={infos[sample_agent]['metrics_step']['crop_stress']:.4f}"
        )

    parallel_env.close()