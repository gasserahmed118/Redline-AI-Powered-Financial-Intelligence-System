from enum import StrEnum
from typing import Any, Generic, Literal, TypeVar
from pydantic import BaseModel, Field
from app.schemas.citations import Citation
T=TypeVar("T")
class NumericEvidenceState(StrEnum):
    xbrl_verified="xbrl_verified"
    inline_xbrl_verified="inline_xbrl_verified"
    source_supported="source_supported"
    unverified="unverified"
    conflicting="conflicting"
class TaintedValue(BaseModel,Generic[T]):
    value:T
    tainted:bool=True
    source:str|None=None
class Finding(BaseModel):
    analyst_id:str
    claim:str
    materiality:Literal["low","medium","high","critical"]="medium"
    citations:list[Citation]=Field(default_factory=list)
    numbers:dict[str,Any]=Field(default_factory=dict)
    tainted:bool=False
    raw:dict[str,Any]=Field(default_factory=dict)
class Plan(BaseModel):
    objective:str
    companies:list[str]=Field(default_factory=list)
    sources:list[Literal["edgar","federal_register","upload"]]=Field(default_factory=lambda:["edgar"])
    steps:list[str]=Field(default_factory=list)
    model:str|None=None
class BriefingClaim(BaseModel):
    text:str
    citations:list[Citation]=Field(default_factory=list)
    numeric_state:NumericEvidenceState=NumericEvidenceState.unverified
    critic_status:Literal["pending","accepted","rejected","needs_citation"]="pending"
class ActionPayload(BaseModel):
    action_type:Literal["email","sheet","report"]
    to:list[str]=Field(default_factory=list)
    subject:str|None=None
    body:str|None=None
    rows:list[dict[str,Any]]=Field(default_factory=list)
    report_markdown:str|None=None
    metadata:dict[str,Any]=Field(default_factory=dict)
