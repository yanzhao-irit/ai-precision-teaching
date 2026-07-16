"""
Espace étudiant — portail personnel
GET /api/student/me/courses      → cours de l'étudiant
GET /api/student/me/dashboard    → tableau de bord personnel
GET /api/student/me/mastery      → maîtrise par KP
GET /api/student/me/history      → historique des soumissions
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import student_required
from app.core.postgres_client import get_pg_session

router = APIRouter(prefix="/api/student", tags=["Student Portal"])


async def _rows(session: AsyncSession, sql: str, **params) -> list[dict]:
    res = await session.execute(text(sql), params)
    return [dict(r) for r in res.mappings().all()]


async def _get_student_id(session: AsyncSession, user_sub: str) -> int:
    """Resolve user_id → student_id."""
    res = await session.execute(
        text("SELECT student_id FROM app_user WHERE user_id = :uid"),
        {"uid": int(user_sub)},
    )
    row = res.mappings().first()
    if not row or not row["student_id"]:
        raise HTTPException(404, "Profil étudiant introuvable")
    return int(row["student_id"])


@router.get("/me/courses")
async def my_courses(
    session: AsyncSession = Depends(get_pg_session),
    user: dict = Depends(student_required),
):
    student_id = await _get_student_id(session, user["sub"])
    rows = await _rows(
        session,
        """
        SELECT c.course_code, c.course_name, c.term_code, e.class_name,
               COUNT(qr.response_id)                              AS total,
               AVG(CASE WHEN qr.is_correct THEN 1.0 ELSE 0.0 END) AS accuracy,
               MAX(cg.homework_score)                            AS homework_score,
               MAX(cg.final_score)                              AS final_score
        FROM enrollment e
        JOIN course c ON c.course_id = e.course_id
        LEFT JOIN submission s ON s.enrollment_id = e.enrollment_id
        LEFT JOIN question_response qr ON qr.submission_id = s.submission_id
        LEFT JOIN composite_grade cg ON cg.enrollment_id = e.enrollment_id
        WHERE e.student_id = :sid
        GROUP BY c.course_code, c.course_name, c.term_code, e.class_name
        ORDER BY c.course_code
        """,
        sid=student_id,
    )
    return [
        {
            "course_code": r["course_code"],
            "course_name": r["course_name"],
            "term_code": r["term_code"],
            "class_name": r["class_name"],
            "total_responses": int(r["total"] or 0),
            "accuracy": round(float(r["accuracy"]), 3) if r["accuracy"] is not None else None,
            "homework_score": round(float(r["homework_score"]), 1) if r["homework_score"] is not None else None,
            "final_score": round(float(r["final_score"]), 1) if r["final_score"] is not None else None,
        }
        for r in rows
    ]


@router.get("/me/dashboard")
async def my_dashboard(
    course_code: str,
    session: AsyncSession = Depends(get_pg_session),
    user: dict = Depends(student_required),
):
    student_id = await _get_student_id(session, user["sub"])

    # Stats personnelles
    personal = await _rows(
        session,
        """
        SELECT
            COUNT(qr.response_id)                                          AS total_responses,
            SUM(CASE WHEN qr.is_correct THEN 1 ELSE 0 END)               AS correct,
            AVG(CASE WHEN qr.is_correct THEN 1.0 ELSE 0.0 END)           AS accuracy,
            cg.homework_score,
            cg.final_score,
            sp.task_completed_count,
            sp.task_total_count,
            sp.discussion_count,
            sp.chapter_visit_count
        FROM enrollment e
        JOIN course c ON c.course_id = e.course_id AND c.course_code = :cc
        LEFT JOIN submission s ON s.enrollment_id = e.enrollment_id
        LEFT JOIN question_response qr ON qr.submission_id = s.submission_id
        LEFT JOIN composite_grade cg ON cg.enrollment_id = e.enrollment_id
        LEFT JOIN student_progress sp ON sp.enrollment_id = e.enrollment_id
        WHERE e.student_id = :sid
        GROUP BY cg.homework_score, cg.final_score,
                 sp.task_completed_count, sp.task_total_count,
                 sp.discussion_count, sp.chapter_visit_count
        """,
        sid=student_id, cc=course_code,
    )

    # Moyenne de la classe (pour comparaison anonyme)
    class_avg = await _rows(
        session,
        """
        SELECT
            AVG(CASE WHEN qr.is_correct THEN 1.0 ELSE 0.0 END) AS class_accuracy,
            AVG(cg.homework_score)                               AS class_homework,
            AVG(cg.final_score)                                  AS class_final
        FROM enrollment e
        JOIN course c ON c.course_id = e.course_id AND c.course_code = :cc
        LEFT JOIN submission s ON s.enrollment_id = e.enrollment_id
        LEFT JOIN question_response qr ON qr.submission_id = s.submission_id
        LEFT JOIN composite_grade cg ON cg.enrollment_id = e.enrollment_id
        """,
        cc=course_code,
    )

    # KP faibles personnels (accuracy < 0.6)
    weak_kps = await _rows(
        session,
        """
        SELECT kp.label, kp.kp_code,
               COUNT(qr.response_id)                              AS total,
               SUM(CASE WHEN qr.is_correct THEN 1 ELSE 0 END)   AS correct,
               AVG(CASE WHEN qr.is_correct THEN 1.0 ELSE 0.0 END) AS accuracy
        FROM enrollment e
        JOIN course c ON c.course_id = e.course_id AND c.course_code = :cc
        JOIN submission s ON s.enrollment_id = e.enrollment_id
        JOIN question_response qr ON qr.submission_id = s.submission_id
        JOIN question_knowledge_point qkp ON qkp.question_id = qr.question_id
             AND qkp.review_status = 'approved'
        JOIN knowledge_point kp ON kp.kp_id = qkp.kp_id
        WHERE e.student_id = :sid
        GROUP BY kp.label, kp.kp_code
        HAVING AVG(CASE WHEN qr.is_correct THEN 1.0 ELSE 0.0 END) < 0.6
        ORDER BY accuracy ASC
        LIMIT 5
        """,
        sid=student_id, cc=course_code,
    )

    p = personal[0] if personal else {}
    ca = class_avg[0] if class_avg else {}

    def fnum(v):
        return round(float(v), 3) if v is not None else None

    total = int(p.get("total_responses") or 0)
    correct = int(p.get("correct") or 0)

    return {
        "personal": {
            "total_responses": total,
            "correct": correct,
            "accuracy": fnum(p.get("accuracy")),
            "homework_score": fnum(p.get("homework_score")),
            "final_score": fnum(p.get("final_score")),
            "task_completed": p.get("task_completed_count"),
            "task_total": p.get("task_total_count"),
            "discussion_count": p.get("discussion_count"),
            "chapter_visit_count": p.get("chapter_visit_count"),
        },
        "class_avg": {
            "accuracy": fnum(ca.get("class_accuracy")),
            "homework_score": fnum(ca.get("class_homework")),
            "final_score": fnum(ca.get("class_final")),
        },
        "weak_kps": [
            {
                "kp_code": r["kp_code"],
                "label": r["label"],
                "total": int(r["total"]),
                "correct": int(r["correct"]),
                "accuracy": fnum(r["accuracy"]),
            }
            for r in weak_kps
        ],
    }


@router.get("/me/mastery")
async def my_mastery(
    course_code: str,
    session: AsyncSession = Depends(get_pg_session),
    user: dict = Depends(student_required),
):
    student_id = await _get_student_id(session, user["sub"])
    rows = await _rows(
        session,
        """
        SELECT kp.kp_code, kp.label,
               COUNT(qr.response_id)                              AS total,
               SUM(CASE WHEN qr.is_correct THEN 1 ELSE 0 END)   AS correct,
               AVG(CASE WHEN qr.is_correct THEN 1.0 ELSE 0.0 END) AS accuracy
        FROM enrollment e
        JOIN course c ON c.course_id = e.course_id AND c.course_code = :cc
        JOIN submission s ON s.enrollment_id = e.enrollment_id
        JOIN question_response qr ON qr.submission_id = s.submission_id
        JOIN question_knowledge_point qkp ON qkp.question_id = qr.question_id
             AND qkp.review_status = 'approved'
        JOIN knowledge_point kp ON kp.kp_id = qkp.kp_id
        WHERE e.student_id = :sid
        GROUP BY kp.kp_code, kp.label
        ORDER BY accuracy ASC
        """,
        sid=student_id, cc=course_code,
    )

    def tier(acc):
        if acc is None: return "no_data"
        if acc >= 0.7:  return "mastered"
        if acc >= 0.4:  return "partial"
        return "unlearned"

    return [
        {
            "kp_code": r["kp_code"],
            "label": r["label"],
            "total": int(r["total"]),
            "correct": int(r["correct"]),
            "accuracy": round(float(r["accuracy"]), 3) if r["accuracy"] is not None else None,
            "tier": tier(float(r["accuracy"]) if r["accuracy"] is not None else None),
        }
        for r in rows
    ]


@router.get("/me/history")
async def my_history(
    course_code: str,
    session: AsyncSession = Depends(get_pg_session),
    user: dict = Depends(student_required),
):
    student_id = await _get_student_id(session, user["sub"])
    rows = await _rows(
        session,
        """
        SELECT a.title, a.type::text AS type, s.total_score, s.status::text AS status,
               s.submitted_at,
               COUNT(qr.response_id)                              AS total,
               SUM(CASE WHEN qr.is_correct THEN 1 ELSE 0 END)   AS correct
        FROM enrollment e
        JOIN course c ON c.course_id = e.course_id AND c.course_code = :cc
        JOIN submission s ON s.enrollment_id = e.enrollment_id
        JOIN assessment a ON a.assessment_id = s.assessment_id
        LEFT JOIN question_response qr ON qr.submission_id = s.submission_id
        WHERE e.student_id = :sid
        GROUP BY a.title, a.type, s.total_score, s.status, s.submitted_at
        ORDER BY s.submitted_at DESC NULLS LAST
        """,
        sid=student_id, cc=course_code,
    )
    return [
        {
            "title": r["title"],
            "type": r["type"],
            "total_score": float(r["total_score"]) if r["total_score"] is not None else None,
            "status": r["status"],
            "submitted_at": str(r["submitted_at"]) if r["submitted_at"] else None,
            "total_questions": int(r["total"]),
            "correct": int(r["correct"]),
            "accuracy": round(int(r["correct"]) / int(r["total"]), 3) if int(r["total"]) > 0 else None,
        }
        for r in rows
    ]


# ── Self-practice (exercices AI, sans impact sur la maîtrise) ──────────────────

@router.get("/me/practice-kps")
async def practice_kps(
    course_code: str,
    session: AsyncSession = Depends(get_pg_session),
    user: dict = Depends(student_required),
):
    """KP ayant des exercices AI disponibles, l'accuracy de test de l'élève en priorité (faibles en tête)."""
    student_id = await _get_student_id(session, user["sub"])
    rows = await _rows(
        session,
        """
        SELECT kp.kp_code, kp.label,
               COUNT(DISTINCT q.question_id) AS exercise_count,
               (SELECT AVG(CASE WHEN qr.is_correct THEN 1.0 ELSE 0.0 END)
                FROM enrollment e2
                JOIN submission s2 ON s2.enrollment_id = e2.enrollment_id
                JOIN question_response qr ON qr.submission_id = s2.submission_id
                JOIN question_knowledge_point q2 ON q2.question_id = qr.question_id
                     AND q2.review_status = 'approved'
                WHERE e2.student_id = :sid AND q2.kp_id = kp.kp_id) AS accuracy
        FROM knowledge_point kp
        JOIN course c ON c.course_id = kp.course_id AND c.course_code = :cc
        JOIN question_knowledge_point qkp ON qkp.kp_id = kp.kp_id
             AND qkp.review_status = 'approved' AND qkp.source = 'ai_generated'
        JOIN question q ON q.question_id = qkp.question_id
        GROUP BY kp.kp_code, kp.label, kp.kp_id
        ORDER BY accuracy ASC NULLS LAST, kp.label
        """,
        sid=student_id, cc=course_code,
    )
    return [
        {
            "kp_code": r["kp_code"],
            "label": r["label"],
            "exercise_count": int(r["exercise_count"]),
            "accuracy": round(float(r["accuracy"]), 3) if r["accuracy"] is not None else None,
        }
        for r in rows
    ]


@router.get("/me/exercises")
async def practice_exercises(
    course_code: str,
    kp_code: str,
    session: AsyncSession = Depends(get_pg_session),
    user: dict = Depends(student_required),
):
    """Questions d'entraînement pour un KP — SANS révéler la bonne réponse."""
    await _get_student_id(session, user["sub"])  # 401/403 guard
    qrows = await _rows(
        session,
        """
        SELECT q.question_id, q.type::text AS type, q.stem, q.difficulty
        FROM knowledge_point kp
        JOIN course c ON c.course_id = kp.course_id AND c.course_code = :cc AND kp.kp_code = :kp
        JOIN question_knowledge_point qkp ON qkp.kp_id = kp.kp_id
             AND qkp.review_status = 'approved' AND qkp.source = 'ai_generated'
        JOIN question q ON q.question_id = qkp.question_id
        ORDER BY q.question_id
        """,
        cc=course_code, kp=kp_code,
    )
    ids = [int(r["question_id"]) for r in qrows]
    opts: dict[int, list[dict]] = {}
    if ids:
        orows = await _rows(
            session,
            """
            SELECT question_id, option_label, option_text
            FROM question_option WHERE question_id = ANY(:ids)
            ORDER BY question_id, option_label
            """,
            ids=ids,
        )
        for o in orows:
            opts.setdefault(int(o["question_id"]), []).append(
                {"label": o["option_label"], "text": o["option_text"]}
            )
    return [
        {
            "question_id": int(r["question_id"]),
            "type": r["type"],
            "stem": r["stem"],
            "difficulty": r["difficulty"],
            "options": opts.get(int(r["question_id"]), []),
        }
        for r in qrows
    ]


@router.post("/me/exercises/submit")
async def practice_submit(
    body: dict,
    session: AsyncSession = Depends(get_pg_session),
    user: dict = Depends(student_required),
):
    """Enregistre une tentative d'entraînement (table isolée) et renvoie le feedback."""
    student_id = await _get_student_id(session, user["sub"])
    course_code = body.get("course_code")
    question_id = int(body.get("question_id"))
    answer = str(body.get("answer") or "").strip()

    meta = await _rows(
        session,
        """
        SELECT c.course_id, q.explanation,
               (SELECT qkp.kp_id FROM question_knowledge_point qkp
                WHERE qkp.question_id = q.question_id AND qkp.source = 'ai_generated'
                LIMIT 1) AS kp_id
        FROM question q
        JOIN assessment a ON a.assessment_id = q.assessment_id
        JOIN course c ON c.course_id = a.course_id AND c.course_code = :cc
        WHERE q.question_id = :qid
        """,
        cc=course_code, qid=question_id,
    )
    if not meta:
        raise HTTPException(404, "题目不存在")
    m = meta[0]

    orows = await _rows(
        session,
        "SELECT option_label, option_text, is_correct FROM question_option WHERE question_id = :qid ORDER BY option_label",
        qid=question_id,
    )
    correct_label = next((o["option_label"] for o in orows if o["is_correct"]), None)
    is_correct = (answer == correct_label)

    await session.execute(
        text("""
            INSERT INTO practice_attempt (student_id, course_id, question_id, kp_id, student_answer, is_correct)
            VALUES (:sid, :cid, :qid, :kpid, :ans, :ok)
        """),
        {"sid": student_id, "cid": m["course_id"], "qid": question_id,
         "kpid": m["kp_id"], "ans": answer, "ok": is_correct},
    )
    await session.commit()

    return {
        "is_correct": is_correct,
        "correct_label": correct_label,
        "explanation": m["explanation"],
        "options": [
            {"label": o["option_label"], "text": o["option_text"], "is_correct": bool(o["is_correct"])}
            for o in orows
        ],
    }
