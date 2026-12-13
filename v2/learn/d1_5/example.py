"""Run from v2/:  uv run python learn/d1_5/example.py"""

from decimal import Decimal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator


class Order(BaseModel):
    model_config = ConfigDict(extra="forbid")  # unknown keys are errors (zod .strict())

    price: Decimal
    budget: Decimal

    @model_validator(mode="after")  # a decorator: Pydantic calls it once all fields are valid
    def within_budget(self) -> "Order":
        if self.price > self.budget:
            raise ValueError("price is over budget")
        return self


for text in ('{price: "1.10", budget: "2"}', "{price: 1, budgit: 2}", "{price: 3, budget: 2}"):
    try:
        print("OK  ", Order.model_validate(yaml.safe_load(text)))
    except ValidationError as e:
        print("FAIL", [(err["loc"], err["type"]) for err in e.errors()])
