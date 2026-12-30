"""The job event websocket.

Import the API through orchestrator.main: these modules read shared state from it.
"""
from __future__ import annotations
import asyncio
import secrets
from fastapi import WebSocket, WebSocketDisconnect
from fastapi import APIRouter
from orchestrator import main as _main

router = APIRouter()


@router.websocket("/jobs/{job_id}/events")

async def job_events(websocket: WebSocket, job_id: str) -> None:

    token_val = ""

    auth_header = websocket.headers.get("authorization", "")

    if " " in auth_header:

        token_val = auth_header.split(" ", 1)[1]

    elif websocket.headers.get("x-api-token"):

        token_val = websocket.headers.get("x-api-token")



    proto_header = websocket.headers.get("sec-websocket-protocol", "")

    selected_subprotocol = None

    if proto_header:

        parts = [p.strip() for p in proto_header.split(",") if p.strip()]

        for idx, part in enumerate(parts):

            if part.startswith("poseye-auth."):

                token_val = part[len("poseye-auth."):]

                selected_subprotocol = part

                break

            elif part == "poseye-auth" and idx + 1 < len(parts):

                token_val = parts[idx + 1]

                selected_subprotocol = "poseye-auth"

                break



    job = _main.store.get(job_id)

    if not job:

        await websocket.close(code=4404)

        return



    # Check authentication

    if not _main.API_TOKEN or secrets.compare_digest((token_val or "").encode(), _main.API_TOKEN.encode()):

        await websocket.accept(subprotocol=selected_subprotocol)

    else:

        # In-band fallback: accept and wait briefly for an auth JSON frame

        await websocket.accept()

        try:

            msg = await asyncio.wait_for(websocket.receive_json(), timeout=5.0)

            if isinstance(msg, dict) and msg.get("type") == "auth" and msg.get("token") == _main.API_TOKEN:

                pass

            else:

                await websocket.close(code=4401)

                return

        except Exception:

            await websocket.close(code=4401)

            return



    job.loop = asyncio.get_running_loop()  # a project loaded from disk has none yet, and would send no live events
    queue = _main.store.subscribe(job)

    try:

        while True:

            event = await queue.get()

            await websocket.send_json(event.as_dict())

            # A resumed job replays the end of its earlier attempt too; only the newest event ends the stream.
            if event.stage in {"ready", "error", "cancelled", "interrupted"} and event is job.events[-1]:

                # Without this the connection drops, and the page connects again every second for the same events.

                await websocket.close()

                break

    except WebSocketDisconnect:

        return

    except Exception:

        return

    finally:

        _main.store.unsubscribe(job, queue)
