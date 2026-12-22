"""Cost estimates from a price table that the user supplies (spec §9).

No prices ship with the code: they change, and an outdated built-in figure would
look reliable when it is not. A cost is estimated only when the table lists the
exact provider and served model, prices every kind of token the provider reported,
and the input and output token counts are known. Anything else is ``None``
(unknown), never zero.

The file is JSON::

    {
      "version": "2026-12-22",
      "currency": "USD",
      "models": [
        {"provider": "anthropic", "model": "<model id>",
         "input_per_million": 1.0, "output_per_million": 5.0,
         "cache_read_per_million": 0.1, "cache_write_per_million": 1.25}
      ]
    }
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.ai.types import Usage

logger = logging.getLogger(__name__)

MAX_PRICE_TABLE_BYTES = 1_000_000
# Providers whose reported input_tokens already include cache-read tokens. For the
# others (Anthropic, the fake provider) cache reads and writes are reported apart.
_CACHE_READ_INCLUDED_IN_INPUT = frozenset({"openai"})
_MILLION = Decimal(1_000_000)


class ModelPrice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=50)
    model: str = Field(min_length=1, max_length=200)
    input_per_million: Decimal = Field(ge=0)
    output_per_million: Decimal = Field(ge=0)
    cache_read_per_million: Decimal | None = Field(default=None, ge=0)
    cache_write_per_million: Decimal | None = Field(default=None, ge=0)


class PriceTable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = Field(min_length=1, max_length=100)
    currency: str = Field(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    models: list[ModelPrice]

    @model_validator(mode="after")
    def _unique(self) -> PriceTable:
        keys = [(m.provider, m.model) for m in self.models]
        if len(keys) != len(set(keys)):
            raise ValueError("each provider and model may appear only once")
        return self

    def price_for(self, provider: str, model: str) -> ModelPrice | None:
        return next((m for m in self.models if m.provider == provider and m.model == model), None)


@dataclass(frozen=True)
class CostEstimate:
    amount: float
    currency: str
    price_table_version: str


def load_price_table(path: Path) -> PriceTable:
    """Read and validate a price table. Raises ``ValueError`` with a plain reason."""
    try:
        if path.stat().st_size > MAX_PRICE_TABLE_BYTES:
            raise ValueError("the price table file is larger than 1 MB")
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"the price table file cannot be read ({exc.strerror})") from None
    except json.JSONDecodeError as exc:
        raise ValueError(f"the price table is not valid JSON (line {exc.lineno})") from None
    try:
        return PriceTable.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"]) or "file"
        raise ValueError(f"the price table is invalid at {where}: {first['msg']}") from None


def estimate_cost(
    table: PriceTable | None, provider: str, model: str | None, usage: Usage
) -> CostEstimate | None:
    """The estimated cost of one request, or ``None`` when it cannot be known."""
    if table is None or model is None:
        return None
    price = table.price_for(provider, model)
    if price is None or usage.input_tokens is None or usage.output_tokens is None:
        return None
    cache_read = usage.cache_read_input_tokens or 0
    cache_write = usage.cache_write_input_tokens or 0
    if (cache_read and price.cache_read_per_million is None) or (
        cache_write and price.cache_write_per_million is None
    ):
        return None  # the provider billed tokens the table has no price for
    uncached_input = usage.input_tokens
    if provider in _CACHE_READ_INCLUDED_IN_INPUT:
        uncached_input -= cache_read
        if uncached_input < 0:
            return None  # inconsistent usage report
    total = (
        uncached_input * price.input_per_million
        + usage.output_tokens * price.output_per_million
        + cache_read * (price.cache_read_per_million or 0)
        + cache_write * (price.cache_write_per_million or 0)
    ) / _MILLION
    return CostEstimate(
        amount=float(round(total, 8)),
        currency=table.currency,
        price_table_version=table.version,
    )
