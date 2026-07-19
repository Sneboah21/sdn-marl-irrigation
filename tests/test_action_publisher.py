"""
test_action_publisher.py

Smoke test for the action publishing pipeline.

Pipeline tested:

    ActionPublisher
            ↓
      ActionBuilder
            ↓
       FarmAction
            ↓
    ActionStateStore
            ↓
     farm_action.json
            ↓
    ActionStateStore.read_action()

Run:

    python -m tests.test_action_publisher
"""

from integration.action_publisher import ActionPublisher
from integration.action_state_store import ActionStateStore
from integration.integration_config import ACTION_PATH


def main():

    print("\nPublishing action...\n")

    publisher = ActionPublisher()

    published_action = publisher.publish(
        step=26,
        zone_decisions={
            1: {"command": "OPEN"},
            2: {"command": "SET_FLOW", "flow_rate": 0.65},
            3: {"command": "CLOSE"},
            4: {"command": "OPEN"},
        },
    )

    print("Published FarmAction:\n")
    print(published_action)

    print("\nSerialized FarmAction:\n")
    print(published_action.to_dict())

    print("\nReading action back from ActionStateStore...\n")

    store = ActionStateStore(ACTION_PATH)

    loaded_action = store.read_action()

    print(loaded_action)

    print("\nSerialized loaded action:\n")
    print(loaded_action.to_dict())

    print("\nIndividual zone actions:\n")

    for zone in range(1, 5):
        print(
            f"Zone {zone}:",
            store.read_zone_action(zone),
        )

    print("\nAction file exists:", store.exists())
    print("Action path:", ACTION_PATH)


if __name__ == "__main__":
    main()