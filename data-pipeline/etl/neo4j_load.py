"""
Neo4j loader — knowledge graph
Charge les nœuds KnowledgePoint et les relations PREREQUISITE_OF dans Neo4j.
Idempotent : MERGE sur kp_id.
"""
from __future__ import annotations

import os
from .parsers import ParsedKnowledgeGraph

NEO4J_URI  = os.getenv("NEO4J_URI",      "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER",     "neo4j")
NEO4J_PASS = os.getenv("NEO4J_PASSWORD", "password")


def _driver():
    from neo4j import GraphDatabase
    return GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASS))


def load_knowledge_graph(g: ParsedKnowledgeGraph) -> dict:
    drv = _driver()
    n_nodes = n_edges = 0

    with drv.session() as session:
        # ── Nœuds ─────────────────────────────────────────────────────────────
        for node in g.nodes:
            session.run(
                """
                MERGE (k:KnowledgePoint {kp_id: $kp_id})
                SET k.kp_code         = $kp_id,
                    k.label           = $label,
                    k.domain_code     = $domain_code,
                    k.domain_name     = $domain_name,
                    k.cognitive_level = $cognitive_level,
                    k.description     = $description
                """,
                kp_id=node.kp_id,
                label=node.label,
                domain_code=node.domain_code,
                domain_name=node.domain_name,
                cognitive_level=node.cognitive_level,
                description=node.description,
            )
            n_nodes += 1

        # ── Relations ──────────────────────────────────────────────────────────
        for edge in g.edges:
            session.run(
                """
                MATCH (a:KnowledgePoint {kp_id: $from_kp})
                MATCH (b:KnowledgePoint {kp_id: $to_kp})
                MERGE (a)-[r:PREREQUISITE_OF]->(b)
                SET r.strength     = $strength,
                    r.cross_domain = $cross_domain
                """,
                from_kp=edge.from_kp,
                to_kp=edge.to_kp,
                strength=edge.strength,
                cross_domain=edge.cross_domain,
            )
            n_edges += 1

    drv.close()
    return {"nodes": n_nodes, "edges": n_edges}
