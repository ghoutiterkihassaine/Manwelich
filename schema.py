"""The fixed structure every procedure must follow."""
from pydantic import BaseModel, Field


class RequiredDocument(BaseModel):
    name: str
    original_or_copy: str | None = None  # "original", "copy", "both"...
    notes: str | None = None             # validity, légalisé, number of copies...


class Procedure(BaseModel):
    title: str | None = None
    administration: str | None = None    # APC, daira, Actel, CNAS...
    required_documents: list[RequiredDocument] = Field(default_factory=list)
    who_must_be_present: str | None = None
    fees: str | None = None
    processing_time: str | None = None
    available_online: bool | None = None
    online_link: str | None = None
    steps: list[str] = Field(default_factory=list)