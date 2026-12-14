from pydantic import BaseModel, Field


class GetTicketByNumber(BaseModel):
    ticket_number: str = Field(...,max_length=15)