"""
Router de Análise de IA — transforma prompts jurídicos em nós do grafo.

Endpoints:
  POST /cases/{case_id}/analyze
    Body:     { prompt: str, parent_node_id: str }
    Response: { node: DecisionNode, edge: Relationship }
"""

import uuid
from fastapi import APIRouter, HTTPException
from app.schemas import AnalyzeRequest, AnalyzeResponse, Relationship
from app.services import neo4j_client, ai_pipeline

router = APIRouter(prefix="/cases", tags=["analyze"])


@router.post("/{case_id}/analyze", response_model=AnalyzeResponse)
async def analyze_case(case_id: str, body: AnalyzeRequest):
    """
    Analisa um prompt jurídico e adiciona o resultado ao grafo do caso.

    1. Verifica se o caso existe
    2. Verifica se o nó pai existe no caso
    3. Chama o pipeline de IA para gerar o novo nó
    4. Cria a aresta (LEADS_TO) entre pai e filho
    5. Persiste tudo no Neo4j
    6. Retorna { node, edge } para o front atualizar o grafo local
    """
    # Verificar se o caso existe
    case = neo4j_client.get_case_by_id(case_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Caso '{case_id}' não encontrado.")

    # Verificar se o nó pai existe dentro do caso
    parent_ids = {n.id for n in case.nodes}
    if body.parent_node_id not in parent_ids:
        raise HTTPException(
            status_code=404,
            detail=f"Nó pai '{body.parent_node_id}' não encontrado no caso '{case_id}'.",
        )

    # Analisar o prompt com IA
    new_node = await ai_pipeline.analyze_legal_prompt(body.prompt)

    # Determinar label da aresta (SIM/NÃO) com base no prompt
    lower_prompt = body.prompt.lower()
    is_negative = any(
        kw in lower_prompt
        for kw in ("não", "nao", "improcedente", "deserto", "intempestivo", "ausência")
    )
    edge_label = "NÃO" if is_negative else "SIM"

    # Criar a aresta
    new_edge = Relationship(
        id=f"edge-{uuid.uuid4().hex[:12]}",
        source=body.parent_node_id,
        target=new_node.id,
        label=edge_label,
    )

    # Persistir no Neo4j
    neo4j_client.add_node_to_case(case_id, new_node, new_edge)

    return AnalyzeResponse(node=new_node, edge=new_edge)
