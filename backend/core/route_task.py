from core.sets import ROUTE, REQUEST_TYPES, provided_args, is_known_intent

def route_task(intent:str, payload:dict) -> dict:
    if not is_known_intent(intent):
        return {"ok": False, "message": "Unknown intent"}

    tool = ROUTE[intent]

    if tool is None:
        return {"ok": True, "task": None, "args": None}
    if not REQUEST_TYPES[tool]<=provided_args(payload):
        missing_args = REQUEST_TYPES[tool] - provided_args(payload)
        return {"ok": False, "message": f"Missing arguments: {missing_args}"}

    return {"ok": True, "task": tool, "args": payload}
    