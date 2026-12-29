"""Private snapshot contract. Only use business aliases and redacted text."""
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator, AwareDatetime, HttpUrl

IST = timezone(timedelta(hours=5, minutes=30))
Alias = Annotated[str, Field(pattern=r'^[A-Za-z][a-zA-Z0-9_-]{1,48}$')]
Count = Annotated[int, Field(ge=0, strict=True)]
Lang = Literal['en','te','hi']


class Record(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, str_max_length=2000)


class Business(Record):
    id: Alias
    kind: str
    city: str
    source: HttpUrl | None = None
    reps: Count = 0
    credit: StrictBool = False
    partner: StrictBool = False
    stage: Literal['research','launch','demo','booked','pilot','closed']='research'
    language: Lang='en'
    permission: Literal['none','demo','pilot','withdrawn']='none'
    inbound: AwareDatetime | None = None
    message: str=''
    replied: StrictBool=False
    followup: date | None=None
    reminder_done: StrictBool=False
    installed: date | None=None
    start: date | None=None
    first: date | None=None
    repeat: date | None=None
    blocker: str=''
    campaign: Alias | None=None
    assigned: date | None=None
    variant: Literal['A','B'] | None=None
    complete: StrictBool=False

    @model_validator(mode='after')
    def timeline(self):
        if self.stage=='pilot' and not self.start:
            raise ValueError('Pilot requires start')
        if self.start and self.stage not in ('pilot','closed'):
            raise ValueError('Unexpected pilot start')
        if self.first and (not self.start or self.first < self.start):
            raise ValueError('Invalid first check')
        if self.repeat and (not self.first or self.repeat<=self.first):
            raise ValueError('Invalid repeat')
        if sum(bool(x) for x in (self.campaign,self.assigned,self.variant)) not in (0,3):
            raise ValueError('Supply campaign, assigned and variant together')
        if self.assigned and self.start and self.start<self.assigned:
            raise ValueError('Assignment after pilot')
        return self


class Question(Record):
    id: Alias
    role: Literal['owner','driver','salesman']
    version: Alias
    language: Lang
    question: str = Field(min_length=2)


class Keyword(Record):
    query: str
    page: HttpUrl
    impressions: Count
    clicks: Count
    previous: Count=0


class Competitor(Record):
    name: Alias
    source: HttpUrl
    observation: str = Field(min_length=1)


class Service(Record):
    name: Alias
    status: int = Field(ge=0,le=599)
    errors: Count=0
    crashes: Count=0
    backup_ok: StrictBool | None=None


class Snapshot(Record):
    as_of: AwareDatetime
    sample: StrictBool
    businesses: list[Business]
    questions: list[Question]=[]
    search: list[Keyword]=[]
    competitors: list[Competitor]=[]
    services: list[Service]=[]
    campaign: Alias='route'
    slot: int=Field(ge=1,default=1)
    clip: Literal['cash','dues'] | None=None

    @property
    def day(self):
        return self.as_of.astimezone(IST).date()

    @model_validator(mode='after')
    def check(self):
        for rows,attr in [(self.businesses,'id'),(self.questions,'id'),
                          (self.competitors,'name'),(self.services,'name')]:
            keys = [getattr(x,attr).lower() for x in rows]
            if len(keys)!=len(set(keys)):
                raise ValueError('Duplicate alias or source')
        for b in self.businesses:
            if any(d and d>self.day for d in (b.installed,b.start,b.first,b.repeat,b.assigned)):
                raise ValueError('Future event')
            if b.inbound and b.inbound>self.as_of:
                raise ValueError('Future inbound')
        if any(x.clicks>x.impressions for x in self.search):
            raise ValueError('Clicks exceed impressions')
        return self
