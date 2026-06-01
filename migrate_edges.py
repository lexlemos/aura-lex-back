from app.services.neo4j_client import connect, get_driver

connect()

with get_driver().session() as s:
    # Migra arestas antigas com propriedade 'id' para 'edge_id'
    result = s.run("""
        MATCH ()-[r:LEADS_TO]->()
        WHERE r.edge_id IS NULL AND r.id IS NOT NULL
        SET r.edge_id = r.id
        REMOVE r.id
        RETURN count(r) AS migrated
    """).single()
    print(f"Arestas migradas (id -> edge_id): {result['migrated']}")

    # Arestas completamente sem ID
    result2 = s.run("""
        MATCH ()-[r:LEADS_TO]->()
        WHERE r.edge_id IS NULL
        SET r.edge_id = 'edge-' + randomUUID()
        RETURN count(r) AS fixed
    """).single()
    print(f"Arestas sem ID corrigidas: {result2['fixed']}")

print("Migracao concluida.")
