from .. import state
from ..types import Player
from .sender import send_event_and_forget


def whitelist_sync(players: list[Player]):
    """
    将本服白名单玩家列表同步给 hub，用于 QQ 群名片与游戏 ID 匹配
    """

    send_event_and_forget(
        "whitelist_sync",
        {
            "players": players,
            "server": state.server_data,
        },
    )
