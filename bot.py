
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
        raise RuntimeError("Authentification Travian non configuree dans Render.")

    return {
        "JWT": TRAVIAN_JWT,
        TRAVIAN_SESSION_NAME: TRAVIAN_SESSION_VALUE
    }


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
                        "Session Travian expiree. Actualise les variables Render."
                    )

                if response.status_code == 429:
                    raise RuntimeError(
                        "Travian limite temporairement les requetes. Reessaie plus tard."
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
        logging.info("Commande /elephants synchronisee.")


intents = discord.Intents.default()
bot = ElephantsBot(command_prefix="!", intents=intents)


@bot.event
async def on_ready():
    logging.info("KL ELEPHANTS BOT connecte : %s", bot.user)


@bot.tree.command(
    name="elephants",
    description="Recherche les oasis contenant des elephants."
)
@app_commands.describe(
    x="Coordonnee X du centre de recherche",
    y="Coordonnee Y du centre de recherche",
    rayon="Rayon de recherche (1 a 50 cases)"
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
                f"Aucune oasis avec des elephants trouvee "
                f"dans un rayon de {rayon} cases autour de ({x} | {y})."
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
            description += f"\n\n... et {len(results) - 40} autres oasis."

        embed = discord.Embed(
            title="🐘 KL ELEPHANTS BOT",
            description=description,
            color=discord.Color.green()
        )

        embed.add_field(
            name="Centre de recherche",
            value=f"`({x} | {y})`",
            inline=True
        )
        embed.add_field(
            name="Rayon",
            value=f"`{rayon} cases`",
            inline=True
        )
        embed.add_field(
            name="Oasis trouvees",
            value=f"`{len(results)}`",
            inline=True
        )
        embed.set_footer(text="TS7 International")

        await interaction.followup.send(embed=embed)

    except Exception as error:
        logging.exception("Erreur recherche elephants")
        await interaction.followup.send(
            f"❌ Erreur pendant la recherche : {str(error)[:500]}"
        )


if not DISCORD_TOKEN:
    raise RuntimeError("Variable DISCORD_TOKEN manquante.")


def run_discord_bot():
    bot.run(DISCORD_TOKEN)


# Le bot Discord tourne dans un thread, Flask reste gere par Gunicorn.
threading.Thread(
    target=run_discord_bot,
    daemon=True,
    name="discord-bot"
).start()
