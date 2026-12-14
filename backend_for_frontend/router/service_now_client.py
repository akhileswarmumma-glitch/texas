import os
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
import httpx

from models.service_now_model import GetTicketByNumber
from router.auth import get_current_session
from utils.utils import get_http_client, get_logger


router = APIRouter(prefix="/ticket", tags=["Tickets"])

BACKEND_URL_TEXT = os.environ.get("BACKEND_URL_TEXT", "http://localhost:8001")

# Backend route that wraps the MCP tool get_incident_by_number.
# Change this if your backend exposes it under a different path.
GET_TICKET_BY_NUMBER_PATH = "get_incident_by_number"

# Backend statuses that are safe to pass straight through to the frontend.
_PASSTHROUGH_STATUSES = {401, 403, 404, 422, 429}



@router.post("/get_ticket_by_number")
async def get_ticket_details_by_number(
    request: GetTicketByNumber,
    session: Optional[Any] = Depends(get_current_session),
    http_client: httpx.AsyncClient = Depends(get_http_client),
    logger=Depends(get_logger),
):
    if not session:
        raise HTTPException(status_code=401, detail="Auth failed: no valid session")

    if not session:
        raise HTTPException(status_code=401, detail="Auth failed: no valid session")
    backend_token = session.sso_token["user_token"]
    foundry_token = session.sso_token["foundry_token"]
    mcp_token = session.sso_token["mcp_token"]

    if not backend_token or not mcp_token:
        logger.warning("get_ticket_details_by_number: required token missing in session")
        raise HTTPException(
            status_code=401,
            detail="Your session has expired. Please sign in again.",
        )

    headers = {
        "Authorization": f"Bearer {backend_token}",
        "X-MCP-Token": mcp_token,
    }
    if foundry_token:
        headers["X-Foundry-Token"] = foundry_token

    try:
        response = await http_client.post(
            f"{BACKEND_URL_TEXT}/{GET_TICKET_BY_NUMBER_PATH}",
            headers=headers,
            json=request.model_dump(),
            timeout=60.0,
        )
    except httpx.TimeoutException:
        logger.warning("get_ticket_details_by_number: backend timeout")
        raise HTTPException(
            status_code=504,
            detail="The ticket service took too long to respond. Please try again.",
        )
    except httpx.RequestError as ex:  # connect errors, DNS, reset, etc.
        logger.error(
            "get_ticket_details_by_number: backend unreachable: %s", type(ex).__name__
        )
        raise HTTPException(
            status_code=502,
            detail="Could not reach the ticket service. Please try again shortly.",
        )
    except Exception:
        logger.exception("get_ticket_details_by_number: unexpected error calling backend")
        raise HTTPException(
            status_code=500,
            detail="Something went wrong while retrieving the ticket.",
        )

    try:
        body = response.json()
    except ValueError:
        body = None

    if response.status_code == 200 and isinstance(body, dict):
        return body

    # ----Backend returned an error ----
    detail = None
    if isinstance(body, dict):
        detail = body.get("detail") or body.get("error")
    if isinstance(detail, (dict, list)):
        detail = str(detail)

    if response.status_code in _PASSTHROUGH_STATUSES:
        logger.info(
            "get_ticket_details_by_number: backend returned %s", response.status_code
        )
        raise HTTPException(
            status_code=response.status_code,
            detail=detail or "The ticket request could not be completed.",
        )
    logger.error(
        "get_ticket_details_by_number: backend error status=%s", response.status_code
    )
    raise HTTPException(
        status_code=502,
        detail="The ticket service is unavailable right now. Please try again shortly.",
    )