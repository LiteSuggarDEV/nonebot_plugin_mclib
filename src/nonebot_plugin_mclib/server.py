from __future__ import annotations

import asyncio
import re
from ipaddress import ip_address
from urllib.parse import urlsplit

from mcstatus import BedrockServer, JavaServer
from nonebot import logger, on_command
from nonebot.adapters.onebot.v11 import Message
from nonebot.params import CommandArg

java_status = on_command("mc_java", aliases={"mcjava", "mc_java_status", "java服务器"})
be_status = on_command(
    "mc_be", aliases={"mc_bedrock", "mcbedrock", "mc_bedrock_status", "bedrock服务器"}
)


def parse_address(location: str) -> tuple[str, int | None]:
    location = location.strip()
    if not re.fullmatch(r"(?:[\w.-]+|\[[0-9a-fA-F:.]+\])(?::[0-9]+)?", location):
        raise ValueError("地址格式错误")
    parts = urlsplit("//" + location)
    host = parts.hostname
    if (
        not host
        or parts.port == 0
        or not host.rstrip(".")
        or ".." in host
        or host.startswith(".")
    ):
        raise ValueError("地址或端口无效")
    host.encode("idna")
    return host, parts.port


async def query_server(host: str, port: int | None, bedrock: bool) -> str:
    if bedrock:
        server = BedrockServer(host, port or 19132)
    elif port is not None:
        server = JavaServer(host, port)
    else:
        # 只为未指定端口的域名查询 SRV，IP 直接使用默认端口。
        try:
            ip_address(host)
        except ValueError:
            server = await JavaServer.async_lookup(host)
        else:
            server = JavaServer(host, 25565)

    status = await server.async_status()
    target, actual_port = server.address.host, server.address.port
    address = f"[{target}]" if ":" in target else target
    lines = ["成功获取到服务器信息！", f"服务器地址：{address}:{actual_port}"]
    if not bedrock:
        try:
            ip = ip_address(target)
        except ValueError:
            try:
                records = await asyncio.wait_for(
                    asyncio.get_running_loop().getaddrinfo(target, actual_port), 1
                )
                if records:
                    lines.append(f"服务器IP：{records[0][4][0]}")
            except (OSError, asyncio.TimeoutError):
                pass  # 附加信息解析失败不影响已获取的状态。
        else:
            lines.append(f"服务器IP：{ip}")
    else:
        lines.extend(
            [
                f"地图名称：{status.map_name or '未知'}",
                f"游戏模式：{status.gamemode or '未知'}",
            ]
        )
    lines.extend(
        [
            f"服务器延迟：{int(status.latency)}ms",
            f"服务器协议版本：{status.version.protocol}",
            f"服务端版本/信息：{status.version.name}",
            f"MOTD: {status.motd.to_plain()}",
            f"玩家数：{status.players.online}/{status.players.max}",
        ]
    )
    return "\n".join(lines)


async def server_reply(location: str, bedrock: bool = False) -> str:
    try:
        host, port = parse_address(location)
    except ValueError:
        return "请输入服务器地址，格式：域名或 IP[:端口]，端口范围 1–65535。"
    try:
        return await asyncio.wait_for(query_server(host, port, bedrock), timeout=8)
    except asyncio.TimeoutError:
        return "服务器查询超时，请稍后重试。"
    except Exception:
        logger.exception("Minecraft 服务器查询失败")
        return "无法获取服务器状态，请检查地址、端口和服务器是否在线。"


@java_status.handle()
async def handle_java(args: Message = CommandArg()):
    await java_status.send(await server_reply(args.extract_plain_text()))


@be_status.handle()
async def handle_bedrock(args: Message = CommandArg()):
    await be_status.send(await server_reply(args.extract_plain_text(), bedrock=True))
