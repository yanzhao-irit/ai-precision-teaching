"""
AI 智能出题 API（DeepSeek）
==========================
GET  /api/llm/status                     → 是否已配置 DeepSeek 密钥
GET  /api/llm/kps?course_code=            → 该课程知识点（薄弱在前，供选择）
POST /api/llm/generate                    → 生成练习题并落库（review_status='pending'）
GET  /api/llm/pending?course_code=        → 待审核的 AI 生成题
POST /api/llm/approve  {question_id}      → 审核通过（纳入题库统计）
POST /api/llm/reject   {question_id}      → 删除该生成题

所有接口仅限教师。生成的题目在教师审核通过前不参与任何统计
（全站 SQL 均过滤 qkp.review_status = 'approved'）。
"""
from __future__ import annotations

import string

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import teacher_required
from app.api.knowledge_graph import _get_graph
from app.core.config import settings
from app.core.postgres_client import get_pg_session
from app.services.llm import LLMNotConfigured, generate_questions, map_labels_to_kg

router = APIRouter(prefix="/api/llm", tags=["AI Exercises"])

AI_ASSESSMENT_TITLE = "AI 智能出题"


class GenerateBody(BaseModel):
    course_code: str
    kp_code: str
    count: int = 3
    difficulty: int = 3
    lang: str = "zh"


class QuestionIdBody(BaseModel):
    question_id: int


def _labelize(options: list[str], correct_answer: str) -> tuple[list[str], str | None]:
    """把选项映射成 A/B/C… 标签，并找出正确选项标签。"""
    labels = [string.ascii_uppercase[i] for i in range(len(options))]
    ca = (correct_answer or "").strip()
    correct = None
    for lab, txt in zip(labels, options):
        if txt == ca:
            correct = lab
            break
    if correct is None and len(ca) == 1 and ca.upper() in labels:
        correct = ca.upper()
    if correct is None:
        TRUE = {"正确", "对", "T", "true", "True", "√"}
        FALSE = {"错误", "错", "F", "false", "False", "×"}
        for lab, txt in zip(labels, options):
            if (ca in TRUE and txt in TRUE) or (ca in FALSE and txt in FALSE):
                correct = lab
                break
    if correct is None and labels:
        correct = labels[0]
    return labels, correct


@router.get("/status")
async def status(_: dict = Depends(teacher_required)):
    return {"configured": bool(settings.DEEPSEEK_API_KEY), "model": settings.DEEPSEEK_MODEL}


@router.get("/kps")
async def list_kps(
    course_code: str = Query(...),
    session: AsyncSession = Depends(get_pg_session),
    _: dict = Depends(teacher_required),
):
    res = await session.execute(
        text("""
            SELECT kp.kp_code, kp.label,
                   AVG(CASE WHEN qr.is_correct THEN 1.0 ELSE 0.0 END) AS accuracy,
                   COUNT(qr.response_id) AS total
            FROM knowledge_point kp
            JOIN course c ON c.course_id = kp.course_id AND c.course_code = :cc
            LEFT JOIN question_knowledge_point qkp
                   ON qkp.kp_id = kp.kp_id AND qkp.review_status = 'approved'
            LEFT JOIN question_response qr ON qr.question_id = qkp.question_id
            GROUP BY kp.kp_code, kp.label
            ORDER BY accuracy ASC NULLS LAST, kp.label
        """),
        {"cc": course_code},
    )
    return [
        {
            "kp_code": r["kp_code"],
            "label": r["label"],
            "accuracy": round(float(r["accuracy"]), 3) if r["accuracy"] is not None else None,
            "total": int(r["total"] or 0),
        }
        for r in res.mappings().all()
    ]


async def _get_or_create_ai_assessment(session: AsyncSession, course_code: str) -> int:
    row = (await session.execute(
        text("""
            SELECT a.assessment_id
            FROM assessment a
            JOIN course c ON c.course_id = a.course_id AND c.course_code = :cc
            WHERE a.title = :title
            LIMIT 1
        """),
        {"cc": course_code, "title": AI_ASSESSMENT_TITLE},
    )).mappings().first()
    if row:
        return int(row["assessment_id"])

    created = (await session.execute(
        text("""
            INSERT INTO assessment (course_id, type, title, source_file)
            SELECT c.course_id, 'homework', :title, 'ai_generated'
            FROM course c WHERE c.course_code = :cc
            RETURNING assessment_id
        """),
        {"cc": course_code, "title": AI_ASSESSMENT_TITLE},
    )).mappings().first()
    if not created:
        raise HTTPException(404, f"课程不存在：{course_code}")
    return int(created["assessment_id"])


@router.post("/generate")
async def generate(
    body: GenerateBody,
    session: AsyncSession = Depends(get_pg_session),
    _: dict = Depends(teacher_required),
):
    # 1. 解析知识点
    kp = (await session.execute(
        text("""
            SELECT kp.kp_id, kp.label
            FROM knowledge_point kp
            JOIN course c ON c.course_id = kp.course_id AND c.course_code = :cc
            WHERE kp.kp_code = :kp
        """),
        {"cc": body.course_code, "kp": body.kp_code},
    )).mappings().first()
    if not kp:
        raise HTTPException(404, "知识点不存在")

    # 2. 调用 DeepSeek
    count = max(1, min(body.count, 10))
    try:
        questions = await generate_questions(kp["label"], count, body.difficulty, body.lang)
    except LLMNotConfigured as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"DeepSeek 调用失败：{e}")

    if not questions:
        raise HTTPException(502, "DeepSeek 未返回可用题目，请重试。")

    # 3. 落库（pending）
    assessment_id = await _get_or_create_ai_assessment(session, body.course_code)
    seq_row = (await session.execute(
        text("SELECT COALESCE(MAX(seq_no), 0) AS m FROM question WHERE assessment_id = :aid"),
        {"aid": assessment_id},
    )).mappings().first()
    seq = int(seq_row["m"]) if seq_row else 0

    created = 0
    for q in questions:
        labels, correct = _labelize(q["options"], q["correct_answer"])
        seq += 1
        qid = (await session.execute(
            text("""
                INSERT INTO question
                    (assessment_id, seq_no, type, stem, correct_answer, explanation, difficulty, kp_status)
                VALUES (:aid, :seq, :type, :stem, :ans, :expl, :diff, 'pending')
                RETURNING question_id
            """),
            {
                "aid": assessment_id, "seq": seq, "type": q["type"],
                "stem": q["stem"], "ans": correct, "expl": q["explanation"],
                "diff": q["difficulty"],
            },
        )).mappings().first()["question_id"]

        for lab, txt in zip(labels, q["options"]):
            await session.execute(
                text("""
                    INSERT INTO question_option (question_id, option_label, option_text, is_correct)
                    VALUES (:qid, :lab, :txt, :ok)
                """),
                {"qid": qid, "lab": lab, "txt": txt, "ok": lab == correct},
            )

        await session.execute(
            text("""
                INSERT INTO question_knowledge_point
                    (question_id, kp_id, weight, source, review_status)
                VALUES (:qid, :kpid, 1.0, 'ai_generated', 'pending')
            """),
            {"qid": qid, "kpid": kp["kp_id"]},
        )
        await session.execute(
            text("""
                INSERT INTO kp_generation_log (question_id, model, produced_kp, review_result)
                VALUES (:qid, :model, :kp, 'pending')
            """),
            {"qid": qid, "model": settings.DEEPSEEK_MODEL, "kp": kp["label"]},
        )
        created += 1

    await session.commit()
    return {"created": created, "kp_label": kp["label"]}


@router.get("/pending")
async def pending(
    course_code: str = Query(...),
    session: AsyncSession = Depends(get_pg_session),
    _: dict = Depends(teacher_required),
):
    rows = (await session.execute(
        text("""
            SELECT q.question_id, q.type::text AS type, q.stem, q.correct_answer,
                   q.explanation, q.difficulty, kp.label AS kp_label, kp.kp_code
            FROM question q
            JOIN question_knowledge_point qkp
                 ON qkp.question_id = q.question_id
                AND qkp.review_status = 'pending' AND qkp.source = 'ai_generated'
            JOIN knowledge_point kp ON kp.kp_id = qkp.kp_id
            JOIN assessment a ON a.assessment_id = q.assessment_id
            JOIN course c ON c.course_id = a.course_id AND c.course_code = :cc
            ORDER BY q.question_id DESC
        """),
        {"cc": course_code},
    )).mappings().all()

    ids = [int(r["question_id"]) for r in rows]
    opts_by_q: dict[int, list[dict]] = {}
    if ids:
        opt_rows = (await session.execute(
            text("""
                SELECT question_id, option_label, option_text, is_correct
                FROM question_option
                WHERE question_id = ANY(:ids)
                ORDER BY question_id, option_label
            """),
            {"ids": ids},
        )).mappings().all()
        for o in opt_rows:
            opts_by_q.setdefault(int(o["question_id"]), []).append({
                "label": o["option_label"],
                "text": o["option_text"],
                "is_correct": bool(o["is_correct"]),
            })

    return [
        {
            "question_id": int(r["question_id"]),
            "type": r["type"],
            "stem": r["stem"],
            "correct_answer": r["correct_answer"],
            "explanation": r["explanation"],
            "difficulty": r["difficulty"],
            "kp_label": r["kp_label"],
            "kp_code": r["kp_code"],
            "options": opts_by_q.get(int(r["question_id"]), []),
        }
        for r in rows
    ]


@router.post("/approve")
async def approve(
    body: QuestionIdBody,
    session: AsyncSession = Depends(get_pg_session),
    _: dict = Depends(teacher_required),
):
    await session.execute(
        text("UPDATE question_knowledge_point SET review_status = 'approved' WHERE question_id = :qid"),
        {"qid": body.question_id},
    )
    await session.execute(
        text("UPDATE question SET kp_status = 'approved' WHERE question_id = :qid"),
        {"qid": body.question_id},
    )
    await session.execute(
        text("UPDATE kp_generation_log SET review_result = 'approved' WHERE question_id = :qid"),
        {"qid": body.question_id},
    )
    await session.commit()
    return {"ok": True}


@router.post("/reject")
async def reject(
    body: QuestionIdBody,
    session: AsyncSession = Depends(get_pg_session),
    _: dict = Depends(teacher_required),
):
    qid = body.question_id
    for stmt in (
        "DELETE FROM practice_attempt WHERE question_id = :qid",
        "DELETE FROM kp_generation_log WHERE question_id = :qid",
        "DELETE FROM question_knowledge_point WHERE question_id = :qid",
        "DELETE FROM question_option WHERE question_id = :qid",
        "DELETE FROM question WHERE question_id = :qid",
    ):
        await session.execute(text(stmt), {"qid": qid})
    await session.commit()
    return {"ok": True}


async def link_course_kps_to_kg(session: AsyncSession, course_code: str) -> dict:
    """
    Normalise les libellés de knowledge points d'un cours vers le vocabulaire
    canonique du graphe (Neo4j) via DeepSeek. Fusionne / renomme en place.
    Idempotent : ne touche pas aux KP déjà canoniques.
    """
    graph = await _get_graph()
    nodes = await graph.all_nodes()
    kg_labels = [n["label"] for n in nodes if n.get("label")]
    if not kg_labels:
        return {"linked": 0, "note": "graphe vide (Neo4j non peuplé)"}
    kgset = set(kg_labels)

    rows = (await session.execute(
        text("""
            SELECT kp.kp_id, kp.label
            FROM knowledge_point kp
            JOIN course c ON c.course_id = kp.course_id AND c.course_code = :cc
        """),
        {"cc": course_code},
    )).mappings().all()
    raw_rows = [(int(r["kp_id"]), r["label"]) for r in rows if r["label"] not in kgset]
    if not raw_rows:
        return {"linked": 0, "already_canonical": len(rows)}

    raw_labels = sorted({lbl for _, lbl in raw_rows})
    try:
        mapping = await map_labels_to_kg(raw_labels, kg_labels)
    except LLMNotConfigured as e:
        return {"linked": 0, "note": str(e)}
    except Exception as e:  # noqa: BLE001
        return {"linked": 0, "note": f"DeepSeek 失败：{e}"}

    linked = 0
    details: list[dict] = []
    for raw_id, raw_label in raw_rows:
        canonical = mapping.get(raw_label)
        if not canonical:
            continue
        existing = (await session.execute(
            text("""
                SELECT kp.kp_id FROM knowledge_point kp
                JOIN course c ON c.course_id = kp.course_id AND c.course_code = :cc
                WHERE kp.label = :lbl
            """),
            {"cc": course_code, "lbl": canonical},
        )).mappings().first()

        if existing and int(existing["kp_id"]) != raw_id:
            # fusion : repointer les liens vers le KP canonique existant
            canon_id = int(existing["kp_id"])
            await session.execute(
                text("""
                    UPDATE question_knowledge_point qkp SET kp_id = :canon
                    WHERE qkp.kp_id = :raw
                      AND NOT EXISTS (SELECT 1 FROM question_knowledge_point x
                                      WHERE x.question_id = qkp.question_id AND x.kp_id = :canon)
                """),
                {"canon": canon_id, "raw": raw_id},
            )
            await session.execute(
                text("DELETE FROM question_knowledge_point WHERE kp_id = :raw"), {"raw": raw_id})
            await session.execute(
                text("UPDATE practice_attempt SET kp_id = :canon WHERE kp_id = :raw"),
                {"canon": canon_id, "raw": raw_id})
            await session.execute(
                text("DELETE FROM knowledge_point WHERE kp_id = :raw"), {"raw": raw_id})
        else:
            # renommage en place vers le libellé canonique
            await session.execute(
                text("""
                    UPDATE knowledge_point
                    SET label = :lbl, source = 'ai_generated', generated_model = :model
                    WHERE kp_id = :raw
                """),
                {"lbl": canonical, "model": settings.DEEPSEEK_MODEL, "raw": raw_id},
            )
        linked += 1
        details.append({"from": raw_label, "to": canonical})

    await session.commit()
    return {"linked": linked, "candidates": len(raw_rows), "mapping": details}


@router.post("/link-kps")
async def link_kps(
    course_code: str = Query(...),
    session: AsyncSession = Depends(get_pg_session),
    _: dict = Depends(teacher_required),
):
    return await link_course_kps_to_kg(session, course_code)


@router.get("/practice")
async def practice_engagement(
    course_code: str = Query(...),
    session: AsyncSession = Depends(get_pg_session),
    _: dict = Depends(teacher_required),
):
    """Score d'« implication » : combien d'exercices AI chaque élève a fait, et sa réussite."""
    rows = (await session.execute(
        text("""
            SELECT st.student_no, st.full_name,
                   COUNT(pa.attempt_id) AS attempts,
                   SUM(CASE WHEN pa.is_correct THEN 1 ELSE 0 END) AS correct
            FROM practice_attempt pa
            JOIN course c ON c.course_id = pa.course_id AND c.course_code = :cc
            JOIN student st ON st.student_id = pa.student_id
            GROUP BY st.student_no, st.full_name
            ORDER BY attempts DESC, st.student_no
        """),
        {"cc": course_code},
    )).mappings().all()
    return [
        {
            "student_no": r["student_no"],
            "name": r["full_name"],
            "attempts": int(r["attempts"]),
            "correct": int(r["correct"] or 0),
            "accuracy": round(int(r["correct"] or 0) / int(r["attempts"]), 3) if int(r["attempts"]) else None,
        }
        for r in rows
    ]
