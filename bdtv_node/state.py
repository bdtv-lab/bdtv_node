import threading
from concurrent.futures import ThreadPoolExecutor
from logging import Logger

import mcdreforged as mcdr
import requests
from mcdreforged import FunctionThread
from websocket import WebSocketApp

from .types import Server

server_interface: mcdr.PluginServerInterface | None = None
# 日志记录器
logger: Logger | None = None
# BDTV hub 请求地址（不含末尾斜杠）
hub_url_base: str = ""
# 服务器数据
server_data: Server = {
    "nickname": "",
    "slug": "",
    "address": "",
    "port": 0,
}
# 是否正在卸载
closing: bool = False
# 是否需要终止心跳
stop_heartbeat: threading.Event = threading.Event()
heartbeat_thread: FunctionThread | None = None
# 用于 ws 请求的线程池（单线程确保发送有序且线程安全）
threadpool_for_ws: ThreadPoolExecutor | None = None
# 复用的 HTTP Session
http_session: requests.Session | None = None
# 与 hub 的 ws 连接
ws_lock: threading.Lock = threading.Lock()
ws: WebSocketApp | None = None
stop_ws: threading.Event = threading.Event()
ws_thread: FunctionThread | None = None
