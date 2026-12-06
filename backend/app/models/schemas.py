from typing import Any
from uuid import UUID
from pydantic import BaseModel, Field

class BusinessProfile(BaseModel):
    business_id: UUID | None = None
    category_id: str
    profile: dict[str, Any]

class QueryRequest(BaseModel):
    business_id: UUID
    question: str = Field(min_length=1, max_length=2000)
