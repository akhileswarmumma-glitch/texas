"""
models/consent_model.py
-----------------------
Request / response models of the consent endpoints (router/consent.py). Plain models, no validators:
the tool value of /verify is normalised and checked inside the route.
"""
from typing import List, Optional

from pydantic import BaseModel, Field


class ConsentVerifyRequest(BaseModel):
    tool: str = Field(..., description='"snow" or "ai-search"')


class ConsentVerifyResponse(BaseModel):
    tool: str                # what was sent: "snow" | "ai-search"
    tool_name: str           # the tool name that is checked and stored in Cosmos (VITE_..._TOOL)
    agent_name: str
    consent_required: bool
    consent_link: Optional[str] = None
    source: str
    checked_at: str
    cosmos_updated: bool


class ConsentCheckResponse(BaseModel):
    missing_tools: List[str]     # subset of ["snow", "ai-search"]; empty = consent present for both


class ConsentIdentity(BaseModel):
    user_oid: str
    upn: Optional[str] = None
    foundry_token: str
