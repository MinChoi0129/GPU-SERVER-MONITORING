import os
import json

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "static")
SERVERS_JSON_PATH = os.path.join(BASE_DIR, "servers.json")

if not os.path.exists(TEMPLATES_DIR):
    os.makedirs(TEMPLATES_DIR)


def load_servers() -> list[dict]:
    with open(SERVERS_JSON_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


SERVERS = load_servers()
