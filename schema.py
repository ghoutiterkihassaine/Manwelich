"""The fixed structure every procedure must follow.

Owner: B (Extractor). A and C depend on this file, so change it only after telling the team.
The text in each description is sent to the model, so it also works as instructions.
"""
from pydantic import BaseModel, Field

SCHEMA_VERSION = 2  # increase it whenever a field is added, removed or renamed


class RequiredDocument(BaseModel):
    name: str = Field(description="Name of the document, in the original language of the page")
    original_or_copy: str | None = Field(
        default=None, description='"original", "copy" or "both", only if the text says so'
    )
    copies: int | None = Field(
        default=None, description="Number of copies required, only if the text gives a number"
    )
    notes: str | None = Field(
        default=None, description="Conditions: validity period, légalisé, who must sign, etc."
    )
    source_quote: str | None = Field(
        default=None,
        description="The exact sentence or line of the page text that mentions this document, copied word for word",
    )


class Procedure(BaseModel):
    title: str | None = Field(default=None, description="Name of the procedure")
    administration: str | None = Field(default=None, description="APC, daira, Actel, CNAS, ministry...")
    required_documents: list[RequiredDocument] = Field(default_factory=list)
    who_must_be_present: str | None = Field(
        default=None, description="Who must come in person (applicant, father, legal guardian...)"
    )
    fees: str | None = Field(default=None, description="Fees and stamps, with the amounts written in the text")
    processing_time: str | None = Field(default=None, description="How long the procedure takes")
    available_online: bool | None = Field(
        default=None, description="true only if the text says it can be done online"
    )
    online_link: str | None = Field(
        default=None, description="A URL, only if that exact URL is written in the text"
    )
    steps: list[str] = Field(default_factory=list, description="The steps, in order")
    special_cases: list[str] = Field(
        default_factory=list,
        description="Exceptions written in the text: minors, renewal, lost or stolen documents, residents abroad",
    )
