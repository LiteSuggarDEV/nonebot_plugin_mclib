import asyncio
import base64
import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

import nonebot
from mcstatus.responses import BedrockStatusResponse, JavaStatusResponse

nonebot.init(driver="~none")
from nonebot_plugin_mclib import player, server


class ServerTests(IsolatedAsyncioTestCase):
    def test_addresses(self):
        self.assertEqual(server.parse_address(" example.org "), ("example.org", None))
        self.assertEqual(server.parse_address("[::1]:25566"), ("::1", 25566))
        for value in (
            "",
            ":80",
            "a:",
            "a:0",
            "a:-1",
            "a:65536",
            "a:b",
            "http://a",
            "a b",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                server.parse_address(value)

    async def test_java_srv_and_single_status(self):
        status = JavaStatusResponse.build(
            {
                "description": {"text": "Hello", "extra": [{"text": " world"}]},
                "version": {"name": "Test", "protocol": 10},
                "players": {"online": 2, "max": 20},
            },
            latency=42,
        )
        target = server.JavaServer("127.0.0.1", 25570)
        with (
            patch.object(
                server.JavaServer, "async_lookup", return_value=target
            ) as lookup,
            patch.object(
                server.JavaServer, "async_status", return_value=status
            ) as query,
        ):
            reply = await server.server_reply("example.org")
            lookup.assert_awaited_once_with("example.org")
            query.assert_awaited_once()
            for text in ("Hello world", "42ms", "127.0.0.1:25570", "2/20"):
                self.assertIn(text, reply)

    async def test_explicit_port_skips_srv(self):
        with (
            patch.object(server.JavaServer, "async_lookup") as lookup,
            patch.object(
                server.JavaServer, "async_status", side_effect=asyncio.TimeoutError
            ),
        ):
            self.assertIn("超时", await server.server_reply("example.org:25566"))
            lookup.assert_not_awaited()

    async def test_bedrock_default_port(self):
        status = BedrockStatusResponse.build(
            "MCPE;Hello;123;1.20;1;10;123;World;Survival;1;19132;19133".split(";"), 15
        )
        with patch.object(server.BedrockServer, "async_status", return_value=status):
            reply = await server.server_reply("example.org", bedrock=True)
            self.assertIn("example.org:19132", reply)
            self.assertIn("Survival", reply)
            self.assertIn("1.20", reply)


class PlayerTests(IsolatedAsyncioTestCase):
    async def test_invalid_names(self):
        with patch.object(player, "query_player") as query:
            for value in (" ", "name/", "x" * 17):
                self.assertIn("玩家名", await player.player_reply(value, "uuid"))
            query.assert_not_awaited()

    async def test_missing_player_and_rate_limit(self):
        with patch.object(player, "ClientSession") as client:
            session = client.return_value.__aenter__.return_value
            session.get = MagicMock()
            response = session.get.return_value.__aenter__.return_value
            for code, expected in (
                (404, "没有这个玩家"),
                (204, "没有这个玩家"),
                (429, "频繁"),
            ):
                response.status = code
                session.get.reset_mock()
                self.assertIn(expected, await player.player_reply("Steve", "avatar"))
                session.get.assert_called_once()

    async def test_uuid(self):
        with patch.object(player, "fetch_json", return_value={"id": "a" * 32}):
            self.assertEqual(
                await player.player_reply(" Steve ", "uuid"), "Steve的UUID是" + "a" * 32
            )

    async def test_skin_texture_selection(self):
        url = "http://textures.minecraft.net/texture/abc"
        data = json.dumps({"textures": {"SKIN": {"url": url}}}).encode()
        props = [
            {"name": "other"},
            {"name": "textures", "value": base64.b64encode(data)},
        ]
        with patch.object(player, "fetch_json", return_value={"properties": props}):
            self.assertEqual(
                await player.skin_url(AsyncMock(), "id"), "https" + url[4:]
            )
            props.clear()
            with self.assertRaisesRegex(player.PlayerError, "自定义皮肤"):
                await player.skin_url(AsyncMock(), "id")
