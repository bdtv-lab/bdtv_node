from mcdreforged.api.decorator import new_thread

from online_player_api import get_player_list

from . import state, ws_events
from .utils import all_whitelist_players, pure_players


@new_thread("Heartbeat")
def start_heartbeat(delay: float = 5.0):
    """
    开始心跳循环线程，不断尝试发送服务器与在线玩家的心跳请求
    并在白名单发生变更时增量同步给 hub
    """

    logger = state.logger
    stop_event = state.stop_heartbeat
    last_whitelist_key: tuple[tuple[str, str], ...] | None = None

    while not stop_event.is_set():
        try:
            # 获取在线玩家列表并筛选出白名单中的玩家
            players = pure_players(get_player_list())
            ws_events.heartbeat(players)

            # 仅在白名单变化时同步，避免高频重复发送
            wl_players = all_whitelist_players()
            wl_key = tuple(sorted((p["uuid"], p["nickname"]) for p in wl_players))
            if wl_key != last_whitelist_key:
                last_whitelist_key = wl_key
                ws_events.whitelist_sync(wl_players)
        except Exception:
            if logger is not None:
                logger.exception("发送心跳时出现错误")

        stop_event.wait(delay)

    if logger is not None:
        logger.info("Bye!")
