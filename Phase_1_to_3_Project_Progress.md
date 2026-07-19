# RL--SDN Precision Agriculture Project Progress

## Overview

This document summarizes the work completed up to the end of **Phase 3**
of the project. The goal is to build a modular precision agriculture
platform where a Multi-Agent Reinforcement Learning (MARL) environment
interacts with an SDN-based irrigation network through a clean
integration layer.

------------------------------------------------------------------------

# Architecture

    RL Environment
          │
          ▼
    Integration Layer
          │
          ├── Observation Pipeline
          └── Action Pipeline
          │
          ▼
    Gateway
          │
          ▼
    SDN (Mininet + Ryu)

The integration layer acts as the only communication bridge between the
RL environment and the SDN infrastructure.

------------------------------------------------------------------------

# Phase 1 -- Observation Pipeline

Completed:

-   Designed shared observation contracts in `integration/contracts.py`
-   Implemented:
    -   `WeatherState`
    -   `NetworkState`
    -   `ZoneState`
    -   `FarmMetadata`
    -   `FarmSnapshot`
-   Added serialization helpers (`to_dict()` / `from_dict()`).
-   Implemented `SnapshotBuilder` to convert the environment into a
    `FarmSnapshot`.
-   Implemented `ZoneStateStore` abstraction.
-   Implemented `FileZoneStateStore` with:
    -   atomic writes
    -   JSON persistence
    -   snapshot retrieval
    -   per-zone retrieval
-   Implemented `EnvStatePublisher`:
    -   periodic publishing
    -   configurable interval
    -   automatic environment stepping
    -   automatic reset after episode completion

Result:

    Environment
          │
    SnapshotBuilder
          │
    FarmSnapshot
          │
    FileZoneStateStore
          │
    farm_snapshot.json

------------------------------------------------------------------------

# Phase 2 -- Shared Integration Configuration

Completed:

-   Introduced `integration_config.py`.
-   Centralized:
    -   snapshot path
    -   publish interval
    -   runtime configuration
    -   default zone count
-   Added runtime configuration persistence:
    -   `runtime_config.json`
-   Topology now owns the runtime zone count.
-   Publisher automatically reads the runtime configuration.
-   Eliminated hardcoded mismatch between topology zones and publisher
    zones.

Result:

-   Single source of truth for experiment configuration.
-   Topology and publisher always agree on the number of zones.

------------------------------------------------------------------------

# Phase 3 -- Action Pipeline

Designed an action pipeline mirroring the observation pipeline.

## Shared Contracts

Extended `integration/contracts.py` with:

-   `ZoneAction`
-   `ActionMetadata`
-   `FarmAction`
-   `create_action()`

Design principles:

-   Semantic actions only
-   No sockets
-   No Mininet
-   No Ryu
-   No gateway logic
-   No RL algorithm logic

Supported commands:

-   OPEN
-   CLOSE
-   SET_FLOW

`ZoneAction` validates:

-   `SET_FLOW` requires `flow_rate`
-   `flow_rate` must lie in `[0.0, 1.0]`

------------------------------------------------------------------------

## Action Builder

Implemented:

`integration/action_builder.py`

Responsibilities:

-   Accept already-normalized semantic decisions.
-   Construct `ZoneAction` objects.
-   Create a `FarmAction`.
-   Remain completely stateless.

It intentionally performs **no policy decoding**.

------------------------------------------------------------------------

## Action State Store

Implemented:

`integration/action_state_store.py`

Features:

-   Atomic JSON writes
-   Read latest action
-   Read action for a single zone
-   Graceful handling of missing/corrupt files
-   `exists()`
-   `clear()`

Produces:

    farm_action.json

------------------------------------------------------------------------

## Action Publisher

Implemented:

`integration/action_publisher.py`

Responsibilities:

-   Build actions
-   Publish actions
-   Log publication
-   Return published `FarmAction`

Flow:

    RL Agent
          │
    ActionPublisher
          │
    ActionBuilder
          │
    FarmAction
          │
    ActionStateStore
          │
    farm_action.json

------------------------------------------------------------------------

# Testing Completed

## Observation Pipeline

Verified:

-   Snapshot publishing
-   Runtime configuration
-   Topology synchronization
-   Gateway consumed four-zone snapshots correctly

## Action Pipeline

Verified:

### ActionBuilder

-   Builds valid `FarmAction`
-   Produces correct JSON

### ActionStateStore

Verified:

-   publish()
-   read_action()
-   read_zone_action()
-   JSON persistence
-   serialization/deserialization

### ActionPublisher

Verified:

-   End-to-end publishing
-   Correct metadata
-   Correct zone actions
-   Correct JSON output

Example:

``` json
{
  "metadata": {
    "step": 25,
    "schema_version": "1.0"
  },
  "actions": {
    "1": {"command": "OPEN"},
    "2": {
      "command": "SET_FLOW",
      "flow_rate": 0.65
    },
    "3": {"command": "CLOSE"},
    "4": {"command": "OPEN"}
  }
}
```

------------------------------------------------------------------------

# Current Architecture

## Observation Side

    Environment
          │
    SnapshotBuilder
          │
    FarmSnapshot
          │
    FileZoneStateStore
          │
    farm_snapshot.json
          │
    Gateway
          │
    Sensor Nodes

## Action Side

    RL Agent
          │
    ActionPublisher
          │
    ActionBuilder
          │
    FarmAction
          │
    ActionStateStore
          │
    farm_action.json

Both pipelines are now architecturally symmetric.

------------------------------------------------------------------------

# Phase 3 Status

Completed:

-   Shared observation contracts
-   Shared action contracts
-   Snapshot builder
-   Action builder
-   Snapshot publisher
-   Action publisher
-   Snapshot state store
-   Action state store
-   Shared runtime configuration
-   End-to-end smoke tests

The integration layer is now complete and modular.

------------------------------------------------------------------------

# Next Phase (Phase 4)

Objective:

Connect the action pipeline to the SDN gateway.

Planned work:

1.  Gateway reads `farm_action.json`.
2.  Convert `ZoneAction` into valve commands.
3.  Send commands to valve nodes.
4.  Suppress duplicate commands.
5.  Validate the complete RL → Gateway → Valve → SDN loop.

Target architecture:

    RL Agent
          │
    ActionPublisher
          │
    farm_action.json
          │
    Gateway
          │
    Valve Nodes
          │
    Mininet
          │
    Ryu Controller

At the end of Phase 4, the RL environment will actively control the
irrigation network instead of only publishing actions.
