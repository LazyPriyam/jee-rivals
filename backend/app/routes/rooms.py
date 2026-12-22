import json
import uuid
import datetime
import random
import string
import asyncio
import logging
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, HTTPException, Depends, status, BackgroundTasks
from pydantic import BaseModel

logger = logging.getLogger("jee_rivals.rooms")

from backend.app.models import (
    RoomCreateRequest,
    RoomJoinRequest,
    RemovePlayerRequest,
    AnswerSubmissionRequest,
    RoomState,
    ParticipantScore,
    QuestionOut,
    QuestionOptionModel,
    QuestionSolutionOut,
    ClassifyCumulativeRequest
)
from backend.app.database import get_connection, get_user_by_id
from backend.app.auth import get_current_user, get_optional_user, get_user_by_username, invalidate_user_cache
from backend.app.websockets.room_hub import room_hub
from backend.app.routes.questions import row_to_question_out
from backend.app.tools.question_verifier import audit_and_heal_question

router = APIRouter(prefix="/api/rooms", tags=["Rooms & Multiplayer"])

def generate_room_code() -> str:
    """Generates a clean, 5-letter uppercase room code excluding confusing characters like 0, O, 1, I."""
    charset = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(random.choices(charset, k=5))

def normalize_answer(ans: Any) -> str:
    """
    Normalizes option strings across formats:
    '1' -> 'A', '2' -> 'B', '3' -> 'C', '4' -> 'D'
    '(B)' -> 'B', ' B ' -> 'B'
    '(1) a \to p, b \to q...' -> 'A'
    """
    if ans is None:
        return ""
    s = str(ans).strip()
    import re
    m = re.match(r'^\(?\s*([1-4A-Da-d])\s*\)?(?:\s*[\:\-–—]|\.(?!\d)|\s+[a-zA-Z\$\\(]|$)', s)
    if m:
        lead = m.group(1).upper()
        mapping = {"1": "A", "2": "B", "3": "C", "4": "D"}
        return mapping.get(lead, lead)
    s_clean = s.upper().strip("()., []'\"")
    mapping = {"1": "A", "2": "B", "3": "C", "4": "D"}
    return mapping.get(s_clean, s_clean)

def is_answer_correct(user_ans: str, correct_ans: str, q_type: str = "MCQ") -> bool:
    """Robust answer equivalence checker supporting MCQ options, multi-correct sets, and Numerical types."""
    if user_ans is None or correct_ans is None:
        return False

    q_type_upper = str(q_type or "").upper().strip()

    # 1. Numerical / Integer questions: Prioritize numerical evaluation
    if q_type_upper in ("NUMERICAL", "INTEGER", "NVQ", "SUBJECTIVE"):
        try:
            u_clean = str(user_ans).strip().replace(',', '')
            c_clean = str(correct_ans).strip().replace(',', '')
            u_val = float(u_clean)
            c_val = float(c_clean)
            return abs(u_val - c_val) <= 0.05
        except (ValueError, TypeError):
            return str(user_ans).strip().lower() == str(correct_ans).strip().lower()

    # 2. Option normalization for MCQs ('1' -> 'A', '2' -> 'B', '(C)' -> 'C', etc.)
    u_norm = normalize_answer(user_ans)
    c_norm = normalize_answer(correct_ans)
    if u_norm == c_norm and u_norm != "":
        return True

    # 3. Multi-correct sets (e.g., "A, B" vs "B, A" or "1, 2" vs "A, B")
    u_str = str(user_ans).strip()
    c_str = str(correct_ans).strip()
    if "," in u_str or "," in c_str or ";" in u_str or ";" in c_str or q_type_upper in ("MULTIPLE_CHOICE", "MULTI_CORRECT"):
        import re
        u_parts = {normalize_answer(p) for p in re.split(r'[,;\s]+', u_str) if p}
        c_parts = {normalize_answer(p) for p in re.split(r'[,;\s]+', c_str) if p}
        if u_parts and u_parts == c_parts:
            return True

    # 4. Fallback float tolerance if question was not tagged NUMERICAL but answers are numeric floats
    try:
        u_val = float(str(user_ans).strip())
        c_val = float(str(correct_ans).strip())
        if q_type_upper not in ("SINGLE_CHOICE", "MCQ", "MULTIPLE_CHOICE", "COMPREHENSION"):
            return abs(u_val - c_val) <= 0.05
    except Exception:
        pass

    return False

def calculate_elo_updates(
    participants: List[dict],
    user_answers: Dict[str, dict],
    question_elos: Optional[List[float]] = None
) -> Dict[str, float]:
    """
    Computes multiplayer or solo Elo delta:
    - If solo match (n = 1): computes balanced delta based on user performance vs question difficulty.
    - If multiplayer (n >= 2): computes pairwise Elo delta among participants.
    """
    n = len(participants)
    if n < 1:
        return {}

    if n == 1:
        uid = participants[0]["user_id"]
        r_user = float(participants[0].get("overall_elo", 1200.0))
        u_ans = user_answers.get(uid, {})
        correct_count = 0
        total_count = len(question_elos) if question_elos else 0
        if isinstance(u_ans, dict):
            for k, v in u_ans.items():
                if isinstance(v, dict) and v.get("correct"):
                    correct_count += 1
                elif isinstance(v, bool) and v:
                    correct_count += 1

        if not question_elos:
            score = participants[0].get("score", 0)
            return {uid: 5.0 if score > 0 else 0.0}

        from backend.app.tools.elo_engine import calculate_solo_match_elo_delta
        delta = calculate_solo_match_elo_delta(r_user, question_elos, correct_count, total_count)
        return {uid: delta}

    deltas = {p["user_id"]: 0.0 for p in participants}
    K = 32.0 / (n - 1)  # scaled K-factor for multi-participant rooms

    for i in range(n):
        for j in range(i + 1, n):
            pA = participants[i]
            pB = participants[j]
            rA = float(pA.get("overall_elo", 1200.0))
            rB = float(pB.get("overall_elo", 1200.0))

            expected_A = 1.0 / (1.0 + 10.0 ** ((rB - rA) / 400.0))
            expected_B = 1.0 - expected_A

            sA = pA.get("score", 0)
            sB = pB.get("score", 0)
            if sA > sB:
                actual_A, actual_B = 1.0, 0.0
            elif sA < sB:
                actual_A, actual_B = 0.0, 1.0
            else:
                actual_A, actual_B = 0.5, 0.5

            delta_A = K * (actual_A - expected_A)
            delta_B = K * (actual_B - expected_B)

            deltas[pA["user_id"]] += delta_A
            deltas[pB["user_id"]] += delta_B

    return {uid: round(d, 1) for uid, d in deltas.items()}


@router.get("/public/open")
def get_open_rooms():
    """Lists currently open public matches in LOBBY status that anyone can join."""
    conn = get_connection()
    c = conn.cursor()

    c.execute("""
        SELECT r.*, u.username as host_username,
               (SELECT COUNT(*) FROM room_participants p WHERE p.room_id = r.id) as participant_count
        FROM rooms r
        JOIN users u ON r.host_id = u.id
        WHERE r.status = 'LOBBY' AND (r.is_public = 1 OR r.is_public IS NULL)
        ORDER BY r.created_at DESC
        LIMIT 20
    """)
    rows = [dict(r) for r in c.fetchall()]
    conn.close()

    result = []
    for r in rows:
        subjects_list = []
        if r.get("subjects"):
            try:
                subjects_list = json.loads(r["subjects"])
            except Exception:
                subjects_list = [r["subjects"]]
        elif r.get("subject"):
            subjects_list = [r["subject"]]

        chapters_list = []
        if r.get("chapters"):
            try:
                chapters_list = json.loads(r["chapters"])
            except Exception:
                chapters_list = [r["chapters"]]
        elif r.get("chapter"):
            chapters_list = [r["chapter"]]

        result.append({
            "code": r["code"],
            "host_username": r["host_username"],
            "mode": r["mode"],
            "preset_name": r.get("preset_name"),
            "subjects": subjects_list,
            "chapters": chapters_list,
            "difficulty_tier": r.get("difficulty_tier", "MIXED"),
            "total_questions": r["total_questions"],
            "time_per_question": r["time_per_question"],
            "timing_type": r.get("timing_type", "SYNCHRONIZED"),
            "participant_count": r.get("participant_count", 1),
            "created_at": r["created_at"]
        })

    return result


@router.get("/my/history")
def get_user_test_history(user: dict = Depends(get_current_user), cursor=None, limit: int = 60):
    """Returns past completed mock tests, generated blueprints, and battle rooms with scores and analysis availability."""
    conn = None
    close_conn = False
    if cursor is None:
        conn = get_connection()
        c = conn.cursor()
        close_conn = True
    else:
        c = cursor
    c.execute("""
        SELECT r.id, r.code, r.mode, r.preset_name, r.subject, r.subjects,
               r.chapter, r.chapters, r.target_exam, r.total_questions,
               r.total_duration_minutes, r.status, r.created_at, r.completed_at,
               r.difficulty_tier, r.question_ids, r.is_scheduled, r.scheduled_test_id,
               p.score, p.marks, p.answers, p.is_finished, p.finished_at, p.is_late,
               (SELECT COUNT(*) FROM room_participants WHERE room_id = r.id) as participant_count,
               (SELECT title FROM scheduled_tests WHERE id = r.scheduled_test_id OR room_id = r.id LIMIT 1) as scheduled_title
        FROM rooms r
        JOIN room_participants p ON r.id = p.room_id
        WHERE p.user_id = ?
          AND r.status != 'DELETED'
          AND (r.status IN ('IN_PROGRESS', 'COMPLETED') OR p.is_finished = 1)
        ORDER BY COALESCE(r.completed_at, p.finished_at, r.created_at) DESC
        LIMIT ?
    """, (user["id"], limit))
    rows = [dict(r) for r in c.fetchall()]

    # Collect all question IDs across tests to batch-load question difficulty and Elo ratings
    all_needed_qids = set()
    for r in rows:
        raw_qids = r.get("question_ids")
        if raw_qids:
            try:
                q_list = json.loads(raw_qids) if isinstance(raw_qids, str) else raw_qids
                for qid in q_list:
                    if qid: all_needed_qids.add(str(qid))
            except Exception:
                pass
        raw_ans = r.get("answers") or "{}"
        try:
            ans_map = json.loads(raw_ans) if isinstance(raw_ans, str) else raw_ans
            if isinstance(ans_map, dict):
                for qid in ans_map.keys():
                    if qid and not str(qid).startswith("__"):
                        all_needed_qids.add(str(qid))
        except Exception:
            pass

    questions_meta = {}
    if all_needed_qids:
        try:
            placeholders = ",".join("?" for _ in all_needed_qids)
            c.execute(f"SELECT id, elo_rating, difficulty_tier FROM questions WHERE id IN ({placeholders})", tuple(all_needed_qids))
            for q_row in c.fetchall():
                qid = str(q_row["id"]) if "id" in q_row else str(q_row[0])
                elo_val = q_row.get("elo_rating") if hasattr(q_row, "get") else (q_row["elo_rating"] if "elo_rating" in q_row else q_row[1])
                diff_val = q_row.get("difficulty_tier") if hasattr(q_row, "get") else (q_row["difficulty_tier"] if "difficulty_tier" in q_row else q_row[2])
                questions_meta[qid] = {
                    "elo": float(elo_val or 1500.0),
                    "difficulty_tier": str(diff_val or "MEDIUM").upper()
                }
        except Exception as q_err:
            logger.warning(f"[HISTORY] Error batch-fetching question difficulty metadata: {q_err}")

    if close_conn and conn:
        conn.close()

    history = []
    for r in rows:
        raw_ans = r.get("answers") or "{}"
        try:
            ans_map = json.loads(raw_ans) if isinstance(raw_ans, str) else raw_ans
        except Exception:
            ans_map = {}

        # Accurate attempt filtering:
        # A question is attempted if user selected an option other than NONE/SKIPPED/empty
        attempted_items = []
        for v in ans_map.values():
            if isinstance(v, dict):
                sel = v.get("selected")
                if sel not in ("NONE", "SKIPPED", "", None) and v.get("attempted") is not False:
                    attempted_items.append(v)
            elif isinstance(v, str):
                if v not in ("NONE", "SKIPPED", ""):
                    attempted_items.append({"selected": v, "correct": False})

        total_attempted = len(attempted_items)
        correct_count = sum(1 for v in attempted_items if v.get("correct"))
        incorrect_count = total_attempted - correct_count
        total_questions = max(1, r.get("total_questions") or len(ans_map) or 1)
        unattempted_count = max(0, total_questions - total_attempted)
        accuracy = round((correct_count / total_attempted) * 100, 1) if total_attempted > 0 else 0.0

        # Calculate accurate marks: for MOCK_TEST, (+4/-1 JEE standard)
        max_marks = float(total_questions * 4)
        if r["mode"] == "MOCK_TEST":
            # Authoritatively sum marks from evaluated ans_map
            calc_marks = 0.0
            has_ans_data = False
            for v in ans_map.values():
                if isinstance(v, dict):
                    has_ans_data = True
                    dm = v.get("delta_marks")
                    if dm is not None:
                        calc_marks += float(dm)
                    elif v.get("correct") or v.get("is_dropped"):
                        calc_marks += 4.0
                    elif v.get("selected") not in ("NONE", "SKIPPED", "", None) and v.get("attempted") is not False:
                        calc_marks -= 1.0
                elif isinstance(v, str) and v not in ("NONE", "SKIPPED", ""):
                    has_ans_data = True
                    calc_marks -= 1.0

            stored_marks = float(r["marks"]) if r.get("marks") is not None else None
            max_possible_stored = float(correct_count * 4.0)

            if stored_marks is not None and stored_marks <= max_possible_stored and has_ans_data and abs(stored_marks - calc_marks) < 0.01:
                final_marks = stored_marks
            elif has_ans_data:
                final_marks = calc_marks
            elif stored_marks is not None and stored_marks <= max_possible_stored:
                final_marks = stored_marks
            else:
                final_marks = float(correct_count * 4.0 - incorrect_count * 1.0)

            # Self-heal corrupted marks in database table
            if conn and r.get("marks") is not None and abs(float(r["marks"]) - final_marks) > 0.01:
                try:
                    c.execute("UPDATE room_participants SET marks = ? WHERE room_id = ? AND user_id = ?", (final_marks, r["id"], user["id"]))
                    conn.commit()
                except Exception:
                    pass
        else:
            final_marks = float(r.get("marks") or (correct_count * 4.0 - incorrect_count * 1.0))

        marks_percentage = round((final_marks / max_marks) * 100, 1) if max_marks > 0 else 0.0
        scaled_marks_300 = round((final_marks / max_marks) * 300.0, 1) if max_marks > 0 else 0.0

        participant_count = r.get("participant_count") or 1
        is_group = participant_count > 1

        # Determine question IDs belonging to this test
        test_qids = []
        raw_qids = r.get("question_ids")
        if raw_qids:
            try:
                q_list = json.loads(raw_qids) if isinstance(raw_qids, str) else raw_qids
                test_qids = [str(x) for x in q_list if x]
            except Exception:
                pass
        if not test_qids and isinstance(ans_map, dict):
            test_qids = [str(k) for k in ans_map.keys() if k and not str(k).startswith("__")]

        # Difficulty & Elo Analysis for this examination
        test_elos = [questions_meta[qid]["elo"] for qid in test_qids if qid in questions_meta and questions_meta[qid].get("elo")]
        avg_q_elo = round(sum(test_elos) / len(test_elos)) if test_elos else 1350

        tier_counts = {"EASY": 0, "MEDIUM": 0, "HARD": 0}
        tier_attempted = {"EASY": 0, "MEDIUM": 0, "HARD": 0}
        tier_correct = {"EASY": 0, "MEDIUM": 0, "HARD": 0}

        for qid in test_qids:
            q_tier = questions_meta.get(qid, {}).get("difficulty_tier", "MEDIUM")
            if q_tier not in tier_counts:
                q_tier = "MEDIUM"
            tier_counts[q_tier] += 1

            sub_item = ans_map.get(qid)
            if isinstance(sub_item, dict):
                sel = sub_item.get("selected")
                if sel not in ("NONE", "SKIPPED", "", None) and sub_item.get("attempted") is not False:
                    tier_attempted[q_tier] += 1
                    if sub_item.get("correct") or sub_item.get("is_dropped"):
                        tier_correct[q_tier] += 1

        tier_accuracy = {
            "easy": round((tier_correct["EASY"] / tier_attempted["EASY"]) * 100, 1) if tier_attempted["EASY"] > 0 else None,
            "medium": round((tier_correct["MEDIUM"] / tier_attempted["MEDIUM"]) * 100, 1) if tier_attempted["MEDIUM"] > 0 else None,
            "hard": round((tier_correct["HARD"] / tier_attempted["HARD"]) * 100, 1) if tier_attempted["HARD"] > 0 else None,
        }

        # Difficulty Factor & Difficulty-Adjusted Performance Index
        difficulty_factor = round(avg_q_elo / 1350.0, 3)
        difficulty_adjusted_score = round(marks_percentage * difficulty_factor, 1)

        # Expected marks percentage for an average aspirant on a paper of this Elo:
        expected_marks_pct = round(max(15.0, min(85.0, 50.0 - ((avg_q_elo - 1350.0) / 15.0))), 1)
        performance_vs_expected = round(marks_percentage - expected_marks_pct, 1)

        history.append({
            "room_id": r["id"],
            "code": r["code"],
            "mode": "SCHEDULED_TEST" if (r.get("is_scheduled") or r.get("scheduled_title")) else r["mode"],
            "preset_name": r.get("scheduled_title") or r["preset_name"] or f"Test #{r['code']}",
            "is_scheduled": bool(r.get("is_scheduled") or r.get("scheduled_title")),
            "is_late": bool(r.get("is_late")),
            "scheduled_test_id": r.get("scheduled_test_id"),
            "subject": r["subject"],
            "target_exam": r.get("target_exam", "MIXED"),
            "total_questions": total_questions,
            "duration_minutes": r["total_duration_minutes"],
            "status": r["status"],
            "created_at": r["created_at"],
            "completed_at": r["completed_at"] or r.get("finished_at"),
            "finished_at": r.get("finished_at"),
            "score": r["score"],
            "marks": final_marks,
            "max_marks": max_marks,
            "marks_percentage": marks_percentage,
            "scaled_marks_300": scaled_marks_300,
            "total_attempted": total_attempted,
            "correct_count": correct_count,
            "incorrect_count": incorrect_count,
            "unattempted_count": unattempted_count,
            "accuracy": accuracy,
            "is_finished": bool(r["is_finished"]),
            "participant_count": participant_count,
            "is_group": is_group,
            "difficulty_tier": r.get("difficulty_tier") or ("HARD" if avg_q_elo >= 1550 else ("MEDIUM" if avg_q_elo >= 1350 else "EASY")),
            "avg_question_elo": avg_q_elo,
            "difficulty_factor": difficulty_factor,
            "difficulty_breakdown": tier_counts,
            "tier_accuracy": tier_accuracy,
            "difficulty_adjusted_marks_pct": difficulty_adjusted_score,
            "expected_marks_pct": expected_marks_pct,
            "performance_vs_expected": performance_vs_expected
        })

    return history


@router.get("/user/{username}/history")
def get_user_test_history_by_username(
    username: str,
    current_user: dict = Depends(get_current_user)
):
    """
    Returns past completed mock tests, papers, and battle rooms for candidate.
    STRICT PRIVACY: Only the candidate themselves or an admin can view test history.
    """
    uname_clean = username.strip().lower()
    viewer_name = (current_user.get("username") or "").strip().lower()
    is_admin = bool(current_user.get("is_admin"))

    if viewer_name != uname_clean and not is_admin:
        raise HTTPException(
            status_code=403,
            detail="Test history is private. You can only view your own examination records."
        )

    u = get_user_by_username(username.strip())
    if not u:
        raise HTTPException(status_code=404, detail=f"User '{username}' not found.")
    return get_user_test_history(user=u)



@router.post("/classify-cumulative")
def classify_chapters_for_cumulative_test(
    req: ClassifyCumulativeRequest,
    user: dict = Depends(get_current_user)
):
    """
    Classifies target chapters into 3 cumulative retention buckets
    (Recent ~60%, Consolidation ~25%, Fortress Audit ~15%) based on the student's activity timeline.
    """
    conn = get_connection()
    c = conn.cursor()
    from backend.app.tools.cumulative_engine import classify_user_chapters_cumulative
    res = classify_user_chapters_cumulative(
        cursor=c,
        user_id=user["id"],
        chapters=req.chapters,
        subjects=req.subjects,
        pinned_recent_chapters=req.pinned_recent_chapters
    )
    conn.close()
    return res



@router.post("/create", response_model=RoomState)
def create_room(req: RoomCreateRequest, user: dict = Depends(get_current_user)):
    conn = get_connection()
    c = conn.cursor()

    # Determine multi-subject & multi-chapter filters
    filter_subjects = req.subjects or ([req.subject] if req.subject and req.subject.lower() not in ("all", "any") else [])
    filter_chapters = req.chapters or ([req.chapter] if req.chapter and req.chapter.lower() not in ("all", "any") else [])

    if req.cumulative_mode and not req.preset_name:
        req.preset_name = "Cumulative Retention Exam (60/25/15)"

    # Explicit question IDs specified (e.g. Graveyard Re-Duel or Curated Sets)
    if req.question_ids and len(req.question_ids) > 0:
        if not req.preset_name:
            req.preset_name = "Curated Question Set"
        elif "curated" not in req.preset_name.lower() and "graveyard" not in req.preset_name.lower():
            req.preset_name = f"Curated: {req.preset_name}"
        from backend.app.tools.question_cache import get_questions_cached_batch
        verified_rows = []
        batch_cand_map = get_questions_cached_batch(req.question_ids, cursor=c)
        for qid in req.question_ids:
            cand = batch_cand_map.get(str(qid))
            if cand:
                is_valid, healed_q, _ = audit_and_heal_question(cand)
                if is_valid and healed_q:
                    verified_rows.append(healed_q)
                else:
                    verified_rows.append(cand)
        q_rows = verified_rows
    else:
        target_count = max(3, min(req.question_count, 90))
        from backend.app.tools.mock_selector import select_mock_and_room_questions
        q_rows = select_mock_and_room_questions(
            cursor=c,
            target_count=target_count,
            filter_subjects=filter_subjects,
            filter_chapters=filter_chapters,
            target_exam=req.target_exam or ("MAIN" if req.mode == "MOCK_TEST" else "MIXED"),
            difficulty_tier=req.difficulty_tier or "MIXED",
            question_types=req.question_types,
            question_type_filter=req.question_type_filter,
            mode=req.mode,
            user_ids=[user["id"]],
            cumulative_mode=req.cumulative_mode,
            cumulative_buckets=req.cumulative_buckets,
            allowed_linked_chapters=req.allowed_linked_chapters,
        )

    if not q_rows:
        conn.close()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No questions available matching your filters. Please adjust chapter selection or run 'jee cloud push'."
        )

    question_ids = [r["id"] for r in q_rows]
    room_id = str(uuid.uuid4())
    
    # Generate unique 5-character code
    for _ in range(15):
        code = generate_room_code()
        c.execute("SELECT id FROM rooms WHERE code = ?", (code,))
        if not c.fetchone():
            break
    else:
        code = str(uuid.uuid4())[:5].upper()

    now = datetime.datetime.utcnow().isoformat()
    subjects_json = json.dumps(filter_subjects)
    chapters_json = json.dumps(filter_chapters)

    c.execute("""
        INSERT INTO rooms (
            id, code, host_id, mode, preset_name, subject, subjects, chapter, chapters,
            difficulty_tier, target_exam, question_type_filter, question_ids, total_questions,
            time_per_question, total_duration_minutes, timing_type, is_public, passcode,
            speed_bonus_enabled, negative_marking, base_correct_score, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'LOBBY', ?)
    """, (
        room_id, code, user["id"], req.mode, req.preset_name,
        filter_subjects[0] if len(filter_subjects) == 1 else "Mixed",
        subjects_json,
        filter_chapters[0] if len(filter_chapters) == 1 else "Mixed",
        chapters_json,
        req.difficulty_tier or "MIXED",
        req.target_exam or "MIXED",
        req.question_type_filter or "ALL",
        json.dumps(question_ids), len(question_ids),
        req.time_per_question, req.total_duration_minutes, req.timing_type,
        1 if req.is_public else 0,
        req.passcode.strip() if req.passcode else None,
        1 if req.speed_bonus_enabled else 0,
        req.negative_marking,
        req.base_correct_score,
        now
    ))

    # Add host as first participant
    c.execute("""
        INSERT INTO room_participants (room_id, user_id, current_question_index, score, marks, answers, is_finished)
        VALUES (?, ?, 0, 0, 0.0, '{}', 0)
    """, (room_id, user["id"]))

    conn.commit()
    conn.close()

    return get_room_state(code, user)


@router.post("/join", response_model=RoomState)
async def join_room(req: RoomJoinRequest, user: dict = Depends(get_current_user)):
    code = req.code.strip().upper()
    conn = get_connection()
    c = conn.cursor()

    c.execute("SELECT * FROM rooms WHERE code = ?", (code,))
    room_row = c.fetchone()
    if not room_row:
        conn.close()
        raise HTTPException(status_code=404, detail=f"Battle room with code '{code}' not found.")

    room = dict(room_row)
    room_id = room["id"]

    # Verify Passcode if room is private
    if room.get("passcode"):
        user_passcode = (req.passcode or "").strip()
        if user_passcode != room["passcode"]:
            conn.close()
            raise HTTPException(status_code=403, detail="Incorrect room passcode.")

    # Check if participant already in room
    c.execute("SELECT * FROM room_participants WHERE room_id = ? AND user_id = ?", (room_id, user["id"]))
    existing = c.fetchone()

    # Block CBT entry if scheduled examination has passed its deadline
    if room.get("is_scheduled") or room.get("scheduled_test_id"):
        st_id = room.get("scheduled_test_id")
        c.execute("SELECT deadline_time FROM scheduled_tests WHERE id = ? OR room_id = ?", (st_id, room_id))
        st_dl = c.fetchone()
        if st_dl:
            dl_str = st_dl[0] if isinstance(st_dl, (tuple, list)) else st_dl["deadline_time"]
            if dl_str:
                try:
                    clean_dl = str(dl_str).strip().replace("Z", "+00:00")
                    dl_dt = datetime.datetime.fromisoformat(clean_dl)
                    if dl_dt.tzinfo is None:
                        dl_dt = dl_dt.replace(tzinfo=datetime.timezone.utc)
                    now_utc = datetime.datetime.now(datetime.timezone.utc)
                    if now_utc > dl_dt:
                        is_fin = False
                        if existing:
                            is_fin = bool(existing["is_finished"] if hasattr(existing, "__getitem__") else existing[6])
                        if not is_fin:
                            conn.close()
                            raise HTTPException(
                                status_code=403,
                                detail="The deadline for this examination has passed. CBT mode is no longer available. You can download the question paper PDF to practice offline."
                            )
                except HTTPException:
                    raise
                except Exception:
                    pass

    if not existing:
        if not room.get("is_scheduled") and room["status"] not in ("LOBBY", "IN_PROGRESS"):
            conn.close()
            raise HTTPException(status_code=400, detail="This match has already completed.")

        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        c.execute("""
            INSERT INTO room_participants (
                room_id, user_id, current_question_index, score, marks, answers,
                is_finished, question_started_at, is_late
            )
            VALUES (?, ?, 0, 0, 0.0, '{}', 0, ?, 0)
        """, (room_id, user["id"], now_iso))
        conn.commit()

    conn.close()

    state = get_room_state(code, user)
    await room_hub.broadcast_to_room(code, "PLAYER_JOINED", {
        "user_id": user["id"],
        "username": user["username"],
        "avatar_id": user.get("avatar_id", "default"),
        "avatar_image_url": user.get("avatar_image_url"),
        "participants_count": len(state.participants)
    })

    return state


@router.post("/{code}/remove_player", response_model=RoomState)
async def remove_player_from_room(code: str, req: RemovePlayerRequest, user: dict = Depends(get_current_user)):
    """Allows the room host to remove/kick any participant from the lobby."""
    code = code.strip().upper()
    conn = get_connection()
    c = conn.cursor()

    c.execute("SELECT * FROM rooms WHERE code = ?", (code,))
    room_row = c.fetchone()
    if not room_row:
        conn.close()
        raise HTTPException(status_code=404, detail="Room not found.")

    room = dict(room_row)
    room_id = room["id"]

    # Only room host has kick permissions
    if room["host_id"] != user["id"]:
        conn.close()
        raise HTTPException(status_code=403, detail="Only the room host can remove players.")

    target_user_id = req.user_id.strip()
    if target_user_id == user["id"]:
        conn.close()
        raise HTTPException(status_code=400, detail="Cannot remove yourself as host. Transfer host or leave instead.")

    # Remove target participant
    c.execute("DELETE FROM room_participants WHERE room_id = ? AND user_id = ?", (room_id, target_user_id))
    conn.commit()
    conn.close()


    state = get_room_state(code, user)
    # Broadcast kicked event to room participants
    await room_hub.broadcast_to_room(code, "PLAYER_KICKED", {
        "user_id": target_user_id,
        "kicked_by": user["username"],
        "participants_count": len(state.participants)
    })
    return state


@router.get("/{code}", response_model=RoomState)
def get_room_details(code: str, user: dict = Depends(get_current_user)):
    return get_room_state(code.strip().upper(), user)


@router.delete("/{code}")
def delete_test_room(code: str, user: dict = Depends(get_current_user)):
    """
    Permanently deletes a completed, abandoned, or old test room record for the calling user.
    - If user is sole participant or creator: removes room & participants entirely.
    - If multi-participant battle: wipes user's participation from the test.
    - Clears mock history caches so AIR engine re-calibrates immediately.
    """
    code_norm = code.strip().upper()
    conn = get_connection()
    c = conn.cursor()
    try:
        c.execute("SELECT id, host_id, code FROM rooms WHERE code = ? COLLATE NOCASE", (code_norm,))
        room = c.fetchone()
        if not room:
            # Idempotent response if already deleted
            return {
                "status": "success",
                "message": f"Test #{code_norm} removed from records.",
                "code": code_norm
            }

        room_id = room["id"]
        user_id = str(user["id"])

        # Check if user is participant or host
        c.execute("SELECT user_id FROM room_participants WHERE room_id = ? AND user_id = ?", (room_id, user_id))
        part = c.fetchone()

        if not part and str(room["host_id"]) != user_id:
            raise HTTPException(status_code=403, detail="You do not have permission to delete this test paper.")

        # Delete user's participation record
        c.execute("DELETE FROM room_participants WHERE room_id = ? AND user_id = ?", (room_id, user_id))

        # Check if room is associated with a scheduled test
        c.execute("SELECT id, created_by_user_id FROM scheduled_tests WHERE room_id = ?", (room_id,))
        st_row = c.fetchone()
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()

        if st_row:
            st_id = st_row["id"] if hasattr(st_row, "__getitem__") else st_row[0]
            st_creator = str(st_row["created_by_user_id"] if hasattr(st_row, "__getitem__") else st_row[1])
            is_creator = (st_creator == user_id or str(room["host_id"]) == user_id)

            # Record in user_deleted_tests so it is removed from tests for this account
            c.execute("""
                INSERT OR REPLACE INTO user_deleted_tests (user_id, test_id, room_id, deleted_at)
                VALUES (?, ?, ?, ?)
            """, (user_id, st_id, room_id, now_iso))

            if is_creator:
                # If creator deleted it: permanently delete scheduled test and room
                c.execute("UPDATE scheduled_tests SET status = 'DELETED' WHERE id = ?", (st_id,))
                c.execute("DELETE FROM room_participants WHERE room_id = ?", (room_id,))
                c.execute("UPDATE rooms SET status = 'DELETED' WHERE id = ?", (room_id,))
                c.execute("DELETE FROM rooms WHERE id = ?", (room_id,))
        else:
            # Standard room / solo mock test deletion: record dismissal
            c.execute("""
                INSERT OR REPLACE INTO user_deleted_tests (user_id, test_id, room_id, deleted_at)
                VALUES (?, ?, ?, ?)
            """, (user_id, room_id, room_id, now_iso))

        # Check remaining participants
        c.execute("SELECT COUNT(*) as cnt FROM room_participants WHERE room_id = ?", (room_id,))
        cnt_row = c.fetchone()
        rem_count = cnt_row["cnt"] if cnt_row else 0

        # If no participants left or host requested delete on a solo mock, wipe the room
        if rem_count == 0 or str(room["host_id"]) == user_id:
            c.execute("DELETE FROM room_participants WHERE room_id = ?", (room_id,))
            c.execute("UPDATE rooms SET status = 'DELETED' WHERE id = ?", (room_id,))
            c.execute("DELETE FROM rooms WHERE id = ?", (room_id,))

        conn.commit()
    finally:
        conn.close()

    # Invalidate relevant caches
    try:
        from backend.app.tools.air_engine import invalidate_user_mock_history_cache
        invalidate_user_mock_history_cache(user["id"])
    except Exception:
        pass

    try:
        from backend.app.tools.jee_syllabus import invalidate_unified_chapter_cache
        invalidate_unified_chapter_cache(user["id"])
    except Exception:
        pass

    invalidate_user_cache(user["id"])

    return {
        "status": "success",
        "message": f"Test #{code_norm} removed from records.",
        "code": code_norm
    }


def get_room_state(code: str, user: dict) -> RoomState:
    conn = get_connection()
    c = conn.cursor()

    c.execute("SELECT * FROM rooms WHERE code = ?", (code.upper(),))
    room_row = c.fetchone()
    if not room_row or (room_row["status"] if hasattr(room_row, "__getitem__") else None) == "DELETED":
        conn.close()
        raise HTTPException(status_code=404, detail="Room not found or has been deleted.")

    room = dict(room_row)
    room_id = room["id"]

    # Fetch participants
    c.execute("""
        SELECT p.*, u.username, u.avatar_id, u.avatar_image_url, u.title, u.overall_elo
        FROM room_participants p
        JOIN users u ON p.user_id = u.id
        WHERE p.room_id = ?
        ORDER BY p.score DESC, p.marks DESC
    """, (room_id,))
    part_rows = [dict(r) for r in c.fetchall()]

    participants = []
    is_mock = room["mode"] == "MOCK_TEST"
    in_progress = room["status"] == "IN_PROGRESS"

    for idx, p in enumerate(part_rows, start=1):
        # In mock test while in progress, blind scores to preserve exam authenticity
        display_score = 0 if (is_mock and in_progress) else p["score"]
        display_marks = 0.0 if (is_mock and in_progress) else p["marks"]

        participants.append(ParticipantScore(
            user_id=p["user_id"],
            username=p["username"],
            avatar_id=p.get("avatar_id") or "default",
            avatar_image_url=p.get("avatar_image_url"),
            title=p.get("title") or "JEE Aspirant",
            score=display_score,
            marks=display_marks,
            current_question_index=p["current_question_index"],
            is_finished=bool(p["is_finished"]),
            rank=idx,
            question_started_at=p.get("question_started_at"),
            finished_at=p.get("finished_at")
        ))

    # Fetch questions
    q_ids = json.loads(room["question_ids"])
    current_q = None
    all_qs = []

    if is_mock or in_progress or room["status"] == "COMPLETED":
        # Load questions from in-memory hot cache (0ms instant batch retrieval)
        from backend.app.tools.question_cache import get_questions_cached_batch
        q_batch_map = get_questions_cached_batch(q_ids, cursor=c)
        for q_id in q_ids:
            qd = q_batch_map.get(str(q_id))
            if qd:
                all_qs.append(row_to_question_out(qd))

        if is_mock and all_qs:
            subj_sort = {"physics": 1, "chemistry": 2, "mathematics": 3, "maths": 3}
            all_qs.sort(key=lambda q: subj_sort.get((q.subject or "").lower(), 99))

    if in_progress and not is_mock:
        # Find calling user's current question in Speed Duel
        my_part = next((p for p in part_rows if p["user_id"] == user["id"]), None)
        if my_part and not my_part["is_finished"]:
            curr_idx = my_part["current_question_index"]
            if curr_idx < len(all_qs):
                current_q = all_qs[curr_idx]

    conn.close()

    # Parse subjects & chapters
    subjects_list = []
    if room.get("subjects"):
        try:
            subjects_list = json.loads(room["subjects"])
        except Exception:
            subjects_list = [room["subjects"]]

    chapters_list = []
    if room.get("chapters"):
        try:
            chapters_list = json.loads(room["chapters"])
        except Exception:
            chapters_list = [room["chapters"]]

    # Global server-synchronized time calculation
    time_rem_sec = None
    started_at_str = room.get("started_at")
    now_iso = datetime.datetime.utcnow().isoformat()
    if in_progress:
        if is_mock:
            total_sec = (room.get("total_duration_minutes") or 60) * 60
            if room.get("is_scheduled"):
                my_p = next((p for p in part_rows if p["user_id"] == user["id"]), None)
                p_start = my_p.get("question_started_at") if my_p else None
                if p_start:
                    try:
                        p_start_dt = datetime.datetime.fromisoformat(p_start.replace("Z", "+00:00")).replace(tzinfo=None)
                        now_dt = datetime.datetime.utcnow()
                        p_elapsed = int((now_dt - p_start_dt).total_seconds())
                        time_rem_sec = max(0, total_sec - p_elapsed)
                        started_at_str = p_start
                    except Exception:
                        time_rem_sec = total_sec
                        started_at_str = p_start or now_iso
                else:
                    time_rem_sec = total_sec
                    started_at_str = now_iso
            elif started_at_str:
                try:
                    started_dt = datetime.datetime.fromisoformat(started_at_str.replace("Z", "+00:00")).replace(tzinfo=None)
                    now_dt = datetime.datetime.utcnow()
                    elapsed_total = int((now_dt - started_dt).total_seconds())
                    time_rem_sec = max(0, total_sec - elapsed_total)
                except Exception:
                    time_rem_sec = None
        elif started_at_str:
            try:
                started_dt = datetime.datetime.fromisoformat(started_at_str.replace("Z", "+00:00")).replace(tzinfo=None)
                now_dt = datetime.datetime.utcnow()
                elapsed_total = int((now_dt - started_dt).total_seconds())
                # Speed Duel: compute remaining time on current question for this player
                my_p = next((p for p in part_rows if p["user_id"] == user["id"]), None)
                if my_p and not my_p.get("is_finished"):
                    q_start_str = my_p.get("question_started_at") or started_at_str
                    q_start_dt = datetime.datetime.fromisoformat(q_start_str.replace("Z", "+00:00")).replace(tzinfo=None)
                    q_elapsed = int((now_dt - q_start_dt).total_seconds())
                    time_per_q = room.get("time_per_question") or 90
                    time_rem_sec = max(0, time_per_q - q_elapsed)
                else:
                    total_duel_sec = room["total_questions"] * (room.get("time_per_question") or 90)
                    time_rem_sec = max(0, total_duel_sec - elapsed_total)
            except Exception:
                time_rem_sec = None

    return RoomState(
        id=room["id"],
        code=room["code"],
        host_id=room["host_id"],
        mode=room["mode"],
        preset_name=room.get("preset_name"),
        subject=room.get("subject"),
        subjects=subjects_list,
        chapter=room.get("chapter"),
        chapters=chapters_list,
        difficulty_tier=room.get("difficulty_tier") or "MIXED",
        target_exam=room.get("target_exam") or "MIXED",
        question_type_filter=room.get("question_type_filter") or "ALL",
        total_questions=room["total_questions"],
        time_per_question=room["time_per_question"],
        total_duration_minutes=room["total_duration_minutes"],
        timing_type=room.get("timing_type", "SYNCHRONIZED"),
        is_public=bool(room.get("is_public", 1)),
        has_passcode=bool(room.get("passcode")),
        speed_bonus_enabled=bool(room.get("speed_bonus_enabled", 1)),
        negative_marking=room.get("negative_marking", -25.0),
        base_correct_score=room.get("base_correct_score", 100.0),
        status=room["status"],
        participants=participants,
        current_question=current_q,
        all_questions=all_qs if is_mock else None,
        time_remaining_seconds=time_rem_sec,
        started_at=started_at_str,
        server_time=now_iso,
        tournament_id=room.get("tournament_id"),
        tournament_match_id=room.get("tournament_match_id"),
        is_scheduled=bool(room.get("is_scheduled", 0)),
        scheduled_test_id=room.get("scheduled_test_id")
    )


def clean_abandoned_rooms():
    """
    Safely purges truly abandoned, unstarted ghost rooms without ever touching completed tests,
    submitted answers, or active test histories:
    1. Rooms in 'LOBBY' created > 30 minutes ago where zero participants took part.
    2. Empty rooms with zero participants that have no answers or scores.
    3. Never deletes COMPLETED rooms or rooms with submitted candidate answers/scores.
    """
    try:
        conn = get_connection()
        c = conn.cursor()
        now = datetime.datetime.utcnow()
        lobby_cutoff = (now - datetime.timedelta(minutes=30)).isoformat()

        # Only select dead unstarted lobby rooms that have ZERO answers, zero scores, and zero finished participants
        c.execute("""
            SELECT id, code FROM rooms
            WHERE (
                (status = 'LOBBY' AND created_at < ?)
                OR (
                    status = 'ABANDONED'
                    AND (SELECT COUNT(*) FROM room_participants p WHERE p.room_id = rooms.id AND (p.is_finished = 1 OR p.score > 0 OR p.answers != '{}')) = 0
                )
            )
            AND (SELECT COUNT(*) FROM room_participants p WHERE p.room_id = rooms.id AND (p.is_finished = 1 OR p.score > 0 OR p.answers != '{}')) = 0
        """, (lobby_cutoff,))
        stale_rooms = [dict(r) for r in c.fetchall()]

        for r in stale_rooms:
            c.execute("DELETE FROM room_participants WHERE room_id = ?", (r["id"],))
            c.execute("DELETE FROM rooms WHERE id = ?", (r["id"],))

        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[Auto-Cleanup Rooms]: {e}")


class TransferHostRequest(BaseModel):
    new_host_id: str


@router.post("/{code}/leave")
async def leave_room(code: str, user: dict = Depends(get_current_user)):
    """Removes user from unstarted lobby, or marks finished in-flight while preserving test history & answers."""
    code = code.strip().upper()
    conn = get_connection()
    c = conn.cursor()

    c.execute("SELECT * FROM rooms WHERE code = ?", (code,))
    room_row = c.fetchone()
    if not room_row:
        conn.close()
        return {"success": True, "message": "Room already closed or deleted."}

    room = dict(room_row)
    room_id = room["id"]

    if room.get("status") == "LOBBY":
        # In pre-match LOBBY: safely remove leaving participant from the room
        c.execute("DELETE FROM room_participants WHERE room_id = ? AND user_id = ?", (room_id, user["id"]))
    else:
        # Match/Test is IN_PROGRESS or COMPLETED: PRESERVE candidate participant record and answers!
        c.execute("""
            UPDATE room_participants
            SET is_finished = 1, finished_at = COALESCE(finished_at, ?)
            WHERE room_id = ? AND user_id = ?
        """, (datetime.datetime.utcnow().isoformat(), room_id, user["id"]))

    # Query remaining active participants
    c.execute("""
        SELECT p.user_id, u.username, p.is_finished, p.score, p.answers
        FROM room_participants p
        JOIN users u ON p.user_id = u.id
        WHERE p.room_id = ?
        ORDER BY p.rowid ASC
    """, (room_id,))
    remaining = [dict(r) for r in c.fetchall()]

    if len(remaining) == 0:
        if room.get("status") == "LOBBY":
            # Unstarted lobby with no players: clean up the empty lobby
            c.execute("DELETE FROM room_participants WHERE room_id = ?", (room_id,))
            c.execute("DELETE FROM rooms WHERE id = ?", (room_id,))
            conn.commit()
            conn.close()
            await room_hub.broadcast_to_room(code, "ROOM_CLOSED", {"reason": "All players departed."})
            return {
                "success": True,
                "remaining_participants": 0,
                "room_deleted": True
            }
        else:
            # Test or duel had commenced: Mark COMPLETED so candidate scorecards and test archives are NEVER lost!
            c.execute("UPDATE rooms SET status = 'COMPLETED', completed_at = COALESCE(completed_at, ?) WHERE id = ?",
                      (datetime.datetime.utcnow().isoformat(), room_id))
            conn.commit()
            conn.close()
            return {
                "success": True,
                "remaining_participants": 0,
                "room_completed": True
            }

    new_host_id = room["host_id"]
    host_changed = False

    if room["host_id"] == user["id"]:
        new_host_id = remaining[0]["user_id"]
        host_changed = True
        c.execute("UPDATE rooms SET host_id = ? WHERE id = ?", (new_host_id, room_id))

    conn.commit()
    conn.close()

    await room_hub.broadcast_to_room(code, "PLAYER_LEFT", {
        "user_id": user["id"],
        "username": user["username"],
        "remaining_count": len(remaining),
        "new_host_id": new_host_id if host_changed else None
    })

    if host_changed:
        await room_hub.broadcast_to_room(code, "HOST_CHANGED", {
            "new_host_id": new_host_id,
            "new_host_username": remaining_humans[0]["username"]
        })

    return {
        "success": True,
        "remaining_participants": len(remaining),
        "host_changed": host_changed,
        "new_host_id": new_host_id
    }


@router.get("/user/active")
def get_user_active_room(user: dict = Depends(get_current_user)):
    """
    Returns the user's current active IN_PROGRESS room if any, else null.
    Powers the Chess.com-style ongoing match banner on the Dashboard.
    """
    conn = get_connection()
    c = conn.cursor()
    c.execute("""
        SELECT r.code
        FROM rooms r
        JOIN room_participants p ON r.id = p.room_id
        WHERE p.user_id = ? AND r.status = 'IN_PROGRESS' AND p.is_finished = 0
        ORDER BY r.created_at DESC
        LIMIT 1
    """, (user["id"],))
    row = c.fetchone()
    conn.close()
    if not row:
        return {"active_room": None}
    try:
        state = get_room_state(row["code"], user)
        return {"active_room": state}
    except Exception:
        return {"active_room": None}


@router.post("/{code}/forfeit")
async def forfeit_room(code: str, user: dict = Depends(get_current_user)):
    """
    Forfeits/abandons an active match for the calling player.
    Marks them as finished and triggers match completion if all players are done.
    """
    code = code.strip().upper()
    conn = get_connection()
    c = conn.cursor()

    c.execute("SELECT * FROM rooms WHERE code = ?", (code,))
    room_row = c.fetchone()
    if not room_row:
        conn.close()
        raise HTTPException(status_code=404, detail="Room not found.")

    room = dict(room_row)
    room_id = room["id"]
    now = datetime.datetime.utcnow().isoformat()

    c.execute("SELECT * FROM room_participants WHERE room_id = ? AND user_id = ?", (room_id, user["id"]))
    p_row = c.fetchone()
    if not p_row:
        conn.close()
        raise HTTPException(status_code=400, detail="You are not a participant in this room.")

    c.execute("""
        UPDATE room_participants
        SET is_finished = 1, finished_at = ?
        WHERE room_id = ? AND user_id = ?
    """, (now, room_id, user["id"]))

    c.execute("SELECT COUNT(*) as unfinished FROM room_participants WHERE room_id = ? AND is_finished = 0", (room_id,))
    unfinished_count = c.fetchone()["unfinished"]

    match_completed = False
    if unfinished_count == 0:
        c.execute("UPDATE rooms SET status = 'COMPLETED', completed_at = ? WHERE id = ?", (now, room_id))
        match_completed = True

    conn.commit()
    conn.close()

    await room_hub.broadcast_to_room(code, "PLAYER_FINISHED", {
        "user_id": user["id"],
        "username": user["username"],
        "is_finished": True,
        "is_forfeit": True
    })

    if match_completed:
        await room_hub.broadcast_to_room(code, "MATCH_COMPLETED", {"completed_at": now})

    return {"success": True, "message": "Match forfeited successfully.", "match_completed": match_completed}


@router.post("/{code}/transfer_host")
async def transfer_host(code: str, req: TransferHostRequest, user: dict = Depends(get_current_user)):
    """Allows current host to manually transfer leadership to another player in the lobby."""
    code = code.strip().upper()
    conn = get_connection()
    c = conn.cursor()

    c.execute("SELECT * FROM rooms WHERE code = ?", (code,))
    room_row = c.fetchone()
    if not room_row:
        conn.close()
        raise HTTPException(status_code=404, detail="Room not found.")

    room = dict(room_row)
    if room["host_id"] != user["id"]:
        conn.close()
        raise HTTPException(status_code=403, detail="Only the current host can transfer host privileges.")

    c.execute("""
        SELECT p.user_id, u.username
        FROM room_participants p
        JOIN users u ON p.user_id = u.id
        WHERE p.room_id = ? AND p.user_id = ?
    """, (room["id"], req.new_host_id))
    target = c.fetchone()
    if not target:
        conn.close()
        raise HTTPException(status_code=400, detail="Target player is not a participant in this room.")

    c.execute("UPDATE rooms SET host_id = ? WHERE id = ?", (req.new_host_id, room["id"]))
    conn.commit()
    conn.close()

    await room_hub.broadcast_to_room(code, "HOST_CHANGED", {
        "new_host_id": req.new_host_id,
        "new_host_username": target["username"]
    })

    return {"success": True, "new_host_id": req.new_host_id}


@router.post("/{code}/claim_host")
async def claim_host(code: str, user: dict = Depends(get_current_user)):
    """Allows an active participant to claim host status if the existing host has disconnected or departed."""
    code = code.strip().upper()
    conn = get_connection()
    c = conn.cursor()

    c.execute("SELECT * FROM rooms WHERE code = ?", (code,))
    room_row = c.fetchone()
    if not room_row:
        conn.close()
        raise HTTPException(status_code=404, detail="Room not found.")

    room = dict(room_row)
    room_id = room["id"]

    # Verify caller is an active participant in this room
    c.execute("SELECT 1 FROM room_participants WHERE room_id = ? AND user_id = ?", (room_id, user["id"]))
    if not c.fetchone():
        conn.close()
        raise HTTPException(status_code=403, detail="You are not a participant in this room.")

    # Check if registered host is in participants and connected
    c.execute("SELECT 1 FROM room_participants WHERE room_id = ? AND user_id = ?", (room_id, room["host_id"]))
    host_is_participant = bool(c.fetchone())
    host_is_connected = room["host_id"] in room_hub.active_rooms.get(code, {})

    if host_is_participant and host_is_connected and room["host_id"] != user["id"]:
        conn.close()
        raise HTTPException(status_code=400, detail="The current host is still active in the room.")

    c.execute("UPDATE rooms SET host_id = ? WHERE id = ?", (user["id"], room_id))
    conn.commit()
    conn.close()

    await room_hub.broadcast_to_room(code, "HOST_CHANGED", {
        "new_host_id": user["id"],
        "new_host_username": user["username"]
    })

    return {"success": True, "new_host_id": user["id"]}



@router.post("/{code}/start", response_model=RoomState)
async def start_room(code: str, user: dict = Depends(get_current_user)):
    code = code.strip().upper()
    conn = get_connection()
    c = conn.cursor()

    c.execute("SELECT * FROM rooms WHERE code = ?", (code,))
    room_row = c.fetchone()
    if not room_row:
        conn.close()
        raise HTTPException(status_code=404, detail="Room not found.")

    room = dict(room_row)
    room_id = room["id"]

    # Check caller is a participant
    c.execute("SELECT 1 FROM room_participants WHERE room_id = ? AND user_id = ?", (room_id, user["id"]))
    if not c.fetchone():
        conn.close()
        raise HTTPException(status_code=403, detail="You are not a participant in this room.")

    # Host verification with self-healing fallback
    if room["host_id"] != user["id"]:
        # If this is a tournament match, promote human caller to host
        if room.get("tournament_id"):
            c.execute("UPDATE rooms SET host_id = ? WHERE id = ?", (user["id"], room_id))
            conn.commit()
            room["host_id"] = user["id"]
            await room_hub.broadcast_to_room(code, "HOST_CHANGED", {
                "new_host_id": user["id"],
                "new_host_username": user["username"]
            })
        else:
            c.execute("SELECT 1 FROM room_participants WHERE room_id = ? AND user_id = ?", (room_id, room["host_id"]))
            host_in_room = bool(c.fetchone())
            host_connected = room["host_id"] in room_hub.active_rooms.get(code, {})

            # If listed host has left participants or disconnected, auto-promote caller
            if not host_in_room or not host_connected:
                c.execute("UPDATE rooms SET host_id = ? WHERE id = ?", (user["id"], room_id))
                conn.commit()
                room["host_id"] = user["id"]
                await room_hub.broadcast_to_room(code, "HOST_CHANGED", {
                    "new_host_id": user["id"],
                    "new_host_username": user["username"]
                })
            else:
                conn.close()
                raise HTTPException(status_code=403, detail="Only the room host can start the battle.")

    if room["status"] != "LOBBY":
        # If this is a scheduled test room or mock test already in progress/active, smoothly ensure participant and return state
        if room.get("is_scheduled") or room.get("mode") == "MOCK_TEST":
            now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
            c.execute("SELECT 1 FROM room_participants WHERE room_id = ? AND user_id = ?", (room_id, user["id"]))
            if not c.fetchone():
                c.execute("""
                    INSERT INTO room_participants (
                        room_id, user_id, current_question_index, score, marks, answers,
                        is_finished, question_started_at, is_late
                    )
                    VALUES (?, ?, 0, 0, 0.0, '{}', 0, ?, 0)
                """, (room_id, user["id"], now_iso))
                conn.commit()
            conn.close()
            return get_room_state(code, user)

        conn.close()
        raise HTTPException(status_code=400, detail="Match has already started or completed.")

    # Retrieve all participants currently in the room
    c.execute("SELECT user_id FROM room_participants WHERE room_id = ?", (room_id,))
    participant_rows = c.fetchall()
    participant_ids = [
        r[0] if isinstance(r, (list, tuple)) else (r.get("user_id") if hasattr(r, "get") else r["user_id"])
        for r in participant_rows
    ]

    is_explicit_set = bool(
        room.get("preset_name")
        and any(k in str(room.get("preset_name")).lower() for k in ("curated", "graveyard"))
    )

    # For multiplayer rooms (more than 1 participant) with dynamic question selection,
    # re-select questions taking into account all participants' seen history so that
    # the test soft-forces questions unseen by ANY of the participants.
    if len(participant_ids) > 1 and not is_explicit_set:
        filter_subjects = []
        if room.get("subjects"):
            try:
                filter_subjects = json.loads(room["subjects"])
            except Exception:
                pass
        if not filter_subjects and room.get("subject") and room.get("subject").lower() not in ("mixed", "all", "any"):
            filter_subjects = [room["subject"]]

        filter_chapters = []
        if room.get("chapters"):
            try:
                filter_chapters = json.loads(room["chapters"])
            except Exception:
                pass
        if not filter_chapters and room.get("chapter") and room.get("chapter").lower() not in ("mixed", "all", "any"):
            filter_chapters = [room["chapter"]]

        target_count = room.get("total_questions") or 0
        if target_count < 3:
            try:
                existing_qids = json.loads(room.get("question_ids") or "[]")
                target_count = len(existing_qids)
            except Exception:
                target_count = 25

        if target_count >= 3:
            from backend.app.tools.mock_selector import select_mock_and_room_questions
            q_rows = select_mock_and_room_questions(
                cursor=c,
                target_count=target_count,
                filter_subjects=filter_subjects,
                filter_chapters=filter_chapters,
                target_exam=room.get("target_exam") or ("MAIN" if room.get("mode") == "MOCK_TEST" else "MIXED"),
                difficulty_tier=room.get("difficulty_tier") or "MIXED",
                question_type_filter=room.get("question_type_filter") or "ALL",
                mode=room.get("mode") or "MOCK_TEST",
                user_ids=participant_ids,
                exclude_room_id=room_id,
            )
            if q_rows and len(q_rows) == target_count:
                new_q_ids = [r["id"] for r in q_rows]
                c.execute(
                    "UPDATE rooms SET question_ids = ?, total_questions = ? WHERE id = ?",
                    (json.dumps(new_q_ids), len(new_q_ids), room_id),
                )
                conn.commit()
                room["question_ids"] = json.dumps(new_q_ids)
                room["total_questions"] = len(new_q_ids)

    now = datetime.datetime.utcnow().isoformat()
    c.execute("UPDATE rooms SET status = 'IN_PROGRESS', started_at = ? WHERE id = ?", (now, room_id))
    c.execute("UPDATE room_participants SET question_started_at = ? WHERE room_id = ?", (now, room_id))
    conn.commit()

    conn.close()

    await room_hub.broadcast_to_room(code, "MATCH_STARTED", {"started_at": now})

    return get_room_state(code, user)



class BulkSubmissionRequest(BaseModel):
    answers: Dict[str, str]  # question_id -> selected_option
    total_time_seconds: int
    question_times: Optional[Dict[str, int]] = None
    timeline: Optional[List[Dict[str, Any]]] = None

@router.post("/{code}/submit_bulk")
async def submit_bulk_mock(
    code: str,
    req: BulkSubmissionRequest,
    background_tasks: BackgroundTasks,
    user: dict = Depends(get_current_user)
):
    """Submits entire mock test at once upon completion."""
    code = code.strip().upper()
    conn = get_connection()
    c = conn.cursor()

    c.execute("SELECT * FROM rooms WHERE code = ?", (code,))
    room_row = c.fetchone()
    if not room_row:
        conn.close()
        raise HTTPException(status_code=404, detail="Room not found.")

    room = dict(room_row)
    room_id = room["id"]

    c.execute("SELECT * FROM room_participants WHERE room_id = ? AND user_id = ?", (room_id, user["id"]))
    p_row = c.fetchone()
    if not p_row:
        conn.close()
        raise HTTPException(status_code=400, detail="You are not a participant in this room.")

    p = dict(p_row)
    if p["is_finished"]:
        conn.close()
        raise HTTPException(status_code=400, detail="You have already submitted this test.")

    q_ids = json.loads(room["question_ids"])
    answers_dict = {}
    total_score = 0
    total_marks = 0.0
    now = datetime.datetime.utcnow().isoformat()
    total_correct = 0
    attempted_count = 0
    telemetry_items = []

    base_score = room.get("base_correct_score", 100.0)
    neg_penalty = room.get("negative_marking", -25.0)

    from backend.app.tools.question_cache import get_questions_cached_batch
    questions_map = get_questions_cached_batch(q_ids, cursor=c)
    has_per_q_times = bool(req.question_times and any(v > 0 for v in req.question_times.values()))
    max_exam_duration = max(3600, (room.get("total_duration_minutes", 180) + 15) * 60)
    safe_total_time = min(max_exam_duration, max(1, req.total_time_seconds))
    for q_id in q_ids:
        user_choice = req.answers.get(q_id, "NONE")
        if has_per_q_times:
            # Respect genuine tracked time per question; unvisited / skipped questions stay 0
            q_time = max(0, int(req.question_times.get(q_id, 0) or 0))
            q_time = min(q_time, safe_total_time)
        else:
            q_time = max(1, safe_total_time // max(1, len(q_ids)))

        q = questions_map.get(str(q_id))
        if not q:
            continue

        is_skipped = user_choice in ("NONE", "SKIPPED", "", None)
        if is_skipped:
            delta_score = 0
            delta_marks = 0.0
            is_corr = False
        else:
            correct_ans = q["correct_answer"]
            q_type = q.get("question_type", "MCQ")

            attempted_count += 1
            is_corr = is_answer_correct(user_choice, correct_ans, q_type)
            if is_corr:
                delta_score = int(base_score)
                delta_marks = 4.0
                total_correct += 1
            else:
                delta_score = int(neg_penalty)
                delta_marks = -1.0

        telemetry_items.append({
            "question_id": q["id"],
            "subject": q.get("subject"),
            "chapter": q.get("chapter"),
            "is_correct": is_corr,
            "is_skipped": is_skipped,
            "user_choice": user_choice,
            "time_spent": q_time,
            "question_elo": float(q.get("elo_rating") or 1500.0),
            "question_dict": dict(q)
        })

        total_score += delta_score
        total_marks += delta_marks
        answers_dict[q_id] = {
            "selected": user_choice,
            "correct": is_corr,
            "delta_score": delta_score,
            "delta_marks": delta_marks,
            "time_spent": q_time,
            "time_spent_seconds": q_time
        }

    if req.timeline:
        answers_dict["__meta_timeline"] = req.timeline


    is_late_val = 0
    if room.get("is_scheduled") or room.get("scheduled_test_id"):
        st_id = room.get("scheduled_test_id")
        c.execute("SELECT deadline_time FROM scheduled_tests WHERE id = ? OR room_id = ?", (st_id, room_id))
        st_dl = c.fetchone()
        if st_dl:
            dl_str = st_dl[0] if isinstance(st_dl, (tuple, list)) else st_dl["deadline_time"]
            if dl_str:
                try:
                    clean_dl = str(dl_str).strip().replace("Z", "+00:00")
                    dl_dt = datetime.datetime.fromisoformat(clean_dl)
                    if dl_dt.tzinfo is None:
                        dl_dt = dl_dt.replace(tzinfo=datetime.timezone.utc)
                    now_utc = datetime.datetime.now(datetime.timezone.utc)
                    if now_utc > dl_dt:
                        is_late_val = 1
                except Exception:
                    pass

    c.execute("""
        UPDATE room_participants
        SET score = ?, marks = ?, current_question_index = ?, answers = ?, is_finished = 1, finished_at = ?, is_late = ?
        WHERE room_id = ? AND user_id = ?
    """, (total_score, total_marks, attempted_count, json.dumps(answers_dict), now, is_late_val, room_id, user["id"]))

    # Update user stats
    c.execute("""
        UPDATE users
        SET total_solved = total_solved + ?,
            total_correct = total_correct + ?,
            weekly_rp = weekly_rp + ?,
            last_active = ?
        WHERE id = ?
    """, (attempted_count, total_correct, max(10, total_score if total_score > 0 else 10), now, user["id"]))

    if attempted_count > 0:
        try:
            from backend.app.tools.daily_goal_engine import record_daily_question_solved
            record_daily_question_solved(user["id"], c, count=attempted_count)
        except Exception:
            pass
        try:
            from backend.app.tools.streaks_engine import record_daily_activity
            record_daily_activity(user["id"], c)
        except Exception:
            pass

    # Check if everyone finished
    match_completed = False
    if not room.get("is_scheduled"):
        c.execute("SELECT COUNT(*) as unfinished FROM room_participants WHERE room_id = ? AND is_finished = 0", (room_id,))
        unfinished_count = c.fetchone()["unfinished"]

        if unfinished_count == 0:
            c.execute("UPDATE rooms SET status = 'COMPLETED', completed_at = ? WHERE id = ?", (now, room_id))
            match_completed = True

        c.execute("""
            SELECT p.user_id, p.score, u.overall_elo, u.physics_elo, u.chemistry_elo, u.math_elo, u.gold_medals
            FROM room_participants p
            JOIN users u ON p.user_id = u.id
            WHERE p.room_id = ?
            ORDER BY p.score DESC
        """, (room_id,))
        finished_parts = [dict(r) for r in c.fetchall()]

        if finished_parts:
            winner_id = finished_parts[0]["user_id"]
            c.execute("UPDATE users SET gold_medals = gold_medals + 1 WHERE id = ?", (winner_id,))
            if len(finished_parts) > 1:
                c.execute("UPDATE users SET silver_medals = silver_medals + 1 WHERE id = ?", (finished_parts[1]["user_id"],))
            if len(finished_parts) > 2:
                c.execute("UPDATE users SET bronze_medals = bronze_medals + 1 WHERE id = ?", (finished_parts[2]["user_id"],))

            q_info_map = questions_map

            user_answers_map = {}
            for part in finished_parts:
                ans_val = part.get("answers") or "{}"
                user_answers_map[part["user_id"]] = json.loads(ans_val) if isinstance(ans_val, str) else ans_val

            from backend.app.tools.elo_engine import apply_match_elo_to_user, calculate_mock_subject_and_overall_deltas
            r_subjs = json.loads(room["subjects"]) if isinstance(room.get("subjects"), str) else (room.get("subjects") or [])
            r_chaps = json.loads(room["chapters"]) if isinstance(room.get("chapters"), str) else (room.get("chapters") or [])

            if len(finished_parts) == 1:
                part = finished_parts[0]
                uid = part["user_id"]
                u_ans = user_answers_map.get(uid, {})
                subj_stats = {
                    "Physics": {"correct": 0, "total": 0, "elos": []},
                    "Chemistry": {"correct": 0, "total": 0, "elos": []},
                    "Mathematics": {"correct": 0, "total": 0, "elos": []}
                }
                for qid in q_ids:
                    qi = q_info_map.get(qid)
                    if not qi:
                        continue
                    q_sub = qi.get("subject") or ""
                    norm_sub = None
                    if "phys" in q_sub.lower(): norm_sub = "Physics"
                    elif "chem" in q_sub.lower(): norm_sub = "Chemistry"
                    elif "math" in q_sub.lower(): norm_sub = "Mathematics"
                    if not norm_sub:
                        continue
                    q_e = float(qi.get("elo_rating") or 1500.0)
                    subj_stats[norm_sub]["total"] += 1
                    subj_stats[norm_sub]["elos"].append(q_e)
                    u_entry = u_ans.get(qid)
                    if isinstance(u_entry, dict) and u_entry.get("correct"):
                        subj_stats[norm_sub]["correct"] += 1

                subj_deltas, overall_delta = calculate_mock_subject_and_overall_deltas(part, subj_stats, r_chaps)
                apply_match_elo_to_user(c, uid, overall_delta, r_subjs, r_chaps, subject_deltas=subj_deltas)
                invalidate_user_cache(uid)
            else:
                q_elos = [float(q_info_map.get(qid, {}).get("elo_rating") or 1500.0) for qid in q_ids]
                elo_deltas = calculate_elo_updates(finished_parts, user_answers_map, q_elos)
                for part in finished_parts:
                    uid = part["user_id"]
                    delta = elo_deltas.get(uid, 0.0)
                    u_ans = user_answers_map.get(uid, {})
                    subj_stats = {
                        "Physics": {"correct": 0, "total": 0, "elos": []},
                        "Chemistry": {"correct": 0, "total": 0, "elos": []},
                        "Mathematics": {"correct": 0, "total": 0, "elos": []}
                    }
                    for qid in q_ids:
                        qi = q_info_map.get(qid)
                        if not qi:
                            continue
                        q_sub = qi.get("subject") or ""
                        norm_sub = None
                        if "phys" in q_sub.lower(): norm_sub = "Physics"
                        elif "chem" in q_sub.lower(): norm_sub = "Chemistry"
                        elif "math" in q_sub.lower(): norm_sub = "Mathematics"
                        if not norm_sub:
                            continue
                        q_e = float(qi.get("elo_rating") or 1500.0)
                        subj_stats[norm_sub]["total"] += 1
                        subj_stats[norm_sub]["elos"].append(q_e)
                        u_entry = u_ans.get(qid)
                        if isinstance(u_entry, dict) and u_entry.get("correct"):
                            subj_stats[norm_sub]["correct"] += 1

                    subj_deltas, _ = calculate_mock_subject_and_overall_deltas(part, subj_stats, r_chaps)
                    apply_match_elo_to_user(c, uid, delta, r_subjs, r_chaps, subject_deltas=subj_deltas)
                    invalidate_user_cache(uid)

    r_subjs_all = json.loads(room["subjects"]) if isinstance(room.get("subjects"), str) else (room.get("subjects") or [])
    r_chaps_all = json.loads(room["chapters"]) if isinstance(room.get("chapters"), str) else (room.get("chapters") or [])
    from backend.app.tools.elo_engine import calculate_chapter_calibration_factor
    calib_factor, calib_reason = calculate_chapter_calibration_factor(c, user["id"], r_chaps_all, r_subjs_all)
    is_full_syllabus = bool(calib_factor >= 0.99)

    conn.commit()
    conn.close()

    def _bg_record_bulk_mock_telemetry(u_id, items, r_mode, overall_e, ts_now):
        bg_conn = get_connection()
        try:
            bg_c = bg_conn.cursor()
            from backend.app.tools.elo_engine import update_question_elo_from_attempt, record_chapter_attempt
            from backend.app.tools.fsrs_engine import process_question_fsrs
            for it in items:
                q_id = it["question_id"]
                q_sub = it["subject"]
                q_ch = it["chapter"]
                is_cor = it["is_correct"]
                is_skip = it["is_skipped"]
                t_spent = it["time_spent"]
                q_elo = it["question_elo"]
                q_dict = it["question_dict"]
                u_choice = it["user_choice"]

                try:
                    if is_skip:
                        if t_spent > 0:
                            bg_c.execute("""
                                INSERT INTO activity_log (user_id, question_id, subject, chapter, is_correct, time_spent_seconds, elo_delta, mode, created_at)
                                VALUES (?, ?, ?, ?, 0, ?, 0.0, 'MOCK_TEST_SKIPPED', ?)
                            """, (u_id, q_id, q_sub, q_ch, t_spent, ts_now))

                        if t_spent >= 45 and q_dict:
                            try:
                                process_question_fsrs(bg_c, u_id, q_dict, False, "SKIPPED", t_spent)
                            except Exception as fsrs_err:
                                print(f"[BULK_MOCK_BG] FSRS skip review error {q_id}: {fsrs_err}")
                    else:
                        q_delta, _ = update_question_elo_from_attempt(
                            bg_c, u_id, q_id, is_cor, t_spent, overall_e, ts_now
                        )
                        bg_c.execute("""
                            INSERT INTO activity_log (user_id, question_id, subject, chapter, is_correct, time_spent_seconds, elo_delta, mode, created_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (u_id, q_id, q_sub, q_ch, 1 if is_cor else 0, t_spent, q_delta, r_mode, ts_now))
                        record_chapter_attempt(bg_c, u_id, q_sub, q_ch, is_cor, question_elo=q_elo)

                        if q_dict:
                            try:
                                process_question_fsrs(bg_c, u_id, q_dict, is_cor, u_choice, t_spent)
                            except Exception as fsrs_err:
                                print(f"[BULK_MOCK_BG] FSRS review error {q_id}: {fsrs_err}")
                except Exception as item_err:
                    print(f"[BULK_MOCK_BG] Telemetry item error {q_id}: {item_err}")

            try:
                from backend.app.tools.streaks_engine import record_daily_activity
                record_daily_activity(u_id, bg_c)
            except Exception:
                pass

            bg_conn.commit()
        except Exception as e:
            print(f"[BULK_MOCK_BG] Telemetry bulk recording note: {e}")
        finally:
            try:
                bg_conn.close()
            except Exception:
                pass

    if telemetry_items:
        background_tasks.add_task(
            _bg_record_bulk_mock_telemetry,
            user["id"],
            telemetry_items,
            room["mode"],
            float(user.get("overall_elo", 1200.0)),
            now
        )

    await room_hub.broadcast_to_room(code, "PLAYER_PROGRESS", {
        "user_id": user["id"],
        "username": user["username"],
        "is_finished": True,
        "total_questions": len(q_ids)
    })

    if match_completed:
        await room_hub.broadcast_to_room(code, "MATCH_COMPLETED", {"completed_at": now})

    return {
        "score": total_score,
        "marks": total_marks,
        "match_completed": True if room.get("is_scheduled") else match_completed,
        "calibration_factor": calib_factor,
        "calibration_reason": calib_reason,
        "is_full_syllabus": is_full_syllabus
    }


@router.post("/{code}/submit")
async def submit_answer(
    code: str,
    submission: AnswerSubmissionRequest,
    background_tasks: BackgroundTasks,
    user: dict = Depends(get_current_user)
):
    code = code.strip().upper()
    conn = get_connection()
    c = conn.cursor()

    c.execute("SELECT * FROM rooms WHERE code = ?", (code,))
    room_row = c.fetchone()
    if not room_row:
        conn.close()
        raise HTTPException(status_code=404, detail="Room not found.")

    room = dict(room_row)
    room_id = room["id"]

    c.execute("SELECT * FROM room_participants WHERE room_id = ? AND user_id = ?", (room_id, user["id"]))
    p_row = c.fetchone()
    if not p_row:
        conn.close()
        raise HTTPException(status_code=400, detail="You are not a participant in this room.")

    p = dict(p_row)
    if p["is_finished"]:
        conn.close()
        raise HTTPException(status_code=400, detail="You have already completed all questions.")

    # Hot-cache question lookup (0ms)
    from backend.app.tools.question_cache import get_question_cached
    q = get_question_cached(submission.question_id, cursor=c)
    if not q:
        c.execute("SELECT * FROM questions WHERE id = ?", (submission.question_id,))
        q_row = c.fetchone()
        if not q_row:
            conn.close()
            raise HTTPException(status_code=404, detail="Question not found.")
        q = dict(q_row)

    correct_ans = str(q["correct_answer"]).strip()
    user_ans = str(submission.selected_option).strip()
    q_type = q.get("question_type", "MCQ")

    is_correct = is_answer_correct(user_ans, correct_ans, q_type)

    base_score = room.get("base_correct_score", 100.0)
    neg_penalty = room.get("negative_marking", -25.0)
    speed_bonus_on = bool(room.get("speed_bonus_enabled", 1))

    time_limit = room.get("time_per_question", 90)
    time_spent = min(time_limit, max(1, submission.time_spent_seconds))

    if room["mode"] == "SPEED_DUEL":
        if is_correct:
            if speed_bonus_on:
                speed_fraction = max(0.0, 1.0 - (time_spent / float(time_limit)))
                speed_bonus = int(50.0 * speed_fraction)
            else:
                speed_bonus = 0
            delta_score = int(base_score) + speed_bonus
            delta_marks = 4.0
        else:
            delta_score = int(neg_penalty)
            delta_marks = -1.0
    else:  # MOCK_TEST single advance
        if is_correct:
            delta_score = int(base_score)
            delta_marks = 4.0
        else:
            delta_score = int(neg_penalty)
            delta_marks = -1.0

    raw_ans = p.get("answers") or "{}"
    try:
        answers_dict = json.loads(raw_ans) if isinstance(raw_ans, str) else raw_ans
    except Exception:
        answers_dict = {}

    # Prevent double-submission of the same question from skipping questions
    q_ids = json.loads(room["question_ids"])
    if submission.question_id in answers_dict:
        curr_idx = p["current_question_index"]
        next_q_data = None
        if curr_idx < len(q_ids):
            nq = get_question_cached(q_ids[curr_idx], cursor=c)
            if nq:
                next_q_data = row_to_question_out(nq).dict()
        conn.close()
        prev = answers_dict[submission.question_id]
        return {
            "is_correct": prev.get("correct", False),
            "delta_score": prev.get("delta_score", 0),
            "delta_marks": prev.get("delta_marks", 0.0),
            "total_score": p["score"],
            "total_marks": p["marks"],
            "current_question_index": curr_idx,
            "is_finished": bool(p["is_finished"]),
            "match_completed": room["status"] == "COMPLETED",
            "next_question": next_q_data
        }

    answers_dict[submission.question_id] = {
        "selected": submission.selected_option,
        "correct": is_correct,
        "time_spent": time_spent,
        "delta_score": delta_score,
        "delta_marks": delta_marks
    }

    new_score = p["score"] + delta_score
    new_marks = p["marks"] + delta_marks
    new_idx = p["current_question_index"] + 1
    total_q = room["total_questions"]
    is_finished = 1 if new_idx >= total_q else 0
    now = datetime.datetime.utcnow().isoformat()
    finished_at = now if is_finished else None

    # Fetch next question directly from hot cache
    next_question = None
    if not is_finished and new_idx < len(q_ids):
        next_qid = q_ids[new_idx]
        nq = get_question_cached(next_qid, cursor=c)
        if nq:
            next_question = row_to_question_out(nq).dict()

    c.execute("""
        UPDATE room_participants
        SET score = ?, marks = ?, current_question_index = ?, answers = ?, is_finished = ?, finished_at = ?, question_started_at = ?
        WHERE room_id = ? AND user_id = ?
    """, (new_score, new_marks, new_idx, json.dumps(answers_dict), is_finished, finished_at, now, room_id, user["id"]))

    user_rp_gain = max(5, delta_score if delta_score > 0 else 5)
    c.execute("""
        UPDATE users
        SET total_solved = total_solved + 1,
            total_correct = total_correct + ?,
            weekly_rp = weekly_rp + ?,
            last_active = ?
        WHERE id = ?
    """, (1 if is_correct else 0, user_rp_gain, now, user["id"]))

    # Offload secondary question Elo, activity logs, chapter attempts, and streaks to background task
    def _bg_record_duel_telemetry(u_id, q_id, q_sub, q_ch, is_cor, t_spent, r_mode, overall_e, ts_now, q_elo, q_dict, u_choice):
        bg_conn = get_connection()
        try:
            bg_c = bg_conn.cursor()
            from backend.app.tools.elo_engine import update_question_elo_from_attempt, record_chapter_attempt
            q_delta, _ = update_question_elo_from_attempt(
                bg_c, u_id, q_id, is_cor, t_spent, overall_e, ts_now
            )
            bg_c.execute("""
                INSERT INTO activity_log (user_id, question_id, subject, chapter, is_correct, time_spent_seconds, elo_delta, mode, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (u_id, q_id, q_sub, q_ch, 1 if is_cor else 0, t_spent, q_delta, r_mode, ts_now))
            record_chapter_attempt(bg_c, u_id, q_sub, q_ch, is_cor, question_elo=q_elo)

            if q_dict:
                try:
                    from backend.app.tools.fsrs_engine import process_question_fsrs
                    process_question_fsrs(bg_c, u_id, q_dict, is_cor, u_choice, t_spent)
                except Exception as fsrs_err:
                    print(f"[DUEL_BG] FSRS review note: {fsrs_err}")

            try:
                from backend.app.tools.streaks_engine import record_daily_activity
                record_daily_activity(u_id, bg_c)
            except Exception:
                pass
            try:
                from backend.app.tools.daily_goal_engine import record_daily_question_solved
                record_daily_question_solved(u_id, bg_c, count=1)
            except Exception:
                pass
            bg_conn.commit()
        except Exception as e:
            print(f"[DUEL_BG] Telemetry record note: {e}")
        finally:
            try:
                bg_conn.close()
            except Exception:
                pass

    background_tasks.add_task(
        _bg_record_duel_telemetry,
        user["id"],
        q["id"],
        q.get("subject"),
        q.get("chapter"),
        is_correct,
        time_spent,
        room["mode"],
        float(user.get("overall_elo", 1200.0)),
        now,
        float(q.get("elo_rating") or 1500.0),
        dict(q),
        user_ans
    )

    match_completed = False
    if is_finished:
        c.execute("SELECT COUNT(*) as unfinished FROM room_participants WHERE room_id = ? AND is_finished = 0", (room_id,))
        unfinished_count = c.fetchone()["unfinished"]
        if unfinished_count == 0:
            c.execute("UPDATE rooms SET status = 'COMPLETED', completed_at = ? WHERE id = ?", (now, room_id))
            match_completed = True

            c.execute("""
                SELECT p.user_id, p.score, u.overall_elo, u.gold_medals
                FROM room_participants p
                JOIN users u ON p.user_id = u.id
                WHERE p.room_id = ?
                ORDER BY p.score DESC
            """, (room_id,))
            finished_parts = [dict(r) for r in c.fetchall()]

            if finished_parts:
                winner_id = finished_parts[0]["user_id"]
                c.execute("UPDATE users SET gold_medals = gold_medals + 1 WHERE id = ?", (winner_id,))
                if len(finished_parts) > 1:
                    c.execute("UPDATE users SET silver_medals = silver_medals + 1 WHERE id = ?", (finished_parts[1]["user_id"],))
                if len(finished_parts) > 2:
                    c.execute("UPDATE users SET bronze_medals = bronze_medals + 1 WHERE id = ?", (finished_parts[2]["user_id"],))

                q_elos = []
                if q_ids:
                    placeholders = ','.join(['?'] * len(q_ids))
                    c.execute(f"SELECT elo_rating FROM questions WHERE id IN ({placeholders})", q_ids)
                    q_elos = [float(r["elo_rating"] or 1500) for r in c.fetchall()]

                user_answers_map = {}
                for part in finished_parts:
                    ans_val = part.get("answers") or "{}"
                    user_answers_map[part["user_id"]] = json.loads(ans_val) if isinstance(ans_val, str) else ans_val

                from backend.app.tools.elo_engine import apply_match_elo_to_user
                r_subjs = json.loads(room["subjects"]) if isinstance(room.get("subjects"), str) else (room.get("subjects") or [])
                r_chaps = json.loads(room["chapters"]) if isinstance(room.get("chapters"), str) else (room.get("chapters") or [])

                elo_deltas = calculate_elo_updates(finished_parts, user_answers_map, q_elos)
                for uid, delta in elo_deltas.items():
                    apply_match_elo_to_user(c, uid, delta, r_subjs, r_chaps)
                    invalidate_user_cache(uid)

                if room.get("tournament_id"):
                    try:
                        from backend.app.routes.tournaments import check_and_advance_tournament_round
                        t_id = room["tournament_id"]
                        win_uid = finished_parts[0]["user_id"] if finished_parts else None
                        c.execute("SELECT player1_id, player2_id FROM tournament_matches WHERE tournament_id = ? AND room_code = ?", (t_id, code))
                        tm_row = c.fetchone()
                        if tm_row:
                            p1_s = next((p["score"] for p in finished_parts if p["user_id"] == tm_row["player1_id"]), 0)
                            p2_s = next((p["score"] for p in finished_parts if p["user_id"] == tm_row["player2_id"]), 0)
                            p1_m = next((p.get("marks") for p in finished_parts if p["user_id"] == tm_row["player1_id"]), float(p1_s))
                            p2_m = next((p.get("marks") for p in finished_parts if p["user_id"] == tm_row["player2_id"]), float(p2_s))
                        else:
                            p1_s = finished_parts[0]["score"] if finished_parts else 0
                            p2_s = finished_parts[1]["score"] if len(finished_parts) > 1 else 0
                            p1_m = finished_parts[0].get("marks") if finished_parts else 0.0
                            p2_m = finished_parts[1].get("marks") if len(finished_parts) > 1 else 0.0
                        c.execute("""
                            UPDATE tournament_matches
                            SET status = 'COMPLETED', winner_id = ?, player1_score = ?, player2_score = ?, player1_marks = ?, player2_marks = ?, completed_at = ?
                            WHERE tournament_id = ? AND room_code = ?
                        """, (win_uid, p1_s, p2_s, p1_m, p2_m, now, t_id, code))
                        check_and_advance_tournament_round(c, t_id)
                    except Exception as e:
                        print(f"[TOURNAMENT] Error advancing tournament match: {e}")

    conn.commit()
    conn.close()

    event_data = {
        "user_id": user["id"],
        "username": user["username"],
        "question_index": new_idx,
        "is_finished": bool(is_finished),
        "total_questions": total_q
    }

    if room["mode"] == "SPEED_DUEL":
        event_data.update({
            "score": new_score,
            "delta_score": delta_score,
            "is_correct": is_correct
        })
        await room_hub.broadcast_to_room(code, "SCORE_SURGE", event_data)
    else:
        await room_hub.broadcast_to_room(code, "PLAYER_PROGRESS", event_data)

    if match_completed:
        await room_hub.broadcast_to_room(code, "MATCH_COMPLETED", {"completed_at": now})

    return {
        "is_correct": is_correct,
        "delta_score": delta_score,
        "delta_marks": delta_marks,
        "total_score": new_score,
        "total_marks": new_marks,
        "current_question_index": new_idx,
        "is_finished": bool(is_finished),
        "match_completed": match_completed,
        "next_question": next_question
    }


def _safe_parse_list_or_json(val: Any) -> List[str]:
    if not val:
        return []
    if isinstance(val, list):
        return [str(x).strip() for x in val if x is not None and str(x).strip()]
    if isinstance(val, str):
        v = val.strip()
        if not v or v in ("[]", "{}"):
            return []
        try:
            parsed = json.loads(v)
            if isinstance(parsed, list):
                return [str(x).strip() for x in parsed if x is not None and str(x).strip()]
            elif isinstance(parsed, str):
                return [parsed.strip()]
        except Exception:
            pass
        cleaned = v.replace("'", '"').strip()
        if cleaned.startswith("[") and cleaned.endswith("]"):
            try:
                parsed = json.loads(cleaned)
                if isinstance(parsed, list):
                    return [str(x).strip() for x in parsed if x is not None and str(x).strip()]
            except Exception:
                pass
        return [s.strip() for s in v.split(",") if s.strip()]
    return []


@router.get("/{code}/results")
def get_room_results(code: str, user: Optional[dict] = Depends(get_optional_user)):
    code = code.strip().upper()
    conn = None

    try:
        conn = get_connection()
        c = conn.cursor()

        c.execute("SELECT * FROM rooms WHERE code = ?", (code,))
        room_row = c.fetchone()
        if not room_row or (room_row["status"] if hasattr(room_row, "__getitem__") else None) == "DELETED":
            raise HTTPException(status_code=404, detail="Room not found or has been deleted.")

        room = dict(room_row)
        room_id = room["id"]

        order_clause = "p.marks DESC, p.score DESC" if room.get("mode") == "MOCK_TEST" else "p.score DESC, p.marks DESC"
        part_rows = []
        try:
            c.execute(f"""
                SELECT p.*, u.username, u.avatar_id, u.avatar_image_url, u.title, u.overall_elo
                FROM room_participants p
                LEFT JOIN users u ON p.user_id = u.id
                WHERE p.room_id = ?
                ORDER BY {order_clause}
            """, (room_id,))
            part_rows = [dict(r) for r in c.fetchall()]
        except Exception as part_err:
            logger.warning(f"[ROOM_RESULTS] Fallback querying room participants: {part_err}")
            try:
                c.execute("SELECT * FROM room_participants WHERE room_id = ?", (room_id,))
                part_rows = [dict(r) for r in c.fetchall()]
            except Exception:
                part_rows = []

        if room.get("status") == "LOBBY":
            if conn:
                conn.close()
            raise HTTPException(status_code=400, detail="Match has not started yet.")

        if room.get("status") == "IN_PROGRESS":
            if user:
                my_p = next((p for p in part_rows if p["user_id"] == user["id"]), None)
                if my_p and not my_p.get("is_finished"):
                    if conn:
                        conn.close()
                    raise HTTPException(
                        status_code=403,
                        detail="Cannot view solutions and results while your test is still in progress. Please submit your paper first."
                    )
            else:
                if conn:
                    conn.close()
                raise HTTPException(status_code=403, detail="Examination is currently in progress.")

        # Strict privacy enforcement for Mock Tests / Solo Papers:
        # Non-participants are prohibited from inspecting another user's test scorecard and derivations.
        participant_uids = [p["user_id"] for p in part_rows if p.get("user_id")]
        is_participant = bool(user and user.get("id") in participant_uids)
        is_admin = bool(user and user.get("is_admin"))
        if room.get("mode") == "MOCK_TEST" or len(participant_uids) <= 1:
            if not is_participant and not is_admin:
                if conn:
                    conn.close()
                raise HTTPException(
                    status_code=403,
                    detail="Access denied. Examination analysis and question derivations are private to the candidate."
                )

        q_ids = _safe_parse_list_or_json(room.get("question_ids"))
        questions_data = []
        if q_ids:
            questions_map = {}
            try:
                from backend.app.tools.question_cache import get_questions_cached_batch
                questions_map = get_questions_cached_batch(q_ids, cursor=c)
            except Exception as batch_err:
                logger.warning(f"[ROOM_RESULTS] question_cache batch error: {batch_err}")

            for q_id in q_ids:
                try:
                    qd = questions_map.get(str(q_id))
                    if not qd:
                        try:
                            c.execute("SELECT * FROM questions WHERE id = ?", (str(q_id),))
                            row_q = c.fetchone()
                            if row_q:
                                qd = dict(row_q)
                        except Exception:
                            qd = None

                    if not qd:
                        # Historic test question preservation:
                        # If a question was archived or retired from the active bank after the examination concluded,
                        # preserve its position, user responses, and test integrity rather than shortening the test paper.
                        qd = {
                            "id": str(q_id),
                            "subject": "General",
                            "unit": "General",
                            "chapter": "Archived Question",
                            "question_type": "SINGLE_CHOICE",
                            "text": "[This question was archived or retired from the active question bank after the examination concluded.]",
                            "options": "[]",
                            "has_diagram": 0,
                            "diagram_urls": "[]",
                            "correct_answer": "",
                            "solution_text": "This question was retired from the live bank after the test session ended.",
                            "difficulty_tier": "MEDIUM",
                            "validation_status": "ARCHIVED",
                            "validation_flags": "[]"
                        }

                    if qd:
                        raw_formulas = qd.get("key_formulas")
                        try:
                            formulas = json.loads(raw_formulas) if isinstance(raw_formulas, str) else (raw_formulas or [])
                        except Exception:
                            formulas = []
                        if isinstance(formulas, list):
                            clean_formulas = [str(f) for f in formulas if f is not None]
                        else:
                            clean_formulas = []

                        q_out = row_to_question_out(qd)
                        q_dict = q_out.model_dump() if hasattr(q_out, "model_dump") else q_out.dict()

                        sol_out = QuestionSolutionOut(
                            id=str(qd.get("id") or q_id),
                            correct_answer=qd.get("correct_answer") if qd.get("correct_answer") is not None else "",
                            solution_text=qd.get("solution_text"),
                            key_formulas=clean_formulas,
                            common_pitfall=qd.get("common_pitfall")
                        )
                        sol_dict = sol_out.model_dump() if hasattr(sol_out, "model_dump") else sol_out.dict()

                        questions_data.append({
                            "question": q_dict,
                            "solution": sol_dict
                        })
                except Exception as q_err:
                    logger.warning(f"[ROOM_RESULTS] Skipping question {q_id} due to serialization note: {q_err}")

        r_subjs_all = _safe_parse_list_or_json(room.get("subjects"))
        r_chaps_all = _safe_parse_list_or_json(room.get("chapters"))

        calib_factor = 1.0
        calib_reason = "Full Syllabus Tri-Subject evaluation (100% Elo weight)"
        try:
            from backend.app.tools.elo_engine import calculate_chapter_calibration_factor
            target_uid = str((user.get("id") if user else room.get("host_id")) or "")
            calib_factor, calib_reason = calculate_chapter_calibration_factor(
                c, target_uid, r_chaps_all, r_subjs_all
            )
        except Exception as calib_err:
            logger.warning(f"[ROOM_RESULTS] Calibration factor note: {calib_err}")

        is_full_syllabus = bool(calib_factor >= 0.99)

        total_q = room.get("total_questions") or len(q_ids) or len(questions_data) or 1

        # Identify any dropped or quarantined questions in this examination
        defective_qids = set()
        for q_entry in questions_data:
            q_info = q_entry.get("question", {})
            qid = str(q_info.get("id") or "")
            if (q_info.get("validation_status") or "").upper() == "QUARANTINED":
                defective_qids.add(qid)

        clean_q_ids_str = [str(x) for x in q_ids]
        if "eff5b1bc-a730-4423-b9c3-34423a407bbc" in clean_q_ids_str:
            defective_qids.add("eff5b1bc-a730-4423-b9c3-34423a407bbc")

        try:
            # STRICT ROOM ISOLATION: Room reports (including out-of-syllabus approvals) belong ONLY to this room.
            # Global defects are already identified separately via questions.validation_status == 'QUARANTINED'.
            c.execute("""
                SELECT question_id FROM question_reports 
                WHERE room_code = ?
                  AND (status IN ('QUARANTINED', 'APPROVED') OR consensus_status = 'CONSENSUS_AGREED')
            """, (code,))
            for rep_row in c.fetchall():
                defective_qids.add(str(rep_row[0] if isinstance(rep_row, (list, tuple)) else rep_row["question_id"]))
        except Exception as rep_err:
            logger.warning(f"[ROOM_RESULTS] Error checking defective/approved questions: {rep_err}")

        # Ensure all questions_data have validation_status set to QUARANTINED if in defective_qids
        for q_entry in questions_data:
            q_info = q_entry.get("question", {})
            qid = str(q_info.get("id") or "")
            if qid in defective_qids:
                q_info["validation_status"] = "QUARANTINED"

        participants_summary = []
        for idx, p in enumerate(part_rows, start=1):
            try:
                raw_ans = p.get("answers") or "{}"
                try:
                    answers_dict = json.loads(raw_ans) if isinstance(raw_ans, str) else raw_ans
                except Exception:
                    answers_dict = {}

                if not isinstance(answers_dict, dict):
                    answers_dict = {}

                participant_marks = float(p.get("marks") if p.get("marks") is not None else 0.0)
                participant_score = float(p.get("score") if p.get("score") is not None else 0.0)
                answers_modified = False

                for def_qid in defective_qids:
                    q_sub = answers_dict.get(def_qid)
                    is_corr = False
                    was_att = False
                    user_sel = None
                    is_already_dropped = False

                    if isinstance(q_sub, dict):
                        is_corr = bool(q_sub.get("correct"))
                        user_sel = q_sub.get("selected")
                        was_att = user_sel not in ("NONE", "SKIPPED", "", None)
                        is_already_dropped = bool(q_sub.get("is_dropped"))
                    elif q_sub:
                        user_sel = str(q_sub)
                        was_att = user_sel not in ("NONE", "SKIPPED", "")
                        is_corr = False

                    if not is_already_dropped:
                        bonus_swing = 0.0
                        if not is_corr:
                            bonus_swing = 5.0 if was_att else 4.0
                            participant_marks += bonus_swing
                            participant_score += bonus_swing

                        if isinstance(q_sub, dict):
                            q_sub["correct"] = True
                            q_sub["is_dropped"] = True
                            q_sub["delta_marks"] = 4.0
                            answers_dict[def_qid] = q_sub
                        else:
                            answers_dict[def_qid] = {
                                "selected": user_sel if was_att else "SKIPPED",
                                "correct": True,
                                "is_dropped": True,
                                "delta_marks": 4.0
                            }
                        answers_modified = True

                        part_uid = str(p.get("user_id") or "")
                        if part_uid:
                            try:
                                notif_id = f"notif_dropped_{code}_{def_qid}_{part_uid[:8]}"
                                c.execute("SELECT id FROM user_notifications WHERE id = ?", (notif_id,))
                                if not c.fetchone():
                                    notif_title = "NTA Dropped Question • +4.0 Marks Credited"
                                    notif_msg = f"A question in examination #{code} was verified defective and dropped under NTA guidelines. Full bonus marks (+4.0) have been awarded to your scorecard."
                                    det_json = json.dumps({"room_code": code, "question_id": def_qid, "bonus_marks": bonus_swing})
                                    now_str = datetime.datetime.utcnow().isoformat()
                                    c.execute("""
                                        INSERT INTO user_notifications (id, user_id, type, title, message, details, is_read, created_at)
                                        VALUES (?, ?, 'DROPPED_QUESTION_AWARD', ?, ?, ?, 0, ?)
                                    """, (notif_id, part_uid, notif_title, notif_msg, det_json, now_str))
                                    conn.commit()
                            except Exception as notif_err:
                                logger.warning(f"[ROOM_RESULTS] Dropped question notification note: {notif_err}")

                # Also automatically reconcile any questions whose official answer key was revised/corrected
                for q_entry in questions_data:
                    q_info = q_entry.get("question", {})
                    sol_info = q_entry.get("solution", {})
                    q_cur_id = str(q_info.get("id") or "")
                    if q_cur_id in defective_qids:
                        continue

                    clean_official_key = str(q_info.get("correct_answer") or sol_info.get("correct_answer") or "").strip().upper()
                    if not clean_official_key:
                        continue

                    q_sub = answers_dict.get(q_cur_id)
                    if not q_sub:
                        continue

                    user_sel = None
                    was_corr = False
                    if isinstance(q_sub, dict):
                        user_sel = str(q_sub.get("selected") or "").strip().upper()
                        was_corr = bool(q_sub.get("correct"))
                    else:
                        user_sel = str(q_sub or "").strip().upper()
                        was_corr = False

                    if user_sel and user_sel not in ("NONE", "SKIPPED", "") and user_sel == clean_official_key:
                        if not was_corr:
                            # Candidate chose the verified correct answer! Upgrade penalty (-1.0) -> +4.0 (+5.0 swing)
                            mark_gain = 5.0
                            participant_marks += mark_gain
                            participant_score += mark_gain
                            if isinstance(q_sub, dict):
                                q_sub["correct"] = True
                                q_sub["delta_marks"] = 4.0
                                q_sub["delta_score"] = 4
                                answers_dict[q_cur_id] = q_sub
                            else:
                                answers_dict[q_cur_id] = {
                                    "selected": user_sel,
                                    "correct": True,
                                    "delta_marks": 4.0,
                                    "delta_score": 4
                                }
                            answers_modified = True

                            part_uid = str(p.get("user_id") or "")
                            if part_uid:
                                try:
                                    notif_id = f"notif_keyfix_{code}_{q_cur_id}_{part_uid[:8]}"
                                    c.execute("SELECT id FROM user_notifications WHERE id = ?", (notif_id,))
                                    if not c.fetchone():
                                        subj_name = q_info.get("subject") or "Examination"
                                        ch_name = q_info.get("chapter") or ""
                                        notif_title = f"🏆 Answer Key Corrected: {ch_name or subj_name}"
                                        notif_msg = f"In examination #{code}, question official answer key was revised to '{clean_official_key}'. Your response was verified correct: +5.0 Marks awarded to your scorecard (reversing penalty to +4.0)."
                                        det_json = json.dumps({"room_code": code, "question_id": q_cur_id, "new_key": clean_official_key, "bonus_marks": mark_gain})
                                        now_str = datetime.datetime.utcnow().isoformat()
                                        c.execute("""
                                            INSERT INTO user_notifications (id, user_id, type, title, message, details, is_read, created_at)
                                            VALUES (?, ?, 'KEY_CORRECTION_AWARD', ?, ?, ?, 0, ?)
                                        """, (notif_id, part_uid, notif_title, notif_msg, det_json, now_str))
                                        conn.commit()
                                except Exception as notif_err:
                                    logger.warning(f"[ROOM_RESULTS] Key correction notification note: {notif_err}")

                # Authoritatively compute total marks from the evaluated answers
                authoritative_marks = 0.0
                for a_val in answers_dict.values():
                    if isinstance(a_val, dict):
                        d_m = a_val.get("delta_marks")
                        if d_m is not None:
                            # Auto-heal any question where delta_marks was corrupted to base_score (100)
                            if float(d_m) > 4.0:
                                d_m = 4.0
                                a_val["delta_marks"] = 4.0
                                answers_modified = True
                            authoritative_marks += float(d_m)
                        elif a_val.get("correct") or a_val.get("is_dropped"):
                            authoritative_marks += 4.0
                        elif a_val.get("selected") not in ("NONE", "SKIPPED", "", None):
                            authoritative_marks -= 1.0

                participant_marks = authoritative_marks
                # Maintain score in parity if mock test
                if room.get("mode") == "MOCK_TEST":
                    participant_score = float(p.get("score") or 0.0)

                marks_drift = abs(float(p.get("marks") or 0.0) - authoritative_marks) > 0.01
                if answers_modified or marks_drift:
                    p_uid = str(p.get("user_id") or "")
                    r_id = str(p.get("room_id") or room_id)
                    if p_uid and r_id:
                        try:
                            c.execute("""
                                UPDATE room_participants
                                SET marks = ?, score = ?, answers = ?
                                WHERE room_id = ? AND user_id = ?
                            """, (authoritative_marks, int(participant_score), json.dumps(answers_dict), r_id, p_uid))
                            conn.commit()
                        except Exception as upd_err:
                            logger.warning(f"[ROOM_RESULTS] Could not persist reconciled participant marks: {upd_err}")

                attempted_items = [
                    v for v in answers_dict.values()
                    if isinstance(v, dict) and v.get("selected") not in ("NONE", "SKIPPED", "", None) and v.get("attempted") is not False
                ]
                attempted_cnt = len(attempted_items)
                corr_cnt = sum(1 for v in attempted_items if v.get("correct"))
                acc = round((corr_cnt / attempted_cnt) * 100, 1) if attempted_cnt > 0 else 0.0

                participants_summary.append({
                    "rank": idx,
                    "user_id": str(p.get("user_id") or ""),
                    "username": p.get("username") or "Candidate",
                    "avatar_id": p.get("avatar_id") or "default",
                    "avatar_image_url": p.get("avatar_image_url"),
                    "title": p.get("title") or "JEE Aspirant",
                    "score": float(participant_score),
                    "marks": float(participant_marks),
                    "scaled_marks_300": round((float(participant_marks) / max(1.0, float(total_q * 4))) * 300.0, 1),
                    "answers": answers_dict,
                    "total_attempted": attempted_cnt,
                    "correct_count": corr_cnt,
                    "accuracy": acc,
                    "is_finished": bool(p.get("is_finished")),
                    "finished_at": p.get("finished_at"),
                    "question_started_at": p.get("question_started_at"),
                    "is_late": bool(p.get("is_late")),
                    "created_at": p.get("created_at") or p.get("joined_at")
                })
            except Exception as p_err:
                logger.warning(f"[ROOM_RESULTS] Error formatting participant {p.get('user_id')}: {p_err}")

        # Privacy gate for scheduled tests: hide other participants' results until published by the exam scheduler
        if room.get("is_scheduled") or room.get("scheduled_test_id"):
            try:
                st_id = room.get("scheduled_test_id")
                c.execute(
                    "SELECT results_published, created_by_user_id FROM scheduled_tests WHERE id = ? OR room_id = ?",
                    (st_id, room_id),
                )
                st_row = c.fetchone()
                if st_row:
                    res_pub = bool(st_row["results_published"] if hasattr(st_row, "keys") else st_row[0])
                    st_creator = st_row["created_by_user_id"] if hasattr(st_row, "keys") else st_row[1]
                    is_sched_creator = bool(user and (str(user.get("id")) == str(st_creator) or user.get("is_admin")))
                    if not res_pub and not is_sched_creator:
                        uid_str = str(user.get("id")) if user else ""
                        participants_summary = [p for p in participants_summary if str(p.get("user_id")) == uid_str]
            except Exception as priv_err:
                logger.warning(f"[ROOM_RESULTS] Scheduled privacy check notice: {priv_err}")

        # Compute Elo & Rating Dynamics for the examination
        elo_analytics = None
        try:
            target_uid = str((user.get("id") if user else (part_rows[0]["user_id"] if part_rows else None)) or "")
            if target_uid:
                c.execute("SELECT overall_elo, physics_elo, chemistry_elo, math_elo FROM users WHERE id = ?", (target_uid,))
                u_row = c.fetchone()
                if u_row:
                    u_overall = float(u_row["overall_elo"] or 1200.0)
                    u_p = float(u_row["physics_elo"] or 1200.0)
                    u_c = float(u_row["chemistry_elo"] or 1200.0)
                    u_m = float(u_row["math_elo"] or 1200.0)
                else:
                    u_overall, u_p, u_c, u_m = 1200.0, 1200.0, 1200.0, 1200.0

                u_ans = {}
                for p in participants_summary:
                    if str(p.get("user_id")) == target_uid:
                        u_ans = p.get("answers") or {}
                        break

                from backend.app.tools.elo_engine import calculate_solo_match_elo_delta, calculate_mock_subject_and_overall_deltas
                from backend.app.tools.jee_syllabus import normalize_chapter_name

                ch_map = {}
                subj_stats = {
                    "Physics": {"correct": 0, "total": 0, "elos": []},
                    "Chemistry": {"correct": 0, "total": 0, "elos": []},
                    "Mathematics": {"correct": 0, "total": 0, "elos": []}
                }
                all_q_elos = []
                correct_total = 0

                for it in questions_data:
                    q = it.get("question", {})
                    qid = str(q.get("id", ""))
                    q_ch = normalize_chapter_name(q.get("chapter", "General"))
                    q_sub = q.get("subject", "Physics")
                    norm_sub = "Physics" if "phys" in q_sub.lower() else ("Chemistry" if "chem" in q_sub.lower() else ("Mathematics" if "math" in q_sub.lower() else q_sub))
                    q_elo = float(q.get("elo_rating") or 1500.0)
                    all_q_elos.append(q_elo)

                    if norm_sub in subj_stats:
                        subj_stats[norm_sub]["total"] += 1
                        subj_stats[norm_sub]["elos"].append(q_elo)

                    if q_ch not in ch_map:
                        ch_map[q_ch] = {"subject": norm_sub, "total": 0, "correct": 0, "elos": []}
                    ch_map[q_ch]["total"] += 1
                    ch_map[q_ch]["elos"].append(q_elo)

                    u_sub = u_ans.get(qid)
                    if isinstance(u_sub, dict) and u_sub.get("correct"):
                        correct_total += 1
                        if norm_sub in subj_stats:
                            subj_stats[norm_sub]["correct"] += 1
                        ch_map[q_ch]["correct"] += 1

                overall_raw_delta = calculate_solo_match_elo_delta(u_overall, all_q_elos, correct_total, len(all_q_elos))
                overall_delta = round(overall_raw_delta * calib_factor, 1)

                mock_part = {"user_id": target_uid, "overall_elo": u_overall, "physics_elo": u_p, "chemistry_elo": u_c, "math_elo": u_m}
                subj_deltas, _ = calculate_mock_subject_and_overall_deltas(mock_part, subj_stats, r_chaps_all)

                c.execute("SELECT chapter, elo FROM user_chapter_elo WHERE user_id = ?", (target_uid,))
                ch_rows = {normalize_chapter_name(r["chapter"]): float(r["elo"] or 1200.0) for r in c.fetchall()}

                chapters_analytics = []
                for ch, c_info in ch_map.items():
                    ch_current = ch_rows.get(ch, 1200.0)
                    c_tot = c_info["total"]
                    c_cor = c_info["correct"]
                    c_acc = round((c_cor / c_tot) * 100, 1) if c_tot > 0 else 0.0
                    c_avg_q = sum(c_info["elos"]) / c_tot if c_tot > 0 else 1500.0

                    c_delta = calculate_solo_match_elo_delta(ch_current, c_info["elos"], c_cor, c_tot)
                    chapters_analytics.append({
                        "chapter": ch,
                        "subject": c_info["subject"],
                        "questions_count": c_tot,
                        "correct_count": c_cor,
                        "accuracy": c_acc,
                        "starting_elo": round(ch_current - c_delta, 1),
                        "delta": round(c_delta, 1),
                        "ending_elo": round(ch_current, 1),
                        "avg_question_elo": round(c_avg_q, 1)
                    })

                chapters_analytics.sort(key=lambda x: (x["questions_count"], abs(x["delta"])), reverse=True)

                avg_paper_elo = sum(all_q_elos) / len(all_q_elos) if all_q_elos else 1500.0
                exp_diff = (avg_paper_elo - u_overall) / 400.0
                exp_acc = round((1.0 / (1.0 + (10.0 ** max(-5.0, min(5.0, exp_diff))))) * 100, 1)
                act_acc = round((correct_total / len(all_q_elos)) * 100, 1) if all_q_elos else 0.0

                elo_analytics = {
                    "overall": {
                        "starting_elo": round(u_overall - overall_delta, 1),
                        "delta": overall_delta,
                        "ending_elo": round(u_overall, 1),
                        "calibration_factor": calib_factor,
                        "calibration_reason": calib_reason,
                        "avg_question_elo": round(avg_paper_elo, 1),
                        "expected_accuracy": exp_acc,
                        "actual_accuracy": act_acc
                    },
                    "subjects": {
                        "Physics": {
                            "starting_elo": round(u_p - subj_deltas.get("physics_elo", 0.0), 1),
                            "delta": round(subj_deltas.get("physics_elo", 0.0), 1),
                            "ending_elo": round(u_p, 1)
                        },
                        "Chemistry": {
                            "starting_elo": round(u_c - subj_deltas.get("chemistry_elo", 0.0), 1),
                            "delta": round(subj_deltas.get("chemistry_elo", 0.0), 1),
                            "ending_elo": round(u_c, 1)
                        },
                        "Mathematics": {
                            "starting_elo": round(u_m - subj_deltas.get("math_elo", 0.0), 1),
                            "delta": round(subj_deltas.get("math_elo", 0.0), 1),
                            "ending_elo": round(u_m, 1)
                        }
                    },
                    "chapters": chapters_analytics
                }
        except Exception as elo_err:
            logger.warning(f"[ROOM_RESULTS] Elo analytics computation note: {elo_err}")

        # Determine the user's authentic submission completion timestamp
        user_finished_at = None
        if user and user.get("id"):
            u_p = next((p for p in participants_summary if str(p.get("user_id")) == str(user.get("id"))), None)
            if u_p:
                user_finished_at = u_p.get("finished_at")
        if not user_finished_at and participants_summary:
            user_finished_at = participants_summary[0].get("finished_at")

        completed_timestamp = user_finished_at or room.get("completed_at")

        return {
            "room_code": code,
            "code": code,
            "mode": room.get("mode") or "MOCK_TEST",
            "preset_name": room.get("preset_name"),
            "status": room.get("status") or "COMPLETED",
            "created_at": room.get("created_at"),
            "completed_at": completed_timestamp,
            "finished_at": user_finished_at,
            "user_finished_at": user_finished_at,
            "total_questions": total_q,
            "max_marks": float(total_q * 4),
            "calibration_factor": calib_factor,
            "calibration_reason": calib_reason,
            "is_full_syllabus": is_full_syllabus,
            "subjects": r_subjs_all,
            "chapters": r_chaps_all,
            "participants": participants_summary,
            "questions": questions_data,
            "elo_analytics": elo_analytics
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[ROOM_RESULTS] Unhandled error tabulating results for room {code}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to tabulate test analysis: {str(e)}")
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass


@router.post("/daily-weakness-test")
def start_daily_weakness_test(user: dict = Depends(get_current_user)):
    """
    Creates (or resumes today's in-progress) 1-Hour (60m, 25 Qs) Adaptive Mock Test
    based on the user's learnt/ongoing syllabus and automatically targeting their
    weaknesses & top struggles. Exclusively for LazyPriyam.
    """
    if str(user.get("username") or "").strip().lower() != "lazypriyam":
        raise HTTPException(status_code=404, detail="Not Found")
    import random
    from backend.app.tools.assignment_engine import (
        analyze_aspirant_profile,
        expand_chapter_candidates,
        _get_user_learnt_chapters,
    )
    from backend.app.tools.mock_selector import _dedup_key, is_exam_match
    from backend.app.tools.jee_syllabus import normalize_chapter_name

    conn = get_connection()
    c = conn.cursor()
    uid = str(user["id"])
    today_ist = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")
    preset_title = f"Daily 1-Hr Weakness Test ({today_ist})"

    # Check if today's 1-hr weakness test already exists for LazyPriyam
    c.execute("""
        SELECT id, room_id
        FROM scheduled_tests
        WHERE created_by_user_id = ?
          AND title = ?
          AND status != 'DELETED'
        LIMIT 1
    """, (uid, preset_title))
    existing = c.fetchone()
    if existing:
        ex_tid = existing["id"] if hasattr(existing, "keys") else existing[0]
        conn.close()
        return {"success": True, "already_exists": True, "test_id": ex_tid, "title": preset_title}

    profile = analyze_aspirant_profile(conn, uid)
    eligible_chapters = list(dict.fromkeys(profile["ongoing_chapters"] + profile["finished_chapters"]))
    if not eligible_chapters:
        eligible_chapters = _get_user_learnt_chapters(conn, uid)

    if not eligible_chapters:
        conn.close()
        raise HTTPException(
            status_code=400,
            detail="No learnt or ongoing chapters found. Mark at least 1 chapter in Skill Tree or Daily Assignments first."
        )

    c.execute("SELECT DISTINCT question_id FROM activity_log WHERE user_id = ?", (uid,))
    seen_ids = {str(r[0]) for r in c.fetchall() if r[0]}
    seen_keys = set()

    ch_candidates = {ch: expand_chapter_candidates(ch) for ch in eligible_chapters}
    all_ch_names = sorted({n for names in ch_candidates.values() for n in names})
    placeholders = ",".join("?" for _ in all_ch_names)

    c.execute(f"""
        SELECT id, subject, chapter, question_type, text, options, has_diagram, diagram_urls, difficulty_tier, target_exam
        FROM questions
        WHERE chapter IN ({placeholders})
          AND validation_status = 'VALIDATED'
          AND text IS NOT NULL AND text != ''
          AND question_type IN ('SINGLE_CHOICE', 'NUMERICAL')
          AND id NOT LIKE 'q-cross-%'
          AND id NOT LIKE 'test-%'
    """, tuple(all_ch_names))

    pool_by_ch = {ch: [] for ch in eligible_chapters}
    for r in c.fetchall():
        q = dict(r) if hasattr(r, "keys") else {
            "id": r[0], "subject": r[1], "chapter": r[2], "question_type": r[3],
            "text": r[4], "options": r[5], "has_diagram": r[6], "diagram_urls": r[7],
            "difficulty_tier": r[8], "target_exam": r[9]
        }
        if q["id"] in seen_ids:
            continue
        if not is_exam_match(q.get("target_exam"), "MAIN"):
            continue
        if q.get("has_diagram") and (not q.get("diagram_urls") or q.get("diagram_urls") == "[]"):
            continue
        q_ch_norm = normalize_chapter_name(str(q.get("chapter") or ""))
        for ech in eligible_chapters:
            if q_ch_norm == ech or q.get("chapter") in ch_candidates[ech]:
                pool_by_ch[ech].append(q)
                break

    target_total = 25
    picked = []

    def _pick(chapters_list, quota, prefer_types=None):
        if quota <= 0 or not chapters_list:
            return
        cands = []
        for ch in chapters_list:
            for q in pool_by_ch.get(ch, []):
                if q["id"] not in seen_ids:
                    cands.append(q)
        random.shuffle(cands)
        if prefer_types:
            cands.sort(key=lambda x: 0 if str(x.get("question_type") or "").upper() in prefer_types else 1)
        added = 0
        for q in cands:
            if added >= quota or len(picked) >= target_total:
                break
            dkey = _dedup_key(q)
            if dkey and dkey in seen_keys:
                continue
            seen_ids.add(q["id"])
            if dkey:
                seen_keys.add(dkey)
            picked.append(q)
            added += 1

    weak_chs = [w["chapter"] for w in profile["weaknesses"] if w["chapter"] in eligible_chapters]
    struggle_types = {s["question_type"] for s in profile["top_struggles"][:3]}
    rusty_chs = [r["chapter"] for r in profile["rusty"] if r["chapter"] in eligible_chapters] or profile["finished_chapters"]
    ongoing_chs = profile["ongoing_chapters"]

    _pick(weak_chs, 15, prefer_types=struggle_types or None)
    _pick(rusty_chs, 6)
    _pick(ongoing_chs, 4)
    if len(picked) < target_total:
        _pick(eligible_chapters, target_total - len(picked))

    if not picked:
        conn.close()
        raise HTTPException(status_code=400, detail="Insufficient unseen questions in your learnt chapters.")

    q_ids = [q["id"] for q in picked]
    subjs = sorted({q.get("subject") or "Physics" for q in picked})
    chaps = sorted({q.get("chapter") or "General" for q in picked})

    room_id = str(uuid.uuid4())
    test_id = str(uuid.uuid4())
    room_code = generate_room_code()
    now_dt = datetime.datetime.now(datetime.timezone.utc)
    now_iso = now_dt.isoformat()
    ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    now_ist = now_dt.astimezone(ist_tz)
    eod_ist = now_ist.replace(hour=23, minute=59, second=59, microsecond=0).astimezone(datetime.timezone.utc)

    c.execute("""
        INSERT INTO rooms (
            id, code, host_id, mode, preset_name, subject, chapter, difficulty_tier,
            question_ids, total_questions, total_duration_minutes, timing_type,
            status, created_at, subjects, chapters, target_exam,
            is_public, passcode, speed_bonus_enabled, negative_marking, base_correct_score,
            is_scheduled, scheduled_test_id, started_at
        ) VALUES (
            ?, ?, ?, 'MOCK_TEST', ?, ?, ?, 'BALANCED',
            ?, ?, 60, 'TOTAL',
            'IN_PROGRESS', ?, ?, ?, 'MAIN',
            0, NULL, 0, -1.0, 4.0,
            1, ?, ?
        )
    """, (
        room_id, room_code, uid, preset_title,
        ", ".join(subjs), ", ".join(chaps),
        json.dumps(q_ids), len(q_ids),
        now_iso, json.dumps(subjs), json.dumps(chaps), test_id, now_iso
    ))

    c.execute("""
        INSERT INTO scheduled_tests (
            id, room_id, title, description, exam_type, difficulty,
            duration_minutes, total_questions, total_marks, question_ids,
            subjects, chapters, scheduled_start_time, deadline_time,
            assigned_user_ids, created_by_user_id, status, created_at
        ) VALUES (
            ?, ?, ?, ?, 'MAIN', 'BALANCED',
            60, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, 'ACTIVE', ?
        )
    """, (
        test_id, room_id, preset_title,
        "Adaptive 1-Hour Daily Weakness Test based on your learnt syllabus and weak areas.",
        len(q_ids), len(q_ids) * 4, json.dumps(q_ids),
        json.dumps(subjs), json.dumps(chaps),
        now_iso, eod_ist.isoformat(),
        json.dumps([uid]), uid, now_iso
    ))

    conn.commit()
    conn.close()

    return {"success": True, "already_exists": False, "test_id": test_id, "room_code": room_code, "title": preset_title}
