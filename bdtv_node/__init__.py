import logging
import threading
from concurrent.futures import ThreadPoolExecutor

import mcdreforged as mcdr
import requests

from . import state, ws_events
from .commands import register_command
from .config import load_or_init_config
from .heart import start_heartbeat
from .utils import handle_player_join, pure_players
from .ws import close_ws, start_ws

THREAD_JOIN_TIMEOUT = 5.0


def on_player_joined(server: mcdr.PluginServerInterface, player: str, info: mcdr.Info):
    real_player = pure_players([player])

    # 非 0 则为单一玩家名称存在于白名单中
    if len(real_player) != 0:
        handle_player_join(server, real_player[0])  # type: ignore[operator]


def on_user_info(server: mcdr.PluginServerInterface, info: mcdr.Info):
    if not info.is_player or not info.player:
        return

    player = pure_players([info.player])
    if len(player) < 1:
        return

    ws_events.player_chat(player[0], info.content if info.content is not None else "")


def on_load(server: mcdr.PluginServerInterface, prev_module):
    state.server_interface = server
    state.logger = server.logger
    state.closing = False
    logger = state.logger

    logger.info("分配线程池")
    state.threadpool_for_ws = ThreadPoolExecutor(
        max_workers=1,
        thread_name_prefix="BDTVNode-WS-Send",
    )
    state.http_session = requests.Session()

    config = load_or_init_config(server)

    state.server_data = {
        "address": config["mc_public_address"],
        "port": config["mc_port"],
        "nickname": config["server_nickname"],
        "slug": config["server_slug"],
    }
    state.hub_url_base = config["bdtv_hub_base"].rstrip("/")

    register_command(server)

    # 已有自定义 on_error / on_close 日志，屏蔽 websocket 库自身冗余输出
    logging.getLogger("websocket").setLevel(logging.CRITICAL)
    state.stop_ws = threading.Event()
    state.ws_thread = start_ws()  # type: ignore[operator]

    state.stop_heartbeat = threading.Event()
    state.heartbeat_thread = start_heartbeat()  # type: ignore[operator]


def on_unload(server: mcdr.PluginServerInterface):
    logger = state.logger or server.logger
    state.closing = True

    # 向心跳线程发送终止信号
    state.stop_heartbeat.set()
    if state.heartbeat_thread is not None:
        logger.info("等待心跳线程终止")
        state.heartbeat_thread.join(timeout=THREAD_JOIN_TIMEOUT)
        if state.heartbeat_thread.is_alive():
            logger.warning("心跳线程未在超时时间内退出")
        state.heartbeat_thread = None

    logger.info("等待 WebSocket 线程终止")
    close_ws()
    if state.ws_thread is not None:
        state.ws_thread.join(timeout=THREAD_JOIN_TIMEOUT)
        if state.ws_thread.is_alive():
            logger.warning("WebSocket 线程未在超时时间内退出")
        state.ws_thread = None

    if state.threadpool_for_ws is not None:
        logger.info("等待线程池终止")
        state.threadpool_for_ws.shutdown(wait=True, cancel_futures=True)
        state.threadpool_for_ws = None

    if state.http_session is not None:
        state.http_session.close()
        state.http_session = None
