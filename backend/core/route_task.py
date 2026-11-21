from core.sets import ROUTE, missing_args, provided_args, is_known_intent

def route_task(intent:str, payload:dict) -> dict:
    if not is_known_intent(intent):
        return {"ok": False, "message": "Unknown intent"}

    tool = ROUTE[intent]

    if tool is None:
        return {"ok": True, "task": None, "args": None}
    _ = provided_args  # conservé pour compat : d'autres modules l'importent d'ici
    manquants = missing_args(tool, payload)
    if manquants:
        return {"ok": False, "message": f"Missing arguments: {manquants}"}

    return {"ok": True, "task": tool, "args": payload}
    