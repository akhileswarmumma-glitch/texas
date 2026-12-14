from pydantic import BaseModel, Field

from models.chat_model import ID_PATTERN


class ButtonRequest(BaseModel):
    cache_hit: str = Field(..., min_length=1, max_length=32)
    conversation_id: str = Field(..., min_length=1, max_length=128, pattern=ID_PATTERN)
    interaction_id: str = Field(..., min_length=1, max_length=128)
    previous_response_id: str = Field(..., max_length=128, pattern=ID_PATTERN)
    check_consent: bool
    user_message: str = Field(..., min_length=1, max_length=4000)
    user_selected_language: str = Field(..., min_length=2, max_length=10)