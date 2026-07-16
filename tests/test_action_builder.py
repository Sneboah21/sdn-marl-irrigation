from integration.action_builder import ActionBuilder

builder = ActionBuilder()

action = builder.build(
    step=10,
    zone_decisions={
        1: {"command": "OPEN"},
        2: {"command": "CLOSE"},
        3: {"command": "SET_FLOW", "flow_rate": 0.55},
        4: {"command": "OPEN"},
    },
)

print(action)
print(action.to_dict())