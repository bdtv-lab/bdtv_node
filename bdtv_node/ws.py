import json
from urllib.parse import quote

import mcdreforged as mcdr
from mcdreforged.api.decorator import new_thread
from websocket import WebSocketApp

from bdtv_node.types import Player, Server
from bdtv_node.utils import all_whitelist_players, pure_players
from online_player_api import get_player_list

from . import state, ws_events

WS_PING_INTERVAL = 20
WS_PING_TIMEOUT = 10


def build_ws_url(hub_url_base: str, server_slug: str) -> str:
    """
    将 HTTP(S) 基础地址转换为 WebSocket 连接地址
    """

    base = hub_url_base.rstrip("/")
    if base.startswith("https://"):
        ws_base = "wss://" + base[len("https://") :]
    elif base.startswith("http://"):
        ws_base = "ws://" + base[len("http://") :]
    else:
        ws_base = base
    return f"{ws_base}/ws?slug={quote(server_slug, safe='')}"


def _send_online_heartbeat():
    try:
        ws_events.whitelist_sync(all_whitelist_players())
        players = pure_players(get_player_list())
        ws_events.heartbeat(players)
    except Exception:
        if state.logger is not None:
            state.logger.exception("建立连接后上报心跳失败")


def close_ws():
    """
    请求停止 WebSocket 重连循环并关闭当前连接
    """

    state.stop_ws.set()
    with state.ws_lock:
        ws = state.ws
        state.ws = None
    if ws is not None:
        try:
            ws.close()
        except Exception:
            pass


@new_thread("WebSocket")
def start_ws(reconnect_delay: float = 3.0):
    """
    运行可中断的 WebSocket 自动重连循环

    避免使用 websocket-client 内置 reconnect 参数在卸载时被 time.sleep 阻塞或误重连
    """

    logger = state.logger
    stop_event = state.stop_ws
    ws_url = build_ws_url(state.hub_url_base, state.server_data["slug"])
    has_connected = False
    is_open = False

    def _on_open(_ws: WebSocketApp):
        nonlocal has_connected, is_open
        is_open = True
        if logger is not None:
            if has_connected:
                logger.info("已重新与 hub 建立 WebSocket 连接")
            else:
                logger.info("与 hub 的 WebSocket 连接已建立")
        has_connected = True
        _send_online_heartbeat()

    def _on_error(_ws: WebSocketApp, err: Exception):
        if stop_event.is_set() or logger is None:
            return
        logger.error(f"与 hub 的 WebSocket 连接出现错误: {err}")

    def _on_close(_ws: WebSocketApp, _close_status_code, close_msg):
        nonlocal is_open
        if not is_open:
            return
        is_open = False
        if logger is None:
            return
        suffix = f": {close_msg}" if close_msg is not None else ""
        logger.warning(f"与 hub 的 WebSocket 连接已断开{suffix}")

    while not stop_event.is_set():
        ws = WebSocketApp(
            ws_url,
            on_message=handle_message,
            on_open=_on_open,
            on_error=_on_error,
            on_close=_on_close,
        )
        with state.ws_lock:
            if stop_event.is_set():
                break
            state.ws = ws

        try:
            ws.run_forever(
                ping_interval=WS_PING_INTERVAL,
                ping_timeout=WS_PING_TIMEOUT,
            )
        except Exception:
            if not stop_event.is_set() and logger is not None:
                logger.exception("WebSocket 循环出现未预期异常")
        finally:
            with state.ws_lock:
                if state.ws is ws:
                    state.ws = None

        if stop_event.is_set():
            break
        stop_event.wait(reconnect_delay)


def handle_message(_ws: WebSocketApp, data):
    logger = state.logger
    server = state.server_interface
    if server is None or logger is None:
        return

    try:
        event = json.loads(data)
    except (json.JSONDecodeError, TypeError) as e:
        logger.warning(f"收到无法解析的 hub 消息: {e}")
        return

    if not isinstance(event, dict):
        return

    event_type = event.get("event")
    event_data = event.get("data")
    if not isinstance(event_type, str) or event_data is None:
        return

    logger.info(f"接收到事件: {event_type}")

    if not server.is_server_running():
        return

    # 处理来自服务器的事件
    try:
        match event_type:
            case "group_member_sent_msg":
                component_raw = event_data.get("component")
                if component_raw is not None:
                    try:
                        rich = mcdr.RTextBase.from_json_object(component_raw)
                        server.say(rich)
                        return
                    except (TypeError, ValueError, KeyError) as e:
                        logger.warning(f"解析 QQ 富文本组件失败，回退纯文本: {e}")

                sender_nickname = event_data["sender_nickname"]
                message = event_data["message"]
                server.say(f"QQ <{sender_nickname}> {message}")

            case "client_sent_msg":
                sender: Player = event_data["sender"]
                source: Server = event_data["source"]
                message = event_data["message"]
                server.say(f"{source['nickname']} <{sender['nickname']}> {message}")

            case "console_sent_msg":
                server.say(f"[Server] {event_data}")

            case "player_join":
                s: Server = event_data["server"]
                p: Player = event_data["player"]
                server.say(
                    mcdr.RText(
                        f"{p['nickname']}加入了{s['nickname']}",
                        color=mcdr.RColor.yellow,
                    )
                )

            case "player_left":
                s: Server = event_data["server"]
                p: Player = event_data["player"]
                server.say(
                    mcdr.RText(
                        f"{p['nickname']}离开了{s['nickname']}",
                        color=mcdr.RColor.yellow,
                    )
                )
    except (KeyError, TypeError) as e:
        logger.warning(f"处理事件 {event_type} 时缺少字段或格式错误: {e}")
