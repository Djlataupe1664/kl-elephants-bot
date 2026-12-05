
import os
import re
import time
import asyncio
import logging
import threading

import discord
from discord import app_commands
from discord.ext import commands
import requests
from flask import Flask, jsonify

logging.basicConfig(level=logging.INFO)

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
TRAVIAN_JWT = os.getenv("TRAVIAN_JWT")
TRAVIAN_SESSION_NAME = os.getenv("TRAVIAN_SESSION_NAME")
TRAVIAN_SESSION_VALUE = os.getenv("TRAVIAN_SESSION_VALUE")

TRAVIAN_URL = "https://ts7.x1.international.travian.com/api/v1/map/position"
MAP_URL = "https://ts7.x1.international.travian.com/map"

MAX_RADIUS = 50
GRID_STEP = 8

app = Flask(__name__)


@app.route("/")
def home():
    return jsonify({
        "status": "online",
        "bot": "KL ELEPHANTS BOT"
    })


def get_cookies():
    if not TRAVIAN_JWT or not TRAVIAN_SESSION_NAME or not TRAVIAN_SESSION_VALUE:
        raise RuntimeError("Travian authentication is not configured.")

    return {
        "JWT": TRAVIAN_JWT,
        TRAVIAN_SESSION_NAME: TRAVIAN_SESSION_VALUE
    }


def check_travian_session():
    session = requests.Session()
    session.cookies.update(get_cookies())

    headers = {
        "Content-Type": "application/json; charset=UTF-8",
        "Origin": "https://ts7.x1.international.travian.com",
        "Referer": "https://ts7.x1.international.travian.com/map"
    }

    payload = {
        "data": {
            "x": 0,
            "y": 0,
            "zoomLevel": 1,
            "ignorePositions": []
        }
    }

    try:
        response = session.post(
            TRAVIAN_URL,
            json=payload,
            headers=headers,
            timeout=20
        )
        return response.status_code
    finally:
        session.close()


def scan_area(center_x, center_y, radius):
    session = requests.Session()
    session.cookies.update(get_cookies())

    headers = {
        "Content-Type": "application/json; charset=UTF-8",
        "Origin": "https://ts7.x1.international.travian.com",
        "Referer": "https://ts7.x1.international.travian.com/map"
    }

    found = {}
    offsets = range(-48, 49, GRID_STEP)

    try:
        for dx in offsets:
            for dy in offsets:
                if dx * dx + dy * dy > (radius + 8) ** 2:
                    continue

                payload = {
                    "data": {
                        "x": center_x + dx,
                        "y": center_y + dy,
                        "zoomLevel": 1,
                        "ignorePositions": []
                    }
                }

                response = session.post(
                    TRAVIAN_URL,
                    json=payload,
                    headers=headers,
                    timeout=20
                )

                if response.status_code == 401:
                    raise RuntimeError(
                        "Travian session expired. Please use /setjwt."
                    )

                if response.status_code == 429:
                    raise RuntimeError(
                        "Travian is temporarily limiting requests. Try again later."
                    )

                response.raise_for_status()
                data = response.json()

                for tile in data.get("tiles", []):
                    if tile.get("did") != -1:
                        continue

                    position = tile.get("position", {})
                    x = position.get("x")
                    y = position.get("y")

                    if x is None or y is None:
                        continue

                    distance_squared = (
                        (x - center_x) ** 2 + (y - center_y) ** 2
                    )

                    if distance_squared > radius ** 2:
                        continue

                    text = tile.get("text", "")

                    match = re.search(
                        r'class="unit u40".*?class="value[^"]*">\s*(\d+)',
                        text,
                        re.DOTALL
                    )

                    if match:
                        found[(x, y)] = int(match.group(1))

                time.sleep(0.3)

    finally:
        session.close()

    return sorted(
        found.items(),
        key=lambda item: item[1],
        reverse=True
    )


class ElephantsBot(commands.Bot):

    async def setup_hook(self):
        await self.tree.sync()
        logging.info("Slash commands synchronized.")


intents = discord.Intents.default()
bot = ElephantsBot(command_prefix="!", intents=intents)


@bot.event
async def on_ready():
    logging.info("KL ELEPHANTS BOT connected: %s", bot.user)


# ==========================================
# /SESSION
# ==========================================

@bot.tree.command(
    name="session",
    description="Check Travian session status."
)
async def session_command(interaction: discord.Interaction):

    await interaction.response.defer(
        ephemeral=True,
        thinking=True
    )

    try:
        status = await asyncio.to_thread(check_travian_session)

        if status == 200:
            await interaction.followup.send(
                "✅ **Travian session is valid!**\n"
                "Your JWT is working.",
                ephemeral=True
            )

        elif status == 401:
            await interaction.followup.send(
                "❌ **Travian session expired!**\n"
                "Please use `/setjwt` to update your JWT.",
                ephemeral=True
            )

        elif status == 429:
            await interaction.followup.send(
                "⚠️ Travian is temporarily limiting requests. Try again later.",
                ephemeral=True
            )

        else:
            await interaction.followup.send(
                f"⚠️ Travian returned HTTP {status}. "
                "Session status could not be confirmed.",
                ephemeral=True
            )

    except Exception:
        logging.exception("Session check failed")
        await interaction.followup.send(
            "❌ Unable to check the Travian session. "
            "Check the Render logs.",
            ephemeral=True
        )


# ==========================================
# /SETJWT MODAL
# ==========================================

class SetJWTModal(discord.ui.Modal, title="Update Travian JWT"):

    jwt_input = discord.ui.TextInput(
        label="New Travian JWT",
        placeholder="Paste your new JWT here...",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=4000
    )

    async def on_submit(self, interaction: discord.Interaction):

        if not interaction.guild or not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message(
                "❌ Only server administrators can update the JWT.",
                ephemeral=True
            )
            return

        new_jwt = self.jwt_input.value.strip()

        if not new_jwt:
            await interaction.response.send_message(
                "❌ JWT cannot be empty.",
                ephemeral=True
            )
            return

        global TRAVIAN_JWT
        TRAVIAN_JWT = new_jwt

        logging.info("Travian JWT updated through Discord.")

        await interaction.response.send_message(
            "✅ **Travian JWT updated!**\n"
            "The bot will use the new JWT immediately.\n"
            "Use `/session` to check the session.",
            ephemeral=True
        )


@bot.tree.command(
    name="setjwt",
    description="Update the Travian JWT."
)
@app_commands.default_permissions(administrator=True)
async def setjwt_command(interaction: discord.Interaction):

    if not interaction.guild or not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "❌ Only server administrators can use this command.",
            ephemeral=True
        )
        return

    await interaction.response.send_modal(SetJWTModal())


# ==========================================
# /ELEPHANTS
# ==========================================

@bot.tree.command(
    name="elephants",
    description="Find elephant oases around your coordinates."
)
@app_commands.describe(
    x="X coordinate of the search center",
    y="Y coordinate of the search center",
    rayon="Search radius (1 to 50 tiles)"
)
async def elephants(
    interaction: discord.Interaction,
    x: int,
    y: int,
    rayon: app_commands.Range[int, 1, 50] = 50
):

    await interaction.response.defer(thinking=True)

    try:
        results = await asyncio.to_thread(
            scan_area, x, y, rayon
        )

        if not results:
            await interaction.followup.send(
                f"No elephant oases found within {rayon} tiles "
                f"of ({x} | {y})."
            )
            return

        lines = []

        for (ox, oy), count in results[:40]:
            link = f"{MAP_URL}?x={ox}&y={oy}&zoom=1"
            lines.append(
                f"🐘 **{count} elephants** — [{ox} | {oy}]({link})"
            )

        description = "\n".join(lines)

        if len(results) > 40:
            description += f"\n\n... and {len(results) - 40} more oases."

        embed = discord.Embed(
            title="🐘 KL ELEPHANTS BOT",
            description=description,
            color=discord.Color.green()
        )

        embed.add_field(
            name="Search center",
            value=f"`({x} | {y})`",
            inline=True
        )

        embed.add_field(
            name="Radius",
            value=f"`{rayon} tiles`",
            inline=True
        )

        embed.add_field(
            name="Oases found",
            value=f"`{len(results)}`",
            inline=True
        )

        embed.set_footer(text="TS7 International")

        await interaction.followup.send(embed=embed)

    except Exception as error:
        logging.exception("Elephant search error")
        await interaction.followup.send(
            f"❌ Search error: {str(error)[:500]}"
        )


# ==========================================
# START BOT
# ==========================================

if not DISCORD_TOKEN:
    raise RuntimeError("Missing DISCORD_TOKEN environment variable.")


def run_discord_bot():
    bot.run(DISCORD_TOKEN)


threading.Thread(
    target=run_discord_bot,
    daemon=True,
    name="discord-bot"
).start()
