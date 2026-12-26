from __future__ import annotations

import asyncio
import base64
import json
import re

from aiohttp import ClientError, ClientSession, ClientTimeout
from nonebot import logger, on_command
from nonebot.adapters.onebot.v11 import Message, MessageSegment
from nonebot.params import CommandArg


mc_body = on_command("mc_body", aliases={"MC_BODY"}, priority=10, block=True)
mc_uuid = on_command(
    "mc_uuid",
    aliases={"MC_UUID", "mc_UUID", "MC_uuid"},
    priority=10,
    block=True,
)
mc_skin = on_command("mc_skin", priority=10, block=True)
mc_avatar = on_command("mc_avatar", priority=10, block=True)


class PlayerError(Exception):
    """可直接回复给用户的查询错误。"""


async def fetch_json(session: ClientSession, url: str) -> dict:
    async with session.get(url) as response:
        if response.status in (204, 404):
            raise PlayerError("没有这个玩家！")
        if response.status == 429:
            raise PlayerError("查询过于频繁，请稍后再试。")
        response.raise_for_status()
        data = await response.json()
        if not isinstance(data, dict):
            raise ValueError("无效的玩家资料")
        return data


async def skin_url(session: ClientSession, uuid: str) -> str:
    profile = await fetch_json(
        session, f"https://sessionserver.mojang.com/session/minecraft/profile/{uuid}"
    )
    for prop in profile.get("properties", []):
        if prop.get("name") != "textures":
            continue
        textures = json.loads(base64.b64decode(prop["value"]))["textures"]
        if "SKIN" in textures:
            url = textures["SKIN"]["url"]
            if not re.fullmatch(
                r"https?://textures[.]minecraft[.]net/texture/[a-fA-F0-9]+", url
            ):
                raise ValueError("无效的皮肤地址")
            return url.replace("http://", "https://", 1)
    raise PlayerError("该玩家没有设置自定义皮肤。")


async def query_player(player: str, kind: str) -> str | MessageSegment:
    async with ClientSession(timeout=ClientTimeout(total=5)) as session:
        profile = await fetch_json(
            session, f"https://api.mojang.com/users/profiles/minecraft/{player}"
        )
        uuid = profile["id"]
        if not re.fullmatch(r"[a-fA-F0-9]{32}", uuid):
            raise ValueError("无效的 UUID")
        if kind == "uuid":
            return f"{player}的UUID是{uuid}"
        if kind == "skin":
            url = await skin_url(session, uuid)
        elif kind == "avatar":
            url = f"https://crafatar.com/avatars/{uuid}?size=512&overlay"
        else:
            url = f"https://crafatar.com/renders/body/{uuid}?overlay"

        async with session.get(url) as response:
            response.raise_for_status()
            if not response.content_type.startswith("image/"):
                raise PlayerError("图片服务暂不可用，请稍后重试。")
            image = await response.read()
            if not image:
                raise PlayerError("未获取到图片，请稍后重试。")
            return MessageSegment.image(image)


async def player_reply(player: str, kind: str) -> str | MessageSegment:
    player = player.strip()
    if not player:
        return "请输入玩家名！"
    if not re.fullmatch(r"[a-zA-Z0-9_]{1,16}", player):
        return "玩家名应为 1–16 位英文字母、数字或下划线。"
    try:
        return await asyncio.wait_for(query_player(player, kind), timeout=12)
    except PlayerError as exc:
        return str(exc)
    except asyncio.TimeoutError:
        return "玩家查询超时，请稍后重试。"
    except (ClientError, ValueError, KeyError, TypeError, AttributeError):
        logger.exception("Minecraft 玩家查询失败")
        return "玩家查询失败，请稍后重试。"


@mc_uuid.handle()
async def handle_uuid(args: Message = CommandArg()):
    await mc_uuid.send(await player_reply(args.extract_plain_text(), "uuid"))


@mc_skin.handle()
async def handle_skin(args: Message = CommandArg()):
    await mc_skin.send(await player_reply(args.extract_plain_text(), "skin"))


@mc_avatar.handle()
async def handle_avatar(args: Message = CommandArg()):
    await mc_avatar.send(await player_reply(args.extract_plain_text(), "avatar"))


@mc_body.handle()
async def handle_body(args: Message = CommandArg()):
    await mc_body.send(await player_reply(args.extract_plain_text(), "body"))
