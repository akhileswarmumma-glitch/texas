"""
router/consent.py
-----------------
BFF consent check for Foundry agents that use OAuth identity passthrough.

ENDPOINTS (mounted under /api by main-bff.py  ->  /api/consent/...)
    POST /api/consent/verify           the ONLY consent endpoint, for BOTH tools. Used for the first check and again
                                       when the user clicks "Proceed to next step" after granting consent.
    GET  /api/consent/doc/{user_oid}   reads the consent document of that user from Cosmos. Needs only the user_oid.
    POST /api/consent/check            checks BOTH tools at once and returns only the tools that still need consent.
                                       Also reachable through POST /api/chat and /api/chatV1 with check_consent=true.
    DELETE /api/consent/all            dev only: deletes every document in the consent container.

POST /api/consent/verify
    Auth    : the application session cookie (get_current_session). The user's Foundry token comes from the session.
    Body    : { "tool": "snow" }   or   { "tool": "ai-search" }          (ONLY the tool; no agent name)
    The tool value selects the tool name and the Foundry agent from the environment:

        tool         tool name (env)               agent (env)
        snow         VITE_SNOW_MCP_TOOL            SNOW_CONSENT_AGENT
        ai-search    VITE_AI_SEARCH_MCP_TOOL       AI_SEARCH_CONSENT_AGENT

    Response: { "tool": "snow",                    <- what was sent
                "tool_name": "<VITE_..._TOOL>",    <- the tool name that is checked and stored in Cosmos
                "agent_name": "<..._CONSENT_AGENT>",
                "consent_required": false,         <- true when the user still has to consent
                "consent_link": null,              <- the consent link when consent_required is true
                "source": "cosmos" | "agent_check",
                "checked_at": "...",
                "cosmos_updated": false }

FLOW
    1. Read the user's document from Cosmos (id = partition key = user_oid, taken from the token).
    2. tools[<tool>].consent_present == true  -> return consent_required=false (source "cosmos").
                                                 The agent is NOT called and nothing is written.
    3. Otherwise (no document, no entry for the tool, or consent_present false) call the Foundry agent with the
       user's token. The agent is the one chosen by the tool value (see the table above). Its instructions live in
       Foundry; this code only sends the tool name as the input.
       The agent output is classified by classify_agent_output():
         - oauth_consent_request returned          -> consent REQUIRED: return consent_required=true + consent_link.
                                                     NOTHING is written to Cosmos.
         - mcp_call completed without error        -> consent PRESENT (evidence "mcp_call").
         - mcp_list_tools returned without error   -> consent PRESENT (evidence "mcp_list_tools"). Foundry connected to
                                                     the MCP server with the USER's token; without consent it would have
                                                     returned oauth_consent_request instead. This is what makes the check
                                                     reliable when the model answers in text and skips the tool call.
                                                     Switch off with ACCEPT_LIST_TOOLS_AS_CONSENT = False.
         - anything else (nothing above, mcp_list_tools with an error, mcp_call with an error and no successful list,
           response failed, transient errors)      -> INCONCLUSIVE: the call is retried (AGENT_MAX_ATTEMPTS) and only
                                                     after the last attempt 502 is returned. Nothing is written.
         - timeout (504) / 401 / 403 / 404 from Foundry are not retried.
       When consent is present, write consent_present=true (plus the evidence) to Cosmos and return
       consent_required=false (source "agent_check").

POST /api/consent/check
    Auth    : the application session cookie (get_current_session). Nothing is sent in the body.
    Response: { "missing_tools": [] }                      consent is present for both tools
              { "missing_tools": ["ai-search"] }           only this tool still needs consent
              { "missing_tools": ["snow", "ai-search"] }   both tools still need consent
    FLOW (same method as /verify, applied to both tools; the agent checks run in parallel)
      1. Read the user's document from Cosmos once.
      2. Tools whose Cosmos entry has consent_present == true are NOT sent to the agent.
      3. Every remaining tool is checked through its Foundry agent (same run_agent_check as /verify, same retries):
           - consent present   -> consent_present=true is written to Cosmos for that tool
           - consent required  -> the tool is added to missing_tools (nothing is written)
           - inconclusive      -> the tools that did succeed are still written to Cosmos, then the endpoint answers
                                  502/504 (a failed check is never reported as "missing" or "consented")
      Cases: both in Cosmos -> [] | one in Cosmos -> agent for the other | none in Cosmos -> agent for both.
      Consent links are not returned here; use /verify for the link of one tool.

COSMOS DOCUMENT (one per user; id = user_oid; partition key path = /user_oid)
    { "id": "<oid>", "user_oid": "<oid>", "user_upn": "...",
      "tools": { "<tool_name from the table>": { "consent_present": true, "last_consented_at": "...",
                                  "last_checked_at": "...", "source": "agent_check",
                                  "evidence": "mcp_call" | "mcp_list_tools" } },
      "created_at": "...", "updated_at": "...", "ttl": <CONSENT_DOC_TTL_SECONDS> }

    TTL: every write sets updated_at = now and ttl = CONSENT_DOC_TTL_SECONDS. Cosmos restarts the item's TTL
    countdown from the moment of each write (its own _ts), so the document expires CONSENT_DOC_TTL_SECONDS after the
    LAST update. Reads (Cosmos hits) do not write, so they do not extend it. The TTL is per document, so it applies
    to all tools of that user together. The container must have TTL switched on (DefaultTimeToLive set, -1 is fine).

    Tokens and consent links are never stored or logged.

AUTH NOTE
    The token is decoded with decode_jwt_token (exp / tid / oid are checked, the signature is not), as elsewhere in
    this BFF. Foundry itself rejects an invalid token when the agent is called, but a Cosmos hit is answered before
    that, so a forged oid could be told "consent present" for that user.
"""
import asyncio
import contextlib
import inspect
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from azure.ai.projects.aio import AIProjectClient
from azure.core.credentials import AccessToken
from azure.core.credentials_async import AsyncTokenCredential
from azure.cosmos.aio import CosmosClient
from azure.cosmos.exceptions import (
    CosmosHttpResponseError,
    CosmosResourceExistsError,
    CosmosResourceNotFoundError,
)
from azure.identity.aio import DefaultAzureCredential as AsyncDefaultAzureCredential
from fastapi import APIRouter, Depends, HTTPException, Path, Request, Query

from models.consent_model import (
    ConsentCheckResponse,
    ConsentIdentity,
    ConsentVerifyRequest,
    ConsentVerifyResponse,
)
from router.auth import TENANT_ID, dev_only, get_current_session
from utils.utils import decode_jwt_token, get_logger

router = APIRouter(prefix="/consent", tags=["Consent"])

# =====================================================================================================
# CONFIG  --  FILL THESE IN
# =====================================================================================================
# Foundry project (same value the text backend uses as PROJECT_ENDPOINT)
PROJECT_ENDPOINT = os.environ.get("PROJECT_ENDPOINT")
# Cosmos container that holds the consent documents (partition key path: /user_oid)
CONSENT_COSMOS_ENDPOINT = os.environ.get("COSMOS_ENDPOINT")
CONSENT_COSMOS_DATABASE = os.environ.get("COSMOS_TOKEN_DATABASE_NAME")
CONSENT_COSMOS_CONTAINER = "consent_check"

# Seconds the consent document lives after its LAST write (Cosmos counts it from the write time).
# -1 = never expires. 2592000 = 30 days.  <-- CHANGE THIS to the retention you want.
CONSENT_DOC_TTL_SECONDS = 2592000

# Tool names (the key stored in the Cosmos document) and the Foundry agent that checks each tool, from the environment.
# The agent's prompt / instructions live IN the Foundry agent; this code only sends the tool name as the agent input.
SNOW_MCP_TOOL = (os.environ.get("VITE_SNOW_MCP_TOOL") or "").strip()
SNOW_CONSENT_AGENT = (os.environ.get("SNOW_CONSENT_AGENT") or "").strip()
AI_SEARCH_MCP_TOOL = (os.environ.get("VITE_AI_SEARCH_MCP_TOOL") or "").strip()
AI_SEARCH_CONSENT_AGENT = (os.environ.get("AI_SEARCH_CONSENT_AGENT") or "").strip()

# What is sent to the agent as its input. {tool} = the tool name (VITE_..._TOOL value).
AGENT_INPUT_TEMPLATE = "{tool}"

AGENT_TIMEOUT_S = 60.0                  # max seconds to wait for ONE agent attempt
AGENT_MAX_ATTEMPTS = 3                  # attempts per agent check when the outcome is inconclusive / transient error
AGENT_RETRY_BACKOFF_S = 0.6             # pause before retry n = AGENT_RETRY_BACKOFF_S * n
AGENT_TOTAL_BUDGET_S = 75.0             # no new attempt is started when less than ~5 s of this budget is left
# A successful mcp_list_tools item (no error) proves Foundry reached the MCP server with the user's token, i.e. consent
# is present, even when the model then answers in text without calling the tool.
ACCEPT_LIST_TOOLS_AS_CONSENT = True
CONSENT_COSMOS_SYSTEM_KEYS = ("_rid", "_self", "_etag", "_attachments")   # hidden from GET /doc (_ts is kept)

# =====================================================================================================
# Constants (the request / response models live in models/consent_model.py)
# =====================================================================================================
# The tool name is used as a key inside a Cosmos patch path, so the env values must be plain identifiers.
NAME_PATTERN = re.compile(r"^[A-Za-z0-9_\-]{1,128}$")
SUPPORTED_TOOLS = ("snow", "ai-search")
OID_PATTERN = r"^[A-Za-z0-9\-]{1,64}$"


# =====================================================================================================
# Identity: the user's Foundry token, taken from the application session (get_current_session)
# =====================================================================================================
async def get_consent_identity(
    foundry_token: str
) -> ConsentIdentity:
    token = foundry_token

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Missing Foundry token",
        )
    try:
        claims = decode_jwt_token(token)
    except HTTPException:
        raise HTTPException(status_code=401, detail="Invalid bearer token")
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=401, detail="Invalid bearer token")
    exp = claims.get("exp")
    if not isinstance(exp, (int, float)) or exp < time.time():
        raise HTTPException(status_code=401, detail="Bearer token has expired")
    if TENANT_ID and claims.get("tid") != TENANT_ID:
        raise HTTPException(status_code=403, detail="Bearer token belongs to another tenant")
    oid = claims.get("oid")
    if not oid:
        raise HTTPException(status_code=401, detail="Bearer token does not contain oid")
    return ConsentIdentity(
        user_oid=str(oid),
        upn=claims.get("preferred_username") or claims.get("upn"),
        foundry_token=token,
    )


# =====================================================================================================
# Cosmos (async client, created lazily once per worker; closed from main-bff.py's lifespan)
# =====================================================================================================
_cosmos_credential: Optional[AsyncDefaultAzureCredential] = None
_cosmos_client: Optional[CosmosClient] = None
_container: Any = None
_init_lock = asyncio.Lock()


def _assert_configured() -> None:
    values = (PROJECT_ENDPOINT, CONSENT_COSMOS_ENDPOINT, CONSENT_COSMOS_DATABASE, CONSENT_COSMOS_CONTAINER)
    if any((not v) or v.startswith("<") for v in values):
        raise HTTPException(status_code=500, detail="Consent config is incomplete: fill in the variables in consent.py")


async def _get_container() -> Any:
    global _cosmos_credential, _cosmos_client, _container
    if _container is not None:
        return _container
    async with _init_lock:
        if _container is None:
            _assert_configured()
            _cosmos_credential = AsyncDefaultAzureCredential()
            _cosmos_client = CosmosClient(CONSENT_COSMOS_ENDPOINT, credential=_cosmos_credential)
            _container = _cosmos_client.get_database_client(CONSENT_COSMOS_DATABASE).get_container_client(
                CONSENT_COSMOS_CONTAINER
            )
    return _container


async def aclose_consent_cosmos() -> None:
    """Call once from main-bff.py's lifespan shutdown."""
    global _cosmos_credential, _cosmos_client, _container
    _container = None
    if _cosmos_client is not None:
        with contextlib.suppress(Exception):
            await _cosmos_client.close()
        _cosmos_client = None
    if _cosmos_credential is not None:
        with contextlib.suppress(Exception):
            await _cosmos_credential.close()
        _cosmos_credential = None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def read_consent_doc(user_oid: str) -> Optional[Dict[str, Any]]:
    container = await _get_container()
    try:
        return await container.read_item(item=user_oid, partition_key=user_oid)
    except CosmosResourceNotFoundError:
        return None


async def write_consent_present(user_oid: str, upn: Optional[str], tool_key: str,
                                evidence: Optional[str] = None) -> None:
    """Called ONLY when the agent confirmed consent. Sets the tool's entry to consent_present=true and refreshes the
    document's updated_at and ttl. The write itself restarts the Cosmos TTL countdown (_ts). Only this tool's entry
    is patched, so the user's other tools are never overwritten; the document is created the first time."""
    container = await _get_container()
    ts = _utc_now()
    entry = {
        "consent_present": True,
        "last_consented_at": ts,
        "last_checked_at": ts,
        "source": "agent_check",
    }
    if evidence:
        entry["evidence"] = evidence          # "mcp_call" | "mcp_list_tools"
    ops: List[Dict[str, Any]] = [
        {"op": "set", "path": f"/tools/{tool_key}", "value": entry},
        {"op": "set", "path": "/updated_at", "value": ts},
        {"op": "set", "path": "/ttl", "value": CONSENT_DOC_TTL_SECONDS},
    ]
    last_error: Optional[BaseException] = None
    for _ in range(3):
        try:
            await container.patch_item(item=user_oid, partition_key=user_oid, patch_operations=ops)
            return
        except CosmosResourceNotFoundError:
            doc = {
                "id": user_oid, "user_oid": user_oid, "user_upn": upn,
                "tools": {tool_key: entry}, "created_at": ts, "updated_at": ts, "ttl": CONSENT_DOC_TTL_SECONDS,
            }
            try:
                await container.create_item(doc)
                return
            except CosmosResourceExistsError:      # another request created it a moment ago -> patch again
                continue
        except CosmosHttpResponseError as ex:
            last_error = ex
            if getattr(ex, "status_code", None) == 400:    # document exists but has no "tools" object yet
                ops = [
                    {"op": "set", "path": "/tools", "value": {tool_key: entry}},
                    {"op": "set", "path": "/updated_at", "value": ts},
                    {"op": "set", "path": "/ttl", "value": CONSENT_DOC_TTL_SECONDS},
                ]
                continue
            raise
    raise RuntimeError(f"consent write did not succeed: {last_error}")


# =====================================================================================================
# Foundry (Responses API, same client pattern as the text backend)
# =====================================================================================================
class StaticTokenCredential(AsyncTokenCredential):
    def __init__(self, token: str) -> None:
        self._token = token

    async def get_token(self, *scopes, **kwargs) -> AccessToken:
        return AccessToken(self._token, int(time.time()) + 3600)

    async def close(self) -> None:
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args) -> None:
        await self.close()


def _output_items(response: Any) -> List[Dict[str, Any]]:
    try:
        dumped = response if isinstance(response, dict) else response.model_dump()
        items = dumped.get("output") or []
        return [i for i in items if isinstance(i, dict)]
    except Exception:  # noqa: BLE001
        return []


def find_consent_item(items: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    for item in items:
        if item.get("type") == "oauth_consent_request":
            return item
    return None


_TOOL_ITEM_TYPES = ("mcp_call", "function_call", "tool_call")
_URL_RE = re.compile(r"https?://\S+")


def _clean(text: Any, limit: int = 200) -> str:
    """Log-safe text: links removed (consent links are never logged), whitespace collapsed, truncated."""
    return " ".join(_URL_RE.sub("<url>", str(text or "")).split())[:limit]


def _item_error(item: Dict[str, Any]) -> Optional[str]:
    err = item.get("error")
    if not err:
        return None
    if isinstance(err, dict):
        err = err.get("message") or err.get("code") or err
    return _clean(err, 150)


def _tool_call_completed(items: List[Dict[str, Any]]) -> bool:
    for item in items:
        if item.get("type") in _TOOL_ITEM_TYPES and item.get("status") in ("completed", None) and not item.get("error"):
            return True
    return False


def _agent_message_text(items: List[Dict[str, Any]]) -> str:
    parts: List[str] = []
    for item in items:
        if item.get("type") == "message":
            for part in item.get("content") or []:
                if isinstance(part, dict) and part.get("text"):
                    parts.append(str(part["text"]))
    return _clean(" ".join(parts))


def classify_agent_output(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Turns the agent's output items into one verdict:
         state    "consent_required" | "consent_present" | "inconclusive"
         evidence what the verdict is based on
         detail   log-safe explanation (only filled for "inconclusive")"""
    consent = find_consent_item(items)
    if consent:
        return {"state": "consent_required", "evidence": "oauth_consent_request",
                "consent_link": str(consent.get("consent_link") or "") or None, "detail": ""}
    if _tool_call_completed(items):
        return {"state": "consent_present", "evidence": "mcp_call", "consent_link": None, "detail": ""}
    list_items = [i for i in items if i.get("type") == "mcp_list_tools"]
    if ACCEPT_LIST_TOOLS_AS_CONSENT and any(not _item_error(i) for i in list_items):
        return {"state": "consent_present", "evidence": "mcp_list_tools", "consent_link": None, "detail": ""}

    detail = f"no consent evidence; item types={[i.get('type') for i in items]}"
    errors = [e for e in (_item_error(i) for i in items if i.get("type") in _TOOL_ITEM_TYPES + ("mcp_list_tools",)) if e]
    if errors:
        detail += f"; tool errors={errors[:2]}"
    text = _agent_message_text(items)
    if text:
        detail += f"; agent message={text!r}"
    return {"state": "inconclusive", "evidence": None, "consent_link": None, "detail": detail}


class AgentCheckError(Exception):
    def __init__(self, status_code: int, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.detail = detail


async def run_agent_check(foundry_token: str, agent_name: str, agent_input: str) -> Dict[str, Any]:
    """Calls the Foundry agent with the USER's token (prompt / instructions live in the agent) and returns
    {"consent_required", "consent_link", "evidence", "attempts"}. An inconclusive outcome or a transient error is
    retried up to AGENT_MAX_ATTEMPTS times; AgentCheckError is raised only when no attempt gave a clear answer."""
    project = AIProjectClient(
        endpoint=PROJECT_ENDPOINT,
        credential=StaticTokenCredential(foundry_token),
        allow_preview=True,
    )
    started = time.monotonic()
    history: List[str] = []
    last_status = 502
    try:
        oai = project.get_openai_client(agent_name=agent_name)
        if inspect.isawaitable(oai):
            oai = await oai

        for attempt in range(1, AGENT_MAX_ATTEMPTS + 1):
            remaining = AGENT_TOTAL_BUDGET_S - (time.monotonic() - started)
            if attempt > 1 and remaining < 5:
                break
            try:
                response = await asyncio.wait_for(
                    oai.responses.create(input=agent_input, stream=False),
                    timeout=max(1.0, min(AGENT_TIMEOUT_S, remaining)),
                )
            except asyncio.TimeoutError:
                raise AgentCheckError(504, "The consent check timed out. Please try again.",
                                      f"attempt {attempt} timed out; " + " | ".join(history))
            except Exception as ex:  # noqa: BLE001
                status = getattr(ex, "status_code", None)
                if status in (401, 403, 404):                       # retrying cannot help
                    raise AgentCheckError(status, "The consent check could not be completed.",
                                          f"{type(ex).__name__}: {_clean(ex, 300)}")
                last_status = 429 if status == 429 else 502
                history.append(f"attempt {attempt}: {type(ex).__name__} status={status}: {_clean(ex)}")
                if attempt < AGENT_MAX_ATTEMPTS:
                    await asyncio.sleep(AGENT_RETRY_BACKOFF_S * attempt)
                continue

            items = _output_items(response)
            verdict = classify_agent_output(items)
            if verdict["state"] != "inconclusive":
                return {"consent_required": verdict["state"] == "consent_required",
                        "consent_link": verdict["consent_link"], "evidence": verdict["evidence"],
                        "attempts": attempt}

            last_status = 502
            detail = verdict["detail"]
            if getattr(response, "status", None) == "failed":
                detail += f"; response status=failed id={getattr(response, 'id', None)}"
            history.append(f"attempt {attempt}: {detail}")
            if attempt < AGENT_MAX_ATTEMPTS:
                await asyncio.sleep(AGENT_RETRY_BACKOFF_S * attempt)

        raise AgentCheckError(
            last_status, "The consent check was inconclusive. Please try again.",
            f"attempts={len(history)}; " + " | ".join(history),
        )
    finally:
        with contextlib.suppress(Exception):
            await project.close()


# =====================================================================================================
# Routes
# =====================================================================================================
@router.post("/verify", response_model=ConsentVerifyResponse)
async def consent_verify(
    request: Request,
    body: ConsentVerifyRequest,
    session: Optional[Any] = Depends(get_current_session),
    logger=Depends(get_logger),
):
    foundry_token = session.sso_token["foundry_token"]
    identity = await get_consent_identity(foundry_token)
    started = time.perf_counter()
    rid = getattr(request.state, "request_id", None)
    tool = (body.tool or "").strip().lower()    # "snow" | "ai-search"
    if tool not in SUPPORTED_TOOLS:
        raise HTTPException(status_code=422, detail=f"tool must be one of {list(SUPPORTED_TOOLS)}")

    # The tool value decides which tool name and which Foundry agent are used. Both come from the environment.
    if tool == "snow":
        tool_key, agent_name = SNOW_MCP_TOOL, SNOW_CONSENT_AGENT
        tool_env, agent_env = "VITE_SNOW_MCP_TOOL", "SNOW_CONSENT_AGENT"
    elif tool == "ai-search":
        tool_key, agent_name = AI_SEARCH_MCP_TOOL, AI_SEARCH_CONSENT_AGENT
        tool_env, agent_env = "VITE_AI_SEARCH_MCP_TOOL", "AI_SEARCH_CONSENT_AGENT"
    else:  # unreachable (the request model only allows the two values above); kept as a safe guard
        raise HTTPException(status_code=400, detail=f"Unsupported tool '{tool}'. Allowed: {list(SUPPORTED_TOOLS)}")

    for value, env_name in ((tool_key, tool_env), (agent_name, agent_env)):
        if not value:
            raise HTTPException(status_code=500, detail=f"Consent config is incomplete: set {env_name}")
        if not NAME_PATTERN.match(value):
            raise HTTPException(
                status_code=500,
                detail=f"Consent config is invalid: {env_name} may only contain letters, digits, '_' and '-'",
            )
    _assert_configured()
    agent_input = AGENT_INPUT_TEMPLATE.format(tool=tool_key)

    # 1) Cosmos first. A read failure is logged and the flow continues with the agent.
    doc: Optional[Dict[str, Any]] = None
    cosmos_read_error: Optional[str] = None
    try:
        doc = await read_consent_doc(identity.user_oid)
    except HTTPException:
        raise
    except Exception as ex:  # noqa: BLE001
        cosmos_read_error = f"{type(ex).__name__}: {str(ex)[:200]}"
    entry = ((doc or {}).get("tools") or {}).get(tool_key) or {}

    def _log(extra: Dict[str, Any]) -> None:
        logger.log({
            "event": "bff_consent_verify", "request_id": rid, "user_oid": identity.user_oid, "tool": tool,
            "tool_name": tool_key,
            "agent_name": agent_name, "cosmos_read_error": cosmos_read_error,
            "latency_ms": round((time.perf_counter() - started) * 1000, 2), **extra,
        })

    # 2) Cosmos says consent is present -> answer straight away. No agent call, no write.
    if entry.get("consent_present") is True:
        _log({"source": "cosmos", "consent_required": False, "agent_called": False, "cosmos_updated": False})
        return ConsentVerifyResponse(tool=tool, tool_name=tool_key, agent_name=agent_name, consent_required=False, consent_link=None, source="cosmos",
                                     checked_at=_utc_now(), cosmos_updated=False)

    # 3) Not in Cosmos (or false) -> ask the agent.
    agent_started = time.perf_counter()
    try:
        result = await run_agent_check(identity.foundry_token, agent_name, agent_input)
    except AgentCheckError as ex:
        _log({"source": "agent_check", "agent_called": True, "error": ex.message, "error_detail": ex.detail,
              "status": ex.status_code, "agent_ms": round((time.perf_counter() - agent_started) * 1000, 2)})
        raise HTTPException(status_code=ex.status_code, detail=ex.message)
    agent_ms = round((time.perf_counter() - agent_started) * 1000, 2)

    # 3a) The agent returned a consent link -> hand it back. Nothing is written to Cosmos.
    if result["consent_required"]:
        _log({"source": "agent_check", "consent_required": True, "agent_called": True, "agent_ms": agent_ms,
              "cosmos_updated": False, "has_consent_link": bool(result.get("consent_link")),
              "attempts": result.get("attempts")})
        return ConsentVerifyResponse(tool=tool, tool_name=tool_key, agent_name=agent_name, consent_required=True, consent_link=result.get("consent_link"),
                                     source="agent_check", checked_at=_utc_now(), cosmos_updated=False)

    # 3b) The agent confirmed consent -> write it to Cosmos (updated_at and ttl refreshed).
    updated = False
    try:
        await write_consent_present(identity.user_oid, identity.upn, tool_key, evidence=result.get("evidence"))
        updated = True
    except Exception as ex:  # noqa: BLE001  (the answer is still returned; the failure is logged)
        logger.log({
            "event": "bff_consent_cosmos_write_failed", "request_id": rid, "user_oid": identity.user_oid,
            "tool": tool, "tool_name": tool_key, "error": f"{type(ex).__name__}: {str(ex)[:300]}",
        })
    _log({"source": "agent_check", "consent_required": False, "agent_called": True, "agent_ms": agent_ms,
          "cosmos_updated": updated, "evidence": result.get("evidence"), "attempts": result.get("attempts")})
    return ConsentVerifyResponse(tool=tool, tool_name=tool_key, agent_name=agent_name, consent_required=False, consent_link=None, source="agent_check",
                                 checked_at=_utc_now(), cosmos_updated=updated)


def _resolve_tool(tool: str) -> Dict[str, str]:
    """Same tool -> (tool name, agent) mapping and validation that /verify uses, for the tools of /check."""
    if tool == "snow":
        tool_key, agent_name = SNOW_MCP_TOOL, SNOW_CONSENT_AGENT
        tool_env, agent_env = "VITE_SNOW_MCP_TOOL", "SNOW_CONSENT_AGENT"
    elif tool == "ai-search":
        tool_key, agent_name = AI_SEARCH_MCP_TOOL, AI_SEARCH_CONSENT_AGENT
        tool_env, agent_env = "VITE_AI_SEARCH_MCP_TOOL", "AI_SEARCH_CONSENT_AGENT"
    else:  # unreachable: only values from SUPPORTED_TOOLS are passed in
        raise HTTPException(status_code=400, detail=f"Unsupported tool '{tool}'. Allowed: {list(SUPPORTED_TOOLS)}")
    for value, env_name in ((tool_key, tool_env), (agent_name, agent_env)):
        if not value:
            raise HTTPException(status_code=500, detail=f"Consent config is incomplete: set {env_name}")
        if not NAME_PATTERN.match(value):
            raise HTTPException(
                status_code=500,
                detail=f"Consent config is invalid: {env_name} may only contain letters, digits, '_' and '-'",
            )
    return {
        "tool": tool,                                           # "snow" | "ai-search"
        "tool_key": tool_key,                                   # key stored in the Cosmos document
        "agent_name": agent_name,
        "agent_input": AGENT_INPUT_TEMPLATE.format(tool=tool_key),
    }


@router.post("/check", response_model=ConsentCheckResponse)
async def consent_check(
    request: Request,
    session: Optional[Any] = Depends(get_current_session),
    logger=Depends(get_logger),
):
    """Checks consent for BOTH tools (snow, ai-search) and returns the tools that still need consent.
    Nothing is read from the body; the user comes from the session cookie.
    Also called directly by POST /api/chat and /api/chatV1 when check_consent=true."""
    if not session:
        raise HTTPException(status_code=401, detail="Auth failed: no valid session")
    foundry_token = session.sso_token["foundry_token"]
    identity = await get_consent_identity(foundry_token)
    started = time.perf_counter()
    rid = getattr(request.state, "request_id", None)

    tools = [_resolve_tool(t) for t in SUPPORTED_TOOLS]      # order: snow, ai-search
    _assert_configured()

    # 1) Cosmos first (one read for both tools). A read failure is logged and the flow continues with the agents.
    doc: Optional[Dict[str, Any]] = None
    cosmos_read_error: Optional[str] = None
    try:
        doc = await read_consent_doc(identity.user_oid)
    except HTTPException:
        raise
    except Exception as ex:  # noqa: BLE001
        cosmos_read_error = f"{type(ex).__name__}: {str(ex)[:200]}"
    doc_tools = (doc or {}).get("tools") or {}

    # 2) Tools already consented in Cosmos are done; only the rest go to the agent.
    per_tool: Dict[str, Dict[str, Any]] = {
        t["tool"]: {"tool_name": t["tool_key"], "agent_name": t["agent_name"], "source": "cosmos",
                    "agent_called": False, "consent_required": False, "cosmos_updated": False}
        for t in tools
    }
    to_check = [t for t in tools if (doc_tools.get(t["tool_key"]) or {}).get("consent_present") is not True]
    missing: List[str] = []
    first_error: Optional[AgentCheckError] = None
    agent_ms: Optional[float] = None

    # 3) Agent checks for the remaining tools, in parallel.
    if to_check:
        agent_started = time.perf_counter()
        results = await asyncio.gather(
            *(run_agent_check(identity.foundry_token, t["agent_name"], t["agent_input"]) for t in to_check),
            return_exceptions=True,
        )
        agent_ms = round((time.perf_counter() - agent_started) * 1000, 2)

        for t, res in zip(to_check, results):
            info = per_tool[t["tool"]]
            info.update({"source": "agent_check", "agent_called": True})
            if isinstance(res, asyncio.CancelledError):
                raise res
            if isinstance(res, BaseException):
                err = res if isinstance(res, AgentCheckError) else AgentCheckError(
                    502, "The consent check could not be completed.", f"{type(res).__name__}: {_clean(res, 300)}")
                info.update({"error": err.message, "error_detail": err.detail, "status": err.status_code})
                first_error = first_error or err
                continue
            info.update({"evidence": res.get("evidence"), "attempts": res.get("attempts")})
            if res["consent_required"]:                       # agent returned a consent request -> still missing
                info["consent_required"] = True
                missing.append(t["tool"])
                continue
            try:                                              # agent confirmed consent -> store it
                await write_consent_present(identity.user_oid, identity.upn, t["tool_key"],
                                            evidence=res.get("evidence"))
                info["cosmos_updated"] = True
            except Exception as ex:  # noqa: BLE001  (the answer is still returned; the failure is logged)
                logger.log({
                    "event": "bff_consent_cosmos_write_failed", "request_id": rid, "user_oid": identity.user_oid,
                    "tool": t["tool"], "tool_name": t["tool_key"], "error": f"{type(ex).__name__}: {str(ex)[:300]}",
                })

    logger.log({
        "event": "bff_consent_check", "request_id": rid, "user_oid": identity.user_oid,
        "missing_tools": missing, "tools": per_tool, "agent_ms": agent_ms,
        "cosmos_read_error": cosmos_read_error, "failed": first_error is not None,
        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
    })

    # A check that could not be completed is neither "consented" nor "missing" -> report it as an error.
    if first_error is not None:
        raise HTTPException(status_code=first_error.status_code, detail=first_error.message)
    return ConsentCheckResponse(missing_tools=missing)


@router.get("/doc/{user_oid}", dependencies=[Depends(dev_only)])
async def read_consent_document(user_oid: str = Path(..., pattern=OID_PATTERN)):
    """Reads the consent document for user_oid. Only the user_oid is needed (no token, no session)."""
    _assert_configured()
    try:
        doc = await read_consent_doc(user_oid)
    except HTTPException:
        raise
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Cosmos read failed: {type(ex).__name__}")
    if doc is None:
        raise HTTPException(status_code=404, detail="No consent document for this user_oid")
    return {k: v for k, v in doc.items() if k not in CONSENT_COSMOS_SYSTEM_KEYS}


@router.delete("/all", dependencies=[Depends(dev_only)])
async def delete_all_consent_docs(
    request: Request,
    confirm: bool = Query(False, description="Must be true, otherwise nothing is deleted."),
    session: Optional[Any] = Depends(get_current_session),
    logger=Depends(get_logger),
):
    """Deletes EVERY document in the consent container (CONSENT_COSMOS_CONTAINER). Irreversible."""
    if not session:
        raise HTTPException(status_code=401, detail="Auth failed: no valid session")
    if not confirm:
        raise HTTPException(status_code=400, detail="Add ?confirm=true to delete all consent documents")
    _assert_configured()

    started = time.perf_counter()
    rid = getattr(request.state, "request_id", None)
    container = await _get_container()

    # 1) Collect id + partition key first (cheap projection), so we are not deleting while paging the query.
    try:
        docs = [d async for d in container.query_items(query="SELECT c.id, c.user_oid FROM c")]
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Cosmos query failed: {type(ex).__name__}")

    # 2) Delete in parallel, 20 at a time. Partition key path is /user_oid (falls back to id, which equals it).
    sem = asyncio.Semaphore(20)
    counts = {"deleted": 0, "already_gone": 0, "failed": 0}

    async def _delete(doc: Dict[str, Any]) -> None:
        async with sem:
            try:
                await container.delete_item(item=doc["id"], partition_key=doc.get("user_oid") or doc["id"])
                counts["deleted"] += 1
            except CosmosResourceNotFoundError:     # expired by TTL in the meantime
                counts["already_gone"] += 1
            except Exception:  # noqa: BLE001
                counts["failed"] += 1

    await asyncio.gather(*(_delete(d) for d in docs))

    logger.log({
        "event": "bff_consent_delete_all", "request_id": rid, "container": CONSENT_COSMOS_CONTAINER,
        "found": len(docs), **counts, "latency_ms": round((time.perf_counter() - started) * 1000, 2),
    })
    return {
        "container": CONSENT_COSMOS_CONTAINER,
        "found": len(docs),
        **counts,
        "status": "ok" if counts["failed"] == 0 else "partial",
    }