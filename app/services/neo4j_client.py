"""
Cliente Neo4j — singleton com todas as queries Cypher do Aura Lex.

Schema do grafo:
  (:Case   { id, title, created_at })
  (:LexNode { id, case_id, type, title, description })
  (:Reference { id, type, title, url })

  (:Case)-[:HAS_NODE]->(:LexNode)
  (:LexNode)-[:LEADS_TO { id, label }]->(:LexNode)
  (:LexNode)-[:CITES]->(:Reference)
"""

import os
from neo4j import GraphDatabase, Driver
from dotenv import load_dotenv
from app.schemas import CaseItem, DecisionNode, ReferenceItem, Relationship

load_dotenv()

# ---------------------------------------------------------------------------
# Instância global do driver (gerenciada pelo lifespan do FastAPI)
# ---------------------------------------------------------------------------

_driver: Driver | None = None


def get_driver() -> Driver:
    global _driver
    if _driver is None:
        raise RuntimeError("Driver Neo4j não foi inicializado. Chame connect() primeiro.")
    return _driver


def connect():
    global _driver
    uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    user = os.getenv("NEO4J_USER", "neo4j")
    password = os.getenv("NEO4J_PASS", "password")
    _driver = GraphDatabase.driver(uri, auth=(user, password))
    _driver.verify_connectivity()
    print(f"[OK] Neo4j conectado em {uri}")


def disconnect():
    global _driver
    if _driver:
        _driver.close()
        _driver = None
        print("[OK] Neo4j desconectado.")


# ---------------------------------------------------------------------------
# Helpers internos
# ---------------------------------------------------------------------------

def _to_dict(value):
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if hasattr(value, "items"):
        return dict(value.items())
    try:
        return dict(value)
    except Exception:
        return {}


def _record_to_case(case_record, nodes_records, edges_records) -> CaseItem:
    """Converte registros brutos do Neo4j em um CaseItem."""
    case_record = _to_dict(case_record)

    nodes: list[DecisionNode] = []
    for row in nodes_records:
        row = _to_dict(row)
        n = _to_dict(row.get("n"))

        # collect(ref) pode incluir None quando o OPTIONAL MATCH não encontra
        # referências — filtramos aqui antes de iterar
        refs_raw = [r for r in (row.get("refs") or []) if r is not None]
        references = []
        for r in refs_raw:
            ref = _to_dict(r)
            references.append(
                ReferenceItem(
                    id=ref.get("id", ""),
                    type=ref.get("type", "doctrine"),
                    title=ref.get("title", ""),
                    url=ref.get("url"),
                )
            )

        nodes.append(
            DecisionNode(
                id=n.get("id", ""),
                type=n.get("type", "decision"),
                title=n.get("title", ""),
                description=n.get("description", ""),
                references=references,
            )
        )


    edges: list[Relationship] = []
    for row in edges_records:
        row = _to_dict(row)
        edges.append(
            Relationship(
                # A propriedade é "edge_id" no Neo4j para evitar conflito
                # com o ID interno do elemento (element_id)
                id=row.get("edge_id", ""),
                source=row.get("source_id", ""),
                target=row.get("target_id", ""),
                label=row.get("edge_label", "SIM"),
            )
        )

    return CaseItem(
        id=case_record.get("id", ""),
        title=case_record.get("title", ""),
        nodes=nodes,
        edges=edges,
    )


# ---------------------------------------------------------------------------
# Queries públicas
# ---------------------------------------------------------------------------

def get_all_cases() -> list[CaseItem]:
    driver = get_driver()
    cases: list[CaseItem] = []

    with driver.session() as session:
        case_rows = session.run("MATCH (c:Case) RETURN c ORDER BY c.created_at").data()

        for row in case_rows:
            case_node = row["c"]
            case_id = case_node["id"]

            nodes_rows = session.run(
                """
                MATCH (c:Case {id: $case_id})-[:HAS_NODE]->(n:LexNode)
                OPTIONAL MATCH (n)-[:CITES]->(ref:Reference)
                RETURN n, collect(ref) AS refs
                """,
                case_id=case_id,
            ).data()

            edges_rows = session.run(
                """
                MATCH (c:Case {id: $case_id})-[:HAS_NODE]->(src:LexNode)
                MATCH (src)-[r:LEADS_TO]->(tgt:LexNode)
                RETURN r.edge_id AS edge_id, r.label AS edge_label,
                       src.id AS source_id, tgt.id AS target_id
                """,
                case_id=case_id,
            ).data()

            cases.append(_record_to_case(case_node, nodes_rows, edges_rows))

    return cases


def get_case_by_id(case_id: str) -> CaseItem | None:
    driver = get_driver()

    with driver.session() as session:
        case_row = session.run(
            "MATCH (c:Case {id: $id}) RETURN c", id=case_id
        ).single()

        if not case_row:
            return None

        nodes_rows = session.run(
            """
            MATCH (c:Case {id: $case_id})-[:HAS_NODE]->(n:LexNode)
            OPTIONAL MATCH (n)-[:CITES]->(ref:Reference)
            RETURN n, collect(ref) AS refs
            """,
            case_id=case_id,
        ).data()

        edges_rows = session.run(
            """
            MATCH (c:Case {id: $case_id})-[:HAS_NODE]->(src:LexNode)
            MATCH (src)-[r:LEADS_TO]->(tgt:LexNode)
            RETURN r.edge_id AS edge_id, r.label AS edge_label,
                   src.id AS source_id, tgt.id AS target_id
            """,
            case_id=case_id,
        ).data()

        return _record_to_case(case_row["c"], nodes_rows, edges_rows)


def create_case(case_id: str, title: str, root_node: DecisionNode) -> CaseItem:
    """Cria um (:Case) com um nó raiz (:LexNode) já conectado."""
    driver = get_driver()

    with driver.session() as session:
        # Criar o Case
        session.run(
            """
            CREATE (c:Case {
                id: $id,
                title: $title,
                created_at: datetime()
            })
            """,
            id=case_id,
            title=title,
        )

        # Criar o nó raiz e conectar ao Case
        _create_lex_node_tx(session, case_id, root_node)

    return get_case_by_id(case_id)


def delete_case(case_id: str) -> bool:
    """Remove o caso e todos os nós/arestas/referências ligados a ele."""
    driver = get_driver()

    with driver.session() as session:
        result = session.run(
            """
            MATCH (c:Case {id: $case_id})
            OPTIONAL MATCH (c)-[:HAS_NODE]->(n:LexNode)
            OPTIONAL MATCH (n)-[:CITES]->(ref:Reference)
            DETACH DELETE c, n, ref
            RETURN count(c) AS deleted
            """,
            case_id=case_id,
        ).single()

    return True


def add_node_to_case(
    case_id: str,
    node: DecisionNode,
    edge: Relationship,
) -> None:
    """Adiciona um novo LexNode ao grafo do caso e cria a aresta LEADS_TO."""
    driver = get_driver()

    with driver.session() as session:
        # Criar o nó e conectar ao Case
        _create_lex_node_tx(session, case_id, node)

        # Criar a aresta LEADS_TO entre o nó pai e o novo nó
        session.run(
            """
            MATCH (src:LexNode {id: $source_id})
            MATCH (tgt:LexNode {id: $target_id})
            CREATE (src)-[:LEADS_TO {edge_id: $edge_id, label: $label}]->(tgt)
            """,
            source_id=edge.source,
            target_id=edge.target,
            edge_id=edge.id,
            label=edge.label,
        )


# ---------------------------------------------------------------------------
# Helper interno de escrita de nó
# ---------------------------------------------------------------------------

def _create_lex_node_tx(session, case_id: str, node: DecisionNode):
    """Cria um :LexNode, suas :Reference e os relacionamentos no grafo."""
    session.run(
        """
        MATCH (c:Case {id: $case_id})
        CREATE (n:LexNode {
            id: $id,
            type: $type,
            title: $title,
            description: $description
        })
        CREATE (c)-[:HAS_NODE]->(n)
        """,
        case_id=case_id,
        id=node.id,
        type=node.type,
        title=node.title,
        description=node.description,
    )

    for ref in node.references:
        session.run(
            """
            MATCH (n:LexNode {id: $node_id})
            MERGE (ref:Reference {id: $ref_id})
            ON CREATE SET ref.type = $type, ref.title = $title, ref.url = $url
            CREATE (n)-[:CITES]->(ref)
            """,
            node_id=node.id,
            ref_id=ref.id,
            type=ref.type,
            title=ref.title,
            url=ref.url,
        )
