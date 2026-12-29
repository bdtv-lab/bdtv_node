import json

from websocket import WebSocketException

from .. import state


def send_event_and_forget(action: str, data: dict):
    executor = state.threadpool_for_ws
    if state.closing or executor is None:
        return

    payload = json.dumps(
        {
            "action": action,
            "data": data,
        },
        ensure_ascii=False,
    )

    def _send():
        if state.closing:
            return
        with state.ws_lock:
            ws = state.ws
            if ws is None:
                return
            try:
                ws.send(payload)
            except (WebSocketException, OSError):
                pass

    try:
        executor.submit(_send)
    except RuntimeError:
        pass
