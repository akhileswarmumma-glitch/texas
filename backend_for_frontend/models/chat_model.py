from pydantic import BaseModel, Field

# F11: bound inputs before they are forwarded to the text backend.
# IDs: letters, digits, underscore, hyphen (covers UUIDs and Foundry "resp_..." IDs).
ID_PATTERN = r"^[A-Za-z0-9_\-]*$"

class ChatRequest(BaseModel):
    check_consent: bool = False
    user_message: str = Field(..., min_length=1, max_length=4000)
    user_selected_language: str = Field(default="en", min_length=2, max_length=10)
    previous_response_id: str = Field(..., max_length=128, pattern=ID_PATTERN)
    conversation_id: str = Field(..., min_length=1, max_length=128, pattern=ID_PATTERN)
    interaction_id: str | None = None
    cache_hit: str = "miss"
    