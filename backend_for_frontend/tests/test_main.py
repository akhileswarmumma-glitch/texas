"""
================================================================================
SINGLE-FILE PYTEST SUITE for the BFF (Backend-For-Frontend) service
================================================================================

Covers EVERY mounted file in this project:
    main.py
    router/auth.py, router/text_chat.py, router/consent.py,
    router/voice_chat.py, router/service_now_client.py
    models/auth_models.py, models/chat_model.py, models/service_now_model.py
    utils/utils.py, utils/nr_logger.py, utils/canonical_redirect.py,
    utils/session_cache.py

    (router/cookies.py is fully commented out and is NOT mounted by main.py,
    so it has no tests -- see section 12.)

Everything lives in this one file: fake `azure.*` module stubs, Cosmos
container fakes, MSAL app fakes, a fake upstream-websocket relay target,
shared fixtures, and every test. No conftest.py or other helper modules are
required -- just drop this file next to `main.py` (i.e. at the project root,
as a sibling of the `router/`, `models/`, `utils/` packages) and run:

    pip install -r requirements.txt   # or: pip install -e ".[test]"
    pytest -q test_main.py

WHY `azure.*` AND `msal` ARE FAKED, BUT `diskcache` IS USED FOR REAL:
    `azure-identity` / `azure-keyvault-secrets` / `azure-cosmos` all make
    REAL NETWORK CALLS at some point (Key Vault secret fetches, Cosmos
    reads/writes) -- those must be faked for hermetic, offline unit tests.
    `msal.ConfidentialClientApplication(...)` ALSO makes a real network call
    at CONSTRUCTION time (OIDC tenant discovery against
    `https://login.microsoftonline.com/<tenant>/v2.0/.well-known/
    openid-configuration`) -- so the whole `msal` package is faked too (see
    the fake `msal.ConfidentialClientApplication` in section 1); individual
    tests instead assign a small, fully-controllable `FakeMsalApp` (section
    4) directly to `router.auth._msal_app_singleton`. `diskcache.Cache`, by
    contrast, does only LOCAL SQLite file I/O (no network, ever) -- we let
    it run for real against a throwaway temp directory, which gives genuine
    test coverage of `utils/session_cache.py` (TTL expiry, get/set/delete)
    rather than testing a mock of it.

IMPORTANT -- ENV VARS ARE FORCE-SET, NOT `setdefault()`-ED:
    Same reasoning as the other services in this project: a CI pipeline may
    pre-export these variable NAMES as empty strings before the unit-test
    stage populates them, silently defeating a `setdefault()`-based default.
    Every env var this file depends on is force-assigned
    (`os.environ[name] = value`) BEFORE `import main` runs. `SESSION_CACHE_DIR`
    in particular MUST be set before import, since `utils/session_cache.py`
    reads it at module import time into the `CACHE_DIR` constant.

Section index (search for these headers):
  1. FAKE AZURE MODULES + ENV VARS (must run before `import main`)
  2. IMPORT MODULE UNDER TEST (main.py, plus the router/utils/models
     submodules it pulls in transitively)
  3. COSMOS CONTAINER TEST HELPERS (AsyncMock-based, swapped onto
     router.auth's module-level container_* globals per test)
  4. MSAL TEST HELPERS (FakeMsalApp, swapped onto
     router.auth._msal_app_singleton per test)
  5. FAKE UPSTREAM WEBSOCKET (for router/voice_chat.py relay tests --
     stands in for the real `websockets.connect(...)` upstream connection
     to the voice backend)
  6. SHARED FIXTURES (TestClient with real lifespan, auth override,
     cosmos/msal reset)
  7. TESTS: models (auth_models.py, chat_model.py) -- trivial but included
     for completeness
  8. TESTS: utils/utils.py (decode_jwt_token, create_session, dependency
     functions, user_from_session, classify_status/friendly_message)
  9. TESTS: utils/nr_logger.py (NewRelicLogger -- console echo, batching,
     shipping, disabled/console-only mode, build_logger)
  10. TESTS: utils/session_cache.py (REAL diskcache -- init/aclose,
      get/set/invalidate, TTL expiry)
  11. TESTS: utils/canonical_redirect.py (CanonicalHostRedirectMiddleware)
  12. router/cookies.py -- intentionally NO tests (file is fully commented out
      and not mounted by main.py)
  13. TESTS: router/auth.py -- pure helpers (resolve_redirect_uri, login-flow
      store/pop, msal_app singleton, get_user_oid, get_session_from_cosmos)
  14. TESTS: router/auth.py -- HTTP routes (/login, /auth/callback,
      /get_token_with_session_id, /decoded_*_token_details, /auth/me,
      /get_user_details, /logout) via TestClient
  15. TESTS: router/text_chat.py (/api/get_conversation_id, /api/chat,
      /api/chatV1 streaming) via TestClient
  16. TESTS: router/voice_chat.py (/voice/chat websocket relay) via
      TestClient.websocket_connect
  17. TESTS: main.py -- app-level (health, access-log middleware, exception
      handlers, SPA fallback, lifespan wiring, GracefulWebSocketProtocol,
      cloud-metadata probe blocking, security / cache headers, CORS)
  18. TESTS: main.py -- F1 / F2 / F3 security headers (CSP, Permissions-Policy,
      anti-clickjacking) and the CSP builder helpers
  19. TESTS: router/consent.py (identity, Cosmos helpers, Foundry agent check,
      /api/consent/verify, dev-only /api/consent/doc and /api/consent/all)
  20. TESTS: router/service_now_client.py + models/service_now_model.py
      (/ticket/get_ticket_by_number)
================================================================================
"""
from __future__ import annotations  # noqa: E402 -- see other test files in
# this project for why: makes every annotation in this file lazy (string,
# never evaluated at runtime), so subscripted-builtin generics used as
# annotations (e.g. `-> tuple[str, str]`) don't require a specific Python
# minor version to parse.

# =============================================================================
# Standard library / third-party imports used across the whole file
# =============================================================================
import asyncio
import collections
import contextlib
import json
import os
import shutil
import sys
import tempfile
import time
import types
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import jwt as pyjwt
import pytest

# =============================================================================
# 1. FAKE AZURE MODULES + ENV VARS  (must run before `import main`)
# =============================================================================
_TEST_CACHE_DIR = tempfile.mkdtemp(prefix="bff_test_session_cache_")

_TEST_ENV_VALUES = {
    "ALLOWED_ORIGINS": "https://app.example.com",
    "ENABLE_APIS": "false",
    "KEY_VAULT": "test-keyvault",
    # These three are Key-Vault SECRET NAMES (not the secret values
    # themselves) -- router/auth.py looks up a secret whose NAME is the
    # value of each of these env vars. Our FakeSecretClient resolves any
    # non-empty name to f"{name}-secret-value", deterministically.
    "AAD_CLIENT_ID": "aad-client-id-secret-name",
    "AAD_CLIENT_SECRET": "aad-client-secret-secret-name",
    "AAD_TENANT_ID": "aad-tenant-id-secret-name",
    "AAD_REDIRECT_URI": "https://app.example.com/auth/callback",
    "AAD_REDIRECT_URIS": "https://app.example.com/auth/callback,https://other.example.com/auth/callback",
    "POST_LOGIN_REDIRECT": "https://app.example.com/",
    "AAD_LOGIN_SCOPES": "https://app.example.com",
    "LOGIN_FLOW_TTL_SECONDS": "600",
    "COSMOS_ENDPOINT": "https://test-cosmos.documents.azure.com:443/",
    "COSMOS_TOKEN_DATABASE_NAME": "test-token-db",
    "BACKEND_URL_TEXT": "http://text-backend.internal:8001",
    "BACKEND_URL_VOICE": "ws://voice-backend.internal:3001",
    "SESSION_CACHE_DIR": _TEST_CACHE_DIR,
    "SESSION_CACHE_TTL_SECONDS": "45",
    "CANONICAL_HOST": "canonical.example.com",
    "CANONICAL_SCHEME": "https",
    "KNOWN_REDIRECT_HOSTS": "alt.example.com,app.azurewebsites.net",
    "CANONICAL_REDIRECT_EXEMPT_PATHS": "/health,/healthz",
    "UNKNOWN_HOST_BEHAVIOR": "pass",
    "INIT_HANDSHAKE_TIMEOUT_S": "10",
    "MAX_RELAY_FRAME_BYTES": str(20 * 1024 * 1024),
    # --- MCP on-behalf-of token (router/auth.py) ---------------------------
    # MCP_CLIENT_ID is, like AAD_CLIENT_ID, a Key-Vault SECRET NAME (resolved
    # by FakeSecretClient); AAD_MCP_SCOPE is a plain value.
    "MCP_CLIENT_ID": "mcp-client-id-secret-name",
    "AAD_MCP_SCOPE": "https://mcp.example.com",
    # --- router/consent.py -----------------------------------------------
    # All of these are read once, at import time, into module constants.
    "PROJECT_ENDPOINT": "https://test-foundry.services.ai.azure.com/api/projects/test",
    "VITE_SNOW_MCP_TOOL": "snow_mcp_tool",
    "SNOW_CONSENT_AGENT": "snow-consent-agent",
    "VITE_AI_SEARCH_MCP_TOOL": "ai_search_mcp_tool",
    "AI_SEARCH_CONSENT_AGENT": "ai-search-consent-agent",
}
for _k, _v in _TEST_ENV_VALUES.items():
    os.environ[_k] = _v
# Deliberately force-EMPTY -- New Relic shipping stays disabled (console-only
# mode) for the test run; no background HTTP shipping thread/task started
# against a fake/unreachable URL.
os.environ["NEW_RELIC_LICENSE_KEY"] = ""
os.environ["NEW_RELIC_LOG_URL"] = ""
os.environ["NEW_RELIC_LOGTYPE"] = "bff_test"
os.environ["NEW_RELIC_SERVICE_NAME"] = "bff-test"
os.environ["NEW_RELIC_CONSOLE_ECHO"] = "true"
# main.py derives its Content-Security-Policy at IMPORT time from these. Force them
# empty (== "unset": CSP_MODE falls back to "enforce", blob: scripts stay allowed, no
# extra hosts) so a developer's shell / CI environment can never change what the CSP
# tests see.
for _k in (
    "CSP_MODE", "CSP_ALLOW_BLOB_SCRIPTS", "VITE_GOOGLE_FONT_URL", "VITE_DEFAULT_BG_IMAGE",
    "CSP_STYLE_SRC_EXTRA", "CSP_FONT_SRC_EXTRA", "CSP_IMG_SRC_EXTRA", "CSP_CONNECT_SRC_EXTRA",
):
    os.environ[_k] = ""


def _make_module(name: str) -> types.ModuleType:
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    return mod


# ---- top-level `azure` namespace package -----------------------------------
_make_module("azure")

# ---- azure.identity (SYNC) / azure.identity.aio (ASYNC) --------------------
_azure_identity = _make_module("azure.identity")
_azure_identity_aio = _make_module("azure.identity.aio")


class FakeDefaultAzureCredential:
    """Sync credential -- used by nr_logger.py (Key Vault) and
    router/auth.py's sync SecretClient. `.close()` is sync."""

    def __init__(self, *args, **kwargs):
        self.kwargs = kwargs
        self.closed = False

    def close(self) -> None:
        self.closed = True


class FakeAsyncDefaultAzureCredential:
    """Async credential -- used by router/auth.py's async Cosmos client.
    `.close()` is a coroutine."""

    def __init__(self, *args, **kwargs):
        self.kwargs = kwargs
        self.closed = False

    async def close(self) -> None:
        self.closed = True


_azure_identity.DefaultAzureCredential = FakeDefaultAzureCredential
_azure_identity_aio.DefaultAzureCredential = FakeAsyncDefaultAzureCredential

# ---- azure.keyvault.secrets -------------------------------------------------
_azure_keyvault = _make_module("azure.keyvault")
_azure_keyvault_secrets = _make_module("azure.keyvault.secrets")


class FakeSecretClient:
    """Fake Key Vault client: resolves a secret name to a deterministic,
    test-only value of f'{name}-secret-value' -- never touches the network.
    Falsy/None names resolve to an empty string (matching "not configured")."""

    def __init__(self, vault_url, credential):
        self.vault_url = vault_url
        self.credential = credential

    def get_secret(self, name):
        if not name:
            return SimpleNamespace(value="")
        return SimpleNamespace(value=f"{name}-secret-value")


_azure_keyvault_secrets.SecretClient = FakeSecretClient

# ---- azure.cosmos.aio (ASYNC CosmosClient) ---------------------------------
_azure_cosmos = _make_module("azure.cosmos")
_azure_cosmos_aio = _make_module("azure.cosmos.aio")


class _DefaultFakeContainer:
    """Placeholder container installed at import time so `init_cosmos()`
    (run once, for real, by the TestClient lifespan fixture -- see section
    6) has something non-None to assign to `container_sessions` /
    `container_user` / `container_login_flows`. Every route-level test then
    OVERWRITES these three module attributes with fresh, per-test
    `AsyncMock()` instances (see `_reset_cosmos_containers` fixture) --
    this class's own methods are never actually exercised by any test."""

    async def create_item(self, *a, **kw):
        return {}

    async def read_item(self, *a, **kw):
        return {}

    async def patch_item(self, *a, **kw):
        return {}

    async def delete_item(self, *a, **kw):
        return {}


class _FakeDatabase:
    def get_container_client(self, name):
        return _DefaultFakeContainer()


class FakeCosmosClient:
    def __init__(self, endpoint, credential):
        self.endpoint = endpoint
        self.credential = credential
        self.closed = False

    def get_database_client(self, name):
        return _FakeDatabase()

    async def close(self) -> None:
        self.closed = True


_azure_cosmos_aio.CosmosClient = FakeCosmosClient

# ---- azure.cosmos.exceptions ------------------------------------------------
# router/auth.py and router/consent.py both branch on these exact exception
# classes, and consent.write_consent_present() relies on the real SDK's class
# hierarchy (CosmosResourceNotFoundError / CosmosResourceExistsError are
# SUBCLASSES of CosmosHttpResponseError, listed first in its except chain).
_azure_cosmos_exceptions = _make_module("azure.cosmos.exceptions")


class CosmosHttpResponseError(Exception):
    def __init__(self, status_code=None, message=None, *args, **kwargs):
        super().__init__(message or "")
        self.status_code = status_code
        self.message = message


class CosmosResourceNotFoundError(CosmosHttpResponseError):
    def __init__(self, message="Entity with the specified id does not exist", **kwargs):
        super().__init__(status_code=404, message=message)


class CosmosResourceExistsError(CosmosHttpResponseError):
    def __init__(self, message="Entity with the specified id already exists", **kwargs):
        super().__init__(status_code=409, message=message)


_azure_cosmos_exceptions.CosmosHttpResponseError = CosmosHttpResponseError
_azure_cosmos_exceptions.CosmosResourceNotFoundError = CosmosResourceNotFoundError
_azure_cosmos_exceptions.CosmosResourceExistsError = CosmosResourceExistsError

# ---- azure.core.credentials / azure.core.credentials_async -----------------
# router/consent.py's StaticTokenCredential subclasses AsyncTokenCredential and
# returns an AccessToken.
_make_module("azure.core")
_azure_core_credentials = _make_module("azure.core.credentials")
_azure_core_credentials_async = _make_module("azure.core.credentials_async")

_azure_core_credentials.AccessToken = collections.namedtuple("AccessToken", ["token", "expires_on"])


class AsyncTokenCredential:
    """Bare base class -- consent.StaticTokenCredential overrides everything."""


_azure_core_credentials_async.AsyncTokenCredential = AsyncTokenCredential

# ---- azure.ai.projects.aio (Foundry AIProjectClient) -------------------------
# Placeholder only: router/consent.py imports the NAME at module import time.
# Every consent test that reaches run_agent_check() swaps in a fully
# controllable fake via `install_fake_agent(...)` (section 3), so this class's
# own methods are never exercised.
_make_module("azure.ai")
_make_module("azure.ai.projects")
_azure_ai_projects_aio = _make_module("azure.ai.projects.aio")


class _PlaceholderAIProjectClient:
    def __init__(self, *args, **kwargs):
        raise RuntimeError("tests must install_fake_agent(...) before calling run_agent_check()")


_azure_ai_projects_aio.AIProjectClient = _PlaceholderAIProjectClient

# ---- msal -------------------------------------------------------------------
# CORRECTION vs. this file's original plan: `msal.ConfidentialClientApplication.
# __init__` is NOT purely local -- it performs REAL OIDC tenant discovery over
# the network (a GET to .../v2.0/.well-known/openid-configuration) unless that
# authority is pre-registered/well-known. That makes constructing a real one
# unsuitable for hermetic unit tests, so -- unlike diskcache -- `msal` IS
# faked here (matching the ServiceNow MCP server's test suite in this same
# project). `router.auth.msal_app()` builds its singleton from this fake
# class; individual tests instead usually bypass that entirely by assigning
# a `FakeMsalApp` (section 4 below) directly to
# `router_auth._msal_app_singleton`.
_msal = _make_module("msal")


class FakeConfidentialClientApplication:
    def __init__(self, client_id=None, client_credential=None, authority=None):
        self.client_id = client_id
        self.client_credential = client_credential
        self.authority = authority

    def initiate_auth_code_flow(self, scopes, redirect_uri):
        raise NotImplementedError("configure via FakeMsalApp / router_auth._msal_app_singleton instead")

    def acquire_token_by_auth_code_flow(self, flow, query_params):
        raise NotImplementedError("configure via FakeMsalApp / router_auth._msal_app_singleton instead")

    def acquire_token_on_behalf_of(self, user_assertion, scopes):
        raise NotImplementedError("configure via FakeMsalApp / router_auth._msal_app_singleton instead")


_msal.ConfidentialClientApplication = FakeConfidentialClientApplication


# =============================================================================
# 2. IMPORT MODULE UNDER TEST
# =============================================================================
import main  # noqa: E402
import router.auth as router_auth  # noqa: E402
import router.text_chat as router_text_chat  # noqa: E402
import router.consent as router_consent  # noqa: E402
import router.voice_chat as router_voice_chat  # noqa: E402
import router.service_now_client as router_service_now  # noqa: E402
import router.button as router_button  # noqa: E402
import utils.utils as utils_utils  # noqa: E402
import utils.nr_logger as nr_logger_module  # noqa: E402
import utils.session_cache as session_cache_module  # noqa: E402
import utils.canonical_redirect as canonical_redirect_module  # noqa: E402
from models.auth_models import (  # noqa: E402
    SSOToken, SuccessResponse, ConversationResponse, UserData,
    UserDetailResponse, DeleteResponse,
)
from models.chat_model import ChatRequest  # noqa: E402
from models.service_now_model import GetTicketByNumber  # noqa: E402
from azure.cosmos.exceptions import (  # noqa: E402  (the fakes from section 1)
    CosmosHttpResponseError, CosmosResourceExistsError, CosmosResourceNotFoundError,
)
from fastapi.testclient import TestClient  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402


# =============================================================================
# 3. COSMOS CONTAINER TEST HELPERS
# =============================================================================
def fresh_async_mock_container() -> AsyncMock:
    """A plain AsyncMock covers create_item/read_item/patch_item/delete_item
    (and anything else) with zero boilerplate -- each test configures
    `.return_value` / `.side_effect` directly, then asserts on call args."""
    return AsyncMock()


def make_session_doc(
    *, session_id: str = "sess-1", user_oid: str = "oid-1", username: str = "alice@example.com",
    user_token: Optional[str] = None, foundry_token: str = "foundry-tok", speech_token: str = "speech-tok",
    mcp_token: str = "mcp-tok", expires_in_minutes: int = 60,
) -> dict:
    if user_token is None:
        user_token = make_jwt({"oid": user_oid, "name": "Alice Example", "preferred_username": username})
    now = datetime.now(timezone.utc)
    return {
        "id": session_id,
        "user_oid": user_oid,
        "username": username,
        "user_token": user_token,
        "foundry_token": foundry_token,
        "speech_token": speech_token,
        "mcp_token": mcp_token,
        "created_at": now.isoformat(),
        "last_seen": now.isoformat(),
        "expires_at": (now + timedelta(minutes=expires_in_minutes)).isoformat(),
        "ttl": 5400,
    }


class AsyncIter:
    """Stand-in for the async iterator a real Cosmos `container.query_items(...)`
    returns (that method is SYNC and returns an async-iterable pager, so it
    cannot be modelled with a plain AsyncMock)."""

    def __init__(self, items):
        self._items = list(items)

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self._items:
            raise StopAsyncIteration
        return self._items.pop(0)


# =============================================================================
# 4. MSAL TEST HELPERS
# =============================================================================
class FakeMsalApp:
    """Configurable fake for `router.auth.msal_app()`'s return value.
    Every method returns a canned success result by default; tests
    override `.xxx_result` / `.xxx_exception` per scenario."""

    def __init__(self):
        self.initiate_result = {"auth_uri": "https://login.microsoftonline.com/fake-auth-uri"}
        self.acquire_by_flow_result = {"access_token": "user-token-abc"}
        self.acquire_by_flow_exception: Optional[BaseException] = None
        self.obo_results_by_scope: dict[tuple, dict] = {}
        self.obo_default_result = {"access_token": "obo-token-default"}
        self.calls: list[dict] = []

    def initiate_auth_code_flow(self, scopes, redirect_uri):
        self.calls.append({"method": "initiate_auth_code_flow", "scopes": scopes, "redirect_uri": redirect_uri})
        return self.initiate_result

    def acquire_token_by_auth_code_flow(self, flow, query_params):
        self.calls.append({"method": "acquire_token_by_auth_code_flow", "flow": flow, "query_params": query_params})
        if self.acquire_by_flow_exception:
            raise self.acquire_by_flow_exception
        return self.acquire_by_flow_result

    def acquire_token_on_behalf_of(self, user_assertion, scopes):
        self.calls.append({"method": "acquire_token_on_behalf_of", "user_assertion": user_assertion, "scopes": tuple(scopes)})
        key = tuple(scopes)
        return self.obo_results_by_scope.get(key, self.obo_default_result)


def install_fake_msal_app() -> FakeMsalApp:
    fake_app = FakeMsalApp()
    router_auth._msal_app_singleton = fake_app
    return fake_app


def make_jwt(claims: dict, secret: str = "unused-signing-secret-at-least-32-bytes-long") -> str:
    """decode_jwt_token() explicitly does NOT verify signature (by design --
    see its docstring), so an HS256 token with a throwaway secret is a fine,
    simple stand-in everywhere in this test file."""
    return pyjwt.encode(claims, secret, algorithm="HS256")


def make_foundry_jwt(*, oid: Optional[str] = "oid-1", tid: Optional[str] = None, exp_offset: Optional[int] = 3600,
                     upn: Optional[str] = "alice@example.com", **extra) -> str:
    """A Foundry-style bearer token for router/consent.py's get_consent_identity().
    That function checks `exp` (must be a number in the future), `tid` (must equal
    router.consent.TENANT_ID, which is router.auth.TENANT_ID) and `oid` (required).
    Pass `oid=None` / `exp_offset=None` to OMIT that claim; `tid=None` means "the
    correct tenant"."""
    claims: dict = {"tid": tid if tid is not None else router_auth.TENANT_ID}
    if oid is not None:
        claims["oid"] = oid
    if exp_offset is not None:
        claims["exp"] = int(time.time()) + exp_offset
    if upn is not None:
        claims["preferred_username"] = upn
    claims.update(extra)
    return make_jwt(claims)


class FakeAgentResponse:
    """What `oai.responses.create(...)` returns: `.model_dump()["output"]` is the
    item list router/consent.py inspects; `.status` / `.id` are read via getattr."""

    def __init__(self, output=None, status: str = "completed", response_id: str = "resp-1"):
        self._output = output if output is not None else []
        self.status = status
        self.id = response_id

    def model_dump(self) -> dict:
        return {"output": self._output}


def consent_request_item(link: Optional[str] = "https://consent.example.com/grant?code=abc") -> dict:
    item = {"type": "oauth_consent_request"}
    if link is not None:
        item["consent_link"] = link
    return item


def completed_tool_call_item() -> dict:
    return {"type": "mcp_call", "status": "completed"}


class FakeApiError(Exception):
    """An SDK-style error carrying `.status_code`, as the Foundry client raises."""

    def __init__(self, status_code: Optional[int], message: str = "api error"):
        super().__init__(message)
        self.status_code = status_code


def install_fake_agent(monkeypatch, *, response=None, exception: Optional[BaseException] = None,
                       delay: float = 0.0, async_get_client: bool = False) -> SimpleNamespace:
    """Patches `router.consent.AIProjectClient` with a controllable fake so
    `run_agent_check()` never opens a real Foundry connection. Returns a state
    object: `.projects` (every fake client constructed, with `.endpoint`,
    `.credential`, `.allow_preview`, `.agent_name`, `.closed`) and
    `.create_calls` (the kwargs of every `responses.create(...)` call).

    `async_get_client=True` makes `get_openai_client()` return an awaitable
    (consent.py supports both the sync and async SDK shapes)."""
    state = SimpleNamespace(projects=[], create_calls=[])

    class _Responses:
        async def create(self, **kwargs):
            state.create_calls.append(kwargs)
            if delay:
                await asyncio.sleep(delay)
            if exception is not None:
                raise exception
            return response

    class _OpenAI:
        responses = _Responses()

    class _Project:
        def __init__(self, endpoint=None, credential=None, allow_preview=False):
            self.endpoint = endpoint
            self.credential = credential
            self.allow_preview = allow_preview
            self.agent_name = None
            self.closed = False
            state.projects.append(self)

        def get_openai_client(self, agent_name=None):
            self.agent_name = agent_name
            if async_get_client:
                async def _aget():
                    return _OpenAI()
                return _aget()
            return _OpenAI()

        async def close(self):
            self.closed = True

    monkeypatch.setattr(router_consent, "AIProjectClient", _Project)
    return state


# =============================================================================
# 5. FAKE UPSTREAM WEBSOCKET  (stands in for `websockets.connect(...)` to the
#    voice backend, for router/voice_chat.py relay tests)
# =============================================================================
class FakeUpstreamWebSocket:
    """Minimal async stand-in for a `websockets` client connection: supports
    `async for message in ws` (iterating received frames) and `await
    ws.send(data)` (recording sent frames). Also used as the object
    `websockets.connect(...)` "returns" via `__aenter__`/`__aexit__`."""

    def __init__(self, incoming: Optional[list] = None, connect_exception: Optional[BaseException] = None):
        self._incoming: asyncio.Queue = asyncio.Queue()
        for item in (incoming or []):
            self._incoming.put_nowait(item)
        self._closed = False
        self.sent: list = []
        self.connect_exception = connect_exception

    async def queue_message(self, message) -> None:
        await self._incoming.put(message)

    async def close_incoming(self) -> None:
        await self._incoming.put(StopAsyncIteration)

    async def send(self, data) -> None:
        if self._closed:
            raise RuntimeError("connection closed")
        self.sent.append(data)

    def __aiter__(self):
        return self

    async def __anext__(self):
        item = await self._incoming.get()
        if item is StopAsyncIteration:
            raise StopAsyncIteration
        return item

    # ---- async context manager protocol (what `_open_upstream_connection`
    #      is awaited/entered/exited through in router/voice_chat.py) -------
    async def __aenter__(self):
        if self.connect_exception:
            raise self.connect_exception
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self._closed = True
        return False


def install_fake_upstream(monkeypatch, upstream: FakeUpstreamWebSocket) -> None:
    """Patches `router.voice_chat.websockets.connect` so
    `_open_upstream_connection(...)` (which calls `websockets.connect(...)`
    and later awaits `__aenter__`/`__aexit__` on the result) receives our
    fake instead of opening a real TCP connection."""

    def _fake_connect(url, **kwargs):
        return upstream

    monkeypatch.setattr(router_voice_chat.websockets, "connect", _fake_connect)


# =============================================================================
# 6. SHARED FIXTURES
# =============================================================================
def run_async(coro):
    """Helper to run a coroutine in tests without needing pytest-asyncio."""
    return asyncio.run(coro)


def flush_console_echo(app) -> None:
    """Deterministically waits for every console-echo print job already
    submitted to `NewRelicLogger._console_executor` to finish.

    WHY THIS EXISTS: `NewRelicLogger.log()` dispatches its actual
    `print(..., flush=True)` onto a dedicated single-worker background
    thread via `loop.run_in_executor(...)` and does NOT await it (that's
    the whole point -- see nr_logger.py's module docstring on avoiding
    blocking the event loop). That means a plain `client.get(...)` /
    `client.post(...)` call can return, and `capsys.readouterr()` can run,
    BEFORE that background thread has actually written its line to stdout
    -- a real, observed race (not hypothetical) that intermittently failed
    a couple of console-output-asserting tests in this suite. Since the
    executor has exactly ONE worker thread and processes submitted jobs in
    FIFO order, submitting one more (trivial) job and waiting for IT to
    finish guarantees every job submitted before it has already completed
    -- a fast, deterministic wait instead of an arbitrary `time.sleep(...)`.
    """
    logger = getattr(app.state, "logger", None)
    if logger is None:
        return
    executor = getattr(logger, "_console_executor", None)
    if executor is None:
        return
    executor.submit(lambda: None).result(timeout=5)


@pytest.fixture(scope="session", autouse=True)
def _cleanup_test_cache_dir():
    yield
    shutil.rmtree(_TEST_CACHE_DIR, ignore_errors=True)


@pytest.fixture()
def client():
    """A TestClient with the REAL lifespan actually run (build_logger(),
    init_cosmos(), init_session_cache() all execute for real against our
    fakes / real-but-local diskcache) -- then, immediately after startup,
    every Cosmos container is swapped for a fresh AsyncMock so each test
    gets full, isolated control over "Cosmos" behavior without needing to
    re-run the whole lifespan per test."""
    # base_url matches an entry in AAD_REDIRECT_URIS (https://app.example.com)
    # so /login and /auth/callback tests resolve a valid, allow-listed
    # redirect_uri by default without every single test needing to pass
    # explicit Host/X-Forwarded-Host headers.
    with TestClient(main.app, base_url="https://app.example.com") as c:
        router_auth.container_sessions = fresh_async_mock_container()
        router_auth.container_user = fresh_async_mock_container()
        router_auth.container_login_flows = fresh_async_mock_container()
        yield c


@pytest.fixture(autouse=True)
def _reset_msal_singleton():
    """Ensure no MSAL app instance leaks between tests."""
    router_auth._msal_app_singleton = None
    yield
    router_auth._msal_app_singleton = None


@pytest.fixture()
def enable_dev_apis(monkeypatch):
    """router/auth.py's dev_only() dependency (used by /get_token_with_session_id and
    /decoded_*_token_details) reads the module-level ENABLE_APIS flag on every call
    and returns 404 when it is False. The suite sets ENABLE_APIS="false" (the
    production-safe setting), so tests for those dev-only routes opt in explicitly
    by flipping the flag for the duration of the test."""
    monkeypatch.setattr(router_auth, "ENABLE_APIS", True)


@pytest.fixture()
def fake_session():
    """A ready-to-use session object matching the shape `get_current_session`
    (really `SSOToken`) or a plain namespace with `.sso_token` would provide
    to a dependent route -- used to override `get_current_session` directly
    via FastAPI's `dependency_overrides` for router-level tests that don't
    want to exercise the full Cosmos-backed session lookup themselves."""
    return SimpleNamespace(sso_token=make_session_doc())


@pytest.fixture()
def override_session(fake_session):
    """Overrides `router_auth.get_current_session` (the shared dependency
    used by text_chat.py, voice_chat.py, and auth.py's own token-detail
    routes) to return `fake_session` directly, bypassing Cosmos/cache
    entirely -- appropriate for tests that are about the ROUTE's own logic,
    not session-resolution itself (which has its own dedicated tests in
    section 13/14)."""
    main.app.dependency_overrides[router_auth.get_current_session] = lambda: fake_session
    yield fake_session
    main.app.dependency_overrides.pop(router_auth.get_current_session, None)


@pytest.fixture()
def mock_logger():
    """Overrides the `get_logger` dependency with a plain `MagicMock()` so a test
    can assert on exactly what a route logged (`mock_logger.log.call_args_list).

    IMPORTANT: a bare `MagicMock()` accepts ANY attribute, including
    `.warning()` / `.error()` / `.info()` / `.exception()`. router/
    service_now_client.py calls those, but the real `NewRelicLogger` only has
    `.log()` -- so the ticket tests use this fixture to exercise the route's
    INTENDED status mapping, and one dedicated xfail test (section 20) flags the
    mismatch against the real logger."""
    logger = MagicMock()
    main.app.dependency_overrides[utils_utils.get_logger] = lambda: logger
    yield logger
    main.app.dependency_overrides.pop(utils_utils.get_logger, None)


@contextlib.contextmanager
def fake_backend(handler):
    """Context manager: routes the shared pooled `httpx.AsyncClient` dependency
    (`get_http_client`) to an `httpx.MockTransport(handler)` for the duration of
    the `with` block -- the same technique the /api/chat tests use inline."""
    backend = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    main.app.dependency_overrides[utils_utils.get_http_client] = lambda: backend
    try:
        yield backend
    finally:
        main.app.dependency_overrides.pop(utils_utils.get_http_client, None)


# =============================================================================
# 7. TESTS: models (auth_models.py, chat_model.py, service_now_model.py)
# =============================================================================
def test_chat_request_model_shape():
    req = ChatRequest(user_message="hi", previous_response_id="", conversation_id="conv-1")
    assert req.user_message == "hi"
    assert req.user_selected_language == "en"
    assert req.conversation_id == "conv-1"
    assert req.interaction_id is None
    assert req.cache_hit == "miss"


def test_chat_request_model_accepts_interaction_and_cache_metadata():
    req = ChatRequest(
        user_message="hi",
        user_selected_language="es",
        previous_response_id="resp-1",
        conversation_id="conv-1",
        interaction_id="interaction-1",
        cache_hit="hit",
    )
    assert req.interaction_id == "interaction-1"
    assert req.user_selected_language == "es"
    assert req.cache_hit == "hit"


def test_sso_token_model():
    tok = SSOToken(message="Success", sso_token={"a": 1})
    assert tok.message == "Success"
    assert tok.sso_token == {"a": 1}


def test_success_and_delete_response_models():
    assert SuccessResponse(message="Success").message == "Success"
    assert DeleteResponse(message="Success").message == "Success"


def test_conversation_response_model():
    resp = ConversationResponse(message="Success", conversation_id="conv-1")
    assert resp.conversation_id == "conv-1"


def test_user_detail_response_model():
    data = UserData(name="Alice", preferred_username="alice@example.com")
    resp = UserDetailResponse(message="Success", data=data)
    assert resp.data.name == "Alice"
    assert resp.data.preferred_username == "alice@example.com"


def _chat_payload(**overrides) -> dict:
    payload = {"user_message": "hi", "previous_response_id": "", "conversation_id": "conv-1"}
    payload.update(overrides)
    return payload


def test_chat_request_message_length_bounds():
    from pydantic import ValidationError
    assert ChatRequest(**_chat_payload(user_message="x")).user_message == "x"
    assert len(ChatRequest(**_chat_payload(user_message="x" * 4000)).user_message) == 4000
    with pytest.raises(ValidationError):
        ChatRequest(**_chat_payload(user_message=""))
    with pytest.raises(ValidationError):
        ChatRequest(**_chat_payload(user_message="x" * 4001))


def test_chat_request_language_length_bounds():
    from pydantic import ValidationError
    assert ChatRequest(**_chat_payload(user_selected_language="es")).user_selected_language == "es"
    with pytest.raises(ValidationError):
        ChatRequest(**_chat_payload(user_selected_language="e"))  # min_length=2
    with pytest.raises(ValidationError):
        ChatRequest(**_chat_payload(user_selected_language="x" * 11))  # max_length=10


def test_chat_request_id_fields_accept_uuid_and_foundry_ids():
    req = ChatRequest(**_chat_payload(
        previous_response_id="resp_0a1B-2c3D",
        conversation_id="0b8f5a52-7c1e-4b1a-9d3f-1234567890ab",
    ))
    assert req.previous_response_id == "resp_0a1B-2c3D"


@pytest.mark.parametrize("field", ["previous_response_id", "conversation_id"])
@pytest.mark.parametrize("bad_value", ["has space", "semi;colon", "slash/inside", "dot.dot", "new\nline"])
def test_chat_request_id_fields_reject_unsafe_characters(field, bad_value):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        ChatRequest(**_chat_payload(**{field: bad_value}))


def test_chat_request_id_fields_length_bounds():
    from pydantic import ValidationError
    assert ChatRequest(**_chat_payload(previous_response_id="a" * 128)).previous_response_id == "a" * 128
    with pytest.raises(ValidationError):
        ChatRequest(**_chat_payload(previous_response_id="a" * 129))
    with pytest.raises(ValidationError):
        ChatRequest(**_chat_payload(conversation_id=""))  # conversation_id requires min_length=1
    with pytest.raises(ValidationError):
        ChatRequest(**_chat_payload(conversation_id="a" * 129))


def test_chat_request_requires_previous_response_id_and_conversation_id():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        ChatRequest(user_message="hi", conversation_id="c1")  # previous_response_id missing
    with pytest.raises(ValidationError):
        ChatRequest(user_message="hi", previous_response_id="")  # conversation_id missing


def test_get_ticket_by_number_model_length_bound():
    from pydantic import ValidationError
    assert GetTicketByNumber(ticket_number="INC0010001").ticket_number == "INC0010001"
    assert GetTicketByNumber(ticket_number="x" * 15).ticket_number == "x" * 15  # max_length=15 is inclusive
    with pytest.raises(ValidationError):
        GetTicketByNumber(ticket_number="x" * 16)
    with pytest.raises(ValidationError):
        GetTicketByNumber()  # required


# =============================================================================
# 8. TESTS: utils/utils.py
# =============================================================================
def test_decode_jwt_token_valid():
    token = make_jwt({"oid": "abc", "name": "Bob"})
    claims = utils_utils.decode_jwt_token(token)
    assert claims["oid"] == "abc"
    assert claims["name"] == "Bob"


def test_decode_jwt_token_does_not_verify_signature():
    # Signed with an arbitrary secret main.py never configured -- decoding
    # must still succeed since verify_signature=False is explicit.
    token = pyjwt.encode({"oid": "xyz"}, "totally-different-secret-value-32-bytes-plus", algorithm="HS256")
    claims = utils_utils.decode_jwt_token(token)
    assert claims["oid"] == "xyz"


def test_decode_jwt_token_malformed_raises_http_500():
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc_info:
        utils_utils.decode_jwt_token("not-a-valid-jwt-at-all")
    assert exc_info.value.status_code == 500


def test_create_session_generates_url_safe_unique_ids():
    ids = {utils_utils.create_session() for _ in range(20)}
    assert len(ids) == 20
    for sid in ids:
        assert isinstance(sid, str) and len(sid) > 20


def test_get_logger_dependency_reads_app_state():
    fake_request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(logger="the-logger")))
    assert utils_utils.get_logger(fake_request) == "the-logger"


def test_get_ws_logger_dependency_reads_app_state():
    fake_ws = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(logger="the-ws-logger")))
    assert utils_utils.get_ws_logger(fake_ws) == "the-ws-logger"


def test_get_http_client_dependency_reads_app_state():
    fake_request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(http_client="the-client")))
    assert utils_utils.get_http_client(fake_request) == "the-client"


def test_user_from_session_extracts_oid_and_name():
    session = SimpleNamespace(sso_token={"user_token": make_jwt({"oid": "oid-1", "name": "Carol"})})
    info = utils_utils.user_from_session(session)
    assert info == {"user_oid": "oid-1", "user_name": "Carol"}


def test_user_from_session_falls_back_to_preferred_username():
    session = SimpleNamespace(sso_token={"user_token": make_jwt({"oid": "oid-2", "preferred_username": "dave@example.com"})})
    info = utils_utils.user_from_session(session)
    assert info["user_name"] == "dave@example.com"


def test_user_from_session_none_session_returns_none_fields():
    info = utils_utils.user_from_session(None)
    assert info == {"user_oid": None, "user_name": None}


def test_user_from_session_missing_sso_token_returns_none_fields():
    session = SimpleNamespace(sso_token=None)
    info = utils_utils.user_from_session(session)
    assert info == {"user_oid": None, "user_name": None}


def test_user_from_session_never_raises_on_garbage_input():
    class Weird:
        @property
        def sso_token(self):
            raise RuntimeError("boom")
    info = utils_utils.user_from_session(Weird())
    assert info == {"user_oid": None, "user_name": None}


@pytest.mark.parametrize(
    "status, expected_category",
    [
        (401, "auth_error"), (403, "auth_error"), (404, "not_found"),
        (422, "validation_error"), (429, "rate_limited"),
        (502, "upstream_error"), (503, "upstream_error"), (504, "upstream_error"),
        (400, "client_error"), (418, "client_error"),
        (500, "bff_server_error"), (599, "bff_server_error"),
    ],
)
def test_classify_status(status, expected_category):
    assert utils_utils.classify_status(status) == expected_category


def test_friendly_message_known_categories():
    assert utils_utils.friendly_message("auth_error") == "Authentication or authorization failed."
    assert utils_utils.friendly_message("bff_proxy_error") == "The BFF could not reach the backend service."


def test_friendly_message_unknown_category_falls_back():
    assert utils_utils.friendly_message("some_unknown_category") == "An error occurred."


# =============================================================================
# 9. TESTS: utils/nr_logger.py
# =============================================================================
def _make_nr_logger(**overrides) -> "nr_logger_module.NewRelicLogger":
    defaults = dict(
        license_key="", url="", logtype="test_logtype", service_name="test-service",
        flush_interval=0.05, max_batch=100, max_queue=100, console_echo=True,
    )
    defaults.update(overrides)
    return nr_logger_module.NewRelicLogger(**defaults)


def test_new_relic_logger_disabled_when_no_license_key_or_url(caplog):
    with caplog.at_level("WARNING", logger="nr_logger"):
        logger = _make_nr_logger(license_key="", url="")
    assert logger._nr_enabled is False
    assert any("CONSOLE-ONLY mode" in r.message for r in caplog.records)


def test_new_relic_logger_enabled_when_both_key_and_url_set():
    logger = _make_nr_logger(license_key="k", url="https://x.example/log/v1")
    assert logger._nr_enabled is True


def test_new_relic_logger_start_noop_when_disabled():
    logger = _make_nr_logger(license_key="", url="")
    logger.start()
    assert logger._task is None
    assert logger._client is None


def test_new_relic_logger_log_console_echo_writes_json_line(capsys):
    async def scenario():
        logger = _make_nr_logger(console_echo=True)
        logger.log({"event": "my_event", "foo": "bar"})
        await asyncio.sleep(0.05)  # let the executor-dispatched print land
        await logger.aclose()

    run_async(scenario())
    captured = capsys.readouterr()
    payload = json.loads(captured.out.strip().splitlines()[-1])
    assert payload["event"] == "my_event"
    assert payload["foo"] == "bar"


def test_new_relic_logger_log_enriches_record_with_metadata(capsys):
    async def scenario():
        logger = _make_nr_logger(service_name="svc-x", logtype="lt-x")
        logger.log({"event": "e1"})
        await asyncio.sleep(0.05)
        await logger.aclose()

    run_async(scenario())
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["service.name"] == "svc-x"
    assert payload["logtype"] == "lt-x"
    assert "timestamp" in payload
    assert "timestamp_iso" in payload
    assert "host" in payload
    assert payload["message"] == "e1"  # falls back to event when no "message" key


def test_new_relic_logger_log_message_key_takes_precedence_over_event(capsys):
    async def scenario():
        logger = _make_nr_logger()
        logger.log({"event": "e1", "message": "custom message"})
        await asyncio.sleep(0.05)
        await logger.aclose()

    run_async(scenario())
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["message"] == "custom message"


def test_new_relic_logger_log_uses_traffic_source_ctx(capsys):
    async def scenario():
        logger = _make_nr_logger()
        token = nr_logger_module.traffic_source_ctx.set("zap")
        try:
            logger.log({"event": "e1"})
        finally:
            nr_logger_module.traffic_source_ctx.reset(token)
        await asyncio.sleep(0.05)
        await logger.aclose()

    run_async(scenario())
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["traffic_source"] == "zap"


def test_new_relic_logger_log_does_not_overwrite_explicit_traffic_source(capsys):
    async def scenario():
        logger = _make_nr_logger()
        token = nr_logger_module.traffic_source_ctx.set("zap")
        try:
            logger.log({"event": "e1", "traffic_source": "explicit"})
        finally:
            nr_logger_module.traffic_source_ctx.reset(token)
        await asyncio.sleep(0.05)
        await logger.aclose()

    run_async(scenario())
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["traffic_source"] == "explicit"


def test_new_relic_logger_serialize_failure_falls_back_to_error_line(capsys):
    class Unserializable:
        def __str__(self):
            raise RuntimeError("no string")

    async def scenario():
        logger = _make_nr_logger()
        logger.log({"event": "e1", "bad": Unserializable()})
        await asyncio.sleep(0.05)
        await logger.aclose()

    run_async(scenario())
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["event"] == "bff_log_serialize_error"


def test_new_relic_logger_queue_full_drops_silently_and_warns(caplog):
    logger = _make_nr_logger(license_key="k", url="https://x.example/log/v1", max_queue=1, console_echo=False)
    # Do NOT call start() -- the queue is never drained, so it fills up.
    with caplog.at_level("WARNING", logger="nr_logger"):
        logger.log({"event": "e1"})
        logger.log({"event": "e2"})  # queue is full -> dropped, must not raise
    assert any("queue full" in r.message for r in caplog.records)


def test_new_relic_logger_ships_batches_via_real_run_loop():
    shipped_payloads = []

    class FakeHttpxClient:
        def __init__(self, *a, **kw):
            pass

        async def post(self, url, headers, content):
            shipped_payloads.append({"url": url, "headers": headers, "body": json.loads(content)})
            return httpx.Response(202)

        async def aclose(self):
            pass

    async def scenario():
        with patch.object(nr_logger_module.httpx, "AsyncClient", FakeHttpxClient):
            logger = _make_nr_logger(
                license_key="my-key", url="https://log-api.example/log/v1",
                logtype="mytype", service_name="myservice", console_echo=False,
                flush_interval=0.05, max_batch=100,
            )
            logger.start()
            logger.log({"event": "e1"})
            logger.log({"event": "e2"})
            await asyncio.sleep(0.2)  # let the flush_interval elapse at least once
            await logger.aclose()

    run_async(scenario())
    assert len(shipped_payloads) >= 1
    all_messages = [m["message"] for p in shipped_payloads for m in p["body"][0]["logs"]]
    assert "e1" in all_messages
    assert "e2" in all_messages
    assert shipped_payloads[0]["headers"]["Api-Key"] == "my-key"
    assert shipped_payloads[0]["body"][0]["common"]["attributes"]["logtype"] == "mytype"


def test_new_relic_logger_ship_handles_non_2xx_response(caplog):
    async def scenario():
        logger = _make_nr_logger(license_key="k", url="https://x.example/log/v1", console_echo=False)
        logger._client = AsyncMock()
        logger._client.post.return_value = httpx.Response(500, text="server error")
        with caplog.at_level("WARNING", logger="nr_logger"):
            await logger._ship([{"event": "e1"}])
        return caplog.records

    records = run_async(scenario())
    assert any("ingest failed" in r.message for r in records)


def test_new_relic_logger_ship_handles_client_exception(caplog):
    async def scenario():
        logger = _make_nr_logger(license_key="k", url="https://x.example/log/v1", console_echo=False)
        logger._client = AsyncMock()
        logger._client.post.side_effect = RuntimeError("network down")
        with caplog.at_level("WARNING", logger="nr_logger"):
            await logger._ship([{"event": "e1"}])  # must not raise
        return caplog.records

    records = run_async(scenario())
    assert any("ingest exception" in r.message for r in records)


def test_new_relic_logger_ship_noop_for_empty_batch_or_no_client():
    async def scenario():
        logger = _make_nr_logger(console_echo=False)
        await logger._ship([])  # no client, empty batch -- must not raise
        logger._client = AsyncMock()
        await logger._ship([])  # empty batch even with a client -- still a no-op
        logger._client.post.assert_not_called()

    run_async(scenario())


def test_build_logger_reads_config_from_env_and_secret_client():
    logger = nr_logger_module.build_logger()
    assert logger.logtype == "bff_test"
    assert logger.service_name == "bff-test"
    # NEW_RELIC_LICENSE_KEY env var is "" -> FakeSecretClient.get_secret("")
    # resolves to "" (falsy secret name -> empty value) -> disabled.
    assert logger._nr_enabled is False


# =============================================================================
# 10. TESTS: utils/session_cache.py  (REAL diskcache against a throwaway
#     temp directory -- see module docstring section 1 for why)
# =============================================================================
@pytest.fixture()
def isolated_session_cache(monkeypatch):
    """Runs init_session_cache()/aclose_session_cache() against a FRESH,
    per-test temp directory (not the shared `_TEST_CACHE_DIR` the app's own
    lifespan uses), so cache-content tests never interfere with each other
    or with the `client` fixture's own cache instance."""
    temp_dir = tempfile.mkdtemp(prefix="bff_test_session_cache_case_")
    monkeypatch.setattr(session_cache_module, "CACHE_DIR", temp_dir)
    run_async(session_cache_module.init_session_cache())
    try:
        yield
    finally:
        run_async(session_cache_module.aclose_session_cache())
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_session_cache_get_miss_returns_none(isolated_session_cache):
    result = run_async(session_cache_module.get_cached_session("nonexistent"))
    assert result is None


def test_session_cache_set_then_get_round_trips(isolated_session_cache):
    doc = {"id": "sess-1", "user_oid": "oid-1"}
    run_async(session_cache_module.set_cached_session("sess-1", doc))
    result = run_async(session_cache_module.get_cached_session("sess-1"))
    assert result == doc


def test_session_cache_invalidate_removes_entry(isolated_session_cache):
    doc = {"id": "sess-1"}
    run_async(session_cache_module.set_cached_session("sess-1", doc))
    run_async(session_cache_module.invalidate_cached_session("sess-1"))
    assert run_async(session_cache_module.get_cached_session("sess-1")) is None


def test_session_cache_ttl_expiry(isolated_session_cache, monkeypatch):
    # NOTE: uses a generous margin (0.2s TTL / up to ~3s poll) rather than a
    # single fixed sleep -- diskcache's expiry is wall-clock/real-time based
    # (backed by actual SQLite reads), and a single tight sleep() proved
    # genuinely flaky under load in a shared CI/sandbox environment (the
    # background thread pool + disk I/O can occasionally take longer than
    # a small fixed margin). Polling up to a generous timeout keeps the
    # test fast in the common case while eliminating that flakiness.
    monkeypatch.setattr(session_cache_module, "CACHE_TTL_SECONDS", 0.2)
    doc = {"id": "sess-1"}
    run_async(session_cache_module.set_cached_session("sess-1", doc))
    assert run_async(session_cache_module.get_cached_session("sess-1")) == doc

    deadline = time.monotonic() + 3.0
    expired = False
    while time.monotonic() < deadline:
        if run_async(session_cache_module.get_cached_session("sess-1")) is None:
            expired = True
            break
        time.sleep(0.1)
    assert expired, "cached session did not expire within the TTL + generous polling window"


def test_session_cache_keys_are_namespaced():
    assert session_cache_module._key("abc") == "session:abc"


def test_session_cache_get_set_invalidate_are_noop_before_init(monkeypatch):
    monkeypatch.setattr(session_cache_module, "_cache", None)
    assert run_async(session_cache_module.get_cached_session("x")) is None
    run_async(session_cache_module.set_cached_session("x", {"a": 1}))  # must not raise
    run_async(session_cache_module.invalidate_cached_session("x"))  # must not raise


def test_construct_cache_with_retry_succeeds_first_try():
    temp_dir = tempfile.mkdtemp(prefix="bff_test_cache_direct_")
    try:
        import diskcache
        with patch.object(session_cache_module, "CACHE_DIR", temp_dir):
            cache = session_cache_module._construct_cache_with_retry()
            assert isinstance(cache, diskcache.Cache)
            cache.close()
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_construct_cache_with_retry_retries_then_succeeds(monkeypatch):
    import diskcache
    real_cache_cls = diskcache.Cache
    attempts = {"n": 0}

    def _flaky_cache(path):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise RuntimeError("database is locked")
        return real_cache_cls(path)

    monkeypatch.setattr(session_cache_module.time, "sleep", lambda s: None)
    monkeypatch.setattr(session_cache_module.diskcache, "Cache", _flaky_cache)
    temp_dir = tempfile.mkdtemp(prefix="bff_test_cache_retry_")
    try:
        with patch.object(session_cache_module, "CACHE_DIR", temp_dir):
            cache = session_cache_module._construct_cache_with_retry()
            assert attempts["n"] == 3
            cache.close()
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_construct_cache_with_retry_raises_after_exhausting_attempts(monkeypatch):
    monkeypatch.setattr(session_cache_module.time, "sleep", lambda s: None)
    monkeypatch.setattr(
        session_cache_module.diskcache, "Cache",
        lambda path: (_ for _ in ()).throw(RuntimeError("permanently locked")),
    )
    with pytest.raises(RuntimeError, match="permanently locked"):
        session_cache_module._construct_cache_with_retry()


# =============================================================================
# 11. TESTS: utils/canonical_redirect.py
# =============================================================================
def _make_canonical_app():
    from starlette.applications import Starlette
    from starlette.responses import PlainTextResponse
    from starlette.routing import Route

    async def echo(request):
        return PlainTextResponse(f"ok:{request.url.path}")

    app = Starlette(routes=[
        Route("/health", echo), Route("/healthz", echo),
        Route("/some/path", echo), Route("/", echo),
    ])
    app.add_middleware(canonical_redirect_module.CanonicalHostRedirectMiddleware)
    return app


def test_canonical_redirect_passes_through_on_canonical_host():
    app = _make_canonical_app()
    with TestClient(app, base_url="https://canonical.example.com") as c:
        resp = c.get("/some/path", follow_redirects=False)
    assert resp.status_code == 200
    assert resp.text == "ok:/some/path"


def test_canonical_redirect_redirects_known_alt_host():
    app = _make_canonical_app()
    with TestClient(app, base_url="https://alt.example.com") as c:
        resp = c.get("/some/path", follow_redirects=False)
    assert resp.status_code == 307
    assert resp.headers["location"] == "https://canonical.example.com/some/path"


def test_canonical_redirect_preserves_query_string():
    app = _make_canonical_app()
    with TestClient(app, base_url="https://alt.example.com") as c:
        resp = c.get("/some/path?x=1&y=2", follow_redirects=False)
    assert resp.headers["location"] == "https://canonical.example.com/some/path?x=1&y=2"


def test_canonical_redirect_exempts_health_paths():
    app = _make_canonical_app()
    with TestClient(app, base_url="https://alt.example.com") as c:
        resp = c.get("/health", follow_redirects=False)
        resp2 = c.get("/healthz", follow_redirects=False)
    assert resp.status_code == 200
    assert resp2.status_code == 200


def test_canonical_redirect_unknown_host_passes_through_by_default():
    app = _make_canonical_app()
    with TestClient(app, base_url="https://totally-unknown-host.example") as c:
        resp = c.get("/some/path", follow_redirects=False)
    assert resp.status_code == 200


def test_canonical_redirect_unknown_host_rejected_when_configured(monkeypatch):
    monkeypatch.setattr(canonical_redirect_module, "UNKNOWN_HOST_BEHAVIOR", "reject")
    app = _make_canonical_app()
    with TestClient(app, base_url="https://totally-unknown-host.example") as c:
        resp = c.get("/some/path", follow_redirects=False)
    assert resp.status_code == 400


def test_canonical_redirect_honors_x_forwarded_host():
    app = _make_canonical_app()
    with TestClient(app, base_url="https://canonical.example.com") as c:
        resp = c.get("/some/path", headers={"x-forwarded-host": "alt.example.com"}, follow_redirects=False)
    assert resp.status_code == 307
    assert "canonical.example.com" in resp.headers["location"]


def test_canonical_redirect_strips_port_from_forwarded_host():
    app = _make_canonical_app()
    with TestClient(app, base_url="https://canonical.example.com") as c:
        resp = c.get("/some/path", headers={"x-forwarded-host": "alt.example.com:8443"}, follow_redirects=False)
    assert resp.status_code == 307
    assert resp.headers["location"] == "https://canonical.example.com/some/path"


def test_canonical_redirect_forwarded_host_takes_priority_over_host_header():
    # Host says "canonical" (would pass through) but x-forwarded-host says a known ALT host.
    app = _make_canonical_app()
    with TestClient(app, base_url="https://canonical.example.com") as c:
        resp = c.get("/", headers={"x-forwarded-host": "app.azurewebsites.net"}, follow_redirects=False)
    assert resp.status_code == 307


def test_canonical_redirect_first_value_of_comma_separated_forwarded_host_is_used():
    app = _make_canonical_app()
    with TestClient(app, base_url="https://canonical.example.com") as c:
        resp = c.get("/some/path", headers={"x-forwarded-host": "alt.example.com, proxy.internal"}, follow_redirects=False)
    assert resp.status_code == 307


def test_canonical_redirect_host_match_is_case_insensitive():
    app = _make_canonical_app()
    with TestClient(app, base_url="https://alt.example.com") as c:
        resp = c.get("/some/path", headers={"host": "ALT.Example.COM"}, follow_redirects=False)
    assert resp.status_code == 307


def test_canonical_redirect_uses_configured_scheme(monkeypatch):
    monkeypatch.setattr(canonical_redirect_module, "CANONICAL_SCHEME", "http")
    app = _make_canonical_app()
    with TestClient(app, base_url="https://alt.example.com") as c:
        resp = c.get("/some/path", follow_redirects=False)
    assert resp.headers["location"] == "http://canonical.example.com/some/path"


def test_is_exempt_wildcard_pattern():
    with patch.object(canonical_redirect_module, "CANONICAL_REDIRECT_EXEMPT_PATHS", {"/health*"}):
        assert canonical_redirect_module._is_exempt("/health") is True
        assert canonical_redirect_module._is_exempt("/health/live") is True
        assert canonical_redirect_module._is_exempt("/other") is False



# =============================================================================
# 12. router/cookies.py -- intentionally NO tests
# =============================================================================
# router/cookies.py is fully commented out and main.py never includes its
# router, so there is nothing to test (the old /set-cookie tests were removed
# along with the commented-out validation-handler test that used that route --
# that handler is now covered through /api/chat, see section 17).
# If cookies.py is ever re-enabled, mount its router in main.py and restore
# tests for: httponly/secure/samesite flags, "never log the cookie value", and
# the 422 on a missing field.


# =============================================================================
# 13. TESTS: router/auth.py -- pure helpers
# =============================================================================
def test_resolve_redirect_uri_accepts_allowed_uri():
    fake_request = SimpleNamespace(
        headers={}, url=SimpleNamespace(scheme="https", hostname="app.example.com"),
    )
    uri = router_auth.resolve_redirect_uri(fake_request)
    assert uri == "https://app.example.com/auth/callback"


def test_resolve_redirect_uri_rejects_unlisted_host():
    fake_request = SimpleNamespace(
        headers={}, url=SimpleNamespace(scheme="https", hostname="evil.example.com"),
    )
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc_info:
        router_auth.resolve_redirect_uri(fake_request)
    assert exc_info.value.status_code == 400


def test_resolve_redirect_uri_honors_forwarded_headers():
    fake_request = SimpleNamespace(
        headers={"x-forwarded-proto": "https", "x-forwarded-host": "app.example.com"},
        url=SimpleNamespace(scheme="http", hostname="internal-service"),
    )
    uri = router_auth.resolve_redirect_uri(fake_request)
    assert uri == "https://app.example.com/auth/callback"


def test_get_request_origin_falls_back_to_host_header():
    fake_request = SimpleNamespace(
        headers={"host": "app.example.com"}, url=SimpleNamespace(scheme="https", hostname="ignored"),
    )
    scheme, host = router_auth._get_request_origin(fake_request)
    assert scheme == "https"
    assert host == "app.example.com"


def test_msal_app_singleton_constructs_once():
    router_auth._msal_app_singleton = None
    app1 = router_auth.msal_app()
    app2 = router_auth.msal_app()
    assert app1 is app2
    assert isinstance(app1, router_auth.msal.ConfidentialClientApplication)
    assert app1.client_id == router_auth.CLIENT_ID
    assert app1.authority == router_auth.AUTHORITY


def test_msal_app_returns_existing_singleton_without_reconstructing():
    router_auth._msal_app_singleton = None
    app1 = router_auth.msal_app()
    # Replace the singleton with a sentinel and confirm msal_app() returns
    # THAT (proving it doesn't unconditionally rebuild on every call).
    sentinel = object()
    router_auth._msal_app_singleton = sentinel
    assert router_auth.msal_app() is sentinel


def test_store_and_pop_login_flow_round_trip():
    router_auth.container_login_flows = fresh_async_mock_container()
    stored_docs = {}

    async def fake_create_item(doc):
        stored_docs[doc["id"]] = doc

    async def fake_read_item(item, partition_key):
        if item not in stored_docs:
            raise KeyError("not found")
        return stored_docs[item]

    async def fake_delete_item(item, partition_key):
        stored_docs.pop(item, None)

    router_auth.container_login_flows.create_item.side_effect = fake_create_item
    router_auth.container_login_flows.read_item.side_effect = fake_read_item
    router_auth.container_login_flows.delete_item.side_effect = fake_delete_item

    run_async(router_auth.store_login_flow("flow-1", {"auth_uri": "https://x"}))
    result = run_async(router_auth.pop_login_flow("flow-1"))
    assert result == {"auth_uri": "https://x"}
    # one-time use: popped again -> None (already deleted)
    result2 = run_async(router_auth.pop_login_flow("flow-1"))
    assert result2 is None


def test_pop_login_flow_returns_none_when_not_found():
    router_auth.container_login_flows = fresh_async_mock_container()
    router_auth.container_login_flows.read_item.side_effect = Exception("not found")
    result = run_async(router_auth.pop_login_flow("nonexistent"))
    assert result is None


def test_pop_login_flow_swallows_delete_failure():
    router_auth.container_login_flows = fresh_async_mock_container()
    router_auth.container_login_flows.read_item.return_value = {"flow": {"a": 1}}
    router_auth.container_login_flows.delete_item.side_effect = RuntimeError("delete failed")
    result = run_async(router_auth.pop_login_flow("flow-1"))
    assert result == {"a": 1}  # still returns the flow despite delete failure


def test_get_user_oid_success():
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_user.read_item.return_value = {"user_oid": "oid-123"}
    result = run_async(router_auth.get_user_oid("sess-1"))
    assert result == "oid-123"


def test_get_user_oid_returns_none_on_any_failure():
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_user.read_item.side_effect = Exception("not found")
    result = run_async(router_auth.get_user_oid("sess-1"))
    assert result is None


def test_get_session_from_cosmos_cache_miss_falls_through_to_cosmos(monkeypatch):
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_sessions = fresh_async_mock_container()
    router_auth.container_user.read_item.return_value = {"user_oid": "oid-1"}
    doc = make_session_doc(session_id="sess-1", user_oid="oid-1")
    router_auth.container_sessions.read_item.return_value = dict(doc)

    monkeypatch.setattr(router_auth, "get_cached_session", AsyncMock(return_value=None))
    monkeypatch.setattr(router_auth, "set_cached_session", AsyncMock())

    result = run_async(router_auth.get_session_from_cosmos("sess-1"))
    assert result["id"] == "sess-1"
    router_auth.container_sessions.patch_item.assert_awaited_once()


def test_get_session_from_cosmos_cache_hit_skips_session_doc_read_but_verifies_mapping(monkeypatch):
    # F6: a cache hit no longer skips Cosmos ENTIRELY -- the tiny sessions_user
    # mapping (deleted on logout) is point-read on every request so a logout on
    # another replica takes effect immediately. Only the large session-document
    # read and the last_seen patch are skipped.
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_sessions = fresh_async_mock_container()
    router_auth.container_user.read_item.return_value = {"user_oid": "oid-1"}
    cached_doc = make_session_doc(session_id="sess-1", user_oid="oid-1")
    monkeypatch.setattr(router_auth, "get_cached_session", AsyncMock(return_value=cached_doc))

    result = run_async(router_auth.get_session_from_cosmos("sess-1"))
    assert result == cached_doc
    router_auth.container_user.read_item.assert_awaited_once_with(item="sess-1", partition_key="sess-1")
    router_auth.container_sessions.read_item.assert_not_called()
    router_auth.container_sessions.patch_item.assert_not_called()


def test_get_session_from_cosmos_cache_hit_rejected_when_mapping_is_gone(monkeypatch):
    # Logged out on another replica: the sessions_user mapping no longer exists, so the
    # locally cached copy must be dropped and the session rejected (-> None).
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_sessions = fresh_async_mock_container()
    router_auth.container_user.read_item.side_effect = CosmosResourceNotFoundError()
    monkeypatch.setattr(
        router_auth,
        "get_cached_session",
        AsyncMock(return_value=make_session_doc(session_id="sess-1")),
    )
    invalidate_mock = AsyncMock()
    monkeypatch.setattr(router_auth, "invalidate_cached_session", invalidate_mock)

    assert run_async(router_auth.get_session_from_cosmos("sess-1")) is None
    invalidate_mock.assert_awaited_once_with("sess-1")
    router_auth.container_sessions.read_item.assert_not_called()


def test_get_session_from_cosmos_cache_hit_rejected_when_mapping_user_differs(monkeypatch):
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_sessions = fresh_async_mock_container()
    router_auth.container_user.read_item.return_value = {"user_oid": "some-other-user"}
    monkeypatch.setattr(router_auth, "get_cached_session",
                        AsyncMock(return_value=make_session_doc(session_id="sess-1", user_oid="oid-1")))
    invalidate_mock = AsyncMock()
    monkeypatch.setattr(router_auth, "invalidate_cached_session", invalidate_mock)

    assert run_async(router_auth.get_session_from_cosmos("sess-1")) is None
    invalidate_mock.assert_awaited_once_with("sess-1")


def test_get_session_from_cosmos_cache_hit_near_expiry_invalidates_and_refetches(monkeypatch):
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_sessions = fresh_async_mock_container()
    near_expiry_cached = make_session_doc(session_id="sess-1", user_oid="oid-1", expires_in_minutes=5)  # within the 10-min buffer
    fresh_doc = make_session_doc(session_id="sess-1", user_oid="oid-1", expires_in_minutes=60)

    monkeypatch.setattr(router_auth, "get_cached_session", AsyncMock(return_value=near_expiry_cached))
    invalidate_mock = AsyncMock()
    monkeypatch.setattr(router_auth, "invalidate_cached_session", invalidate_mock)
    monkeypatch.setattr(router_auth, "set_cached_session", AsyncMock())

    router_auth.container_user.read_item.return_value = {"user_oid": "oid-1"}
    router_auth.container_sessions.read_item.return_value = dict(fresh_doc)

    result = run_async(router_auth.get_session_from_cosmos("sess-1"))
    invalidate_mock.assert_awaited_once_with("sess-1")
    assert result["id"] == "sess-1"


def test_get_session_from_cosmos_expired_session_returns_none():
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_sessions = fresh_async_mock_container()
    router_auth.container_user.read_item.return_value = {"user_oid": "oid-1"}
    expired_doc = make_session_doc(session_id="sess-1", user_oid="oid-1", expires_in_minutes=-60)
    router_auth.container_sessions.read_item.return_value = dict(expired_doc)

    with patch.object(router_auth, "get_cached_session", AsyncMock(return_value=None)):
        result = run_async(router_auth.get_session_from_cosmos("sess-1"))
    assert result is None  # swallowed by the outer try/except -> None


def test_get_session_from_cosmos_no_user_oid_returns_none():
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_user.read_item.side_effect = Exception("not found")
    with patch.object(router_auth, "get_cached_session", AsyncMock(return_value=None)):
        result = run_async(router_auth.get_session_from_cosmos("sess-1"))
    assert result is None


def test_get_session_from_cosmos_cache_miss_patches_last_seen_and_caches(monkeypatch):
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_sessions = fresh_async_mock_container()
    router_auth.container_user.read_item.return_value = {"user_oid": "oid-1"}
    router_auth.container_sessions.read_item.return_value = make_session_doc(session_id="sess-1", user_oid="oid-1")
    monkeypatch.setattr(router_auth, "get_cached_session", AsyncMock(return_value=None))
    set_mock = AsyncMock()
    monkeypatch.setattr(router_auth, "set_cached_session", set_mock)

    result = run_async(router_auth.get_session_from_cosmos("sess-1"))

    router_auth.container_sessions.read_item.assert_awaited_once_with(item="sess-1", partition_key="oid-1")
    patch_kwargs = router_auth.container_sessions.patch_item.await_args.kwargs
    assert patch_kwargs["item"] == "sess-1"
    assert patch_kwargs["partition_key"] == "oid-1"
    assert patch_kwargs["patch_operations"][0]["op"] == "replace"
    assert patch_kwargs["patch_operations"][0]["path"] == "/last_seen"
    # the refreshed last_seen is written to the returned doc AND the local cache copy
    assert result["last_seen"] == patch_kwargs["patch_operations"][0]["value"]
    set_mock.assert_awaited_once()
    assert set_mock.await_args.args[0] == "sess-1"


# ---- check_session_status (F6: used by the voice relay's revalidation watcher) ----
def test_check_session_status_active():
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_user.read_item.return_value = {"user_oid": "oid-1"}
    assert run_async(router_auth.check_session_status("sess-1")) == "active"
    router_auth.container_user.read_item.assert_awaited_once_with(item="sess-1", partition_key="sess-1")


def test_check_session_status_active_when_expected_oid_matches():
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_user.read_item.return_value = {"user_oid": "oid-1"}
    assert run_async(router_auth.check_session_status("sess-1", "oid-1")) == "active"


def test_check_session_status_revoked_when_mapping_not_found(monkeypatch):
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_user.read_item.side_effect = CosmosResourceNotFoundError()
    invalidate_mock = AsyncMock()
    monkeypatch.setattr(router_auth, "invalidate_cached_session", invalidate_mock)
    assert run_async(router_auth.check_session_status("sess-1", "oid-1")) == "revoked"
    invalidate_mock.assert_awaited_once_with("sess-1")


def test_check_session_status_revoked_when_mapping_belongs_to_another_user(monkeypatch):
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_user.read_item.return_value = {"user_oid": "someone-else"}
    invalidate_mock = AsyncMock()
    monkeypatch.setattr(router_auth, "invalidate_cached_session", invalidate_mock)
    assert run_async(router_auth.check_session_status("sess-1", "oid-1")) == "revoked"
    invalidate_mock.assert_awaited_once_with("sess-1")


def test_check_session_status_unknown_on_other_cosmos_error():
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_user.read_item.side_effect = RuntimeError("cosmos is down")
    assert run_async(router_auth.check_session_status("sess-1", "oid-1")) == "unknown"


def test_check_session_status_without_expected_oid_does_not_compare_users():
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_user.read_item.return_value = {"user_oid": "whoever"}
    assert run_async(router_auth.check_session_status("sess-1")) == "active"


# ---- revoke_session (F6: called by /logout) ----
def _install_revoke_mocks(monkeypatch, cached_doc=None):
    router_auth.container_user = fresh_async_mock_container()
    router_auth.container_sessions = fresh_async_mock_container()
    monkeypatch.setattr(router_auth, "get_cached_session", AsyncMock(return_value=cached_doc))
    invalidate_mock = AsyncMock()
    monkeypatch.setattr(router_auth, "invalidate_cached_session", invalidate_mock)
    return invalidate_mock


def test_revoke_session_deletes_mapping_then_session_doc_then_cache(monkeypatch):
    invalidate_mock = _install_revoke_mocks(monkeypatch)
    router_auth.container_user.read_item.return_value = {"user_oid": "oid-1"}

    run_async(router_auth.revoke_session("sess-1"))

    router_auth.container_user.delete_item.assert_awaited_once_with(item="sess-1", partition_key="sess-1")
    # the SESSION document lives in the sessions container, partitioned by user_oid
    router_auth.container_sessions.delete_item.assert_awaited_once_with(item="sess-1", partition_key="oid-1")
    invalidate_mock.assert_awaited_once_with("sess-1")


def test_revoke_session_mapping_not_found_falls_back_to_cached_user_oid(monkeypatch):
    invalidate_mock = _install_revoke_mocks(
        monkeypatch, cached_doc=make_session_doc(session_id="sess-1", user_oid="oid-cached"),
    )
    router_auth.container_user.read_item.side_effect = CosmosResourceNotFoundError()
    router_auth.container_user.delete_item.side_effect = CosmosResourceNotFoundError()

    run_async(router_auth.revoke_session("sess-1"))  # already-revoked mapping is NOT an error

    router_auth.container_sessions.delete_item.assert_awaited_once_with(item="sess-1", partition_key="oid-cached")
    invalidate_mock.assert_awaited_once_with("sess-1")


def test_revoke_session_unknown_session_is_idempotent_and_skips_session_doc_delete(monkeypatch):
    invalidate_mock = _install_revoke_mocks(monkeypatch, cached_doc=None)
    router_auth.container_user.read_item.side_effect = CosmosResourceNotFoundError()
    router_auth.container_user.delete_item.side_effect = CosmosResourceNotFoundError()

    run_async(router_auth.revoke_session("sess-unknown"))  # must not raise

    router_auth.container_sessions.delete_item.assert_not_called()  # no user_oid -> nothing to address
    invalidate_mock.assert_awaited_once_with("sess-unknown")


def test_revoke_session_never_addresses_a_user_keyed_consent_document(monkeypatch):
    # The per-user consent doc lives in the same "sessions" container with id == user_oid.
    # If the resolved user_oid equals the session id the session document delete is skipped.
    _install_revoke_mocks(monkeypatch)
    router_auth.container_user.read_item.return_value = {"user_oid": "sess-1"}

    run_async(router_auth.revoke_session("sess-1"))

    router_auth.container_user.delete_item.assert_awaited_once()
    router_auth.container_sessions.delete_item.assert_not_called()


def test_revoke_session_mapping_delete_failure_propagates(monkeypatch):
    # The mapping is the authoritative marker: if it cannot be deleted, logout must FAIL.
    _install_revoke_mocks(monkeypatch)
    router_auth.container_user.read_item.return_value = {"user_oid": "oid-1"}
    router_auth.container_user.delete_item.side_effect = RuntimeError("cosmos write failed")

    with pytest.raises(RuntimeError, match="cosmos write failed"):
        run_async(router_auth.revoke_session("sess-1"))
    router_auth.container_sessions.delete_item.assert_not_called()


def test_revoke_session_session_doc_delete_failure_is_swallowed(monkeypatch):
    invalidate_mock = _install_revoke_mocks(monkeypatch)
    router_auth.container_user.read_item.return_value = {"user_oid": "oid-1"}
    router_auth.container_sessions.delete_item.side_effect = RuntimeError("doc delete failed")

    run_async(router_auth.revoke_session("sess-1"))  # mapping is gone -> session already invalid; must not raise

    invalidate_mock.assert_awaited_once_with("sess-1")


def test_revoke_session_session_doc_not_found_is_ignored(monkeypatch):
    _install_revoke_mocks(monkeypatch)
    router_auth.container_user.read_item.return_value = {"user_oid": "oid-1"}
    router_auth.container_sessions.delete_item.side_effect = CosmosResourceNotFoundError()
    run_async(router_auth.revoke_session("sess-1"))  # must not raise


# =============================================================================
# 14. TESTS: router/auth.py -- HTTP routes
# =============================================================================
def test_login_route_redirects_to_auth_uri_and_sets_flow_cookie(client):
    fake_app = install_fake_msal_app()
    fake_app.initiate_result = {"auth_uri": "https://login.microsoftonline.com/fake-auth-uri-xyz"}

    resp = client.get("/login", follow_redirects=False)
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == "https://login.microsoftonline.com/fake-auth-uri-xyz"
    assert "login_flow_id" in resp.headers.get("set-cookie", "")
    router_auth.container_login_flows.create_item.assert_awaited_once()


def test_login_route_rejects_unknown_host(client):
    resp = client.get("/login", headers={"host": "evil.example.com"}, follow_redirects=False)
    assert resp.status_code == 400


def test_login_route_returns_401_when_msal_flow_missing_auth_uri(client):
    fake_app = install_fake_msal_app()
    fake_app.initiate_result = {}  # no "auth_uri" key
    resp = client.get("/login", follow_redirects=False)
    assert resp.status_code == 401
    assert resp.json()["error"] == "Failed to build auth URL"


def test_login_route_unexpected_error_returns_500(client):
    fake_app = install_fake_msal_app()
    fake_app.initiate_auth_code_flow = MagicMock(side_effect=RuntimeError("msal exploded"))
    resp = client.get("/login", follow_redirects=False)
    assert resp.status_code == 500
    assert "unexpected error while login" in resp.json()["detail"]


def test_login_route_passes_login_scopes_and_redirect_uri_to_msal(client):
    fake_app = install_fake_msal_app()
    client.get("/login", follow_redirects=False)
    call = fake_app.calls[0]
    assert call["method"] == "initiate_auth_code_flow"
    assert call["scopes"] == router_auth.LOGIN_SCOPES
    assert call["redirect_uri"] == "https://app.example.com/auth/callback"


def test_auth_callback_success_creates_session_and_redirects(client):
    fake_app = install_fake_msal_app()
    user_token = make_jwt({"oid": "oid-1", "preferred_username": "alice@example.com"})
    fake_app.acquire_by_flow_result = {"access_token": user_token}
    fake_app.obo_default_result = {"access_token": "obo-tok"}

    router_auth.container_login_flows.read_item.return_value = {"flow": {"state": "abc"}}

    resp = client.get(
        "/auth/callback?code=xyz&state=abc",
        cookies={"login_flow_id": "flow-1"},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == router_auth.POST_LOGIN_REDIRECT
    assert "session_id" in resp.headers.get("set-cookie", "")
    router_auth.container_sessions.create_item.assert_awaited_once()
    router_auth.container_user.create_item.assert_awaited_once()

    session_doc = router_auth.container_sessions.create_item.call_args.args[0]
    assert session_doc["user_oid"] == "oid-1"
    assert session_doc["username"] == "alice@example.com"
    assert session_doc["user_token"] == user_token
    assert session_doc["foundry_token"] == "obo-tok"
    assert session_doc["speech_token"] == "obo-tok"
    assert session_doc["mcp_token"] == "obo-tok"
    # sessions_user mapping document: id == session_id, carries the user_oid
    user_doc = router_auth.container_user.create_item.call_args.args[0]
    assert user_doc["id"] == session_doc["id"] == user_doc["session_id"]
    assert user_doc["user_oid"] == "oid-1"


def test_auth_callback_requests_three_obo_tokens_with_the_right_scopes(client):
    fake_app = install_fake_msal_app()
    user_token = make_jwt({"oid": "oid-1", "preferred_username": "alice@example.com"})
    fake_app.acquire_by_flow_result = {"access_token": user_token}
    router_auth.container_login_flows.read_item.return_value = {"flow": {"state": "abc"}}

    client.get("/auth/callback?code=xyz&state=abc", cookies={"login_flow_id": "flow-1"}, follow_redirects=False)

    obo_calls = [c for c in fake_app.calls if c["method"] == "acquire_token_on_behalf_of"]
    assert [c["scopes"] for c in obo_calls] == [
        tuple(router_auth.FOUNDRY_SCOPES),
        tuple(router_auth.COGNITIVE_SERVICES_SCOPES),
        tuple(router_auth.MCP_SCOPE),
    ]
    assert all(c["user_assertion"] == user_token for c in obo_calls)


def test_auth_callback_login_flow_is_one_time_use(client):
    # pop_login_flow() reads the flow document AND deletes it.
    install_fake_msal_app().acquire_by_flow_result = {"access_token": make_jwt({"oid": "o", "preferred_username": "a@b.c"})}
    router_auth.container_login_flows.read_item.return_value = {"flow": {"state": "abc"}}
    client.get("/auth/callback?code=xyz&state=abc", cookies={"login_flow_id": "flow-1"}, follow_redirects=False)
    router_auth.container_login_flows.delete_item.assert_awaited_once_with(item="flow-1", partition_key="flow-1")


def test_auth_callback_no_matching_login_flow_cookie(client):
    resp = client.get("/auth/callback?code=xyz", follow_redirects=False)
    assert resp.status_code == 401
    assert "No matching login" in resp.json()["error"]


def test_auth_callback_flow_not_found_in_store(client):
    router_auth.container_login_flows.read_item.side_effect = Exception("not found")
    resp = client.get("/auth/callback?code=xyz", cookies={"login_flow_id": "missing-flow"}, follow_redirects=False)
    assert resp.status_code == 401


def test_auth_callback_msal_exchange_raises_value_error(client):
    fake_app = install_fake_msal_app()
    fake_app.acquire_by_flow_exception = ValueError("state mismatch")
    router_auth.container_login_flows.read_item.return_value = {"flow": {"state": "abc"}}

    resp = client.get("/auth/callback?code=xyz", cookies={"login_flow_id": "flow-1"}, follow_redirects=False)
    assert resp.status_code == 401
    assert "state mismatch" in resp.json()["error"]


def test_auth_callback_msal_exchange_returns_error_key(client):
    fake_app = install_fake_msal_app()
    fake_app.acquire_by_flow_result = {"error": "invalid_grant", "error_description": "bad code"}
    router_auth.container_login_flows.read_item.return_value = {"flow": {"state": "abc"}}

    resp = client.get("/auth/callback?code=xyz", cookies={"login_flow_id": "flow-1"}, follow_redirects=False)
    assert resp.status_code == 401
    assert resp.json()["error"] == "bad code"


def test_auth_callback_foundry_obo_error_returns_401(client):
    fake_app = install_fake_msal_app()
    user_token = make_jwt({"oid": "oid-1", "preferred_username": "a@b.com"})
    fake_app.acquire_by_flow_result = {"access_token": user_token}
    fake_app.obo_results_by_scope[tuple(router_auth.FOUNDRY_SCOPES)] = {
        "error": "invalid_scope", "error_description": "bad foundry scope",
    }
    router_auth.container_login_flows.read_item.return_value = {"flow": {"state": "abc"}}

    resp = client.get("/auth/callback?code=xyz", cookies={"login_flow_id": "flow-1"}, follow_redirects=False)
    assert resp.status_code == 401
    assert resp.json()["error"] == "bad foundry scope"


def test_auth_callback_speech_obo_error_returns_401(client):
    fake_app = install_fake_msal_app()
    user_token = make_jwt({"oid": "oid-1", "preferred_username": "a@b.com"})
    fake_app.acquire_by_flow_result = {"access_token": user_token}
    fake_app.obo_results_by_scope[tuple(router_auth.COGNITIVE_SERVICES_SCOPES)] = {
        "error": "invalid_scope", "error_description": "bad speech scope",
    }
    router_auth.container_login_flows.read_item.return_value = {"flow": {"state": "abc"}}

    resp = client.get("/auth/callback?code=xyz", cookies={"login_flow_id": "flow-1"}, follow_redirects=False)

    assert resp.status_code == 401
    assert resp.json()["error"] == "bad speech scope"
    router_auth.container_sessions.create_item.assert_not_called()  # no half-built session


def test_auth_callback_mcp_obo_error_returns_401(client):
    fake_app = install_fake_msal_app()
    user_token = make_jwt({"oid": "oid-1", "preferred_username": "a@b.com"})
    fake_app.acquire_by_flow_result = {"access_token": user_token}
    fake_app.obo_results_by_scope[tuple(router_auth.MCP_SCOPE)] = {
        "error": "invalid_scope", "error_description": "bad mcp scope",
    }
    router_auth.container_login_flows.read_item.return_value = {"flow": {"state": "abc"}}

    resp = client.get("/auth/callback?code=xyz", cookies={"login_flow_id": "flow-1"}, follow_redirects=False)

    assert resp.status_code == 401
    assert resp.json()["error"] == "bad mcp scope"
    router_auth.container_sessions.create_item.assert_not_called()
    router_auth.container_user.create_item.assert_not_called()


def test_auth_callback_cosmos_write_failure_returns_500(client):
    fake_app = install_fake_msal_app()
    fake_app.acquire_by_flow_result = {"access_token": make_jwt({"oid": "oid-1", "preferred_username": "a@b.com"})}
    router_auth.container_login_flows.read_item.return_value = {"flow": {"state": "abc"}}
    router_auth.container_sessions.create_item.side_effect = RuntimeError("cosmos down")

    resp = client.get("/auth/callback?code=xyz", cookies={"login_flow_id": "flow-1"}, follow_redirects=False)

    assert resp.status_code == 500
    assert resp.json()["detail"] == "Internal server error"

    flush_console_echo(client.app)
    captured = capsys.readouterr()

    lines = [
        json.loads(line)
        for line in captured.out.splitlines()
        if line.strip().startswith("{")
    ]

    error_logs = [
        line
        for line in lines
        if line.get("event") == "bff_error"
        and line.get("path") == "/auth/callback"
    ]

    assert len(error_logs) == 1
    assert error_logs[0]["status"] == 500
    assert "cosmos down" in error_logs[0]["error"]


def test_auth_callback_token_without_oid_claim_returns_500(client):
    fake_app = install_fake_msal_app()
    fake_app.acquire_by_flow_result = {"access_token": make_jwt({"preferred_username": "a@b.com"})}  # no "oid"
    router_auth.container_login_flows.read_item.return_value = {"flow": {"state": "abc"}}

    resp = client.get("/auth/callback?code=xyz", cookies={"login_flow_id": "flow-1"}, follow_redirects=False)

    assert resp.status_code == 500


def test_get_token_with_session_id_success(client, enable_dev_apis):
    router_auth.get_cached_session = router_auth.get_cached_session  # no-op reference for clarity
    doc = make_session_doc(session_id="sess-1")
    with patch.object(router_auth, "get_cached_session", AsyncMock(return_value=None)):
        router_auth.container_user.read_item.return_value = {"user_oid": doc["user_oid"]}
        router_auth.container_sessions.read_item.return_value = dict(doc)
        resp = client.get("/get_token_with_session_id", cookies={"session_id": "sess-1"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["message"] == "Success"
    assert body["sso_token"]["id"] == "sess-1"


def test_get_token_with_session_id_missing_cookie_401(client, enable_dev_apis):
    resp = client.get("/get_token_with_session_id")
    assert resp.status_code == 401


def test_get_token_with_session_id_invalid_session_401(client, enable_dev_apis):
    with patch.object(router_auth, "get_cached_session", AsyncMock(return_value=None)):
        router_auth.container_user.read_item.side_effect = Exception("no such user")
        resp = client.get("/get_token_with_session_id", cookies={"session_id": "bad-session"})
    assert resp.status_code == 401


def test_decoded_user_token_details_route(client, override_session, enable_dev_apis):
    resp = client.get("/decoded_user_token_details")
    assert resp.status_code == 200
    claims = resp.json()
    assert claims["name"] == "Alice Example"


def test_decoded_foundry_token_details_route(client, enable_dev_apis):
    session = SimpleNamespace(sso_token={
        "user_token": make_jwt({"oid": "x"}),
        "foundry_token": make_jwt({"scope": "foundry-scope"}),
        "speech_token": make_jwt({"scope": "speech-scope"}),
    })
    main.app.dependency_overrides[router_auth.get_current_session] = lambda: session
    try:
        resp = client.get("/decoded_foundry_token_details")
        assert resp.status_code == 200
        assert resp.json()["scope"] == "foundry-scope"

        resp2 = client.get("/decoded_speech_token_details")
        assert resp2.status_code == 200
        assert resp2.json()["scope"] == "speech-scope"
    finally:
        main.app.dependency_overrides.pop(router_auth.get_current_session, None)


def test_decoded_mcp_token_details_route(client, enable_dev_apis):
    session = SimpleNamespace(sso_token=make_session_doc(mcp_token=make_jwt({"scope": "mcp-scope", "oid": "x"})))
    main.app.dependency_overrides[router_auth.get_current_session] = lambda: session
    try:
        resp = client.get("/decoded_mcp_token_details")
    finally:
        main.app.dependency_overrides.pop(router_auth.get_current_session, None)
    assert resp.status_code == 200
    assert resp.json()["scope"] == "mcp-scope"


def test_decoded_token_route_with_undecodable_token_returns_500(client, enable_dev_apis):
    session = SimpleNamespace(sso_token=make_session_doc(mcp_token="not-a-jwt"))
    main.app.dependency_overrides[router_auth.get_current_session] = lambda: session
    try:
        resp = client.get("/decoded_mcp_token_details")
    finally:
        main.app.dependency_overrides.pop(router_auth.get_current_session, None)
    assert resp.status_code == 500


@pytest.mark.parametrize(
    "path",
    [
        "/get_token_with_session_id",
        "/decoded_user_token_details",
        "/decoded_foundry_token_details",
        "/decoded_speech_token_details",
        "/decoded_mcp_token_details",
    ],
)
def test_dev_only_routes_return_404_when_apis_disabled(client, monkeypatch, path):
    monkeypatch.setattr(router_auth, "ENABLE_APIS", False)
    resp = client.get(path, cookies={"session_id": "sess-1"})
    assert resp.status_code == 404


def test_auth_me_success(client):
    # A cache hit is still verified against the sessions_user mapping (F6), so the mapping
    # read must return the same user_oid as the cached session document.
    router_auth.container_user.read_item.return_value = {"user_oid": "oid-1"}
    with patch.object(router_auth, "get_cached_session", AsyncMock(return_value=make_session_doc())):
        resp = client.post("/auth/me", cookies={"session_id": "sess-1"})
    assert resp.status_code == 200
    assert resp.json()["message"] == "Success"


def test_auth_me_cached_session_rejected_after_logout_elsewhere(client):
    # Cached copy exists locally, but the mapping was deleted by a logout on another replica.
    router_auth.container_user.read_item.side_effect = CosmosResourceNotFoundError()
    with patch.object(router_auth, "get_cached_session", AsyncMock(return_value=make_session_doc())), \
            patch.object(router_auth, "invalidate_cached_session", AsyncMock()) as invalidate_mock:
        resp = client.post("/auth/me", cookies={"session_id": "sess-1"})
    assert resp.status_code == 401
    invalidate_mock.assert_awaited_once_with("sess-1")


def test_auth_me_missing_cookie_401(client):
    resp = client.post("/auth/me")
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Session invalid or expired."


def test_auth_me_invalid_session_401(client):
    with patch.object(router_auth, "get_cached_session", AsyncMock(return_value=None)):
        router_auth.container_user.read_item.side_effect = Exception("no user")
        resp = client.post("/auth/me", cookies={"session_id": "bad"})
    assert resp.status_code == 401
    assert resp.json()["detail"] == "token not exist"


def test_get_user_details_route(client, override_session):
    resp = client.get("/get_user_details")
    assert resp.status_code == 200
    body = resp.json()
    assert body["data"]["name"] == "Alice Example"
    assert body["data"]["preferred_username"] == "alice@example.com"


def test_get_user_details_empty_claims_surface_as_500(client):
    # QUIRK (documents current behaviour): the route raises HTTPException(404) for an
    # empty claim set, but that exception is raised INSIDE its own `try` and is caught
    # by the broad `except Exception`, so the client sees 500 instead of 404.
    session = SimpleNamespace(sso_token=make_session_doc(user_token=make_jwt({})))
    main.app.dependency_overrides[router_auth.get_current_session] = lambda: session
    try:
        resp = client.get("/get_user_details")
    finally:
        main.app.dependency_overrides.pop(router_auth.get_current_session, None)
    assert resp.status_code == 500


def test_logout_route_revokes_session_and_clears_cookie(client):
    # F6: /logout now calls revoke_session() (sessions_user mapping + session document +
    # local cache) BEFORE reporting success.
    with patch.object(router_auth, "revoke_session", AsyncMock()) as revoke_mock:
        resp = client.post("/logout", cookies={"session_id": "sess-1"})
    assert resp.status_code == 200
    assert resp.json()["message"] == "Success"
    revoke_mock.assert_awaited_once_with("sess-1")
    # delete_cookie() -> Set-Cookie header clearing session_id
    assert "session_id=" in resp.headers.get("set-cookie", "")


def test_logout_route_deletes_mapping_and_session_document_in_cosmos(client):
    router_auth.container_user.read_item.return_value = {"user_oid": "oid-1"}
    with patch.object(router_auth, "get_cached_session", AsyncMock(return_value=None)), \
            patch.object(router_auth, "invalidate_cached_session", AsyncMock()) as invalidate_mock:
        resp = client.post("/logout", cookies={"session_id": "sess-1"})
    assert resp.status_code == 200
    router_auth.container_user.delete_item.assert_awaited_once_with(item="sess-1", partition_key="sess-1")
    router_auth.container_sessions.delete_item.assert_awaited_once_with(item="sess-1", partition_key="oid-1")
    invalidate_mock.assert_awaited_once_with("sess-1")


def test_logout_route_revocation_failure_returns_500_and_keeps_cookie(client):
    # If the session cannot be revoked the user must NOT be told they are logged out.
    with patch.object(router_auth, "revoke_session", AsyncMock(side_effect=RuntimeError("cosmos down"))):
        resp = client.post("/logout", cookies={"session_id": "sess-1"})
    assert resp.status_code == 500
    assert resp.json()["detail"] == "Logout could not be completed. Please try again."
    assert "session_id=" not in resp.headers.get("set-cookie", "")


def test_logout_route_without_session_id_still_succeeds(client):
    with patch.object(router_auth, "revoke_session", AsyncMock()) as revoke_mock:
        resp = client.post("/logout")
    assert resp.status_code == 200
    assert resp.json()["message"] == "Success"
    revoke_mock.assert_not_awaited()


# =============================================================================
# 15. TESTS: router/text_chat.py
# =============================================================================
def test_get_conversation_id_success(client, override_session):
    resp = client.get("/api/get_conversation_id")
    assert resp.status_code == 200
    body = resp.json()
    assert body["message"] == "Success"
    assert len(body["conversation_id"]) > 10


def test_get_conversation_id_no_session_401():
    # Bypass override_session -- explicitly force get_current_session to
    # return a falsy value via dependency override, matching the route's
    # own `if not session:` guard.
    main.app.dependency_overrides[router_auth.get_current_session] = lambda: None
    try:
        with TestClient(main.app, base_url="https://app.example.com") as c:
            resp = c.get("/api/get_conversation_id")
        assert resp.status_code == 401
    finally:
        main.app.dependency_overrides.pop(router_auth.get_current_session, None)


def test_proxy_chat_success(client, override_session):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"Bearer {override_session.sso_token['user_token']}"
        assert request.headers["x-foundry-token"] == override_session.sso_token["foundry_token"]
        assert request.headers["x-mcp-token"] == override_session.sso_token["mcp_token"]
        return httpx.Response(200, json={"agent_response": "hello", "response_id": "resp-1"})

    fake_backend = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    main.app.dependency_overrides[utils_utils.get_http_client] = lambda: fake_backend
    try:
        resp = client.post("/api/chat", json={"user_message": "hi", "previous_response_id": "", "conversation_id": "c1"})
    finally:
        main.app.dependency_overrides.pop(utils_utils.get_http_client, None)
    assert resp.status_code == 200
    assert resp.json()["agent_response"] == "hello"


def test_proxy_chat_no_session_401():
    main.app.dependency_overrides[router_auth.get_current_session] = lambda: None
    try:
        with TestClient(main.app, base_url="https://app.example.com") as c:
            resp = c.post("/api/chat", json={"user_message": "hi", "previous_response_id": "", "conversation_id": "c1"})
        assert resp.status_code == 401
    finally:
        main.app.dependency_overrides.pop(router_auth.get_current_session, None)


def test_proxy_chat_network_error_returns_502(client, override_session):
    def handler(request: httpx.Request):
        raise httpx.ConnectError("connection refused")

    fake_backend = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    main.app.dependency_overrides[utils_utils.get_http_client] = lambda: fake_backend
    try:
        resp = client.post("/api/chat", json={"user_message": "hi", "previous_response_id": "", "conversation_id": "c1"})
    finally:
        main.app.dependency_overrides.pop(utils_utils.get_http_client, None)
    assert resp.status_code == 502
    assert "could not reach backend" in resp.json()["detail"]


def test_proxy_chat_backend_error_status_propagated(client, override_session):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate_limited", "detail": "slow down"})

    fake_backend = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    main.app.dependency_overrides[utils_utils.get_http_client] = lambda: fake_backend
    try:
        resp = client.post("/api/chat", json={"user_message": "hi", "previous_response_id": "", "conversation_id": "c1"})
    finally:
        main.app.dependency_overrides.pop(utils_utils.get_http_client, None)
    assert resp.status_code == 429
    assert resp.json()["detail"] == "rate_limited"


def test_proxy_chat_backend_error_non_json_body(client, override_session):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, content=b"plain text failure")

    fake_backend = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    main.app.dependency_overrides[utils_utils.get_http_client] = lambda: fake_backend
    try:
        resp = client.post("/api/chat", json={"user_message": "hi", "previous_response_id": "", "conversation_id": "c1"})
    finally:
        main.app.dependency_overrides.pop(utils_utils.get_http_client, None)
    assert resp.status_code == 500
    assert "plain text failure" in resp.json()["detail"]


def test_proxy_chat_forwards_body_to_backend_chat_endpoint(client, override_session):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["json"] = json.loads(request.content)
        return httpx.Response(200, json={"agent_response": "ok"})

    with fake_backend(handler):
        response = client.post("/api/chat", json={
            "user_message": "hello",
            "user_selected_language": "es",
            "previous_response_id": "resp-9",
            "conversation_id": "conv-9",
            "interaction_id": "int-1",
            "cache_hit": "hit",
        })

    assert response.status_code == 200
    assert seen["url"] == f"{router_text_chat.BACKEND_URL_TEXT}/chat"
    assert seen["json"] == {
        "user_message": "hello", "user_selected_language": "es", "previous_response_id": "resp-9",
        "conversation_id": "conv-9", "interaction_id": "int-1", "cache_hit": "hit",
    }


def test_button_streams_backend_frames_as_sse(client, override_session):
    payload = {
        "cache_hit": "hit",
        "conversation_id": "conv-9",
        "interaction_id": "IMS0002089",
        "previous_response_id": "11",
        "check_consent": False,
        "user_message": "Yes. I am satisfied with the response.",
        "user_selected_language": "en",
    }
    chunks = [
        b'{"type":"meta","cache_hit":"","interaction_id":"IMS0002089","response_id":"11"}',
        b' data: {"type":"delta","text":"Glad to hear it.","response_language":"en"}',
        b' data: {"type":"done","text":"Glad to hear it.","response_id":"11","ticket_number":"RITM0159457","response_language":"en"}',
    ]

    class ChunkedBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            for chunk in chunks:
                yield chunk

        async def aclose(self):
            return None

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            stream=ChunkedBody(),
            headers={"content-type": "text/event-stream"},
        )

    with fake_backend(handler):
        response = client.post("/api/button", json=payload)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert response.content == b"".join(chunks)


def test_proxy_chat_timeout_returns_502(client, override_session):
    # httpx timeouts are RequestError subclasses -> /chat reports 502 (the ticket route, by
    # contrast, maps a timeout to 504).
    def handler(request: httpx.Request):
        raise httpx.ReadTimeout("backend too slow")

    with fake_backend(handler):
        resp = client.post("/api/chat", json={"user_message": "hi", "previous_response_id": "", "conversation_id": "c1"})
    assert resp.status_code == 502
    assert resp.json()["detail"] == "The chat service took too long to respond. Please try again."
    # the ticket route's timeout is mapped to 504, so this one should be too
    resp2 = client.post("/api/chatV1", json={"user_message": "hi", "previous_response_id": "", "conversation_id": "c1"})
    assert resp2.status_code == 504


def test_proxy_chat_backend_error_prefers_error_key_over_detail_key(client, override_session):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "from-error-key", "detail": "from-detail-key"})

    with fake_backend(handler):
        resp = _post_ticket(client)
    assert resp.json()["detail"] == "from-error-key"


def test_proxy_chat_backend_error_falls_back_to_detail_key(client, override_session):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"detail": "only-detail-key"})

    with fake_backend(handler):
        resp = _post_ticket(client)
    assert resp.json()["detail"] == "only-detail-key"


def test_proxy_chat_backend_error_json_list_body_falls_back_to_raw_text(client, override_session):
    # `parsed.get(...)` raises on a JSON array -> the raw body text becomes the detail.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json=["not", "a", "dict"])

    with fake_backend(handler):
        resp = _post_ticket(client)
    assert resp.status_code == 500
    assert "not" in resp.json()["detail"]


@pytest.mark.parametrize("bad_body", [
    {"user_message": "", "previous_response_id": "", "conversation_id": "c1"},                     # empty message
    {"user_message": "x" * 4001, "previous_response_id": "", "conversation_id": "c1"},            # too long
    {"user_message": "hi", "previous_response_id": "bad id!", "conversation_id": "c1"},           # unsafe id chars
    {"user_message": "hi", "previous_response_id": "", "conversation_id": ""},                    # empty conversation id
    {"user_message": "hi", "previous_response_id": ""},                                             # conversation_id missing
])
@pytest.mark.parametrize("path", ["/api/chat", "/api/chatV1"])
def test_chat_routes_reject_invalid_payload_with_422(client, override_session, path, bad_body):
    called = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        called["n"] += 1
        return httpx.Response(200, json={})

    with fake_backend(handler):
        resp = client.post(path, json=bad_body)
    assert resp.status_code == 422
    assert called["n"] == 0


def test_proxy_chat_v1_streams_backend_response(client, override_session):
    # NOTE: a MockTransport response built with `content=b"..."` (raw bytes)
    # is marked as ALREADY CONSUMED by httpx -- fine for a plain
    # client.post(...), but `http_client.stream(...)` (used internally by
    # /api/chatV1's proxy code) then raises `httpx.StreamConsumed` trying to
    # iterate it a second time. Passing an ASYNC GENERATOR as `content`
    # instead makes httpx wrap it in a real lazy async byte-stream, which
    # `.stream()` can iterate exactly once, same as a real backend response.
    async def body_chunks():
        yield b'data: {"type": "delta", "content": "Hel"}\n\n'
        yield b'data: {"type": "delta", "content": "lo"}\n\n'

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body_chunks(), headers={"content-type": "text/event-stream"})

    fake_backend = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    main.app.dependency_overrides[utils_utils.get_http_client] = lambda: fake_backend
    try:
        with client.stream(
            "POST", "/api/chatV1",
            json={"user_message": "hi", "previous_response_id": "", "conversation_id": "c1"},
        ) as resp:
            assert resp.status_code == 200
            body = b"".join(resp.iter_raw())
    finally:
        main.app.dependency_overrides.pop(utils_utils.get_http_client, None)
    assert b"Hel" in body
    assert b"lo" in body


def test_proxy_chat_v1_backend_error_yields_error_sse_frame(client, override_session):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, content=b"backend exploded")

    fake_backend = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    main.app.dependency_overrides[utils_utils.get_http_client] = lambda: fake_backend
    try:
        with client.stream(
            "POST", "/api/chatV1",
            json={"user_message": "hi", "previous_response_id": "", "conversation_id": "c1"},
        ) as resp:
            body = b"".join(resp.iter_raw())
    finally:
        main.app.dependency_overrides.pop(utils_utils.get_http_client, None)
    assert b'"type": "error"' in body
    assert b"500" in body


def test_proxy_chat_v1_network_error_yields_error_sse_frame(client, override_session):
    def handler(request: httpx.Request):
        raise httpx.ConnectError("refused")

    fake_backend = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    main.app.dependency_overrides[utils_utils.get_http_client] = lambda: fake_backend
    try:
        with client.stream(
            "POST", "/api/chatV1",
            json={"user_message": "hi", "previous_response_id": "", "conversation_id": "c1"},
        ) as resp:
            body = b"".join(resp.iter_raw())
    finally:
        main.app.dependency_overrides.pop(utils_utils.get_http_client, None)
    assert b"bff_proxy_error" in body


def test_proxy_chat_v1_sends_sse_headers_and_forwards_all_three_tokens(client, override_session):
    seen = {}

    async def body_chunks():
        yield b'data: {"type": "delta", "content": "x"}\n\n'

    def handler(request: httpx.Request) -> httpx.Response:
        seen["headers"] = dict(request.headers)
        return httpx.Response(200, content=body_chunks(), headers={"content-type": "text/event-stream"})

    with fake_backend(handler):
        with client.stream(
            "POST", "/api/chatV1",
            json={"user_message": "hi", "previous_response_id": "", "conversation_id": "c1"},
        ) as resp:
            b"".join(resp.iter_raw())
            assert resp.status_code == 200
            assert resp.headers["content-type"].startswith("text/event-stream")
            # The route sets "Cache-Control: no-cache", but main.py's access-log middleware then
            # OVERWRITES it for every /api path with the stricter "no-store, no-cache, ...".
            assert "no-store" in resp.headers["cache-control"]
            assert resp.headers["x-accel-buffering"] == "no"
    assert seen["headers"]["authorization"] == f"Bearer {override_session.sso_token['user_token']}"
    assert seen["headers"]["x-foundry-token"] == override_session.sso_token["foundry_token"]
    assert seen["headers"]["x-mcp-token"] == override_session.sso_token["mcp_token"]


def test_proxy_chat_v1_unexpected_error_yields_bff_server_error_frame(client, override_session):
    def handler(request: httpx.Request):
        raise RuntimeError("kaboom inside transport")

    with fake_backend(handler):
        with client.stream(
            "POST", "/api/chatV1",
            json={"user_message": "hi", "previous_response_id": "", "conversation_id": "c1"},
        ) as resp:
            body = b"".join(resp.iter_raw())
    assert b"bff_server_error" in body
    assert b"kaboom inside transport" in body


def test_voice_relay_missing_tokens_closes_with_1008(client, voice_session_active, mock_ws_logger):
    bad_session = SimpleNamespace(sso_token={})  # missing user_token/foundry_token/speech_token/mcp_token
    with override_current_session(bad_session):
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/voice/chat", headers=VOICE_WS_HEADERS) as ws:
                ws.receive_text()
    assert exc_info.value.code == 1008
    assert any(c.args[0]["event"] == "bff_voice_auth_error" for c in mock_ws_logger.log.call_args_list)


def test_voice_relay_missing_mcp_token_alone_closes_with_1008(client, voice_session_active, fake_session):
    # mcp_token is now REQUIRED in the session (it is part of the upstream auth frame).
    del fake_session.sso_token["mcp_token"]
    with override_current_session(fake_session):
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/voice/chat", headers=VOICE_WS_HEADERS) as ws:
                ws.receive_text()
    assert exc_info.value.code == 1008


@pytest.mark.parametrize("headers", [
    {},                                                    # no Origin header at all
    {"origin": "https://evil.example.com"},                # not in ALLOWED_ORIGINS
    {"origin": "http://app.example.com"},                  # right host, wrong scheme
])
def test_voice_relay_rejects_missing_or_unapproved_origin_before_accept(
    client, monkeypatch, fake_session, voice_session_active, mock_ws_logger, headers,
):
    upstream = FakeUpstreamWebSocket()
    install_fake_upstream(monkeypatch, upstream)
    with override_current_session(fake_session):
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/voice/chat", headers=headers) as ws:
                ws.receive_text()
    assert exc_info.value.code == 1008
    assert upstream.sent == []  # never reached the voice backend
    events = [c.args[0] for c in mock_ws_logger.log.call_args_list]
    assert events[-1]["event"] == "bff_voice_origin_rejected"


def test_voice_relay_trailing_slash_on_origin_is_tolerated(client, monkeypatch, fake_session, voice_session_active):
    upstream = FakeUpstreamWebSocket()
    install_fake_upstream(monkeypatch, upstream)
    with override_current_session(fake_session):
        with client.websocket_connect("/voice/chat", headers={"origin": "https://app.example.com/"}) as ws:
            ws.send_text(json.dumps({"type": "init", "session_id": "sess-slash"}))
            assert wait_until(lambda: len(upstream.sent) >= 1)
            ws.close()


def test_voice_relay_without_application_session_id_closes_with_1008(client, fake_session, voice_session_active):
    # F6: the relay must be able to tie the call to an APPLICATION session (document id or the
    # session_id cookie) so it can re-validate it; neither is present here.
    del fake_session.sso_token["id"]
    with override_current_session(fake_session):
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/voice/chat", headers=VOICE_WS_HEADERS) as ws:
                ws.receive_text()
    assert exc_info.value.code == 1008


def test_voice_relay_falls_back_to_session_id_cookie_for_application_session(
    client, monkeypatch, fake_session, voice_session_active,
):
    upstream = FakeUpstreamWebSocket()
    install_fake_upstream(monkeypatch, upstream)
    del fake_session.sso_token["id"]
    client.cookies.set("session_id", "sess-from-cookie")
    try:
        with override_current_session(fake_session):
            with client.websocket_connect("/voice/chat", headers=VOICE_WS_HEADERS) as ws:
                ws.send_text(json.dumps({"type": "init", "session_id": "voice-sess-1"}))
                assert wait_until(lambda: voice_session_active.await_count >= 1)
                ws.close()
    finally:
        client.cookies.clear()
    voice_session_active.assert_any_await("sess-from-cookie", fake_session.sso_token["user_oid"])


def test_voice_relay_init_handshake_timeout_closes_socket(client, monkeypatch, fake_session, voice_session_active):
    monkeypatch.setattr(router_voice_chat, "INIT_HANDSHAKE_TIMEOUT_S", 0.2)
    with override_current_session(fake_session):
        with client.websocket_connect("/voice/chat", headers=VOICE_WS_HEADERS) as ws:
            # never send the required {"type": "init", ...} frame -- the
            # server sends one clean JSON error frame and then closes.
            error_frame = ws.receive_json()
            assert error_frame["type"] == "error"
            assert "init" in error_frame["message"]
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_text()
            assert exc_info.value.code == 1008


def test_voice_relay_full_bidirectional_pump(client, monkeypatch, fake_session, voice_session_active):
    upstream = FakeUpstreamWebSocket()
    install_fake_upstream(monkeypatch, upstream)

    with override_current_session(fake_session):
        with client.websocket_connect("/voice/chat", headers=VOICE_WS_HEADERS) as ws:

            # Browser -> BFF init
            ws.send_text(
                json.dumps({
                    "type": "init",
                    "session_id": "sess-relay-1",
                    "previous_response_id": "1234",
                    "interaction_id": "interaction-relay-1",
                    "cache_hit": "hit",
                    "user_selected_language": "es",
                })
            )

            # Wait for the BFF to establish the upstream connection and send the auth frame.
            assert wait_until(lambda: len(upstream.sent) >= 1)

            # --------------------------------------------------
            # Verify BFF -> upstream auth frame (tokens travel in this FIRST FRAME now, not in
            # HTTP headers -- and it now carries the MCP token as well)
            # --------------------------------------------------
            auth_message = json.loads(upstream.sent[0])

            assert auth_message == {
                "type": "auth",
                "backend_token": fake_session.sso_token["user_token"],
                "foundry_token": fake_session.sso_token["foundry_token"],
                "speech_token": fake_session.sso_token["speech_token"],
                "mcp_token": fake_session.sso_token["mcp_token"],
                "session_id": "sess-relay-1",
                "previous_response_id": "1234",
                "interaction_id": "interaction-relay-1",
                "cache_hit": "hit",
                "user_selected_language": "es",
            }

            # --------------------------------------------------
            # Client -> upstream binary relay
            # --------------------------------------------------
            ws.send_bytes(b"\x01\x02audio-chunk")
            assert wait_until(lambda: len(upstream.sent) >= 2)
            assert upstream.sent[1] == b"\x01\x02audio-chunk"

            # --------------------------------------------------
            # Client -> upstream text relay
            # --------------------------------------------------
            ws.send_text(json.dumps({"type": "ping"}))
            assert wait_until(lambda: len(upstream.sent) >= 3)
            assert json.loads(upstream.sent[2]) == {"type": "ping"}

            # --------------------------------------------------
            # Upstream -> client relay (text)
            # --------------------------------------------------
            client.portal.call(
                upstream.queue_message,
                json.dumps({
                    "type": "agent_text",
                    "text": "hi",
                }),
            )

            received = ws.receive_text()

            assert json.loads(received) == {
                "type": "agent_text",
                "text": "hi",
            }

            # --------------------------------------------------
            # Upstream -> client relay (binary)
            # --------------------------------------------------
            client.portal.call(upstream.queue_message, b"\x09agent-audio")
            assert ws.receive_bytes() == b"\x09agent-audio"

            # --------------------------------------------------
            # Client disconnects cleanly
            # --------------------------------------------------
            ws.close()


def test_voice_relay_sends_correct_upstream_auth_frame(
    client,
    monkeypatch,
    fake_session,
    voice_session_active,
):
    upstream = FakeUpstreamWebSocket()
    install_fake_upstream(monkeypatch, upstream)

    with override_current_session(fake_session):
        with client.websocket_connect("/voice/chat", headers=VOICE_WS_HEADERS) as ws:

            ws.send_text(
                json.dumps({
                    "type": "init",
                    "session_id": "sess-hdr-1",
                })
            )

            assert wait_until(lambda: len(upstream.sent) >= 1)

            auth_message = json.loads(upstream.sent[0])

            assert auth_message["type"] == "auth"

            assert auth_message["backend_token"] == (
                fake_session.sso_token["user_token"]
            )

            assert auth_message["foundry_token"] == (
                fake_session.sso_token["foundry_token"]
            )

            assert auth_message["speech_token"] == (
                fake_session.sso_token["speech_token"]
            )

            assert auth_message["mcp_token"] == (
                fake_session.sso_token["mcp_token"]
            )

            assert auth_message["session_id"] == "sess-hdr-1"

            # init frame without the optional fields -> the documented defaults
            assert auth_message["previous_response_id"] is None
            assert auth_message["interaction_id"] is None
            assert auth_message["cache_hit"] == "miss"
            assert auth_message["user_selected_language"] == "en"

            ws.close()


def test_voice_relay_connects_to_the_configured_voice_backend_url(
    client, monkeypatch, fake_session, voice_session_active,
):
    upstream = FakeUpstreamWebSocket()
    captured = {}

    def _fake_connect(url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return upstream

    monkeypatch.setattr(router_voice_chat.websockets, "connect", _fake_connect)
    with override_current_session(fake_session):
        with client.websocket_connect("/voice/chat", headers=VOICE_WS_HEADERS) as ws:
            ws.send_text(json.dumps({"type": "init", "session_id": "sess-url-1"}))
            assert wait_until(lambda: len(upstream.sent) >= 1)
            ws.close()
    assert captured["url"] == "ws://voice-backend.internal:3001/chat"
    # tokens are NOT sent as HTTP upgrade headers any more -- the header dict is empty
    kwargs = captured["kwargs"]
    sent_headers = kwargs["additional_headers"] if "additional_headers" in kwargs else kwargs["extra_headers"]
    assert sent_headers == {}


def test_voice_relay_upstream_connect_failure_sends_error_and_closes(client, monkeypatch, fake_session, voice_session_active):
    upstream = FakeUpstreamWebSocket(connect_exception=ConnectionRefusedError("no route to host"))
    install_fake_upstream(monkeypatch, upstream)
    with override_current_session(fake_session):
        with client.websocket_connect("/voice/chat", headers=VOICE_WS_HEADERS) as ws:
            ws.send_text(json.dumps({"type": "init", "session_id": "sess-fail-1"}))
            error_frame = ws.receive_json()
            assert error_frame["type"] == "error"
            assert error_frame["message"] == "could not reach voice backend"
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_text()
            assert exc_info.value.code == 1008


def test_voice_relay_upstream_closes_first_ends_relay_gracefully(client, monkeypatch, fake_session, voice_session_active):
    upstream = FakeUpstreamWebSocket()
    install_fake_upstream(monkeypatch, upstream)
    with override_current_session(fake_session):
        with client.websocket_connect("/voice/chat", headers=VOICE_WS_HEADERS) as ws:
            ws.send_text(json.dumps({"type": "init", "session_id": "sess-close-1"}))
            client.portal.call(upstream.queue_message, "bye")
            assert ws.receive_text() == "bye"
            client.portal.call(upstream.close_incoming)  # upstream ends its side of the conversation
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_text()
            assert exc_info.value.code == 1000  # a normal end (NOT the 1008 used for session end)


def test_voice_relay_logs_session_lifecycle_events(client, monkeypatch, fake_session, voice_session_active, mock_ws_logger):
    upstream = FakeUpstreamWebSocket()
    install_fake_upstream(monkeypatch, upstream)
    with override_current_session(fake_session):
        with client.websocket_connect("/voice/chat", headers=VOICE_WS_HEADERS) as ws:
            ws.send_text(json.dumps({"type": "init", "session_id": "sess-log-1"}))
            assert wait_until(lambda: len(upstream.sent) >= 1)
            ws.close()
        assert wait_until(lambda: any(
            c.args[0]["event"] == "bff_voice_session_ended" for c in mock_ws_logger.log.call_args_list
        ))
    events = [c.args[0] for c in mock_ws_logger.log.call_args_list]
    started = [e for e in events if e["event"] == "bff_voice_session_started"]
    ended = [e for e in events if e["event"] == "bff_voice_session_ended"]
    assert started and started[0]["session_id"] == "sess-log-1"
    assert ended and ended[0]["end_reason"] == "client_disconnected"
    # tokens must never be logged
    flattened = json.dumps(events, default=str)
    for secret in (fake_session.sso_token["user_token"], "foundry-tok", "speech-tok", "mcp-tok"):
        assert secret not in flattened


# ---- F6: an open call is dropped once the application session is revoked ----------------
def test_voice_relay_revoked_session_sends_notice_and_closes_with_1008(
    client, monkeypatch, fake_session, mock_ws_logger,
):
    upstream = FakeUpstreamWebSocket()
    install_fake_upstream(monkeypatch, upstream)
    monkeypatch.setattr(router_voice_chat, "check_session_status", AsyncMock(return_value="revoked"))
    with override_current_session(fake_session):
        with client.websocket_connect("/voice/chat", headers=VOICE_WS_HEADERS) as ws:
            ws.send_text(json.dumps({"type": "init", "session_id": "sess-revoked-1"}))
            notice = ws.receive_json()
            assert notice["type"] == "notice"
            assert notice["code"] == "session_revoked"
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_text()
            assert exc_info.value.code == 1008
    events = [c.args[0] for c in mock_ws_logger.log.call_args_list]
    revoked = [e for e in events if e["event"] == "bff_voice_session_revoked"]
    assert revoked and revoked[0]["reason"] == "session_revoked"
    ended = [e for e in events if e["event"] == "bff_voice_session_ended"]
    assert ended and ended[0]["end_reason"] == "session_revoked"


def test_voice_relay_repeated_session_check_errors_close_with_session_check_failed(
    client, monkeypatch, fake_session,
):
    upstream = FakeUpstreamWebSocket()
    install_fake_upstream(monkeypatch, upstream)
    monkeypatch.setattr(router_voice_chat, "check_session_status", AsyncMock(return_value="unknown"))
    monkeypatch.setattr(router_voice_chat, "SESSION_REVALIDATE_INTERVAL_S", 0.01)
    monkeypatch.setattr(router_voice_chat, "SESSION_REVALIDATE_MAX_ERRORS", 2)
    with override_current_session(fake_session):
        with client.websocket_connect("/voice/chat", headers=VOICE_WS_HEADERS) as ws:
            ws.send_text(json.dumps({"type": "init", "session_id": "sess-checkfail-1"}))
            notice = ws.receive_json()
            assert notice["type"] == "notice"
            assert notice["code"] == "session_check_failed"
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_text()
            assert exc_info.value.code == 1008


def test_voice_relay_revalidates_the_application_session_not_the_voice_session_id(
    client, monkeypatch, fake_session, voice_session_active,
):
    upstream = FakeUpstreamWebSocket()
    install_fake_upstream(monkeypatch, upstream)
    with override_current_session(fake_session):
        with client.websocket_connect("/voice/chat", headers=VOICE_WS_HEADERS) as ws:
            ws.send_text(json.dumps({"type": "init", "session_id": "browser-voice-session"}))
            assert wait_until(lambda: voice_session_active.await_count >= 1)
            ws.close()
    # first positional arg = the APPLICATION session document id ("sess-1"), not the init frame's id
    voice_session_active.assert_any_await("sess-1", "oid-1")


def test_watch_scale_in_sends_notice_when_event_set(monkeypatch):
    async def scenario():
        scale_in_event = asyncio.Event()
        fake_ws = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(scale_in_event=scale_in_event)))
        sent = []

        async def fake_send_json_safe(ws, payload):
            sent.append(payload)

        monkeypatch.setattr(router_voice_chat, "_send_json_safe", fake_send_json_safe)
        logger = MagicMock()

        task = asyncio.create_task(
            router_voice_chat._watch_scale_in(fake_ws, "req-1", "sess-1", {"user_oid": "oid-1"}, logger)
        )
        await asyncio.sleep(0.01)
        scale_in_event.set()
        await asyncio.wait_for(task, timeout=2.0)
        return sent, logger

    sent, logger = run_async(scenario())
    assert len(sent) == 1
    assert sent[0]["type"] == "notice"
    assert sent[0]["code"] == "scale_in"
    logger.log.assert_called_once()


def test_watch_scale_in_returns_immediately_when_no_event_on_app_state():
    async def scenario():
        fake_ws = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))  # no scale_in_event attr
        logger = MagicMock()
        await router_voice_chat._watch_scale_in(fake_ws, "req-1", "sess-1", {}, logger)
        return logger

    logger = run_async(scenario())
    logger.log.assert_not_called()


# ---- F6: _watch_auth_session (unit tests; no websocket needed) --------------------------
def _run_auth_watcher(monkeypatch, statuses, *, max_errors: int = 3):
    """Runs `_watch_auth_session` against a scripted sequence of check_session_status results
    (an Exception instance in the list is RAISED). Returns (watcher_result, check_mock)."""
    check = AsyncMock(side_effect=statuses)
    monkeypatch.setattr(router_voice_chat, "check_session_status", check)
    monkeypatch.setattr(router_voice_chat, "SESSION_REVALIDATE_INTERVAL_S", 0)
    monkeypatch.setattr(router_voice_chat, "SESSION_REVALIDATE_MAX_ERRORS", max_errors)
    result = run_async(asyncio.wait_for(router_voice_chat._watch_auth_session("sess-1", "oid-1"), timeout=2.0))
    return result, check


def test_watch_auth_session_returns_session_revoked_when_status_revoked(monkeypatch):
    result, check = _run_auth_watcher(monkeypatch, ["active", "active", "revoked"])
    assert result == "session_revoked"
    assert check.await_count == 3
    check.assert_awaited_with("sess-1", "oid-1")


def test_watch_auth_session_fails_closed_after_consecutive_unknowns(monkeypatch):
    result, check = _run_auth_watcher(monkeypatch, ["unknown", "unknown", "unknown"], max_errors=3)
    assert result == "session_check_failed"
    assert check.await_count == 3


def test_watch_auth_session_active_resets_the_error_counter(monkeypatch):
    # 2 errors, then a good check (counter resets), then 2 more errors (still < 3), then revoked.
    result, check = _run_auth_watcher(
        monkeypatch, ["unknown", "unknown", "active", "unknown", "unknown", "revoked"], max_errors=3,
    )
    assert result == "session_revoked"
    assert check.await_count == 6


def test_watch_auth_session_treats_an_exception_as_unknown(monkeypatch):
    result, check = _run_auth_watcher(
        monkeypatch, [RuntimeError("boom"), RuntimeError("boom"), RuntimeError("boom")], max_errors=3,
    )
    assert result == "session_check_failed"


def test_watch_auth_session_never_returns_while_session_stays_active(monkeypatch):
    monkeypatch.setattr(router_voice_chat, "check_session_status", AsyncMock(return_value="active"))
    monkeypatch.setattr(router_voice_chat, "SESSION_REVALIDATE_INTERVAL_S", 0.01)

    async def scenario():
        task = asyncio.create_task(router_voice_chat._watch_auth_session("sess-1", "oid-1"))
        await asyncio.sleep(0.1)
        still_running = not task.done()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        return still_running

    assert run_async(scenario()) is True


def test_send_json_safe_swallows_send_errors():
    async def scenario():
        ws = SimpleNamespace(send_json=AsyncMock(side_effect=RuntimeError("socket already closed")))
        await router_voice_chat._send_json_safe(ws, {"type": "notice"})  # must not raise
        ws.send_json.assert_awaited_once_with({"type": "notice"})
    run_async(scenario())


# =============================================================================
# 17. TESTS: main.py -- app-level (health, middleware, exception handlers,
#     SPA fallback, lifespan wiring, GracefulWebSocketProtocol)
# =============================================================================
def test_health_endpoint(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_example_endpoint(client):
    resp = client.get("/api/example")
    assert resp.status_code == 200
    assert resp.json() == {"message": "Data from FastAPI backend"}


def test_access_log_middleware_adds_request_id_header(client):
    resp = client.get("/health")
    assert "x-request-id" in resp.headers


def test_access_log_middleware_preserves_client_supplied_request_id(client):
    resp = client.get("/health", headers={"x-request-id": "my-custom-id"})
    assert resp.headers["x-request-id"] == "my-custom-id"


def test_access_log_middleware_logs_non_health_requests(client, capsys):
    client.get("/api/example")
    flush_console_echo(client.app)
    captured = capsys.readouterr()
    lines = [json.loads(l) for l in captured.out.strip().splitlines() if l.strip().startswith("{")]
    access_logs = [l for l in lines if l.get("event") == "bff_http_request" and l.get("path") == "/api/example"]
    assert len(access_logs) == 1
    assert access_logs[0]["status"] == 200
    assert "latency_ms" in access_logs[0]


def test_access_log_middleware_skips_successful_health_polling(client, capsys):
    client.get("/health")
    flush_console_echo(client.app)
    captured = capsys.readouterr()
    lines = [json.loads(l) for l in captured.out.strip().splitlines() if l.strip().startswith("{")]
    health_access_logs = [l for l in lines if l.get("event") == "bff_http_request" and l.get("path") == "/health"]
    assert health_access_logs == []


def test_access_log_middleware_still_logs_failed_health_probe(
    client,
    capsys,
    tmp_path,
    monkeypatch,
):
    # Ensure no index.html exists, even if CI built the real frontend.
    monkeypatch.setattr(main, "FRONTEND_DIST", tmp_path)

    resp = client.get("/healthz")

    assert resp.status_code == 404

    flush_console_echo(client.app)
    captured = capsys.readouterr()

    lines = [
        json.loads(line)
        for line in captured.out.splitlines()
        if line.strip().startswith("{")
    ]

    assert any(
        line.get("path") == "/healthz"
        and line.get("event") == "bff_http_request"
        and line.get("status") == 404
        for line in lines
    )


def test_zap_user_agent_marker_sets_traffic_source(client, capsys):
    client.get("/api/example", headers={"User-Agent": f"scanner/{main.ZAP_UA_MARKER}"})
    flush_console_echo(client.app)
    captured = capsys.readouterr()
    lines = [json.loads(l) for l in captured.out.strip().splitlines() if l.strip().startswith("{")]
    access_logs = [l for l in lines if l.get("event") == "bff_http_request" and l.get("path") == "/api/example"]
    assert access_logs[0].get("traffic_source") == "zap"


def test_zap_header_marker_sets_traffic_source(client, capsys):
    client.get("/api/example", headers={"X-Zap-Scan": "true"})
    flush_console_echo(client.app)
    captured = capsys.readouterr()
    lines = [json.loads(l) for l in captured.out.strip().splitlines() if l.strip().startswith("{")]
    access_logs = [l for l in lines if l.get("event") == "bff_http_request" and l.get("path") == "/api/example"]
    assert access_logs[0].get("traffic_source") == "zap"


def test_non_zap_request_has_no_traffic_source(client, capsys):
    client.get("/api/example")
    flush_console_echo(client.app)
    captured = capsys.readouterr()
    lines = [json.loads(l) for l in captured.out.strip().splitlines() if l.strip().startswith("{")]
    access_logs = [l for l in lines if l.get("event") == "bff_http_request" and l.get("path") == "/api/example"]
    assert "traffic_source" not in access_logs[0]


def test_http_exception_handler_returns_json_and_logs(client, capsys):
    from fastapi import HTTPException

    fake_request = SimpleNamespace(
        app=SimpleNamespace(state=client.app.state),
        state=SimpleNamespace(request_id="req-auth-error"),
        method="GET",
        url=SimpleNamespace(path="/test-auth-error"),
    )

    response = run_async(
        main.http_exception_handler(
            fake_request,
            HTTPException(
                status_code=401,
                detail="Authentication required",
            ),
        )
    )

    assert response.status_code == 401
    assert json.loads(response.body) == {
        "detail": "Authentication required"
    }

    flush_console_echo(client.app)
    captured = capsys.readouterr()

    lines = [
        json.loads(line)
        for line in captured.out.splitlines()
        if line.strip().startswith("{")
    ]

    error_logs = [
        line
        for line in lines
        if line.get("event") == "bff_error"
        and line.get("path") == "/auth/callback"
    ]

    assert len(error_logs) == 1
    assert error_logs[0]["status"] == 401
    assert error_logs[0]["error_category"] == "auth_error"


def test_validation_exception_handler_returns_422_and_logs(client, override_session, capsys):
    # (This used to be exercised through router/cookies.py's /set-cookie, which is no longer
    # mounted. /api/chat is a real route with a pydantic body model.)
    resp = client.post("/api/chat", json={"user_message": "only-a-message"})
    assert resp.status_code == 422
    missing_fields = {err["loc"][-1] for err in resp.json()["detail"]}
    assert {"previous_response_id", "conversation_id"} <= missing_fields
    flush_console_echo(client.app)
    captured = capsys.readouterr()
    lines = [json.loads(l) for l in captured.out.strip().splitlines() if l.strip().startswith("{")]
    validation_logs = [l for l in lines if l.get("event") == "bff_error" and l.get("error_category") == "validation_error"]
    assert len(validation_logs) == 1
    assert validation_logs[0]["status"] == 422
    assert validation_logs[0]["path"] == "/api/chat"


def test_unhandled_exception_handler_returns_500_and_logs(client, capsys):
    # NOTE: can't test this by registering a NEW `@main.app.get(...)` route
    # at test time -- main.py's SPA fallback (`@app.get("/{full_path:path}")`)
    # is registered once, at import time, as the LAST route, and FastAPI/
    # Starlette match routes in REGISTRATION ORDER. Any route added later
    # (including from a test) is appended AFTER that catch-all in
    # `app.routes`, so the catch-all -- not the new route -- matches every
    # request first. Calling the handler function directly with a hand-built
    # fake Request (same pattern as `_base_error`'s own tests) exercises the
    # exact same code the real ASGI dispatch would call, without that
    # ordering problem.
    fake_request = SimpleNamespace(
        app=SimpleNamespace(state=client.app.state),
        state=SimpleNamespace(request_id="req-boom"),
        method="GET", url=SimpleNamespace(path="/whatever"),
    )
    resp = run_async(main.unhandled_exception_handler(fake_request, RuntimeError("kaboom")))
    assert resp.status_code == 500
    assert json.loads(resp.body) == {"detail": "Internal server error"}

    flush_console_echo(client.app)
    captured = capsys.readouterr()
    lines = [json.loads(l) for l in captured.out.strip().splitlines() if l.strip().startswith("{")]
    unhandled_logs = [l for l in lines if l.get("event") == "bff_unhandled_error"]
    assert len(unhandled_logs) == 1
    assert "RuntimeError: kaboom" in unhandled_logs[0]["error"]
    assert "traceback" in unhandled_logs[0]


def test_spa_fallback_returns_404_when_no_frontend_build(
    client,
    tmp_path,
    monkeypatch,
):
    # Use an empty directory rather than the actual frontend build.
    monkeypatch.setattr(main, "FRONTEND_DIST", tmp_path)

    resp = client.get("/some/nonexistent/spa/route")

    assert resp.status_code == 404
    assert resp.json() == {"detail": "Frontend build not found"}


def test_spa_fallback_serves_index_html_when_present(client, tmp_path, monkeypatch):
    index_file = tmp_path / "index.html"
    index_file.write_text("<html>fake spa</html>")
    monkeypatch.setattr(main, "FRONTEND_DIST", tmp_path)
    resp = client.get("/whatever/route")
    assert resp.status_code == 200
    assert "fake spa" in resp.text


def test_lifespan_initializes_and_tears_down_all_shared_state():
    with TestClient(main.app, base_url="https://app.example.com") as c:
        assert c.app.state.logger is not None
        assert c.app.state.http_client is not None
        assert isinstance(c.app.state.scale_in_event, asyncio.Event)
        assert router_auth.cosmos_client is not None
        # init_cosmos() builds all three containers (sessions, sessions_user, login_flows)
        assert router_auth.container_sessions is not None
        assert router_auth.container_user is not None
        assert router_auth.container_login_flows is not None
        assert session_cache_module._cache is not None
    # After exiting the context, http_client should be closed.
    assert c.app.state.http_client.is_closed is True


def test_lifespan_shutdown_closes_every_shared_resource(monkeypatch):
    closed = []

    def _spy(name, original=None):
        async def _closer(*args, **kwargs):
            closed.append(name)
            if original is not None:
                await original(*args, **kwargs)
        return _closer

    monkeypatch.setattr(main, "aclose_session_cache", _spy("session_cache", main.aclose_session_cache))
    monkeypatch.setattr(main, "aclose_consent_cosmos", _spy("consent_cosmos"))
    monkeypatch.setattr(main, "aclose_cosmos", _spy("cosmos", main.aclose_cosmos))
    with TestClient(main.app, base_url="https://app.example.com"):
        assert closed == []
    assert closed == ["session_cache", "consent_cosmos", "cosmos"]  # the order main.py's finally block uses


def test_lifespan_exposes_logger_to_the_websocket_protocol_module():
    import uvicorn.protocols.websockets.websockets_impl as ws_impl
    with TestClient(main.app, base_url="https://app.example.com") as c:
        assert ws_impl._bff_logger is c.app.state.logger


def test_scale_in_event_is_a_singleton_across_reimports():
    # Simulates main.py's own hasattr-guarded singleton pattern: re-running
    # the guard logic must NOT construct a second, different Event.
    import uvicorn.protocols.websockets.websockets_impl as ws_impl
    assert hasattr(ws_impl, "_bff_scale_in_event")
    existing = ws_impl._bff_scale_in_event
    if not hasattr(ws_impl, "_bff_scale_in_event"):
        ws_impl._bff_scale_in_event = asyncio.Event()
    assert ws_impl._bff_scale_in_event is existing
    assert main.scale_in_event is existing


def test_graceful_websocket_protocol_shutdown_sets_scale_in_event_once():
    main.scale_in_event.clear()

    class FakeHandshakeEvent:
        def is_set(self):
            return True  # handshake already completed -- active session

    fake_self = SimpleNamespace(
        handshake_completed_event=FakeHandshakeEvent(),
        ws_server=SimpleNamespace(closing=False),
    )
    main.GracefulWebSocketProtocol.shutdown(fake_self)
    assert main.scale_in_event.is_set() is True
    assert fake_self.ws_server.closing is True
    main.scale_in_event.clear()  # reset for any subsequent test


def test_graceful_websocket_protocol_shutdown_closes_transport_pre_handshake():
    main.scale_in_event.clear()

    class FakeHandshakeEvent:
        def is_set(self):
            return False  # NOT yet completed -- safe to reject outright

    calls = []
    fake_self = SimpleNamespace(
        handshake_completed_event=FakeHandshakeEvent(),
        ws_server=SimpleNamespace(closing=False),
        send_500_response=lambda: calls.append("send_500_response"),
        transport=SimpleNamespace(close=lambda: calls.append("transport.close")),
    )
    main.GracefulWebSocketProtocol.shutdown(fake_self)
    assert calls == ["send_500_response", "transport.close"]
    main.scale_in_event.clear()


def test_graceful_websocket_protocol_shutdown_logs_via_bff_logger_once(monkeypatch):
    main.scale_in_event.clear()
    import uvicorn.protocols.websockets.websockets_impl as ws_impl
    fake_logger = MagicMock()
    monkeypatch.setattr(ws_impl, "_bff_logger", fake_logger, raising=False)

    class FakeHandshakeEvent:
        def is_set(self):
            return True

    fake_self = SimpleNamespace(handshake_completed_event=FakeHandshakeEvent(), ws_server=SimpleNamespace(closing=False))
    main.GracefulWebSocketProtocol.shutdown(fake_self)
    fake_logger.log.assert_called_once()
    logged = fake_logger.log.call_args.args[0]
    assert logged["event"] == "bff_scale_in_detected"
    main.scale_in_event.clear()


def test_graceful_websocket_protocol_shutdown_swallows_logger_failure(monkeypatch):
    main.scale_in_event.clear()
    import uvicorn.protocols.websockets.websockets_impl as ws_impl
    fake_logger = MagicMock()
    fake_logger.log.side_effect = RuntimeError("logging broke")
    monkeypatch.setattr(ws_impl, "_bff_logger", fake_logger, raising=False)

    class FakeHandshakeEvent:
        def is_set(self):
            return True

    fake_self = SimpleNamespace(handshake_completed_event=FakeHandshakeEvent(), ws_server=SimpleNamespace(closing=False))
    main.GracefulWebSocketProtocol.shutdown(fake_self)  # must not raise
    main.scale_in_event.clear()


def test_ws_protocols_monkeypatch_registers_graceful_protocol():
    assert main.uvicorn.config.WS_PROTOCOLS["websockets"] == "main:GracefulWebSocketProtocol"


@pytest.mark.parametrize("path", [
    "/computeMetadata/v1/instance/",
    "/latest/meta-data/iam/security-credentials/",
    "/metadata/instance",
    "/opc/v2/instance/",
    "/openstack/latest/meta_data.json",
])
def test_cloud_metadata_probe_paths_are_blocked_with_json_404(client, tmp_path, monkeypatch, path):
    # Even WITH a frontend build present, these must never fall through to the SPA's index.html.
    (tmp_path / "index.html").write_text("<html>fake spa</html>")
    monkeypatch.setattr(main, "FRONTEND_DIST", tmp_path)
    resp = client.get(path)
    assert resp.status_code == 404
    assert resp.json() == {"detail": "Endpoint not found"}


def test_blocked_probe_requests_are_logged_as_404(client, capsys):
    client.get("/latest/meta-data/")
    flush_console_echo(client.app)
    captured = capsys.readouterr()
    lines = [json.loads(l) for l in captured.out.strip().splitlines() if l.strip().startswith("{")]
    assert any(
        l.get("event") == "bff_http_request" and l.get("path") == "/latest/meta-data/" and l.get("status") == 404
        for l in lines
    )


def test_security_headers_are_set_on_every_response(client):
    resp = client.get("/health")
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["cross-origin-resource-policy"] == "same-origin"
    assert resp.headers["strict-transport-security"] == "max-age=31536000; includeSubDomains"
    assert resp.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert resp.headers["x-xss-protection"] == "0"


@pytest.mark.parametrize("path", [
    "/health", "/api/example", "/api/consent/verify", "/auth/me", "/login", "/logout",
    "/get_token_with_session_id", "/get_user_details", "/decoded_user_token_details",
])
def test_sensitive_paths_get_no_store_cache_headers(client, path):
    resp = client.get(path, follow_redirects=False)
    assert resp.headers["cache-control"] == "no-store, no-cache, must-revalidate, private"
    assert resp.headers["pragma"] == "no-cache"
    assert resp.headers["expires"] == "0"


def test_spa_routes_do_not_get_the_sensitive_no_store_cache_headers(client, tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<html>fake spa</html>")
    monkeypatch.setattr(main, "FRONTEND_DIST", tmp_path)
    resp = client.get("/landing")
    assert resp.status_code == 200
    assert "no-store" not in resp.headers.get("cache-control", "")
    assert "pragma" not in resp.headers


def test_cors_allows_only_the_configured_origin(client):
    allowed = client.options("/api/example", headers={
        "Origin": "https://app.example.com", "Access-Control-Request-Method": "GET",
    })
    assert allowed.headers["access-control-allow-origin"] == "https://app.example.com"
    assert allowed.headers["access-control-allow-credentials"] == "true"

    denied = client.options("/api/example", headers={
        "Origin": "https://evil.example.com", "Access-Control-Request-Method": "GET",
    })
    assert "access-control-allow-origin" not in denied.headers



def test_base_error_helper_shape():
    fake_request = SimpleNamespace(
        state=SimpleNamespace(request_id="req-1"), method="GET", url=SimpleNamespace(path="/x"),
    )
    result = main._base_error(fake_request, 404, "not_found")
    assert result["event"] == "bff_error"
    assert result["request_id"] == "req-1"
    assert result["status"] == 404
    assert result["error_category"] == "not_found"
    assert result["display_message"] == "The requested resource was not found."


# =============================================================================
# 18. TESTS: main.py -- F1 / F2 / F3 security headers
#     (Content-Security-Policy, Permissions-Policy, anti-clickjacking)
# =============================================================================
def test_permissions_policy_header_present_and_allows_microphone(client):
    resp = client.get("/health")
    pp = resp.headers["permissions-policy"]
    assert "microphone=(self)" in pp          # voice chat needs the mic
    assert "autoplay=(self)" in pp            # TTS replies must be able to play
    assert "camera=()" in pp
    assert "geolocation=()" in pp
    assert "payment=()" in pp
    assert "speaker selection" not in pp      # invalid token with a space


def test_x_frame_options_header_is_sameorigin(client):
    resp = client.get("/health")
    assert resp.headers["x-frame-options"] == "SAMEORIGIN"


def test_csp_mode_defaults_to_enforce():
    # main.py's default is "enforce" (blocking); "report-only" is an opt-in debugging mode.
    assert main.CSP_MODE == "enforce"


def test_csp_report_only_mode_also_enforces_frame_ancestors(client, monkeypatch):
    monkeypatch.setattr(main, "CSP_MODE", "report-only")
    resp = client.get("/health")
    assert resp.headers["content-security-policy-report-only"] == main.CONTENT_SECURITY_POLICY
    # frame-ancestors is ignored in report-only mode, so it is also enforced on its own.
    assert resp.headers["content-security-policy"] == "frame-ancestors 'self'"


def test_csp_enforce_mode_sends_full_blocking_policy(client, monkeypatch):
    monkeypatch.setattr(main, "CSP_MODE", "enforce")
    resp = client.get("/health")
    assert resp.headers["content-security-policy"] == main.CONTENT_SECURITY_POLICY
    assert "content-security-policy-report-only" not in resp.headers


def test_csp_off_mode_sends_no_csp_header(client, monkeypatch):
    monkeypatch.setattr(main, "CSP_MODE", "off")
    resp = client.get("/health")
    assert "content-security-policy" not in resp.headers
    assert "content-security-policy-report-only" not in resp.headers
    # the other two headers are independent of CSP_MODE
    assert "permissions-policy" in resp.headers
    assert resp.headers["x-frame-options"] == "SAMEORIGIN"


def test_csp_policy_contents():
    csp = main.CONTENT_SECURITY_POLICY
    for directive in (
        "default-src 'self'",
        "script-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-src 'none'",
        "frame-ancestors 'self'",
        "worker-src 'self' blob:",
        "media-src 'self' blob:",
    ):
        assert directive in csp
    assert "'unsafe-eval'" not in csp
    script_src = [d for d in csp.split("; ") if d.startswith("script-src")][0]
    assert "'unsafe-inline'" not in script_src
    # the voice WebSocket host is allowed on connect-src (CANONICAL_HOST from the test env)
    assert "wss://canonical.example.com" in csp


def test_csp_headers_present_on_spa_fallback_and_errors(client, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "CSP_MODE", "enforce")
    index_file = tmp_path / "index.html"
    index_file.write_text("<html>fake spa</html>")
    monkeypatch.setattr(main, "FRONTEND_DIST", tmp_path)
    ok = client.get("/some/spa/route")
    assert ok.status_code == 200
    assert "content-security-policy" in ok.headers
    assert ok.headers["x-frame-options"] == "SAMEORIGIN"
    missing = client.get("/api/does-not-exist")
    assert "content-security-policy" in missing.headers


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_csp_skipped_for_api_docs_paths(client, monkeypatch, path):
    # These paths only exist when ENABLE_APIS=true; they 404 in the suite, but the
    # middleware still runs, so the exemption can be asserted on the 404 response.
    monkeypatch.setattr(main, "CSP_MODE", "enforce")
    resp = client.get(path)
    assert "content-security-policy" not in resp.headers
    assert "content-security-policy-report-only" not in resp.headers


def test_build_csp_defaults_have_no_external_hosts():
    csp = main._build_csp()
    assert "style-src 'self' 'unsafe-inline'" in csp
    assert "font-src 'self';" in csp
    assert "img-src 'self' data:" in csp
    assert "connect-src 'self';" in csp
    assert "https://" not in csp


def test_build_csp_extra_hosts_are_added_per_directive():
    csp = main._build_csp(
        canonical_host="roadieranger-dev.txrh.com",
        connect_extra=["https://login.microsoftonline.com"],
        style_extra=["https://fonts.googleapis.com"],
        font_extra=["https://fonts.gstatic.com"],
        img_extra=["https://cdn.example.com"],
    )
    assert "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com" in csp
    assert "font-src 'self' https://fonts.gstatic.com" in csp
    assert "img-src 'self' data: https://cdn.example.com" in csp
    assert "connect-src 'self' wss://roadieranger-dev.txrh.com https://login.microsoftonline.com" in csp
    # script-src is never widened by any of the extra-host settings
    assert "script-src 'self';" in csp


def test_csp_default_script_src_allows_blob_for_the_voice_audio_worklet():
    # The mic AudioWorklet is loaded from a blob: URL and worklets are governed by script-src.
    csp = main.CONTENT_SECURITY_POLICY
    script_src = [d for d in csp.split("; ") if d.startswith("script-src")][0]
    assert script_src == "script-src 'self' blob:"


def test_build_csp_script_extra_only_widens_script_src():
    csp = main._build_csp(script_extra=["blob:"])
    assert "script-src 'self' blob:" in csp
    assert "style-src 'self' 'unsafe-inline';" in csp
    assert "img-src 'self' data:;" in csp
    assert "'unsafe-eval'" not in csp


def test_build_csp_deduplicates_repeated_hosts():
    csp = main._build_csp(style_extra=["https://a.example", "https://a.example"])
    assert csp.count("https://a.example") == 1


def test_frame_ancestors_policy_constant():
    assert main.FRAME_ANCESTORS_POLICY == "frame-ancestors 'self'"


def test_permissions_policy_omits_deprecated_features():
    for deprecated in ("ambient-light-sensor", "battery", "document-domain", "speaker-selection"):
        assert deprecated not in main.PERMISSIONS_POLICY
    assert "publickey-credentials-get=(self)" in main.PERMISSIONS_POLICY


@pytest.mark.parametrize("raw", ["false", "FALSE", "0", "no", "Off", " off "])
def test_env_flag_false_values(monkeypatch, raw):
    monkeypatch.setenv("SOME_FLAG", raw)
    assert main._env_flag("SOME_FLAG", True) is False


@pytest.mark.parametrize("raw", ["true", "1", "yes", "on", "anything-else"])
def test_env_flag_true_values(monkeypatch, raw):
    monkeypatch.setenv("SOME_FLAG", raw)
    assert main._env_flag("SOME_FLAG", False) is True


def test_env_flag_unset_or_blank_uses_default(monkeypatch):
    monkeypatch.delenv("SOME_FLAG", raising=False)
    assert main._env_flag("SOME_FLAG", True) is True
    assert main._env_flag("SOME_FLAG", False) is False
    monkeypatch.setenv("SOME_FLAG", "   ")
    assert main._env_flag("SOME_FLAG", True) is True


@pytest.mark.parametrize("url, expected", [
    ("https://fonts.googleapis.com/css2?family=Inter", "https://fonts.googleapis.com"),
    ("http://cdn.example.com:8080/img/bg.png", "http://cdn.example.com:8080"),
    ("/assets/bg.png", ""),               # relative path: no CSP host needed
    ("data:image/png;base64,AAAA", ""),   # other schemes: no CSP host needed
    ("ftp://files.example.com/x", ""),
    ("", ""),
    (None, ""),
])
def test_origin_of(url, expected):
    assert main._origin_of(url) == expected


def test_vite_csp_hosts_for_google_fonts_adds_gstatic_to_font_src():
    style, font, img = main._vite_csp_hosts(
        "https://fonts.googleapis.com/css2?family=Inter", "https://cdn.example.com/bg.jpg",
    )
    assert style == ["https://fonts.googleapis.com"]
    assert font == ["https://fonts.gstatic.com"]
    assert img == ["https://cdn.example.com"]


def test_vite_csp_hosts_for_non_google_font_host_does_not_add_gstatic():
    style, font, img = main._vite_csp_hosts("https://fonts.example.org/inter.css", "")
    assert style == ["https://fonts.example.org"]
    assert font == []
    assert img == []


def test_vite_csp_hosts_empty_values_add_nothing():
    assert main._vite_csp_hosts("", "") == ([], [], [])


def test_env_list_parses_space_and_comma_separated(monkeypatch):
    monkeypatch.setenv("CSP_FONT_SRC_EXTRA", "https://a.example, https://b.example  https://c.example")
    assert main._env_list("CSP_FONT_SRC_EXTRA") == ["https://a.example", "https://b.example", "https://c.example"]
    monkeypatch.delenv("CSP_FONT_SRC_EXTRA")
    assert main._env_list("CSP_FONT_SRC_EXTRA") == []


# =============================================================================
# 19. TESTS: router/consent.py
#     (/api/consent/verify, dev-only /api/consent/doc/{oid} and /api/consent/all)
# =============================================================================
# Fixtures + small helpers local to this section ------------------------------------------------
@pytest.fixture()
def consent_container(monkeypatch):
    """Installs a fresh AsyncMock as router.consent's lazily-created Cosmos container, so
    `_get_container()` returns it directly and no Cosmos client is ever constructed.
    Default: the user has NO consent document yet (read_item -> not found)."""
    container = fresh_async_mock_container()
    container.read_item.side_effect = CosmosResourceNotFoundError()
    monkeypatch.setattr(router_consent, "_container", container)
    return container


@pytest.fixture()
def consent_session():
    """Overrides get_current_session with a session whose Foundry token is a real, valid
    (unexpired, correct-tenant, has-oid) JWT, as get_consent_identity() requires."""
    session = SimpleNamespace(sso_token=make_session_doc(foundry_token=make_foundry_jwt(oid="oid-1")))
    with override_current_session(session):
        yield session


def _consent_doc(tool_name: str, present: bool = True, **extra) -> dict:
    doc = {"id": "oid-1", "user_oid": "oid-1", "tools": {tool_name: {"consent_present": present}}}
    doc.update(extra)
    return doc


def _logged_events(logger_mock) -> list:
    return [c.args[0] for c in logger_mock.log.call_args_list]


def _verify(client, tool="snow"):
    return client.post("/api/consent/verify", json={"tool": tool})


# ---- ConsentVerifyRequest ---------------------------------------------------------------
@pytest.mark.parametrize("raw, expected", [
    ("snow", "snow"), ("  SNOW  ", "snow"), ("ai-search", "ai-search"), ("AI-Search", "ai-search"),
])
def test_consent_verify_request_normalises_tool(raw, expected):
    assert router_consent.ConsentVerifyRequest(tool=raw).tool == expected


@pytest.mark.parametrize("bad", ["", "   ", "servicenow", "ai_search", "snow;drop", "all"])
def test_consent_verify_request_rejects_unsupported_tool(bad):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        router_consent.ConsentVerifyRequest(tool=bad)


def test_consent_verify_request_requires_tool():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        router_consent.ConsentVerifyRequest()


# ---- get_consent_identity ----------------------------------------------------------------
def test_get_consent_identity_valid_token():
    token = make_foundry_jwt(oid="oid-42", upn="bob@example.com")
    identity = run_async(router_consent.get_consent_identity(token))
    assert identity.user_oid == "oid-42"
    assert identity.upn == "bob@example.com"
    assert identity.foundry_token == token


def test_get_consent_identity_falls_back_to_upn_claim():
    # no `preferred_username` claim -> the `upn` claim is used instead
    token = make_jwt({"oid": "oid-9", "tid": router_auth.TENANT_ID, "exp": int(time.time()) + 3600,
                      "upn": "carol@example.com"})
    identity = run_async(router_consent.get_consent_identity(token))
    assert identity.upn == "carol@example.com"


def test_get_consent_identity_missing_token_is_401():
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc_info:
        run_async(router_consent.get_consent_identity(""))
    assert exc_info.value.status_code == 401
    assert exc_info.value.detail == "Missing Foundry token"


def test_get_consent_identity_undecodable_token_is_401():
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc_info:
        run_async(router_consent.get_consent_identity("not-a-jwt"))
    assert exc_info.value.status_code == 401
    assert exc_info.value.detail == "Invalid bearer token"


def test_get_consent_identity_expired_token_is_401():
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc_info:
        run_async(router_consent.get_consent_identity(make_foundry_jwt(exp_offset=-60)))
    assert exc_info.value.status_code == 401
    assert exc_info.value.detail == "Bearer token has expired"


def test_get_consent_identity_missing_exp_is_treated_as_expired():
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc_info:
        run_async(router_consent.get_consent_identity(make_foundry_jwt(exp_offset=None)))
    assert exc_info.value.status_code == 401


def test_get_consent_identity_wrong_tenant_is_403():
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc_info:
        run_async(router_consent.get_consent_identity(make_foundry_jwt(tid="another-tenant")))
    assert exc_info.value.status_code == 403
    assert "another tenant" in exc_info.value.detail


def test_get_consent_identity_tenant_check_skipped_when_tenant_not_configured(monkeypatch):
    monkeypatch.setattr(router_consent, "TENANT_ID", "")
    identity = run_async(router_consent.get_consent_identity(make_foundry_jwt(tid="any-tenant")))
    assert identity.user_oid == "oid-1"


def test_get_consent_identity_missing_oid_is_401():
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc_info:
        run_async(router_consent.get_consent_identity(make_foundry_jwt(oid=None)))
    assert exc_info.value.status_code == 401
    assert "oid" in exc_info.value.detail


# ---- Cosmos container lifecycle ------------------------------------------------------------
def test_assert_configured_rejects_empty_and_placeholder_values(monkeypatch):
    from fastapi import HTTPException
    router_consent._assert_configured()  # the suite's env is fully configured -> no error
    for attr, bad in (("PROJECT_ENDPOINT", ""), ("PROJECT_ENDPOINT", None),
                      ("CONSENT_COSMOS_ENDPOINT", "<fill-me>"), ("CONSENT_COSMOS_DATABASE", "")):
        with monkeypatch.context() as m:
            m.setattr(router_consent, attr, bad)
            with pytest.raises(HTTPException) as exc_info:
                router_consent._assert_configured()
            assert exc_info.value.status_code == 500
            assert "Consent config is incomplete" in exc_info.value.detail


def test_get_container_is_created_lazily_once_and_cached(monkeypatch):
    monkeypatch.setattr(router_consent, "_container", None)
    monkeypatch.setattr(router_consent, "_cosmos_client", None)
    monkeypatch.setattr(router_consent, "_cosmos_credential", None)

    async def scenario():
        first = await router_consent._get_container()
        second = await router_consent._get_container()
        return first, second

    first, second = run_async(scenario())
    assert first is second
    assert isinstance(router_consent._cosmos_client, FakeCosmosClient)
    assert router_consent._cosmos_client.endpoint == router_consent.CONSENT_COSMOS_ENDPOINT
    assert isinstance(router_consent._cosmos_credential, FakeAsyncDefaultAzureCredential)


def test_get_container_unconfigured_raises_500_before_creating_a_client(monkeypatch):
    from fastapi import HTTPException
    monkeypatch.setattr(router_consent, "_container", None)
    monkeypatch.setattr(router_consent, "_cosmos_client", None)
    monkeypatch.setattr(router_consent, "PROJECT_ENDPOINT", "")
    with pytest.raises(HTTPException) as exc_info:
        run_async(router_consent._get_container())
    assert exc_info.value.status_code == 500
    assert router_consent._cosmos_client is None


def test_aclose_consent_cosmos_closes_client_and_credential_and_resets(monkeypatch):
    client_obj = FakeCosmosClient("https://x", FakeAsyncDefaultAzureCredential())
    credential_obj = FakeAsyncDefaultAzureCredential()
    monkeypatch.setattr(router_consent, "_container", object())
    monkeypatch.setattr(router_consent, "_cosmos_client", client_obj)
    monkeypatch.setattr(router_consent, "_cosmos_credential", credential_obj)

    run_async(router_consent.aclose_consent_cosmos())

    assert client_obj.closed is True
    assert credential_obj.closed is True
    assert router_consent._container is None
    assert router_consent._cosmos_client is None
    assert router_consent._cosmos_credential is None


def test_aclose_consent_cosmos_still_closes_credential_when_client_close_fails(monkeypatch):
    client_obj = FakeCosmosClient("https://x", None)
    client_obj.close = AsyncMock(side_effect=RuntimeError("close failed"))
    credential_obj = FakeAsyncDefaultAzureCredential()
    monkeypatch.setattr(router_consent, "_cosmos_client", client_obj)
    monkeypatch.setattr(router_consent, "_cosmos_credential", credential_obj)

    run_async(router_consent.aclose_consent_cosmos())  # must not raise

    assert credential_obj.closed is True


def test_aclose_consent_cosmos_is_a_noop_when_nothing_was_created(monkeypatch):
    monkeypatch.setattr(router_consent, "_container", None)
    monkeypatch.setattr(router_consent, "_cosmos_client", None)
    monkeypatch.setattr(router_consent, "_cosmos_credential", None)
    run_async(router_consent.aclose_consent_cosmos())  # must not raise


# ---- read_consent_doc / write_consent_present --------------------------------------------------
def test_read_consent_doc_returns_the_document(consent_container):
    consent_container.read_item.side_effect = None
    consent_container.read_item.return_value = {"id": "oid-1", "tools": {}}
    assert run_async(router_consent.read_consent_doc("oid-1")) == {"id": "oid-1", "tools": {}}
    consent_container.read_item.assert_awaited_once_with(item="oid-1", partition_key="oid-1")


def test_read_consent_doc_returns_none_when_not_found(consent_container):
    assert run_async(router_consent.read_consent_doc("oid-1")) is None


def test_read_consent_doc_other_errors_propagate(consent_container):
    consent_container.read_item.side_effect = RuntimeError("cosmos down")
    with pytest.raises(RuntimeError, match="cosmos down"):
        run_async(router_consent.read_consent_doc("oid-1"))


def test_write_consent_present_patches_only_this_tools_entry(consent_container):
    run_async(router_consent.write_consent_present("oid-1", "alice@example.com", "snow_mcp_tool"))

    consent_container.create_item.assert_not_awaited()
    kwargs = consent_container.patch_item.await_args.kwargs
    assert kwargs["item"] == "oid-1"
    assert kwargs["partition_key"] == "oid-1"
    ops = {op["path"]: op for op in kwargs["patch_operations"]}
    assert set(ops) == {"/tools/snow_mcp_tool", "/updated_at", "/ttl"}
    assert all(op["op"] == "set" for op in ops.values())
    assert ops["/ttl"]["value"] == router_consent.CONSENT_DOC_TTL_SECONDS
    entry = ops["/tools/snow_mcp_tool"]["value"]
    assert entry["consent_present"] is True
    assert entry["source"] == "agent_check"
    assert entry["last_consented_at"] == entry["last_checked_at"] == ops["/updated_at"]["value"]


def test_write_consent_present_creates_the_document_when_missing(consent_container):
    consent_container.patch_item.side_effect = CosmosResourceNotFoundError()

    run_async(router_consent.write_consent_present("oid-1", "alice@example.com", "snow_mcp_tool"))

    consent_container.create_item.assert_awaited_once()
    doc = consent_container.create_item.await_args.args[0]
    assert doc["id"] == doc["user_oid"] == "oid-1"
    assert doc["user_upn"] == "alice@example.com"
    assert doc["tools"]["snow_mcp_tool"]["consent_present"] is True
    assert doc["ttl"] == router_consent.CONSENT_DOC_TTL_SECONDS
    assert doc["created_at"] == doc["updated_at"]


def test_write_consent_present_race_on_create_retries_the_patch(consent_container):
    # Two requests both see "no document": ours loses the create race (409) and patches again.
    consent_container.patch_item.side_effect = [CosmosResourceNotFoundError(), None]
    consent_container.create_item.side_effect = CosmosResourceExistsError()

    run_async(router_consent.write_consent_present("oid-1", None, "snow_mcp_tool"))

    assert consent_container.patch_item.await_count == 2
    assert consent_container.create_item.await_count == 1


def test_write_consent_present_400_falls_back_to_setting_the_whole_tools_object(consent_container):
    # Document exists but has no "tools" object yet -> patching "/tools/<key>" is a 400.
    consent_container.patch_item.side_effect = [CosmosHttpResponseError(status_code=400, message="bad path"), None]

    run_async(router_consent.write_consent_present("oid-1", None, "snow_mcp_tool"))

    first_ops = consent_container.patch_item.await_args_list[0].kwargs["patch_operations"]
    second_ops = consent_container.patch_item.await_args_list[1].kwargs["patch_operations"]
    assert first_ops[0]["path"] == "/tools/snow_mcp_tool"
    assert second_ops[0]["path"] == "/tools"
    assert second_ops[0]["value"]["snow_mcp_tool"]["consent_present"] is True


def test_write_consent_present_other_http_errors_are_reraised_immediately(consent_container):
    consent_container.patch_item.side_effect = CosmosHttpResponseError(status_code=500, message="server error")
    with pytest.raises(CosmosHttpResponseError):
        run_async(router_consent.write_consent_present("oid-1", None, "snow_mcp_tool"))
    assert consent_container.patch_item.await_count == 1


def test_write_consent_present_gives_up_after_three_attempts(consent_container):
    consent_container.patch_item.side_effect = CosmosResourceNotFoundError()
    consent_container.create_item.side_effect = CosmosResourceExistsError()
    with pytest.raises(RuntimeError, match="consent write did not succeed"):
        run_async(router_consent.write_consent_present("oid-1", None, "snow_mcp_tool"))
    assert consent_container.patch_item.await_count == 3


# ---- Foundry response helpers -----------------------------------------------------------------
def test_static_token_credential_returns_the_token_with_a_future_expiry():
    cred = router_consent.StaticTokenCredential("tok-123")
    access = run_async(cred.get_token("https://ai.azure.com/.default"))
    assert access.token == "tok-123"
    assert access.expires_on > time.time()

    async def scenario():
        async with router_consent.StaticTokenCredential("tok-456") as c:
            return c
    assert run_async(scenario())._token == "tok-456"  # async context manager returns itself


def test_output_items_accepts_dict_and_model_responses_and_filters_non_dicts():
    assert router_consent._output_items({"output": [{"type": "a"}, "junk", 3]}) == [{"type": "a"}]
    assert router_consent._output_items(FakeAgentResponse([{"type": "b"}])) == [{"type": "b"}]
    assert router_consent._output_items({"output": None}) == []
    assert router_consent._output_items(object()) == []  # no model_dump -> swallowed -> []


def test_find_consent_item_returns_first_oauth_consent_request():
    items = [{"type": "message"}, {"type": "oauth_consent_request", "consent_link": "L1"},
             {"type": "oauth_consent_request", "consent_link": "L2"}]
    assert router_consent.find_consent_item(items)["consent_link"] == "L1"
    assert router_consent.find_consent_item([{"type": "message"}]) is None
    assert router_consent.find_consent_item([]) is None


@pytest.mark.parametrize("items, expected", [
    ([{"type": "mcp_call", "status": "completed"}], True),
    ([{"type": "mcp_call"}], True),                                   # status None counts as completed
    ([{"type": "function_call", "status": "completed"}], True),
    ([{"type": "tool_call", "status": None}], True),
    ([{"type": "mcp_call", "status": "failed"}], False),
    ([{"type": "mcp_call", "status": "in_progress"}], False),
    ([{"type": "mcp_call", "status": "completed", "error": "boom"}], False),
    ([{"type": "message", "status": "completed"}], False),
    ([], False),
])
def test_tool_call_completed(items, expected):
    assert router_consent._tool_call_completed(items) is expected


# ---- run_agent_check ----------------------------------------------------------------------------
def test_run_agent_check_consent_required_returns_link(monkeypatch):
    state = install_fake_agent(monkeypatch, response=FakeAgentResponse([consent_request_item("https://consent/x")]))

    result = run_async(router_consent.run_agent_check("user-foundry-token", "my-agent", "my_tool"))

    assert result == {"consent_required": True, "consent_link": "https://consent/x"}
    project = state.projects[0]
    assert project.endpoint == router_consent.PROJECT_ENDPOINT
    assert project.allow_preview is True
    assert project.agent_name == "my-agent"
    assert project.credential._token == "user-foundry-token"  # the USER's token is what Foundry sees
    assert state.create_calls == [{"input": router_consent.SNOW_MCP_TOOL, "stream": False}]
    assert project.closed is True


def test_run_agent_check_consent_request_without_link_gives_none(monkeypatch):
    install_fake_agent(monkeypatch, response=FakeAgentResponse([consent_request_item(link=None)]))
    result = run_async(router_consent.run_agent_check("t", "a", "tool"))
    assert result == {"consent_required": True, "consent_link": None}


def test_run_agent_check_consent_present_when_tool_call_completed(monkeypatch):
    install_fake_agent(monkeypatch, response=FakeAgentResponse([completed_tool_call_item()]))
    result = run_async(router_consent.run_agent_check("t", "a", "tool"))
    assert result == {"consent_required": False, "consent_link": None}


def test_run_agent_check_supports_async_get_openai_client(monkeypatch):
    install_fake_agent(monkeypatch, response=FakeAgentResponse([completed_tool_call_item()]), async_get_client=True)
    assert run_async(router_consent.run_agent_check("t", "a", "tool"))["consent_required"] is False


def test_run_agent_check_failed_response_status_is_502(monkeypatch):
    state = install_fake_agent(monkeypatch, response=FakeAgentResponse([], status="failed", response_id="resp-bad"))
    with pytest.raises(router_consent.AgentCheckError) as exc_info:
        run_async(router_consent.run_agent_check("t", "a", "tool"))
    assert exc_info.value.status_code == 502
    assert "failed" in exc_info.value.message
    assert "resp-bad" in exc_info.value.detail
    assert state.projects[0].closed is True


def test_run_agent_check_inconclusive_when_no_completed_tool_call_is_502(monkeypatch, items):
    install_fake_agent(monkeypatch, response=FakeAgentResponse(items))
    with pytest.raises(router_consent.AgentCheckError) as exc_info:
        run_async(router_consent.run_agent_check("t", "a", "tool"))
    assert exc_info.value.status_code == 502
    assert "inconclusive" in exc_info.value.message


def test_run_agent_check_require_tool_call_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(router_consent, "REQUIRE_TOOL_CALL", False)
    install_fake_agent(monkeypatch, response=FakeAgentResponse([]))
    assert run_async(router_consent.run_agent_check("t", "a", "tool"))["consent_required"] is False


def test_run_agent_check_consent_request_wins_even_if_tool_call_missing(monkeypatch):
    install_fake_agent(monkeypatch, response=FakeAgentResponse([consent_request_item()], status="failed"))
    assert run_async(router_consent.run_agent_check("t", "a", "tool"))["consent_required"] is True


@pytest.mark.parametrize("sdk_status, expected_http", [(429, 429), (401, 401), (500, 502)])
def test_verify_agent_error_maps_to_http_status_and_writes_nothing(
    client, consent_session, consent_container, mock_logger, monkeypatch, sdk_status, expected_http,
):
    install_fake_agent(monkeypatch, exception=FakeApiError(sdk_status, "agent said no"))

    resp = _verify(client, "snow")

    assert resp.status_code == expected_http
    assert resp.json()["detail"] == "The consent check could not be completed."
    consent_container.patch_item.assert_not_awaited()
    consent_container.create_item.assert_not_awaited()
    event = _logged_events(mock_logger)[-1]
    assert event["status"] == expected_http and "agent said no" in event["error_detail"]


def test_verify_agent_timeout_returns_504(client, consent_session, consent_container, mock_logger, monkeypatch):
    monkeypatch.setattr(router_consent, "AGENT_TIMEOUT_S", 0.05)
    install_fake_agent(monkeypatch, response=FakeAgentResponse([completed_tool_call_item()]), delay=1.0)
    resp = _verify(client, "snow")
    assert resp.status_code == 504
    assert resp.json()["detail"] == "The consent check timed out. Please try again."
    consent_container.patch_item.assert_not_awaited()


def test_verify_inconclusive_agent_result_returns_502_and_writes_nothing(
    client, consent_session, consent_container, mock_logger, monkeypatch,
):
    install_fake_agent(monkeypatch, response=FakeAgentResponse([]))  # tool never called
    resp = _verify(client, "snow")
    assert resp.status_code == 502
    assert "inconclusive" in resp.json()["detail"]
    consent_container.patch_item.assert_not_awaited()
    consent_container.create_item.assert_not_awaited()


@pytest.mark.parametrize("tool, attr, env_name", [
    ("snow", "SNOW_MCP_TOOL", "VITE_SNOW_MCP_TOOL"),
    ("snow", "SNOW_CONSENT_AGENT", "SNOW_CONSENT_AGENT"),
    ("ai-search", "AI_SEARCH_MCP_TOOL", "VITE_AI_SEARCH_MCP_TOOL"),
    ("ai-search", "AI_SEARCH_CONSENT_AGENT", "AI_SEARCH_CONSENT_AGENT"),
])
def test_verify_missing_tool_or_agent_config_returns_500(
    client, consent_session, consent_container, mock_logger, monkeypatch, tool, attr, env_name,
):
    state = install_fake_agent(monkeypatch, response=FakeAgentResponse([completed_tool_call_item()]))
    monkeypatch.setattr(router_consent, attr, "")
    resp = _verify(client, tool)
    assert resp.status_code == 500
    assert env_name in resp.json()["detail"]
    assert "incomplete" in resp.json()["detail"]
    assert state.projects == []
    consent_container.read_item.assert_not_awaited()


@pytest.mark.parametrize("bad_value", ["has space", "semi;colon", "slash/inside", "x" * 129, "dot.dot"])
def test_verify_invalid_tool_name_in_env_is_rejected_with_500(
    client, consent_session, consent_container, mock_logger, monkeypatch, bad_value,
):
    # The tool name becomes a key inside a Cosmos patch PATH, so it must be a plain identifier.
    install_fake_agent(monkeypatch, response=FakeAgentResponse([completed_tool_call_item()]))
    monkeypatch.setattr(router_consent, "SNOW_MCP_TOOL", bad_value)
    resp = _verify(client, "snow")
    assert resp.status_code == 500
    assert "invalid" in resp.json()["detail"]
    consent_container.patch_item.assert_not_awaited()


def test_verify_invalid_agent_name_in_env_is_rejected_with_500(
    client, consent_session, consent_container, mock_logger, monkeypatch,
):
    install_fake_agent(monkeypatch, response=FakeAgentResponse([completed_tool_call_item()]))
    monkeypatch.setattr(router_consent, "SNOW_CONSENT_AGENT", "bad agent!")
    resp = _verify(client, "snow")
    assert resp.status_code == 500
    assert "SNOW_CONSENT_AGENT" in resp.json()["detail"]


def test_verify_unconfigured_project_endpoint_returns_500(
    client, consent_session, consent_container, mock_logger, monkeypatch,
):
    install_fake_agent(monkeypatch, response=FakeAgentResponse([completed_tool_call_item()]))
    monkeypatch.setattr(router_consent, "PROJECT_ENDPOINT", "")
    resp = _verify(client, "snow")
    assert resp.status_code == 500
    assert "Consent config is incomplete" in resp.json()["detail"]


def test_verify_expired_foundry_token_returns_401(client, consent_container, mock_logger, monkeypatch):
    state = install_fake_agent(monkeypatch, response=FakeAgentResponse([completed_tool_call_item()]))
    session = SimpleNamespace(sso_token=make_session_doc(foundry_token=make_foundry_jwt(exp_offset=-30)))
    with override_current_session(session):
        resp = _verify(client, "snow")
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Bearer token has expired"
    assert state.projects == []
    consent_container.read_item.assert_not_awaited()


def test_verify_foundry_token_from_another_tenant_returns_403(client, consent_container, mock_logger, monkeypatch):
    state = install_fake_agent(monkeypatch, response=FakeAgentResponse([completed_tool_call_item()]))
    session = SimpleNamespace(sso_token=make_session_doc(foundry_token=make_foundry_jwt(tid="another-tenant")))
    with override_current_session(session):
        resp = _verify(client, "snow")
    assert resp.status_code == 403
    assert state.projects == []
    consent_container.read_item.assert_not_awaited()


def test_verify_identity_comes_from_the_token_not_the_session_document(
    client, consent_container, mock_logger, monkeypatch,
):
    # The Cosmos document is looked up by the oid INSIDE the Foundry token.
    install_fake_agent(monkeypatch, response=FakeAgentResponse([completed_tool_call_item()]))
    session = SimpleNamespace(sso_token=make_session_doc(
        user_oid="session-doc-oid", foundry_token=make_foundry_jwt(oid="token-oid"),
    ))
    with override_current_session(session):
        _verify(client, "snow")
    consent_container.read_item.assert_awaited_once_with(item="token-oid", partition_key="token-oid")


def test_verify_requires_an_application_session(client, consent_container):
    resp = _verify(client, "snow")  # no session_id cookie, no dependency override
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Session invalid or expired."


@pytest.mark.xfail(
    raises=TypeError,
    reason=(
        "BUG in main.py: validation_exception_handler returns JSONResponse(content={'detail': exc.errors()}). "
        "For an error raised by a pydantic field_validator (ConsentVerifyRequest._normalise_tool) "
        "exc.errors()[i]['ctx']['error'] is a ValueError instance, which json.dumps cannot serialise, so the "
        "handler itself raises TypeError and the client gets a 500 instead of a 422. "
        "Fix: JSONResponse(status_code=422, content={'detail': jsonable_encoder(exc.errors())}). "
        "This test then XPASSes."
    ),
)
def test_verify_rejects_unsupported_tool_with_422(client, consent_session, consent_container):
    resp = _verify(client, "servicenow")
    assert resp.status_code == 422
    consent_container.read_item.assert_not_awaited()


def test_verify_rejects_missing_tool_with_422(client, consent_session, consent_container):
    resp = client.post("/api/consent/verify", json={})
    assert resp.status_code == 422


# ---- GET /api/consent/doc/{user_oid}  (dev only) ----------------------------------------------------
def test_consent_doc_route_is_404_when_dev_apis_disabled(client, consent_container):
    resp = client.get("/api/consent/doc/oid-1")  # the suite runs with ENABLE_APIS=false
    assert resp.status_code == 404
    consent_container.read_item.assert_not_awaited()


def test_consent_doc_route_returns_document_without_cosmos_system_keys(client, enable_dev_apis, consent_container):
    consent_container.read_item.side_effect = None
    consent_container.read_item.return_value = {
        "id": "oid-1", "user_oid": "oid-1", "tools": {"t": {"consent_present": True}},
        "_rid": "r", "_self": "s", "_etag": "e", "_attachments": "a/", "_ts": 1700000000,
    }
    resp = client.get("/api/consent/doc/oid-1")
    assert resp.status_code == 200
    body = resp.json()
    assert body == {"id": "oid-1", "user_oid": "oid-1", "tools": {"t": {"consent_present": True}}, "_ts": 1700000000}


def test_consent_doc_route_404_when_user_has_no_document(client, enable_dev_apis, consent_container):
    resp = client.get("/api/consent/doc/oid-1")
    assert resp.status_code == 404
    assert resp.json()["detail"] == "No consent document for this user_oid"


def test_consent_doc_route_502_when_cosmos_read_fails(client, enable_dev_apis, consent_container):
    consent_container.read_item.side_effect = RuntimeError("cosmos down")
    resp = client.get("/api/consent/doc/oid-1")
    assert resp.status_code == 502
    assert resp.json()["detail"] == "Cosmos read failed: RuntimeError"


@pytest.mark.parametrize("bad_oid", ["bad_oid", "has space", "a" * 65, "semi;colon"])
def test_consent_doc_route_rejects_invalid_oid_pattern_with_422(client, enable_dev_apis, consent_container, bad_oid):
    resp = client.get(f"/api/consent/doc/{bad_oid}")
    assert resp.status_code == 422
    consent_container.read_item.assert_not_awaited()


def test_consent_doc_route_misconfigured_returns_500(client, enable_dev_apis, consent_container, monkeypatch):
    monkeypatch.setattr(router_consent, "CONSENT_COSMOS_DATABASE", "")
    resp = client.get("/api/consent/doc/oid-1")
    assert resp.status_code == 500


# ---- DELETE /api/consent/all  (dev only, destructive) ------------------------------------------------
def test_consent_delete_all_is_404_when_dev_apis_disabled(client, consent_session, consent_container):
    resp = client.delete("/api/consent/all?confirm=true")
    assert resp.status_code == 404
    consent_container.delete_item.assert_not_awaited()


def test_consent_delete_all_requires_a_session(client, enable_dev_apis, consent_session, consent_container):
    resp = client.delete("/api/consent/all?confirm=true")
    assert resp.status_code == 401
    consent_container.delete_item.assert_not_awaited()


def test_consent_delete_all_requires_explicit_confirm(client, enable_dev_apis, consent_session, consent_container):
    resp = client.delete("/api/consent/all")
    assert resp.status_code == 400
    assert "confirm=true" in resp.json()["detail"]
    consent_container.delete_item.assert_not_awaited()
    resp2 = client.delete("/api/consent/all?confirm=false")
    assert resp2.status_code == 400


def test_consent_delete_all_query_failure_returns_502(
    client, enable_dev_apis, consent_session, consent_container, mock_logger,
):
    consent_container.query_items = MagicMock(side_effect=RuntimeError("query failed"))
    resp = client.delete("/api/consent/all?confirm=true")
    assert resp.status_code == 502
    assert resp.json()["detail"] == "Cosmos query failed: RuntimeError"
    consent_container.delete_item.assert_not_awaited()


def test_consent_delete_all_deletes_every_document(
    client, enable_dev_apis, consent_session, consent_container, mock_logger,
):
    docs = [{"id": "a", "user_oid": "a"}, {"id": "b", "user_oid": "b"}, {"id": "c"}]  # "c" has no user_oid
    consent_container.query_items = MagicMock(return_value=AsyncIter(docs))

    resp = client.delete("/api/consent/all?confirm=true")

    assert resp.status_code == 200
    assert resp.json() == {
        "container": router_consent.CONSENT_COSMOS_CONTAINER,
        "found": 3, "deleted": 3, "already_gone": 0, "failed": 0, "status": "ok",
    }
    deleted = {(c.kwargs["item"], c.kwargs["partition_key"]) for c in consent_container.delete_item.await_args_list}
    assert deleted == {("a", "a"), ("b", "b"), ("c", "c")}  # partition key falls back to the id
    event = _logged_events(mock_logger)[-1]
    assert event["event"] == "bff_consent_delete_all" and event["deleted"] == 3


def test_consent_delete_all_reports_partial_failures(
    client, enable_dev_apis, consent_session, consent_container, mock_logger,
):
    docs = [{"id": "ok", "user_oid": "ok"}, {"id": "gone", "user_oid": "gone"}, {"id": "bad", "user_oid": "bad"}]
    consent_container.query_items = MagicMock(return_value=AsyncIter(docs))

    async def _delete(item, partition_key):
        if item == "gone":
            raise CosmosResourceNotFoundError()   # expired by TTL in the meantime
        if item == "bad":
            raise RuntimeError("delete failed")

    consent_container.delete_item.side_effect = _delete

    resp = client.delete("/api/consent/all?confirm=true")

    assert resp.status_code == 200
    assert resp.json() == {
        "container": router_consent.CONSENT_COSMOS_CONTAINER,
        "found": 3, "deleted": 1, "already_gone": 1, "failed": 1, "status": "partial",
    }


def test_consent_delete_all_with_empty_container(
    client, enable_dev_apis, consent_session, consent_container, mock_logger,
):
    consent_container.query_items = MagicMock(return_value=AsyncIter([]))
    resp = client.delete("/api/consent/all?confirm=true")
    assert resp.status_code == 200
    assert resp.json()["found"] == 0 and resp.json()["status"] == "ok"

