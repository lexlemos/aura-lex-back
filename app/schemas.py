from pydantic import BaseModel
from typing import Literal, Optional


# ---------------------------------------------------------------------------
# Entidades base — espelham as interfaces do store.ts do frontend
# ---------------------------------------------------------------------------

class ReferenceItem(BaseModel):
    id: str
    type: Literal["jurisprudence", "law", "doctrine"]
    title: str
    url: Optional[str] = None


class DecisionNode(BaseModel):
    id: str
    type: Literal["decision", "result"]
    title: str
    description: str
    references: list[ReferenceItem] = []


class Relationship(BaseModel):
    id: str
    source: str
    target: str
    label: Literal["SIM", "NÃO"]


class CaseItem(BaseModel):
    id: str
    title: str
    nodes: list[DecisionNode] = []
    edges: list[Relationship] = []


# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------

class CreateCaseRequest(BaseModel):
    title: str


class AnalyzeRequest(BaseModel):
    prompt: str
    parent_node_id: str


# ---------------------------------------------------------------------------
# Response bodies
# ---------------------------------------------------------------------------

class AnalyzeResponse(BaseModel):
    node: DecisionNode
    edge: Relationship


class DeleteResponse(BaseModel):
    ok: bool
    case_id: str
