"""
Knowledge Graph API
GET /api/kg/domains                      → liste des domaines
GET /api/kg/domains/{code}/kps           → KPs d'un domaine
GET /api/kg/kp/{kp_id}                   → détail + voisins
GET /api/kg/kp/{kp_id}/prereqs           → chaîne de prérequis
GET /api/kg/kp/{kp_id}/successors        → KPs qui en dépendent
GET /api/kg/edges                        → toutes les arêtes (rendu graphe)
GET /api/kg/weak-prereqs?course_code=... → prérequis manquants des KP faibles
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.postgres_client import get_pg_session
from app.data_access.graph_repo import GraphRepository

router = APIRouter(prefix="/api/kg", tags=["Knowledge Graph"])


async def _get_graph() -> GraphRepository:
    try:
        from app.core.neo4j_client import get_neo4j_driver
        driver = await get_neo4j_driver()
        return GraphRepository(driver)
    except Exception:
        return GraphRepository(None)


@router.get("/domains")
async def list_domains(graph: GraphRepository = Depends(_get_graph)):
    return await graph.all_domains()


@router.get("/domains/{domain_code}/kps")
async def domain_kps(
    domain_code: str,
    graph: GraphRepository = Depends(_get_graph),
):
    return await graph.kps_of_domain(domain_code)


@router.get("/kp/{kp_id}")
async def kp_detail(
    kp_id: str,
    graph: GraphRepository = Depends(_get_graph),
):
    detail = await graph.kp_detail(kp_id)
    return detail or {}


@router.get("/kp/{kp_id}/prereqs")
async def kp_prereqs(
    kp_id: str,
    depth: int = Query(3, ge=1, le=5),
    graph: GraphRepository = Depends(_get_graph),
):
    return await graph.prerequisites_of_kp(kp_id, depth)


@router.get("/kp/{kp_id}/successors")
async def kp_successors(
    kp_id: str,
    depth: int = Query(3, ge=1, le=5),
    graph: GraphRepository = Depends(_get_graph),
):
    return await graph.successors_of_kp(kp_id, depth)


@router.get("/edges")
async def all_edges(graph: GraphRepository = Depends(_get_graph)):
    return await graph.all_edges()


@router.get("/graph")
async def full_graph(
    course_code: str | None = Query(None),
    session: AsyncSession = Depends(get_pg_session),
    graph: GraphRepository = Depends(_get_graph),
):
    """
    Full graph for visualisation: all KP nodes + prerequisite edges.
    If course_code is given, each node is enriched with the class's
    performance on that KP (matched by label): total / correct / accuracy.
    """
    nodes = await graph.all_nodes()
    edges = await graph.all_edges()

    perf_by_label: dict[str, dict] = {}
    if course_code:
        res = await session.execute(
            text("""
                SELECT kp.label AS label,
                       COUNT(qr.response_id) AS total,
                       SUM(CASE WHEN qr.is_correct THEN 1 ELSE 0 END) AS correct,
                       AVG(CASE WHEN qr.is_correct THEN 1.0 ELSE 0.0 END) AS accuracy
                FROM course c
                JOIN enrollment e ON e.course_id = c.course_id
                JOIN submission s ON s.enrollment_id = e.enrollment_id
                JOIN question_response qr ON qr.submission_id = s.submission_id
                JOIN question_knowledge_point qkp ON qkp.question_id = qr.question_id
                     AND qkp.review_status = 'approved'
                JOIN knowledge_point kp ON kp.kp_id = qkp.kp_id
                WHERE c.course_code = :cc
                GROUP BY kp.label
            """),
            {"cc": course_code},
        )
        for r in res.mappings().all():
            perf_by_label[r["label"]] = {
                "total": int(r["total"]),
                "correct": int(r["correct"]),
                "accuracy": round(float(r["accuracy"]), 3) if r["accuracy"] is not None else None,
            }

    enriched_nodes = []
    for n in nodes:
        p = perf_by_label.get(n.get("label"))
        enriched_nodes.append({
            **n,
            "total": p["total"] if p else 0,
            "correct": p["correct"] if p else 0,
            "accuracy": p["accuracy"] if p else None,
        })

    return {"nodes": enriched_nodes, "edges": edges}


@router.get("/weak-prereqs")
async def weak_prereqs(
    course_code: str = Query(...),
    threshold: float = Query(0.6, ge=0.0, le=1.0),
    session: AsyncSession = Depends(get_pg_session),
    graph: GraphRepository = Depends(_get_graph),
):
    """
    For each weak KP (accuracy < threshold) in the course, fetch its
    prerequisite chain from Neo4j. Returns actionable remediation paths.
    """
    # 1. Get weak KPs from PostgreSQL
    res = await session.execute(
        text("""
            SELECT kp.kp_code, kp.label,
                   COUNT(qr.response_id) AS total,
                   SUM(CASE WHEN qr.is_correct THEN 1 ELSE 0 END) AS correct,
                   AVG(CASE WHEN qr.is_correct THEN 1.0 ELSE 0.0 END) AS accuracy
            FROM course c
            JOIN enrollment e ON e.course_id = c.course_id
            JOIN submission s ON s.enrollment_id = e.enrollment_id
            JOIN question_response qr ON qr.submission_id = s.submission_id
            JOIN question_knowledge_point qkp ON qkp.question_id = qr.question_id
                 AND qkp.review_status = 'approved'
            JOIN knowledge_point kp ON kp.kp_id = qkp.kp_id
            WHERE c.course_code = :cc
            GROUP BY kp.kp_code, kp.label
            HAVING AVG(CASE WHEN qr.is_correct THEN 1.0 ELSE 0.0 END) < :thr
            ORDER BY accuracy ASC
            LIMIT 10
        """),
        {"cc": course_code, "thr": threshold},
    )
    weak_kps = [dict(r) for r in res.mappings().all()]

    # 2. For each weak KP, fetch prerequisite chain from Neo4j
    results = []
    for kp in weak_kps:
        # Try matching by kp_code first, then by label
        prereqs = await graph.prerequisites_of_kp(kp["kp_code"], max_depth=3)
        if not prereqs:
            prereqs = await graph.prerequisites_of_kp(kp["label"], max_depth=3)

        results.append({
            "kp_code": kp["kp_code"],
            "label": kp["label"],
            "total": int(kp["total"]),
            "correct": int(kp["correct"]),
            "accuracy": round(float(kp["accuracy"]), 3) if kp["accuracy"] is not None else None,
            "prerequisites": prereqs,
            "has_graph_data": len(prereqs) > 0,
        })

    return results
