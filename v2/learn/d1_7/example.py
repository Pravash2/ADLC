"""Run from v2/:  uv run python learn/d1_7/example.py"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, ValidationError


class Shop(BaseModel):
    kind: Literal["food", "books"]  # like the TS union "food" | "books"
    items: Annotated[list[str], Field(min_length=1)]  # like zod .array().min(1)


shops = {"ravi": Shop(kind="food", items=["tea"])}

print(shops.get("ravi"))
print(shops.get("nobody"))  # None, no error. shops["nobody"] would raise KeyError

try:
    Shop.model_validate({"kind": "toys", "items": []})
except ValidationError as e:
    print([(err["loc"], err["type"]) for err in e.errors()])
