from integration.action_publisher import ActionPublisher


def main():

    publisher = ActionPublisher()

    action = publisher.publish(
        step=25,
        zone_decisions={
            1: {"command": "OPEN"},
            2: {"command": "SET_FLOW", "flow_rate": 0.65},
            3: {"command": "CLOSE"},
            4: {"command": "OPEN"},
        },
    )

    print()
    print(action)
    print()
    print(action.to_dict())


if __name__ == "__main__":
    main()