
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


def scan_area(center_x, center_y, radius, unit_id):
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
