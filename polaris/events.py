from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field

Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,60}$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Line(Input):
    sku: Identifier
    item: str = Field(pattern=r"^[一-龥A-Za-z0-9 -]{1,64}$")
    supplier: Identifier
    ordered: int = Field(gt=0, le=10**8)
    available: int = Field(ge=0, le=10**8)
    pack: int = Field(gt=0, le=10**6)
    unit: Literal["套", "个", "件"]

    def describe(self):
        gap = self.ordered - self.available
        packs = (gap + self.pack - 1) // self.pack
        total = f"{packs * self.pack} {self.unit}"
        if self.pack > 1:
            total = f"{packs} 件，共 {total}，每件 {self.pack} {self.unit}"
        return f"{self.item} {total}。"


class Cancellation(Input):
    order_id: Identifier


class Purchase(Cancellation):
    revision: int = Field(gt=0, le=10**9)
    sold: bool
    confirmed: bool
    cancelled: bool
    lines: list[Line] = Field(min_length=1, max_length=100)


class Message(Input):
    text: str = Field(min_length=1, max_length=1024)
    room: Identifier
    channel: Literal["wecom", "qianniu"]
    sender: Literal["owner", "customer", "staff", "self", "stranger"]
    mention: bool


class Timeout(Input):
    room: Identifier
    deadline: int


class Schedule(Input):
    day: str
    at: str


EVENTS = {
    "sales.created": Cancellation,
    "purchase.required": Purchase,
    "sales.cancelled": Cancellation,
    "customer.message": Message,
    "timer.expired": Timeout,
    "schedule.daily": Schedule,
}


class Frame(TypedDict, total=False):
    kind: str
    key: str
    body: dict
    event: Input
    skills: list[str]
    reason: str
    digest: str
    replay: bool
