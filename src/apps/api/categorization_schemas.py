"""Product-facing deterministic categorization-rule schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .models.models import CategorizationRuleKind


class CategorizationRuleCreateV1(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    kind: CategorizationRuleKind
    contains_text: str = Field(min_length=1, max_length=255)
    account_id: int
    priority: int = Field(default=100, ge=0, le=10000)

    @field_validator("name", "contains_text")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return value.strip()


class CategorizationRuleUpdateV1(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    account_id: int | None = None
    priority: int | None = Field(default=None, ge=0, le=10000)
    is_active: bool | None = None


class CategorizationRuleReadV1(BaseModel):
    id: int
    name: str
    kind: CategorizationRuleKind
    contains_text: str
    account_id: int
    priority: int
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class CategorizationSuggestionV1(BaseModel):
    matched: bool
    rule: CategorizationRuleReadV1 | None = None
