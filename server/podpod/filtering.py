"""Which episodes of a podcast to leave out of the stack."""

import unicodedata
from typing import Annotated

import pydantic

Words = Annotated[str, pydantic.StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Seconds = Annotated[int, pydantic.Field(ge=0, le=7 * 86400)]


class Filters(pydantic.BaseModel):
    """An episode has to pass all of them."""

    only: Annotated[list[Words], pydantic.Field(max_length=50)] = []  # the title contains one of these
    skip: Annotated[list[Words], pydantic.Field(max_length=50)] = []  # the title contains none of these
    min_duration_s: Seconds | None = None
    max_duration_s: Seconds | None = None

    def leave_out(self, title: str, duration_s: int | None) -> bool:
        """An episode of unknown duration passes the duration filters."""
        name = _plain(title)
        return (
            (bool(self.only) and not any(_plain(words) in name for words in self.only))
            or any(_plain(words) in name for words in self.skip)
            or (duration_s is not None and duration_s < (self.min_duration_s or 0))
            or (
                duration_s is not None
                and self.max_duration_s is not None
                and duration_s > self.max_duration_s
            )
        )


def _plain(text: str) -> str:
    """Without case or accents."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))
