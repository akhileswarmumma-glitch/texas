import json
import os

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from models.button_model import ButtonRequest
from router.auth import get_current_session
from utils.utils import get_http_client, get_logger


router = APIRouter(tags=["Buttons"])

BUTTON_BACKEND_URL = os.environ.get(
    "BUTTON_BACKEND_URL",
    "https://txrh-ca-roadierangerdev-chat.ambitioussea-c635b986.eastus2.azurecontainerapps.io/button",
)


@router.post("/button")
async def proxy_button(
    body: ButtonRequest,
    request: Request,
    session=Depends(get_current_session),
    logger=Depends(get_logger),
    http_client: httpx.AsyncClient = Depends(get_http_client),
):
    if not session:
        raise HTTPException(status_code=401, detail="Auth failed: no valid session")

    tokens = session.sso_token
    user_token = tokens.get("user_token")
    foundry_token = tokens.get("foundry_token")
    mcp_token = tokens.get("mcp_token")
    if not user_token or not foundry_token or not mcp_token:
        raise HTTPException(
            status_code=401,
            detail="Your session has expired. Please sign in again.",
        )

    payload = body.model_dump()
    request_id = getattr(request.state, "request_id", None)
    logger.log({
        "event": "bff_button_stream_started",
        "request_id": request_id,
        "conversation_id": body.conversation_id,
    })

    async def event_stream():
        try:
            async with http_client.stream(
                "POST",
                BUTTON_BACKEND_URL,
                headers={
                    "Authorization": f"Bearer {user_token}",
                    "X-Foundry-Token": foundry_token,
                    "X-MCP-Token": mcp_token,
                },
                json=payload,
                timeout=httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=10.0),
            ) as response:
                if response.status_code != 200:
                    backend_body = (await response.aread()).decode(errors="replace")
                    logger.log({
                        "event": "bff_button_stream_error",
                        "request_id": request_id,
                        "conversation_id": body.conversation_id,
                        "status": response.status_code,
                        "error": backend_body[:2000],
                        "error_category": "backend_error",
                    })
                    yield (
                        "data: "
                        + json.dumps({
                            "type": "error",
                            "status": response.status_code,
                            "error": backend_body,
                        })
                        + "\n\n"
                    ).encode()
                    return

                async for chunk in response.aiter_raw():
                    if await request.is_disconnected():
                        logger.log({
                            "event": "bff_button_stream_disconnected",
                            "request_id": request_id,
                            "conversation_id": body.conversation_id,
                        })
                        break
                    if chunk:
                        yield chunk

                logger.log({
                    "event": "bff_button_stream_completed",
                    "request_id": request_id,
                    "conversation_id": body.conversation_id,
                    "status": response.status_code,
                })
        except httpx.RequestError as error:
            logger.log({
                "event": "bff_button_stream_error",
                "request_id": request_id,
                "conversation_id": body.conversation_id,
                "error": f"{type(error).__name__}: {error}",
                "error_category": "bff_proxy_error",
            })
            yield (
                "data: "
                + json.dumps({"type": "error", "category": "bff_proxy_error", "error": str(error)})
                + "\n\n"
            ).encode()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )