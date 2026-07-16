"""
test_action_store.py

Smoke test for the action persistence layer.

Verifies:

1. ActionBuilder builds a FarmAction
2. ActionStateStore publishes it
3. ActionStateStore reads it back
4. read_zone_action() works
"""

from integration.action_builder import ActionBuilder
from integration.action_state_store import ActionStateStore
from integration.integration_config import ACTION_PATH


def main():

    builder = ActionBuilder()
    store = ActionStateStore(ACTION_PATH)

    print("\nBuilding action...\n")

    action = builder.build(
        step=1,
        zone_decisions={
            1: {"command": "OPEN"},
            2: {"command": "SET_FLOW", "flow_rate": 0.40},
            3: {"command": "CLOSE"},
            4: {"command": "OPEN"},
        },
    )

    print(action)

    print("\nPublishing action...\n")

    store.publish(action)

    print("Reading action back...\n")

    loaded_action = store.read_action()

    print(loaded_action)

    print("\nSerialized action:\n")
    print(loaded_action.to_dict())

    print("\nReading individual zone actions...\n")

    for zone in range(1, 5):
        print(f"Zone {zone}: {store.read_zone_action(zone)}")

    print(f"\nZone 5 (should be None): {store.read_zone_action(5)}")

    print("\nStore exists:", store.exists())


if __name__ == "__main__":
    main()