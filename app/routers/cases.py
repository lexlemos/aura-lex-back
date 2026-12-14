"""
Router de Casos — CRUD completo para CaseItem no Neo4j.

Endpoints:
  GET    /cases              → lista todos os casos
  POST   /cases              → cria novo caso com nó raiz
  GET    /cases/{case_id}    → retorna um caso completo
  DELETE /cases/{case_id}    → remove caso e todo o grafo associado
"""

import uuid
from fastapi import APIRouter, HTTPException
from app.schemas import CaseItem, CreateCaseRequest, DeleteResponse, DecisionNode, ReferenceItem
from app.services import neo4j_client

router = APIRouter(prefix="/cases", tags=["cases"])


@router.get("", response_model=list[CaseItem])
def list_cases():
    """Retorna todos os casos cadastrados no banco."""
    return neo4j_client.get_all_cases()


@router.get("/{case_id}", response_model=CaseItem)
def get_case(case_id: str):
    """Retorna um caso específico com todos os nós e arestas."""
    case = neo4j_client.get_case_by_id(case_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Caso '{case_id}' não encontrado.")
    return case


@router.post("", response_model=CaseItem, status_code=201)
def create_case(body: CreateCaseRequest):
    """
    Cria um novo caso jurídico.
    Um nó raiz padrão é criado automaticamente.
    """
    case_id = f"case-{uuid.uuid4().hex[:12]}"
    root_node_id = f"node-root-{uuid.uuid4().hex[:12]}"

    root_node = DecisionNode(
        id=root_node_id,
        type="decision",
        title="Nó Inicial",
        description="Escreva no chat para criar novas hipóteses de decisão.",
        references=[
            ReferenceItem(
                id=f"ref-init-{uuid.uuid4().hex[:8]}",
                type="law",
                title="Art. 1º, Geral",
            )
        ],
    )

    return neo4j_client.create_case(case_id, body.title, root_node)


@router.delete("/{case_id}", response_model=DeleteResponse)
def delete_case(case_id: str):
    """Remove um caso e todo o grafo associado (nós, arestas, referências)."""
    case = neo4j_client.get_case_by_id(case_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Caso '{case_id}' não encontrado.")

    neo4j_client.delete_case(case_id)
    return DeleteResponse(ok=True, case_id=case_id)
