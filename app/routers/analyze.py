"""
Router de Análise de IA — transforma prompts jurídicos em nós do grafo.

Endpoints:
  POST /cases/{case_id}/analyze
    Body:     { prompt: str, parent_node_id: str }
    Response: { node: DecisionNode, edge: Relationship }
"""

import uuid
import asyncio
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

    # Recuperar contexto jurídico externo (RAG) antes de enviar à LLM
    rag_context = await _retrieve_external_legal_context(body.prompt, case_context)

    combined_context = case_context
    if rag_context:
        combined_context = f"{case_context}\n\nContexto recuperado (RAG):\n{rag_context}"

    new_node = await ai_pipeline.analyze_legal_prompt(
        body.prompt,
        context=combined_context,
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
    node_by_id = {node.id: node for node in case.nodes}
    parent_node = node_by_id.get(parent_node_id)
    if parent_node is None:
        return f"Caso: {case.title}"

    predecessor_map: dict[str, list[str]] = {}
    for edge in case.edges:
        predecessor_map.setdefault(edge.target, []).append(edge.source)

    path_nodes: list[DecisionNode] = []
    current_id = parent_node_id
    visited: set[str] = set()
    while current_id in predecessor_map and current_id not in visited:
        sources = predecessor_map[current_id]
        source_id = sources[0]
        if source_id in visited:
            break
        source_node = node_by_id.get(source_id)
        if source_node is None:
            break
        path_nodes.insert(0, source_node)
        visited.add(current_id)
        current_id = source_id

    lines = [
        f"Caso: {case.title}",
        "Contexto do caminho de decisão até o nó pai:",
    ]

    for node in path_nodes + [parent_node]:
        prefix = "Nó pai selecionado" if node.id == parent_node_id else "Nó ancestral"
        lines.append(_format_node_context(prefix, node))

        child_ids = {
            edge.target
            for edge in case.edges
            if edge.source == node.id
        }
        children = [node_by_id[nid] for nid in child_ids if nid in node_by_id]
        if children:
            lines.append("Nós filhos existentes:")
            lines.extend(_format_node_context("-", child) for child in children[:3])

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


async def _retrieve_external_legal_context(prompt: str, node_history: str) -> str:
    """
    Mock RAG retriever: in production this should call an external legal search
    (ex: Jusbrasil, LexML, Diarios oficiais). For now, return a simulated
    jurisprudence ementa related to damages as plain text.
    """
    # Simulate asynchronous I/O/latency
    await asyncio.sleep(0)

    # Basic heuristic mock based on prompt keywords
    lower = (prompt or "").lower()
    if "danos" in lower or "indeniza" in lower:
        return (
            "Ementa (simulada): Responsabilidade civil por danos materiais e morais. "
            "A jurisprudência aponta entendimento de que a prova do nexo causal e do dano é essencial; "
            "a ausência de fundamentação documental pode afastar o dever de indenizar."
        )

    # Default mock context
    return (
        "Ementa (simulada): Questão processual genérica relacionada ao mérito. "
        "Considere verificar dispositivos legais aplicáveis e precedentes vinculantes."
    )
