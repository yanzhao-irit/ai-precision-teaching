"""
GraphRepository — Neo4j queries for knowledge graph.
Schema: (KnowledgePoint {kp_id, kp_code, label, domain_code, domain_name,
                          cognitive_level, description})
        -[:PREREQUISITE_OF {strength, cross_domain}]->

All methods degrade gracefully to [] when Neo4j is unavailable.
"""
from __future__ import annotations


class GraphRepository:
    def __init__(self, driver):
        self.driver = driver

    async def _run(self, query: str, **params) -> list[dict]:
        if self.driver is None:
            return []
        try:
            async with self.driver.session() as session:
                result = await session.run(query, **params)
                return [r.data() async for r in result]
        except Exception:
            return []

    # ── Prerequisite traversal ────────────────────────────────────────────────

    async def prerequisites_of_kp(self, kp_code: str, max_depth: int = 3) -> list[dict]:
        """Return prerequisite chain for a KP (matched by kp_code OR kp_id OR label)."""
        rows = await self._run(
            f"""
            MATCH (target:KnowledgePoint)
            WHERE target.kp_code = $kp OR target.kp_id = $kp OR target.label = $kp
            MATCH p=(pre:KnowledgePoint)-[:PREREQUISITE_OF*1..{int(max_depth)}]->(target)
            WITH pre, min(length(p)) AS distance
            RETURN pre.kp_id   AS id,
                   pre.kp_code AS kp_code,
                   pre.label   AS label,
                   pre.label   AS label_cn,
                   pre.domain_code AS domain_code,
                   pre.cognitive_level AS cognitive_level,
                   distance
            ORDER BY distance
            """,
            kp=kp_code,
        )
        return rows

    async def successors_of_kp(self, kp_code: str, max_depth: int = 3) -> list[dict]:
        """KPs that depend on the given KP (useful for impact analysis)."""
        rows = await self._run(
            f"""
            MATCH (source:KnowledgePoint)
            WHERE source.kp_code = $kp OR source.kp_id = $kp OR source.label = $kp
            MATCH p=(source)-[:PREREQUISITE_OF*1..{int(max_depth)}]->(succ:KnowledgePoint)
            WITH succ, min(length(p)) AS distance
            RETURN succ.kp_id   AS id,
                   succ.kp_code AS kp_code,
                   succ.label   AS label,
                   succ.domain_code AS domain_code,
                   distance
            ORDER BY distance
            """,
            kp=kp_code,
        )
        return rows

    # ── Graph browsing ────────────────────────────────────────────────────────

    async def all_domains(self) -> list[dict]:
        return await self._run(
            """
            MATCH (k:KnowledgePoint)
            RETURN k.domain_code AS domain_code,
                   k.domain_name AS domain_name,
                   count(k)      AS kp_count
            ORDER BY domain_code
            """
        )

    async def kps_of_domain(self, domain_code: str) -> list[dict]:
        return await self._run(
            """
            MATCH (k:KnowledgePoint {domain_code: $dc})
            RETURN k.kp_id   AS kp_id,
                   k.label   AS label,
                   k.cognitive_level AS cognitive_level,
                   k.description     AS description
            ORDER BY k.kp_id
            """,
            dc=domain_code,
        )

    async def kp_detail(self, kp_id: str) -> dict | None:
        rows = await self._run(
            """
            MATCH (k:KnowledgePoint)
            WHERE k.kp_id = $kp OR k.kp_code = $kp OR k.label = $kp
            OPTIONAL MATCH (pre:KnowledgePoint)-[r:PREREQUISITE_OF]->(k)
            WITH k, collect({kp_id: pre.kp_id, label: pre.label,
                             strength: r.strength, cross_domain: r.cross_domain}) AS prereqs
            OPTIONAL MATCH (k)-[r2:PREREQUISITE_OF]->(succ:KnowledgePoint)
            WITH k, prereqs, collect({kp_id: succ.kp_id, label: succ.label,
                                      strength: r2.strength}) AS successors
            RETURN k.kp_id   AS kp_id,
                   k.label   AS label,
                   k.domain_code AS domain_code,
                   k.domain_name AS domain_name,
                   k.cognitive_level AS cognitive_level,
                   k.description     AS description,
                   prereqs, successors
            LIMIT 1
            """,
            kp=kp_id,
        )
        return rows[0] if rows else None

    async def all_nodes(self) -> list[dict]:
        """All KnowledgePoint nodes — used for full graph rendering."""
        return await self._run(
            """
            MATCH (k:KnowledgePoint)
            RETURN k.kp_id       AS kp_id,
                   k.label       AS label,
                   k.domain_code AS domain_code,
                   k.domain_name AS domain_name,
                   k.cognitive_level AS cognitive_level
            ORDER BY k.kp_id
            """
        )

    async def all_edges(self) -> list[dict]:
        """All PREREQUISITE_OF edges — used for full graph rendering."""
        return await self._run(
            """
            MATCH (a:KnowledgePoint)-[r:PREREQUISITE_OF]->(b:KnowledgePoint)
            RETURN a.kp_id AS source,
                   b.kp_id AS target,
                   r.strength     AS strength,
                   r.cross_domain AS cross_domain
            """
        )

    # ── Legacy compat (kept for DiagnosisEngine) ─────────────────────────────

    async def kp_relations(self, course_code: str) -> list[dict]:
        """All prerequisite pairs as {source_id, target_id}."""
        return await self._run(
            """
            MATCH (a:KnowledgePoint)-[:PREREQUISITE_OF]->(b:KnowledgePoint)
            RETURN a.kp_id AS source_id, b.kp_id AS target_id,
                   'PREREQUISITE_OF' AS relation_type
            """
        )

    async def misconceptions_of_kp(self, kp_code: str) -> list[dict]:
        return await self._run(
            """
            MATCH (kp:KnowledgePoint)-[:HAS_MISCONCEPTION]->(m:Misconception)
            WHERE kp.kp_code = $kp OR kp.kp_id = $kp OR kp.label = $kp
            RETURN m.description AS description
            """,
            kp=kp_code,
        )
