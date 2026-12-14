"""
Script de seed — popula o Neo4j com os 2 casos de mock do frontend.

Uso:
  python seed.py

Precisa que o .env esteja configurado com NEO4J_URI, NEO4J_USER, NEO4J_PASS.
"""

from app.services.neo4j_client import connect, disconnect, create_case, add_node_to_case, get_all_cases
from app.schemas import DecisionNode, ReferenceItem, Relationship


# ---------------------------------------------------------------------------
# Dados — espelham o defaultCases do store.ts do frontend
# ---------------------------------------------------------------------------

CASES_SEED = [
    {
        "id": "case-1",
        "title": "Recurso Ordinário Trabalhista",
        "nodes": [
            DecisionNode(
                id="node-root",
                type="decision",
                title="Admissibilidade Recursal",
                description="O recurso ordinário foi protocolado dentro do prazo de 8 dias úteis?",
                references=[
                    ReferenceItem(id="ref-1", type="law", title="Art. 895, CLT",
                                  url="https://www.jusbrasil.com.br/topicos/10714774/artigo-895-da-consolidacao-das-leis-do-trabalho-decreto-lei-n-5452-de-01-de-maio-de-1943"),
                    ReferenceItem(id="ref-2", type="doctrine", title="Teoria da Recorribilidade Trabalhista"),
                ],
            ),
            DecisionNode(
                id="node-preparo",
                type="decision",
                title="Preparo Efetuado",
                description="As custas processuais e o depósito recursal foram devidamente pagos e comprovados?",
                references=[
                    ReferenceItem(id="ref-3", type="jurisprudence", title="Súmula 245, TST",
                                  url="https://www.jusbrasil.com.br/jurisprudencia/sumulas/tst/sumula-245"),
                ],
            ),
            DecisionNode(
                id="node-intempestivo",
                type="result",
                title="Recurso Intempestivo",
                description="Extinção do processo sem resolução do mérito por intempestividade.",
                references=[
                    ReferenceItem(id="ref-4", type="law", title="Art. 932, III, CPC",
                                  url="https://www.jusbrasil.com.br/topicos/28892497/artigo-932-da-lei-n-13105-de-16-de-marco-de-2015"),
                ],
            ),
            DecisionNode(
                id="node-vinculo",
                type="decision",
                title="Vínculo Empregatício",
                description="Ficou caracterizada a subordinação, habitualidade, onerosidade e pessoalidade?",
                references=[
                    ReferenceItem(id="ref-5", type="law", title="Art. 3º, CLT",
                                  url="https://www.jusbrasil.com.br/topicos/10729780/artigo-3-da-consolidacao-das-leis-do-trabalho-decreto-lei-n-5452-de-01-de-maio-de-1943"),
                    ReferenceItem(id="ref-6", type="doctrine", title="Curso de Trabalho - M. Godinho"),
                ],
            ),
            DecisionNode(
                id="node-deserto",
                type="result",
                title="Recurso Deserto",
                description="Não conhecimento do recurso ordinário por deserção do preparo.",
                references=[
                    ReferenceItem(id="ref-7", type="jurisprudence", title="Súmula 128, TST",
                                  url="https://www.jusbrasil.com.br/jurisprudencia/sumulas/tst/sumula-128"),
                ],
            ),
            DecisionNode(
                id="node-procedente",
                type="result",
                title="Sentença Mantida",
                description="Manutenção do reconhecimento do vínculo empregatício em segunda instância.",
                references=[
                    ReferenceItem(id="ref-8", type="jurisprudence", title="Acórdão Regional, TRT"),
                ],
            ),
            DecisionNode(
                id="node-improcedente",
                type="result",
                title="Sentença Reformada",
                description="Afastamento do vínculo por ausência de prova de subordinação.",
                references=[
                    ReferenceItem(id="ref-9", type="jurisprudence", title="Precedente Subordinação, TRT"),
                ],
            ),
        ],
        "edges": [
            Relationship(id="e1", source="node-root", target="node-preparo", label="SIM"),
            Relationship(id="e2", source="node-root", target="node-intempestivo", label="NÃO"),
            Relationship(id="e3", source="node-preparo", target="node-vinculo", label="SIM"),
            Relationship(id="e4", source="node-preparo", target="node-deserto", label="NÃO"),
            Relationship(id="e5", source="node-vinculo", target="node-procedente", label="SIM"),
            Relationship(id="e6", source="node-vinculo", target="node-improcedente", label="NÃO"),
        ],
    },
    {
        "id": "case-2",
        "title": "Indenização por Danos Morais",
        "nodes": [
            DecisionNode(
                id="node-root-2",
                type="decision",
                title="Ato Ilícito",
                description="Houve conduta ilícita, culposa ou dolosa do réu?",
                references=[
                    ReferenceItem(id="ref-2-1", type="law", title="Art. 186, CC",
                                  url="https://www.jusbrasil.com.br/topicos/10718503/artigo-186-da-lei-n-10406-de-10-de-janeiro-de-2002"),
                ],
            ),
            DecisionNode(
                id="node-dano-2",
                type="decision",
                title="Dano Comprovado",
                description="A vítima sofreu efetivo abalo psicológico ou ofensa aos direitos de personalidade?",
                references=[
                    ReferenceItem(id="ref-2-2", type="law", title="Art. 5º, V, CF/88",
                                  url="https://www.jusbrasil.com.br/topicos/10647895/artigo-5-da-constituicao-federal-de-1988"),
                ],
            ),
            DecisionNode(
                id="node-sem-ato-2",
                type="result",
                title="Ausência de Conduta",
                description="Improcedência. A conduta do réu estava no exercício regular de um direito.",
                references=[
                    ReferenceItem(id="ref-2-3", type="law", title="Art. 188, I, CC",
                                  url="https://www.jusbrasil.com.br/topicos/10718302/artigo-188-da-lei-n-10406-de-10-de-janeiro-de-2002"),
                ],
            ),
            DecisionNode(
                id="node-nexo-2",
                type="decision",
                title="Nexo Causal",
                description="Existe relação direta de causa e efeito entre o ato ilícito e o dano?",
                references=[
                    ReferenceItem(id="ref-2-4", type="law", title="Art. 403, CC",
                                  url="https://www.jusbrasil.com.br/topicos/10708682/artigo-403-da-lei-n-10406-de-10-de-janeiro-de-2002"),
                ],
            ),
            DecisionNode(
                id="node-sem-dano-2",
                type="result",
                title="Ausência de Dano",
                description="Improcedência. Mero dissabor cotidiano não gera direito a indenização moral.",
                references=[
                    ReferenceItem(id="ref-2-5", type="jurisprudence", title="Inadimplemento Contratual, STJ"),
                ],
            ),
            DecisionNode(
                id="node-indenizar-2",
                type="result",
                title="Dever de Indenizar",
                description="Procedência da ação com arbitramento do quantum indenizatório.",
                references=[
                    ReferenceItem(id="ref-2-6", type="law", title="Art. 927, CC",
                                  url="https://www.jusbrasil.com.br/topicos/10675662/artigo-927-da-lei-n-10406-de-10-de-janeiro-de-2002"),
                ],
            ),
            DecisionNode(
                id="node-sem-nexo-2",
                type="result",
                title="Ausência de Responsabilidade",
                description="Improcedência. Ocorrência de culpa exclusiva da vítima ou de força maior.",
                references=[
                    ReferenceItem(id="ref-2-7", type="doctrine", title="Responsabilidade Civil - S. Venosa"),
                ],
            ),
        ],
        "edges": [
            Relationship(id="e2-1", source="node-root-2", target="node-dano-2", label="SIM"),
            Relationship(id="e2-2", source="node-root-2", target="node-sem-ato-2", label="NÃO"),
            Relationship(id="e2-3", source="node-dano-2", target="node-nexo-2", label="SIM"),
            Relationship(id="e2-4", source="node-dano-2", target="node-sem-dano-2", label="NÃO"),
            Relationship(id="e2-5", source="node-nexo-2", target="node-indenizar-2", label="SIM"),
            Relationship(id="e2-6", source="node-nexo-2", target="node-sem-nexo-2", label="NÃO"),
        ],
    },
]


# ---------------------------------------------------------------------------
# Execução
# ---------------------------------------------------------------------------

def run_seed():
    print("🌱 Iniciando seed do Neo4j...")
    connect()

    # Verificar se já existem dados
    existing = get_all_cases()
    existing_ids = {c.id for c in existing}

    for case_data in CASES_SEED:
        if case_data["id"] in existing_ids:
            print(f"  ⏭️  Caso '{case_data['title']}' já existe, pulando.")
            continue

        nodes: list[DecisionNode] = case_data["nodes"]
        edges: list[Relationship] = case_data["edges"]

        # Criar o caso com o primeiro nó como raiz
        print(f"  📁 Criando caso: {case_data['title']}")
        create_case(case_data["id"], case_data["title"], nodes[0])

        # Adicionar os nós restantes (sem arestas ainda)
        for node in nodes[1:]:
            from app.services.neo4j_client import _create_lex_node_tx, get_driver
            with get_driver().session() as session:
                _create_lex_node_tx(session, case_data["id"], node)

        # Adicionar as arestas
        from neo4j import GraphDatabase
        from app.services.neo4j_client import get_driver
        with get_driver().session() as session:
            for edge in edges:
                session.run(
                    """
                    MATCH (src:LexNode {id: $source_id})
                    MATCH (tgt:LexNode {id: $target_id})
                    MERGE (src)-[:LEADS_TO {id: $edge_id, label: $label}]->(tgt)
                    """,
                    source_id=edge.source,
                    target_id=edge.target,
                    edge_id=edge.id,
                    label=edge.label,
                )

        print(f"  ✅ Caso '{case_data['title']}' criado com {len(nodes)} nós e {len(edges)} arestas.")

    disconnect()
    print("🎉 Seed concluído!")


if __name__ == "__main__":
    run_seed()
