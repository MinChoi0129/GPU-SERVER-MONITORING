import asyncio
import traceback

from fastapi import APIRouter, Request, WebSocket
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from fastapi.websockets import WebSocketDisconnect

from app.config import SERVERS, TEMPLATES_DIR
from app.ssh_collector import get_server_status

router = APIRouter()
templates = Jinja2Templates(directory=TEMPLATES_DIR)


@router.get("/", response_class=HTMLResponse)
async def read_root(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            tasks = [asyncio.to_thread(get_server_status, server) for server in SERVERS]
            all_statuses = await asyncio.gather(*tasks)
            await websocket.send_json(all_statuses)
            await asyncio.sleep(5)
    except WebSocketDisconnect:
        print("Client disconnected")
    except Exception:
        traceback.print_exc()
