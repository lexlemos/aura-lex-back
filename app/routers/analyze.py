"""
Router de Análise de IA — transforma prompts jurídicos em nós do grafo.

Endpoints:
  POST /cases/{case_id}/analyze
    Body:     { prompt: str, parent_node_id: str }
    Response: { node: DecisionNode, edge: Relationship }
"""

import uuid
from fastapi import APIRouter, HTTPException
from app.schemas import AnalyzeRequest, AnalyzeResponse, CaseItem, DecisionNode, Relationship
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

    # Analisar o prompt com IA usando o contexto do caso/grafo atual
    case_context = _build_case_context(case, body.parent_node_id)
    new_node = await ai_pipeline.analyze_legal_prompt(
        body.prompt,
        context=case_context,
    )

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


def _build_case_context(case: CaseItem, parent_node_id: str) -> str:
    parent_node = next(
        (node for node in case.nodes if node.id == parent_node_id),
        None,
    )
    if parent_node is None:
        return f"Caso: {case.title}"

    lines = [
        f"Caso: {case.title}",
        _format_node_context("Nó pai selecionado", parent_node),
    ]

    child_ids = {
        edge.target
        for edge in case.edges
        if edge.source == parent_node_id
    }
    children = [node for node in case.nodes if node.id in child_ids]
    if children:
        lines.append("Nós filhos já existentes:")
        lines.extend(_format_node_context("-", child) for child in children[:5])

    return "\n".join(lines)


def _format_node_context(prefix: str, node: DecisionNode) -> str:
    lines = [
        f"{prefix}: {node.title} ({node.type})",
        f"Descrição: {node.description}",
    ]

    if node.references:
        references = []
        for ref in node.references[:3]:
            url = f" - {ref.url}" if ref.url else ""
            references.append(f"{ref.type}: {ref.title}{url}")
        lines.append("Referências: " + "; ".join(references))

    return "\n".join(lines)
