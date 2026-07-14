"""
env_state_publisher.py

Continuously publishes snapshots from PrecisionAgricultureMARLEnv into the
integration layer.

This module is intentionally environment-side only. It does not depend on:

- Mininet
- Ryu
- Sensor nodes
- Gateway
- Prometheus
- Grafana
- Socket communication
"""

from __future__ import annotations

import argparse
import logging
import time
from pathlib import Path
from typing import Optional

from env.precision_agri_env import EnvConfig, PrecisionAgricultureMARLEnv
from integration.file_state_store import FileZoneStateStore
from integration.integration_config import (
    DEFAULT_PUBLISH_INTERVAL_SECONDS,
    DEFAULT_SNAPSHOT_PATH,
    DEFAULT_RUNTIME_CONFIG_PATH,
    resolve_zone_count,
)
from integration.snapshot_builder import SnapshotBuilder
from integration.state_store import ZoneStateStore


log = logging.getLogger(__name__)


class EnvStatePublisher:
    """
    Periodically publishes the latest environment state into a ZoneStateStore.

    By default, the publisher advances the environment with no-op actions
    between publications so the snapshot evolves over time even before the
    SDN layer begins driving decisions.
    """

    def __init__(
        self,
        env: PrecisionAgricultureMARLEnv,
        store: Optional[ZoneStateStore] = None,
        publish_interval_seconds: float = DEFAULT_PUBLISH_INTERVAL_SECONDS,
        auto_step: bool = True,
        auto_reset_on_done: bool = True,
    ) -> None:
        if publish_interval_seconds <= 0:
            raise ValueError("publish_interval_seconds must be > 0")

        self.env = env
        self.builder = SnapshotBuilder(env)
        self.store = store or FileZoneStateStore(str(DEFAULT_SNAPSHOT_PATH))
        self.publish_interval_seconds = float(publish_interval_seconds)
        self.auto_step = auto_step
        self.auto_reset_on_done = auto_reset_on_done
        self.publish_count = 0
        self._running = False

    def build_snapshot(self):
        """
        Build the current farm snapshot from the environment.
        """
        return self.builder.build()

    def publish_once(self) -> None:
        """
        Build and publish a single environment snapshot.
        """
        snapshot = self.build_snapshot()
        self.store.publish(snapshot)
        self.publish_count += 1

        log.info(
            "Published snapshot #%d step=%d zones=%d",
            self.publish_count,
            snapshot.metadata.step,
            len(snapshot.zones),
        )

    def step_environment(self) -> bool:
        """
        Advance the environment by one step using placeholder no-op actions.

        Returns
        -------
        bool
            True if the environment reached the end of the episode.
        """
        zone_actions = [0] * self.env.num_zone_agents
        sensor_actions = [0] * self.env.num_sensor_agents

        _, _, done, _ = self.env.step(
            zone_actions=zone_actions,
            sensor_actions=sensor_actions,
        )

        if done and self.auto_reset_on_done:
            log.info("Environment episode completed at step=%d; resetting.", self.env.current_step)
            self.env.reset()
            return False

        return done

    def run(self, max_cycles: Optional[int] = None) -> None:
        """
        Run the publisher until interrupted.

        Parameters
        ----------
        max_cycles
            Optional limit for the number of publish cycles after the initial
            publication. Mainly useful for smoke tests.
        """
        self._running = True
        cycles_completed = 0

        log.info(
            "Starting environment state publisher interval=%.2fs store=%s auto_step=%s",
            self.publish_interval_seconds,
            self._describe_store(),
            self.auto_step,
        )

        try:
            self.publish_once()

            while self._running:
                if max_cycles is not None and cycles_completed >= max_cycles:
                    break

                time.sleep(self.publish_interval_seconds)

                if self.auto_step:
                    done = self.step_environment()
                    if done and not self.auto_reset_on_done:
                        self.publish_once()
                        break

                self.publish_once()
                cycles_completed += 1

        except KeyboardInterrupt:
            log.info("Publisher interrupted by user. Shutting down cleanly.")
        finally:
            self._running = False
            log.info("Publisher stopped after %d snapshot(s).", self.publish_count)

    def stop(self) -> None:
        """
        Request a clean stop for the publish loop.
        """
        self._running = False

    def _describe_store(self) -> str:
        snapshot_path = getattr(self.store, "snapshot_path", None)
        if snapshot_path is None:
            return self.store.__class__.__name__
        return str(snapshot_path)


def build_arg_parser() -> argparse.ArgumentParser:
    """
    Build the command-line interface for the environment publisher.
    """
    parser = argparse.ArgumentParser(
        description="Publish PrecisionAgricultureMARLEnv snapshots to the integration layer.",
    )
    parser.add_argument(
        "--snapshot-path",
        type=Path,
        default=DEFAULT_SNAPSHOT_PATH,
        help=f"Path to the published farm snapshot JSON (default: {DEFAULT_SNAPSHOT_PATH})",
    )
    parser.add_argument(
        "--publish-interval",
        type=float,
        default=DEFAULT_PUBLISH_INTERVAL_SECONDS,
        help="Seconds between published snapshots.",
    )
    parser.add_argument(
        "--zones",
        type=int,
        default=None,
        help=(
            "Number of farm zones for a standalone environment. If omitted, "
            "the publisher uses the active integration runtime config written "
            f"by the topology at {DEFAULT_RUNTIME_CONFIG_PATH}, or falls back "
            "to the shared default."
        ),
    )
    parser.add_argument(
        "--step-minutes",
        type=int,
        default=30,
        help="Environment step duration in minutes.",
    )
    parser.add_argument(
        "--max-episode-days",
        type=int,
        default=10,
        help="Maximum episode length in days.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed used for the standalone environment.",
    )
    parser.add_argument(
        "--max-cycles",
        type=int,
        default=None,
        help="Optional bounded number of publish cycles after the initial snapshot.",
    )
    parser.add_argument(
        "--no-auto-step",
        action="store_true",
        help="Publish the current environment state without stepping between snapshots.",
    )
    parser.add_argument(
        "--no-auto-reset",
        action="store_true",
        help="Stop after the environment episode completes instead of resetting.",
    )
    return parser


def main() -> None:
    """
    Executable entry point for running the environment state publisher.
    """
    logging.basicConfig(
        level=logging.INFO,
        format="[ENV-PUB %(asctime)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    args = build_arg_parser().parse_args()

    runtime_config_exists = DEFAULT_RUNTIME_CONFIG_PATH.exists()
    resolved_zones = resolve_zone_count(
        args.zones,
        prefer_persisted=True,
        persist_resolved=args.zones is not None,
    )

    if args.zones is not None:
        log.info(
            "Using zones=%d from explicit publisher CLI override and updating %s",
            resolved_zones,
            DEFAULT_RUNTIME_CONFIG_PATH,
        )
    elif runtime_config_exists:
        log.info(
            "Using zones=%d from shared integration runtime config %s",
            resolved_zones,
            DEFAULT_RUNTIME_CONFIG_PATH,
        )
    else:
        log.info(
            "Using zones=%d from shared integration default",
            resolved_zones,
        )

    env_config = EnvConfig(
        num_zones=resolved_zones,
        step_minutes=args.step_minutes,
        max_episode_days=args.max_episode_days,
        seed=args.seed,
    )
    env = PrecisionAgricultureMARLEnv(env_config)

    store = FileZoneStateStore(str(args.snapshot_path))
    publisher = EnvStatePublisher(
        env=env,
        store=store,
        publish_interval_seconds=args.publish_interval,
        auto_step=not args.no_auto_step,
        auto_reset_on_done=not args.no_auto_reset,
    )
    publisher.run(max_cycles=args.max_cycles)


if __name__ == "__main__":
    main()
