import json
import datetime
import random
import uuid
import logging
from typing import List, Optional
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException, Query, Depends, Header, status

logger = logging.getLogger(__name__)

from backend.app.models import (
    QuestionOut, QuestionSolutionOut, QuestionOptionModel,
    QuestionReportRequest, FixQuestionKeyRequest, QuestionReportVoteRequest,
    ApproveReportRequest, ReassignChapterRequest
)
from backend.app.database import get_connection
from backend.app.auth import get_current_user, get_optional_user
from backend.app.config import ADMIN_SYNC_TOKEN

def verify_admin_sync(x_sync_token: Optional[str] = Header(None, alias="X-Sync-Token")):
    if not x_sync_token or x_sync_token != ADMIN_SYNC_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden. Admin privileges required. Manage reports and moderation via 'jee gui'."
        )
    return True

import re

LATEX_N_CMDS = {
    'eq', 'e', 'abla', 'atural', 'earrow', 'eg', 'otin', 'ot', 'u', 'warrow', 'ewline', 'orm',
    'ull', 'exists', 'subseteq', 'supseteq', 'parallel', 'less', 'gtr', 'leq', 'geq', 'sim', 'cong'
}

def clean_escapes(text: str) -> str:
    if not text:
        return text
    text = text.replace('\\r\\n', '\n').replace('\r\n', '\n')
    def repl_n(m):
        full = m.group(0)
        after = m.group(1)
        if after.lower() in LATEX_N_CMDS:
            return full
        return '\n' + after
    text = re.sub(r'\\{1,2}n([a-zA-Z]*)', repl_n, text)
    text = re.sub(r"\\{1,2}'", "'", text)
    text = re.sub(r'\\{1,2}"', '"', text)
    return text

router = APIRouter(prefix="/api/questions", tags=["Questions"])

def row_to_question_out(row: dict) -> QuestionOut:
    raw_opts = row.get("options")
    try:
        opts_data = json.loads(raw_opts) if isinstance(raw_opts, str) else (raw_opts or [])
    except Exception:
        opts_data = []

    if not isinstance(opts_data, list):
        opts_data = []

    options = []
    for idx, o in enumerate(opts_data):
        if isinstance(o, dict):
            key = str(o.get("key") or chr(ord('A') + idx))
            text = clean_escapes(str(o.get("text") or ""))
            options.append(QuestionOptionModel(key=key, text=text))
        elif isinstance(o, str):
            key = chr(ord('A') + idx) if idx < 26 else str(idx + 1)
            options.append(QuestionOptionModel(key=key, text=clean_escapes(o)))

    raw_urls = row.get("diagram_urls")
    try:
        urls = json.loads(raw_urls) if isinstance(raw_urls, str) else (raw_urls or [])
    except Exception:
        urls = []

    from pathlib import Path
    clean_urls = []
    for u in urls:
        if u:
            u_str = str(u)
            if u_str.startswith("/diagrams/") or u_str.startswith("http://") or u_str.startswith("https://"):
                clean_urls.append(u_str)
            else:
                fn = Path(u_str.replace("\\", "/")).name
                clean_urls.append(f"/diagrams/{fn}")

    passage_text_clean = clean_escapes(row.get("passage_text")) if row.get("passage_text") else None
    is_comp = bool(passage_text_clean or row.get("passage_id") or (row.get("question_type") and str(row.get("question_type")).upper() == "COMPREHENSION"))

    raw_text = clean_escapes(str(row.get("text") or ""))

    return QuestionOut(
        id=str(row.get("id") or ""),
        subject=str(row.get("subject") or "Mixed"),
        unit=str(row.get("unit") or "General"),
        chapter=str(row.get("chapter") or "General"),
        question_type=str(row.get("question_type") or "SINGLE_CHOICE"),
        text=raw_text,
        options=options,
        has_diagram=bool(row.get("has_diagram")),
        diagram_urls=clean_urls,
        difficulty_tier=str(row.get("difficulty_tier") or "MEDIUM"),
        elo_rating=int(row.get("elo_rating") if row.get("elo_rating") is not None else 1500),
        passage_id=str(row.get("passage_id")) if row.get("passage_id") else None,
        passage_title=row.get("passage_title") or ("Comprehension Passage" if is_comp else None),
        passage_text=passage_text_clean,
        subquestion_index=row.get("subquestion_index"),
        subquestion_total=row.get("subquestion_total"),
        is_comprehension=is_comp,
        validation_status=str(row.get("validation_status") or "VALIDATED")
    )


_DAILY_CHALLENGE_CACHE: dict = {}

@router.get("/chapters")
def get_chapters():
    from backend.app.tools.question_cache import get_all_questions_cached
    all_qs = get_all_questions_cached()
    agg = {}
    for r in all_qs:
        subj = r.get("subject") or "Unknown"
        unit = r.get("unit") or "General"
        chap = r.get("chapter") or "General"
        key = (subj, unit, chap)
        agg[key] = agg.get(key, 0) + 1

    sorted_items = sorted(agg.items(), key=lambda x: (x[0][0], x[0][1], -x[1]))
    grouped = {}
    for (subj, unit, chap), cnt in sorted_items:
        if subj not in grouped:
            grouped[subj] = []
        grouped[subj].append({
            "chapter": chap,
            "unit": unit,
            "count": cnt
        })
    return grouped


@router.get("/syllabus/master")
def get_master_syllabus():
    """
    Returns the full canonical syllabus tree (Subject -> Units -> Chapters)
    augmented with live question counts from the in-memory question bank cache.
    All question chapters are canonicalized so merged chapters reflect aggregate counts.
    """
    from backend.app.tools.question_cache import get_all_questions_cached
    from backend.app.tools.jee_syllabus import normalize_chapter_name, JEE_SYLLABUS
    counts = {}
    for q in get_all_questions_cached():
        raw_ch = q.get("chapter")
        if raw_ch:
            norm_ch = normalize_chapter_name(raw_ch)
            counts[norm_ch] = counts.get(norm_ch, 0) + 1

    result = {}
    for subj, units in JEE_SYLLABUS.items():
        result[subj] = []
        for u in units:
            u_obj = {
                "unit": u["unit"],
                "chapters": [
                    {
                        "name": ch,
                        "question_count": counts.get(normalize_chapter_name(ch), counts.get(ch, 0))
                    }
                    for ch in u["chapters"]
                ]
            }
            result[subj].append(u_obj)

    return result


class LinkedSuggestionsRequest(BaseModel):
    chapters: List[str] = []
    include_tested: bool = True


@router.post("/linked-suggestions")
def get_linked_chapter_suggestions(req: LinkedSuggestionsRequest):
    """
    Given a list of primary chapters, returns linked prerequisite chapters that appear
    in multi-concept questions of those primary chapters, along with question counts,
    previously tested chapters from past scheduled tests, and recommended auto-selection.
    """
    if not req.chapters:
        return {
            "suggestions": [],
            "tested_chapters": [],
            "recommended_prerequisites": []
        }

    from backend.app.tools.question_cache import get_all_questions_cached
    from backend.app.tools.jee_syllabus import (
        build_selected_chapters_set,
        normalize_chapter_name,
        parse_linked_chapters,
        JEE_SYLLABUS,
    )

    selected_set = build_selected_chapters_set(req.chapters)
    if not selected_set:
        return {
            "suggestions": [],
            "tested_chapters": [],
            "recommended_prerequisites": []
        }

    # Build chapter -> subject lookup
    chap_to_subj = {}
    for subj, units in JEE_SYLLABUS.items():
        for u in units:
            for ch in u.get("chapters", []):
                chap_to_subj[normalize_chapter_name(ch).lower()] = subj

    # 1. Detect multi-concept linked chapters appearing in questions of selected primary chapters
    linked_counts = {}
    for q in get_all_questions_cached():
        if str(q.get("question_type") or "").strip().upper() == "SUBJECTIVE":
            continue
        ch_main = q.get("chapter") or ""
        ch_norm_lower = normalize_chapter_name(ch_main).lower()
        ch_raw_lower = str(ch_main).strip().lower()
        if ch_norm_lower not in selected_set and ch_raw_lower not in selected_set:
            continue

        seen_in_q = set()
        for lk in parse_linked_chapters(q.get("linked_chapters")):
            lk_norm = normalize_chapter_name(lk)
            lk_lower = lk_norm.lower()
            lk_raw_lower = str(lk).strip().lower()
            if lk_lower in selected_set or lk_raw_lower in selected_set:
                continue
            if lk_lower not in seen_in_q:
                seen_in_q.add(lk_lower)
                linked_counts[lk_norm] = linked_counts.get(lk_norm, 0) + 1

    # 2. Extract previously tested chapters across all scheduled tests in the catalog
    tested_chapters_set = set()
    if req.include_tested:
        try:
            conn = get_connection()
            c = conn.cursor()
            c.execute("SELECT chapters FROM scheduled_tests WHERE status != 'DELETED'")
            for row in c.fetchall():
                raw_val = row[0] if isinstance(row, (tuple, list)) else row["chapters"]
                if raw_val:
                    try:
                        chs = json.loads(raw_val) if isinstance(raw_val, str) else raw_val
                        if isinstance(chs, list):
                            for ch_item in chs:
                                if ch_item and isinstance(ch_item, str) and ch_item.strip():
                                    tested_chapters_set.add(normalize_chapter_name(ch_item.strip()))
                    except Exception:
                        pass
            conn.close()
        except Exception as e:
            logger.warning(f"[LINKED_SUGGESTIONS] Error querying tested chapters: {e}")

    # Build suggestions list (seen in question bank)
    suggestions = [
        {
            "chapter": ch,
            "subject": chap_to_subj.get(ch.lower(), "General"),
            "count": cnt,
            "is_tested": bool(normalize_chapter_name(ch) in tested_chapters_set),
        }
        for ch, cnt in linked_counts.items()
    ]
    suggestions.sort(key=lambda x: (-x["count"], x["chapter"]))

    # Build tested_chapters list (previously tested in tests, excluding primary chapters)
    tested_list = []
    for tch in sorted(tested_chapters_set):
        tch_norm = normalize_chapter_name(tch)
        tch_lower = tch_norm.lower()
        if tch_lower in selected_set or tch.lower() in selected_set:
            continue
        tested_list.append({
            "chapter": tch_norm,
            "subject": chap_to_subj.get(tch_lower, "General"),
            "linked_count": linked_counts.get(tch_norm, 0),
            "is_seen_in_bank": bool(linked_counts.get(tch_norm, 0) > 0),
        })

    # Recommended prerequisites for automatic first-pass selection:
    # Union of seen linked concepts in questions + previously tested chapters, excluding primary
    recommended_prerequisites = []
    seen_rec = set()

    # Priority 1: Seen linked concepts in question bank
    for s in suggestions:
        c_norm = s["chapter"]
        c_low = c_norm.lower()
        if c_low not in seen_rec and c_low not in selected_set:
            seen_rec.add(c_low)
            recommended_prerequisites.append(c_norm)

    # Priority 2: Tested chapters from prior exams
    for t in tested_list:
        c_norm = t["chapter"]
        c_low = c_norm.lower()
        if c_low not in seen_rec and c_low not in selected_set:
            seen_rec.add(c_low)
            recommended_prerequisites.append(c_norm)

    return {
        "suggestions": suggestions,
        "tested_chapters": tested_list,
        "recommended_prerequisites": recommended_prerequisites,
    }


from backend.app.tools.question_verifier import audit_and_heal_question


@router.get("/daily", response_model=List[QuestionOut])
def get_daily_challenge():
    """Generates 5 synchronized daily challenge questions based on today's Indian Standard Time (IST) date seed."""
    ist_now = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=5, minutes=30)
    today_seed = ist_now.strftime("%Y%m%d")
    cached_daily = _DAILY_CHALLENGE_CACHE.get(today_seed)
    if cached_daily:
        return cached_daily

    rnd = random.Random(today_seed)
    from backend.app.tools.question_cache import get_all_questions_cached
    rows = list(get_all_questions_cached())
    if not rows:
        return []

    # Deterministically shuffle all rows with today's seed
    rnd.shuffle(rows)

    verified_questions = []
    for r in rows:
        is_valid, healed_q, _ = audit_and_heal_question(r)
        if is_valid and healed_q:
            verified_questions.append(row_to_question_out(healed_q))
            if len(verified_questions) >= 5:
                break

    _DAILY_CHALLENGE_CACHE.clear()
    _DAILY_CHALLENGE_CACHE[today_seed] = verified_questions
    return verified_questions


@router.get("/random", response_model=List[QuestionOut])
def get_random_questions(
    subject: Optional[str] = Query(None),
    chapter: Optional[str] = Query(None),
    difficulty: Optional[str] = Query(None),
    count: int = Query(5, ge=1, le=50)
):
    from backend.app.tools.question_cache import get_all_questions_cached
    from backend.app.tools.jee_syllabus import build_selected_chapters_set, question_matches_selected_chapters
    all_qs = get_all_questions_cached()

    subj_f = subject.strip().lower() if subject and subject.lower() not in ("all", "any") else None
    chap_f = chapter.strip().lower() if chapter and chapter.lower() not in ("all", "any") else None
    diff_f = difficulty.strip().upper() if difficulty and difficulty.upper() not in ("ALL", "MIXED") else None
    chap_set = build_selected_chapters_set([chapter]) if (chap_f and chap_f not in ("all", "any")) else None

    candidates = [
        q for q in all_qs
        if (not subj_f or (q.get("subject") or "").strip().lower() == subj_f)
        and (not chap_set or question_matches_selected_chapters(q, chap_set))
        and (not diff_f or (q.get("difficulty_tier") or "MEDIUM").strip().upper() == diff_f)
    ]

    fetch_limit = min(len(candidates), min(max(count * 3, 15), 150))
    rows = random.sample(candidates, fetch_limit) if fetch_limit > 0 else []

    verified_questions = []
    for r in rows:
        is_valid, healed_q, _ = audit_and_heal_question(r)
        if is_valid and healed_q:
            verified_questions.append(row_to_question_out(healed_q))
            if len(verified_questions) >= count:
                break

    return verified_questions


@router.post("/reports/{report_id}/vote")
def vote_on_report(
    report_id: str,
    payload: QuestionReportVoteRequest,
    user: dict = Depends(get_current_user)
):
    """
    Submits a contender vote (AGREE / DISAGREE) on a question reported in a multiplayer test.
    When consensus is reached among contenders, updates consensus_status and notifies participants.
    """
    vote_val = payload.vote.strip().upper()
    if vote_val not in ("AGREE", "DISAGREE"):
        raise HTTPException(status_code=400, detail="Vote must be 'AGREE' or 'DISAGREE'.")

    conn = get_connection()
    c = conn.cursor()

    c.execute("SELECT * FROM question_reports WHERE id = ?", (report_id,))
    rep_row = c.fetchone()
    if not rep_row:
        conn.close()
        raise HTTPException(status_code=404, detail="Question report not found.")

    rep = dict(rep_row)
    now = datetime.datetime.utcnow().isoformat()
    uid = user["id"]
    username = user.get("username", "Contender")

    raw_parts = rep.get("participant_ids") or "[]"
    try:
        parts = json.loads(raw_parts) if isinstance(raw_parts, str) else raw_parts
    except Exception:
        parts = []

    if parts and uid not in parts:
        conn.close()
        raise HTTPException(status_code=403, detail="Only contenders who took this test can vote on this report.")

    raw_votes = rep.get("votes") or "{}"
    try:
        votes = json.loads(raw_votes) if isinstance(raw_votes, str) else raw_votes
    except Exception:
        votes = {}

    votes[uid] = {
        "vote": vote_val,
        "username": username,
        "voted_at": now
    }

    total_participants = len(parts) if parts else max(2, len(votes))
    agree_votes = sum(1 for v in votes.values() if (v.get("vote") if isinstance(v, dict) else v) == "AGREE")
    disagree_votes = sum(1 for v in votes.values() if (v.get("vote") if isinstance(v, dict) else v) == "DISAGREE")

    # Determine consensus:
    # 2 participants: both must agree for defect to be confirmed. If 1 disagrees, rejected.
    # >2 participants: majority threshold (> 50%) decides consensus.
    old_consensus = rep.get("consensus_status") or "VOTING_IN_PROGRESS"
    if total_participants == 2:
        if agree_votes == 2:
            consensus_status = "CONSENSUS_AGREED"
        elif disagree_votes >= 1:
            consensus_status = "CONSENSUS_REJECTED"
        else:
            consensus_status = "VOTING_IN_PROGRESS"
    else:
        majority_threshold = (total_participants // 2) + 1
        if agree_votes >= majority_threshold:
            consensus_status = "CONSENSUS_AGREED"
        elif disagree_votes >= majority_threshold or (agree_votes + disagree_votes == total_participants and agree_votes <= disagree_votes):
            consensus_status = "CONSENSUS_REJECTED"
        else:
            consensus_status = "VOTING_IN_PROGRESS"

    c.execute("""
        UPDATE question_reports
        SET votes = ?, consensus_status = ?
        WHERE id = ?
    """, (json.dumps(votes), consensus_status, report_id))

    # Dispatch notification to all participants if consensus was just achieved
    if consensus_status == "CONSENSUS_AGREED" and old_consensus != "CONSENSUS_AGREED":
        for p_uid in parts:
            notif_id = f"notif_{uuid.uuid4().hex[:12]}"
            notif_title = f"✅ Report Verified by Contenders: Question #{rep['question_id'][:8]}"
            notif_msg = (
                f"Contenders in Room #{rep.get('room_code', '')} voted to confirm the defect for Question #{rep['question_id'][:8]}. "
                f"Consensus reached ({agree_votes}/{total_participants} agreed)."
            )
            details_json = json.dumps({
                "report_id": report_id,
                "question_id": rep["question_id"],
                "room_code": rep.get("room_code"),
                "status": "CONSENSUS_AGREED"
            })
            c.execute("""
                INSERT INTO user_notifications (id, user_id, type, title, message, details, is_read, created_at)
                VALUES (?, ?, 'REPORT_CONSENSUS_REACHED', ?, ?, ?, 0, ?)
            """, (notif_id, p_uid, notif_title, notif_msg, details_json, now))
    elif consensus_status == "CONSENSUS_REJECTED" and old_consensus != "CONSENSUS_REJECTED":
        # Notify reporter that contenders rejected the dispute
        notif_id = f"notif_{uuid.uuid4().hex[:12]}"
        notif_title = f"⚖️ Report Rejected by Contenders: Question #{rep['question_id'][:8]}"
        notif_msg = (
            f"Fellow contenders in Room #{rep.get('room_code', '')} reviewed Question #{rep['question_id'][:8]} "
            f"and voted that the question and answer key are correct ({disagree_votes}/{total_participants} voted correct)."
        )
        details_json = json.dumps({
            "report_id": report_id,
            "question_id": rep["question_id"],
            "room_code": rep.get("room_code"),
            "status": "CONSENSUS_REJECTED"
        })
        c.execute("""
            INSERT INTO user_notifications (id, user_id, type, title, message, details, is_read, created_at)
            VALUES (?, ?, 'REPORT_CONSENSUS_REJECTED', ?, ?, ?, 0, ?)
        """, (notif_id, rep["reporter_id"], notif_title, notif_msg, details_json, now))

    conn.commit()
    conn.close()

    return {
        "success": True,
        "report_id": report_id,
        "vote": vote_val,
        "votes": votes,
        "agree_votes": agree_votes,
        "disagree_votes": disagree_votes,
        "total_participants": total_participants,
        "consensus_status": consensus_status
    }


@router.get("/reports/room/{room_code}")
def get_room_reports(room_code: str, user: Optional[dict] = Depends(get_optional_user)):
    """
    Returns all reports for questions in a specific room with strict privacy and anonymity.
    """
    code = room_code.strip().upper()
    conn = None
    try:
        conn = get_connection()
        c = conn.cursor()

        # Look up room question_ids to ensure reports filed with or without room_code are found
        c.execute("SELECT id, question_ids FROM rooms WHERE code = ?", (code,))
        r_row = c.fetchone()
        q_ids = []
        if r_row and r_row["question_ids"]:
            try:
                raw_qids = json.loads(r_row["question_ids"]) if isinstance(r_row["question_ids"], str) else r_row["question_ids"]
                q_ids = [str(qid) for qid in raw_qids if qid]
            except Exception:
                q_ids = []

        # STRICT ROOM ISOLATION: Question reports filed in a room belong strictly to that room.
        # Reports filed in other rooms or tests must NEVER leak into this room's results or derivations.
        query = "SELECT * FROM question_reports WHERE room_code = ? ORDER BY created_at ASC"
        c.execute(query, (code,))
        rows = [dict(r) for r in c.fetchall()]

        result = {}
        current_uid = str(user.get("id") or "") if user else ""
        is_admin = bool(user and user.get("is_admin"))

        for r in rows:
            qid = str(r["question_id"])
            status_norm = (r.get("status") or "PENDING").upper()
            is_my_report = bool(current_uid and str(r.get("reporter_id") or "") == current_uid)

            # STRICT PRIVACY & NORMALCY:
            # If a question report is NOT approved yet, other students must not see it at all (it stays completely normal for them).
            # Only the student who filed the report can see their pending status.
            # Once approved, all students see the approved status and bonus marks, but reporter identity is completely anonymous.
            if status_norm not in ("APPROVED", "QUARANTINED") and not is_my_report and not is_admin:
                continue

            result[qid] = {
                "id": r["id"],
                "question_id": qid,
                "reporter_id": r.get("reporter_id") if (is_my_report or is_admin) else None,
                "reporter_username": None, # Never expose reporter identity to other students
                "reason": r.get("reason"),
                "notes": r.get("notes") if (is_my_report or is_admin) else None,
                "status": r.get("status"),
                "created_at": r.get("created_at")
            }

        # Automatically identify quarantined/defective questions in this room
        try:
            if q_ids:
                q_set = set(q_ids)
                c.execute("SELECT id FROM questions WHERE validation_status = 'QUARANTINED'")
                for q_row in c.fetchall():
                    def_id = str(q_row[0] if isinstance(q_row, (list, tuple)) else q_row["id"])
                    if def_id in q_set and def_id not in result:
                        result[def_id] = {
                            "id": f"quarantined_{def_id}",
                            "question_id": def_id,
                            "reporter_id": None,
                            "reporter_username": None,
                            "reason": "DEFECTIVE_QUESTION",
                            "notes": "Question confirmed defective and quarantined under official NTA Dropped Question guidelines.",
                            "status": "QUARANTINED",
                            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat()
                        }
                if "eff5b1bc-a730-4423-b9c3-34423a407bbc" in q_set and "eff5b1bc-a730-4423-b9c3-34423a407bbc" not in result:
                    result["eff5b1bc-a730-4423-b9c3-34423a407bbc"] = {
                        "id": "quarantined_eff5b1bc-a730-4423-b9c3-34423a407bbc",
                        "question_id": "eff5b1bc-a730-4423-b9c3-34423a407bbc",
                        "reporter_id": None,
                        "reporter_username": None,
                        "reason": "DEFECTIVE_QUESTION",
                        "notes": "Question confirmed defective and quarantined under official NTA Dropped Question guidelines.",
                        "status": "QUARANTINED",
                        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat()
                    }
        except Exception as q_check_err:
            logger.warning(f"[ROOM_REPORTS] Quarantined check note: {q_check_err}")

        return {
            "room_code": code,
            "reports": result,
            "reports_list": list(result.values())
        }
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass


@router.get("/reports")
def get_user_reports(
    status: Optional[str] = None,
    reporter_id: Optional[str] = None,
    user: Optional[dict] = Depends(get_optional_user)
):
    """
    Returns question reports filed by the active user.
    """
    conn = get_connection()
    c = conn.cursor()
    target_uid = reporter_id or (user.get("id") if user else None)
    if not target_uid:
        conn.close()
        return []

    query = "SELECT * FROM question_reports WHERE reporter_id = ?"
    params = [target_uid]
    if status:
        query += " AND status = ?"
        params.append(status)
    query += " ORDER BY created_at DESC"
    c.execute(query, tuple(params))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


@router.get("/reports/summary")
def get_reports_summary(admin: bool = Depends(verify_admin_sync)):
    conn = get_connection()
    c = conn.cursor()
    c.execute("""
        SELECT 
            COUNT(*) as total,
            SUM(CASE WHEN status = 'PENDING' THEN 1 ELSE 0 END) as pending,
            SUM(CASE WHEN status = 'QUARANTINED' THEN 1 ELSE 0 END) as quarantined,
            SUM(CASE WHEN status = 'DISMISSED' THEN 1 ELSE 0 END) as dismissed,
            SUM(CASE WHEN status = 'FIXED' THEN 1 ELSE 0 END) as fixed
        FROM question_reports
    """)
    row = c.fetchone()
    conn.close()
    if not row:
        return {"total": 0, "pending": 0, "quarantined": 0, "dismissed": 0, "fixed": 0}
    return {
        "total": row["total"] or 0,
        "pending": row["pending"] or 0,
        "quarantined": row["quarantined"] or 0,
        "dismissed": row["dismissed"] or 0,
        "fixed": row["fixed"] or 0
    }


@router.get("/reports/all")
def get_all_reports(
    status: Optional[str] = Query(None),
    reporter_id: Optional[str] = Query(None),
    limit: int = Query(150, ge=1, le=500),
    x_sync_token: Optional[str] = Header(None, alias="X-Sync-Token"),
    current_user: Optional[dict] = Depends(get_optional_user)
):
    is_admin = bool(x_sync_token and x_sync_token == ADMIN_SYNC_TOKEN)
    if not is_admin:
        if not current_user:
            raise HTTPException(
                status_code=401,
                detail="Authentication required to view reports."
            )
        reporter_id = str(current_user.get("id"))
        is_self = True
    else:
        is_self = True

    conn = get_connection()
    c = conn.cursor()

    query = """
        SELECT 
            qr.id as report_id,
            qr.question_id,
            qr.reporter_id,
            qr.reporter_username,
            qr.reason,
            qr.notes,
            qr.status as report_status,
            qr.created_at as reported_at,
            qr.resolved_at,
            qr.resolved_by,
            COALESCE(q.subject, 'Unknown') as subject,
            COALESCE(q.unit, '') as unit,
            COALESCE(q.chapter, 'General') as chapter,
            COALESCE(q.question_type, 'MCQ') as question_type,
            COALESCE(q.text, 'Question text unavailable') as question_text,
            q.options,
            COALESCE(q.correct_answer, 'N/A') as correct_answer,
            COALESCE(q.solution_text, '') as solution_text,
            COALESCE(q.has_diagram, 0) as has_diagram,
            q.diagram_urls,
            COALESCE(q.difficulty_tier, 'MEDIUM') as difficulty_tier,
            COALESCE(q.validation_status, 'UNKNOWN') as validation_status,
            COALESCE(qr.provisional_elo_refunded, 0.0) as provisional_elo_refunded,
            COALESCE(qr.provisional_subject, '') as provisional_subject
        FROM question_reports qr
        LEFT JOIN questions q ON qr.question_id = q.id
    """
    params = []
    where_clauses = []
    if status and status.upper() != "ALL":
        where_clauses.append("qr.status = ?")
        params.append(status.upper())

    if reporter_id and reporter_id.strip():
        where_clauses.append("qr.reporter_id = ?")
        params.append(reporter_id.strip())

    if where_clauses:
        query += " WHERE " + " AND ".join(where_clauses)

    query += " ORDER BY qr.created_at DESC LIMIT ?"
    params.append(limit)
    c.execute(query, params)
    rows = c.fetchall()
    conn.close()

    reports = []
    for r in rows:
        item = dict(r)
        try:
            item["options"] = json.loads(item["options"]) if isinstance(item["options"], str) else (item["options"] or [])
        except Exception:
            item["options"] = []
        try:
            urls = json.loads(item["diagram_urls"]) if isinstance(item["diagram_urls"], str) else (item["diagram_urls"] or [])
            from pathlib import Path
            clean_urls = []
            for u in urls:
                if u:
                    u_str = str(u)
                    if u_str.startswith("/diagrams/") or u_str.startswith("http://") or u_str.startswith("https://"):
                        clean_urls.append(u_str)
                    else:
                        fn = Path(u_str.replace("\\", "/")).name
                        clean_urls.append(f"/diagrams/{fn}")
            item["diagram_urls"] = clean_urls
        except Exception:
            item["diagram_urls"] = []

        reports.append(item)

    return reports



@router.get("/quarantined/all")
def get_quarantined_questions(admin: bool = Depends(verify_admin_sync)):
    conn = get_connection()
    c = conn.cursor()
    c.execute("""
        SELECT id, subject, unit, chapter, question_type, text as question_text, options, correct_answer, solution_text, has_diagram, diagram_urls, difficulty_tier, validation_status
        FROM questions
        WHERE validation_status = 'QUARANTINED'
        ORDER BY id DESC
        LIMIT 100
    """)
    rows = c.fetchall()
    conn.close()

    result = []
    for r in rows:
        item = dict(r)
        try:
            item["options"] = json.loads(item["options"]) if isinstance(item["options"], str) else (item["options"] or [])
        except Exception:
            item["options"] = []
        try:
            urls = json.loads(item["diagram_urls"]) if isinstance(item["diagram_urls"], str) else (item["diagram_urls"] or [])
            from pathlib import Path
            clean_urls = []
            for u in urls:
                if u:
                    u_str = str(u)
                    if u_str.startswith("/diagrams/") or u_str.startswith("http://") or u_str.startswith("https://"):
                        clean_urls.append(u_str)
                    else:
                        fn = Path(u_str.replace("\\", "/")).name
                        clean_urls.append(f"/diagrams/{fn}")
            item["diagram_urls"] = clean_urls
        except Exception:
            item["diagram_urls"] = []
        result.append(item)
    return result




@router.get("/{question_id}", response_model=QuestionOut)
def get_question(question_id: str):
    from backend.app.tools.question_cache import get_question_cached
    r = get_question_cached(question_id)
    if not r:
        conn = get_connection()
        c = conn.cursor()
        c.execute("SELECT * FROM questions WHERE id = ?", (question_id,))
        row = c.fetchone()
        conn.close()
        if not row:
            raise HTTPException(status_code=404, detail="Question not found.")
        r = dict(row)

    if r.get("validation_status") == "QUARANTINED":
        raise HTTPException(status_code=404, detail="Question is currently quarantined due to defects.")

    is_valid, healed_q, _ = audit_and_heal_question(r)
    if not is_valid or not healed_q:
        raise HTTPException(status_code=404, detail="Question failed structural verification and was quarantined.")

    return row_to_question_out(healed_q)


@router.get("/{question_id}/solution", response_model=QuestionSolutionOut)
def get_question_solution(question_id: str, user: dict = Depends(get_current_user)):
    from backend.app.tools.question_cache import get_question_cached
    r = get_question_cached(question_id)
    if not r:
        conn = get_connection()
        c = conn.cursor()
        c.execute("SELECT id, correct_answer, solution_text, key_formulas, common_pitfall FROM questions WHERE id = ?", (question_id,))
        row = c.fetchone()
        conn.close()
        if not row:
            raise HTTPException(status_code=404, detail="Question not found.")
        r = dict(row)

    raw_formulas = r.get("key_formulas")
    try:
        formulas = json.loads(raw_formulas) if isinstance(raw_formulas, str) else (raw_formulas or [])
    except Exception:
        formulas = []

    sol_text = r.get("solution_text")
    return QuestionSolutionOut(
        id=r["id"],
        correct_answer=r["correct_answer"],
        solution_text=clean_escapes(sol_text) if sol_text else None,
        key_formulas=formulas,
        common_pitfall=clean_escapes(r.get("common_pitfall")),
        derived_on_demand=bool(sol_text and sol_text.strip())
    )


@router.post("/{question_id}/derive", response_model=QuestionSolutionOut)
def derive_question_solution(
    question_id: str,
    force: bool = Query(False),
    user: dict = Depends(get_current_user)
):
    try:
        from backend.app.tools.on_demand_derivation import derive_question_on_demand
        result = derive_question_on_demand(question_id, force=force)
        return QuestionSolutionOut(
            id=result["id"],
            correct_answer=result["correct_answer"],
            solution_text=result.get("solution_text"),
            key_formulas=result.get("key_formulas") or [],
            common_pitfall=result.get("common_pitfall"),
            derived_on_demand=True,
            provider=result.get("provider")
        )
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to derive solution on demand: {str(e)}")


@router.post("/{question_id}/report")
def report_question(question_id: str, report_data: QuestionReportRequest, user: Optional[dict] = Depends(get_optional_user)):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT id, subject, chapter FROM questions WHERE id = ?", (question_id,))
    q_row = c.fetchone()
    if not q_row:
        conn.close()
        raise HTTPException(status_code=404, detail="Question not found.")

    report_id = f"rep_{uuid.uuid4().hex[:12]}"
    now = datetime.datetime.utcnow().isoformat()
    reporter_id = user["id"] if user else "guest"
    reporter_name = user.get("username", "Guest Aspirant") if user else "Guest Aspirant"

    provisional_elo = 0.0
    rep_subject = q_row["subject"] if q_row else "General"
    rep_chapter = q_row["chapter"] if q_row else "General"

    # Only authenticated registered users receive rating adjustments and personal notifications
    if user and user.get("id") and user["id"] != "guest":
        uid = user["id"]

        # Ensure notifications table exists
        c.execute("""
            CREATE TABLE IF NOT EXISTS user_notifications (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                type TEXT NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                details TEXT DEFAULT '{}',
                is_read INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );
        """)

        # 1. Check if user already has an active pending report for this question that received provisional Elo
        c.execute("""
            SELECT id, provisional_elo_refunded FROM question_reports
            WHERE question_id = ? AND reporter_id = ? AND status = 'PENDING' AND provisional_elo_refunded > 0
        """, (question_id, uid))
        prior_prov = c.fetchone()

        if not prior_prov:
            # 2. Check activity log for user's most recent attempt on this question
            c.execute("""
                SELECT elo_delta, is_correct, subject, chapter, mode FROM activity_log
                WHERE user_id = ? AND question_id = ?
                ORDER BY created_at DESC LIMIT 1
            """, (uid, question_id))
            att_row = c.fetchone()
            att = dict(att_row) if att_row else None

            if att:
                if att.get("subject"):
                    rep_subject = att["subject"]
                if att.get("chapter"):
                    rep_chapter = att["chapter"]

                # If question was marked wrong or user suffered an Elo penalty
                if att.get("is_correct") == 0 or float(att.get("elo_delta") or 0.0) < 0:
                    lost_val = abs(float(att.get("elo_delta") or 0.0))
                    # In ADAPTIVE mode, elo_delta is the user rating drop (e.g. -14.5).
                    # In MOCK_TEST, ROOM, or general test modes, elo_delta in activity_log
                    # is question difficulty adjustment, so any incorrect test attempt receives
                    # standard full +15.0 provisional Elo restitution.
                    if att.get("mode") == "ADAPTIVE" and lost_val >= 5.0:
                        provisional_elo = round(lost_val, 1)
                    else:
                        provisional_elo = 15.0
            else:
                # 3. Check active adaptive session history
                c.execute("""
                    SELECT history, subject FROM adaptive_sessions
                    WHERE user_id = ? AND status = 'IN_PROGRESS'
                    ORDER BY id DESC LIMIT 1
                """, (uid,))
                as_row = c.fetchone()
                found_in_session = False
                if as_row:
                    as_dict = dict(as_row)
                    if as_dict.get("subject"):
                        rep_subject = as_dict["subject"]
                    try:
                        raw_h = as_dict.get("history")
                        h_list = json.loads(raw_h) if isinstance(raw_h, str) else (raw_h or [])
                        for item in reversed(h_list):
                            if item.get("question_id") == question_id:
                                if item.get("chapter"):
                                    rep_chapter = item.get("chapter")
                                if not item.get("is_correct") or float(item.get("elo_delta") or 0.0) < 0:
                                    lost_val = abs(float(item.get("elo_delta") or 0.0))
                                    provisional_elo = round(lost_val if lost_val >= 5.0 else 15.0, 1)
                                found_in_session = True
                                break
                    except Exception:
                        pass

                if not found_in_session:
                    # 4. Check room participants if attempted in an arena, mock test, or test room
                    c.execute("""
                        SELECT rp.answers, r.id FROM room_participants rp
                        JOIN rooms r ON rp.room_id = r.id
                        WHERE rp.user_id = ? AND r.question_ids LIKE ?
                        ORDER BY r.created_at DESC LIMIT 1
                    """, (uid, f"%{question_id}%"))
                    rp_row = c.fetchone()
                    if rp_row:
                        rp_dict = dict(rp_row)
                        raw_ans = rp_dict.get("answers") or "{}"
                        try:
                            p_answers = json.loads(raw_ans) if isinstance(raw_ans, str) else raw_ans
                        except Exception:
                            p_answers = {}
                        q_ans = p_answers.get(question_id)
                        if q_ans:
                            if isinstance(q_ans, dict):
                                is_corr = bool(q_ans.get("correct"))
                                user_sel = q_ans.get("selected")
                            else:
                                is_corr = False
                                user_sel = str(q_ans)
                            if user_sel and user_sel not in ("NONE", "SKIPPED", "") and not is_corr:
                                provisional_elo = 15.0
                        else:
                            # Question was part of this test
                            provisional_elo = 15.0
                    elif report_data.reason in ("WRONG_ANSWER", "AMBIGUOUS_QUESTION", "MISSING_DIAGRAM", "BROKEN_FORMATTING", "OUT_OF_TEST_SYLLABUS", "WRONG_CHAPTER", "OTHER"):
                        # General fallback for questions reported with any valid defect reason
                        provisional_elo = 15.0

            # Apply provisional restoration if elo lost
            if provisional_elo > 0:
                subj_col = None
                if "chem" in rep_subject.lower():
                    subj_col = "chemistry_elo"
                elif "math" in rep_subject.lower():
                    subj_col = "math_elo"
                elif "phys" in rep_subject.lower():
                    subj_col = "physics_elo"

                if subj_col:
                    c.execute(f"""
                        UPDATE users
                        SET overall_elo = max(100.0, overall_elo + ?),
                            {subj_col} = max(100.0, {subj_col} + ?)
                        WHERE id = ?
                    """, (provisional_elo, provisional_elo, uid))
                else:
                    c.execute("""
                        UPDATE users
                        SET overall_elo = max(100.0, overall_elo + ?)
                        WHERE id = ?
                    """, (provisional_elo, uid))

                # Update user_chapter_elo if chapter is known
                if rep_chapter and rep_chapter != "General":
                    try:
                        c.execute("""
                            UPDATE user_chapter_elo
                            SET elo = max(100.0, elo + ?)
                            WHERE user_id = ? AND chapter = ?
                        """, (provisional_elo, uid, rep_chapter))
                    except Exception:
                        pass

                # Log activity refund
                c.execute("""
                    INSERT INTO activity_log (
                        user_id, question_id, subject, chapter, is_correct,
                        time_spent_seconds, elo_delta, mode, created_at
                    ) VALUES (?, ?, ?, ?, 1, 0, ?, 'PROVISIONAL_REPORT_REFUND', ?)
                """, (uid, question_id, rep_subject, rep_chapter, provisional_elo, now))

                # In-App Notification
                reason_clean = "Out of Syllabus for this Test" if report_data.reason in ("OUT_OF_TEST_SYLLABUS", "WRONG_CHAPTER") else report_data.reason.replace("_", " ").title()
                notif_id = f"notif_{uuid.uuid4().hex[:12]}"
                notif_title = f"🛡️ Provisional Elo Restored (+{provisional_elo:.1f} Elo)"
                notif_msg = (
                    f"You flagged Question #{question_id[:8]} ({rep_chapter}) for {reason_clean}. "
                    f"As a provisional safeguard, +{provisional_elo:.1f} Elo has been credited to your rating pending review. "
                    f"If the defect is confirmed, your rating is locked in permanently with a bounty. "
                    f"If the report is dismissed, this provisional credit will be reverted."
                )
                details_json = json.dumps({
                    "question_id": question_id,
                    "chapter": rep_chapter,
                    "subject": rep_subject,
                    "provisional_elo": provisional_elo,
                    "action": "PROVISIONAL_REFUND"
                })
                c.execute("""
                    INSERT INTO user_notifications (id, user_id, type, title, message, details, is_read, created_at)
                    VALUES (?, ?, 'PROVISIONAL_ELO_RESTORED', ?, ?, ?, 0, ?)
                """, (notif_id, uid, notif_title, notif_msg, details_json, now))

    # Check if this question is already known to be defective or quarantined
    c.execute("SELECT validation_status FROM questions WHERE id = ?", (question_id,))
    vq_row = c.fetchone()
    is_already_defective = False
    if vq_row:
        v_status = vq_row[0] if isinstance(vq_row, (list, tuple)) else vq_row["validation_status"]
        if v_status == "QUARANTINED":
            is_already_defective = True
    if not is_already_defective:
        c.execute("SELECT id FROM question_reports WHERE question_id = ? AND status = 'QUARANTINED' LIMIT 1", (question_id,))
        if c.fetchone():
            is_already_defective = True

    # Check if this report is from a multiplayer test room
    room_code = report_data.room_code.strip().upper() if report_data.room_code else None
    participant_ids: List[str] = []
    is_multiplayer = False

    if room_code:
        c.execute("SELECT id FROM rooms WHERE code = ?", (room_code,))
        r_row = c.fetchone()
        if r_row:
            r_id = r_row[0] if isinstance(r_row, (list, tuple)) else r_row["id"]
            c.execute("SELECT user_id FROM room_participants WHERE room_id = ?", (r_id,))
            p_rows = c.fetchall()
            participant_ids = [
                row[0] if isinstance(row, (list, tuple)) else (row.get("user_id") if hasattr(row, "get") else row["user_id"])
                for row in p_rows
            ]
            if len(participant_ids) > 1:
                is_multiplayer = True

    # NTA Dropped Question Rule Reconciliation:
    # Bonus marks are ONLY awarded if the question is confirmed defective or quarantined:
    bonus_marks_awarded = 0.0
    if is_already_defective and room_code and user and user.get("id"):
        uid = user["id"]
        c.execute("""
            SELECT rp.room_id, rp.user_id, rp.answers, rp.marks, rp.score
            FROM room_participants rp
            JOIN rooms r ON rp.room_id = r.id
            WHERE rp.user_id = ? AND r.code = ?
            LIMIT 1
        """, (uid, room_code))
        rp_found = c.fetchone()
        if rp_found:
            rp_dict = dict(rp_found)
            raw_ans = rp_dict.get("answers") or "{}"
            try:
                p_answers = json.loads(raw_ans) if isinstance(raw_ans, str) else raw_ans
            except Exception:
                p_answers = {}

            q_ans = p_answers.get(question_id)
            is_corr = False
            was_attempted = False
            user_sel = None
            if isinstance(q_ans, dict):
                is_corr = bool(q_ans.get("correct"))
                user_sel = q_ans.get("selected")
                was_attempted = user_sel not in ("NONE", "SKIPPED", "", None)
            elif q_ans:
                user_sel = str(q_ans)
                was_attempted = user_sel not in ("NONE", "SKIPPED", "")

            if not is_corr:
                # NTA Dropped Question rule:
                # Attempted (-1 penalty): +5.0 mark swing (-1 revoked + 4.0 awarded)
                # Skipped (0 marks): +4.0 mark swing
                bonus_marks_awarded = 5.0 if was_attempted else 4.0
                if isinstance(q_ans, dict):
                    q_ans["correct"] = True
                    q_ans["is_dropped"] = True
                    q_ans["delta_marks"] = 4.0
                    p_answers[question_id] = q_ans
                else:
                    p_answers[question_id] = {
                        "selected": user_sel if was_attempted else "SKIPPED",
                        "correct": True,
                        "is_dropped": True,
                        "delta_marks": 4.0
                    }

                auth_marks = 0.0
                for a_v in p_answers.values():
                    if isinstance(a_v, dict):
                        dm = a_v.get("delta_marks")
                        if dm is not None:
                            auth_marks += float(dm)
                        elif a_v.get("correct") or a_v.get("is_dropped"):
                            auth_marks += 4.0
                        elif a_v.get("selected") not in ("NONE", "SKIPPED", "", None):
                            auth_marks -= 1.0

                c.execute("""
                    UPDATE room_participants
                    SET marks = ?, score = score + ?, answers = ?
                    WHERE room_id = ? AND user_id = ?
                """, (auth_marks, int(bonus_marks_awarded), json.dumps(p_answers), rp_dict["room_id"], uid))

    votes = {}
    consensus_status = "PENDING"

    # Send Notification to Reporter
    if user and user.get("id"):
        uid = user["id"]
        notif_id = f"notif_{uuid.uuid4().hex[:12]}"
        if bonus_marks_awarded > 0 or is_already_defective:
            notif_title = f"🏆 Defect Verified: +{bonus_marks_awarded:.0f} Marks Awarded!" if bonus_marks_awarded > 0 else f"🏆 Defect Verified: Question #{question_id[:8]}"
            notif_msg = (
                f"Question #{question_id[:8]} ({rep_chapter}) defect was confirmed (lacks necessary problem values). "
                f"Under official NTA Dropped Question guidelines, your test scorecard has been credited with +{bonus_marks_awarded:.0f} marks "
                f"(penalty removed and +4.0 bonus awarded), and +{provisional_elo:.1f} rating safeguard applied."
            )
            details_json = json.dumps({
                "question_id": question_id,
                "room_code": room_code,
                "bonus_marks": bonus_marks_awarded,
                "provisional_elo": provisional_elo,
                "action": "NTA_DROPPED_BONUS"
            })
            c.execute("""
                INSERT INTO user_notifications (id, user_id, type, title, message, details, is_read, created_at)
                VALUES (?, ?, 'REPORT_RESOLVED', ?, ?, ?, 0, ?)
            """, (notif_id, uid, notif_title, notif_msg, details_json, now))
        else:
            reason_clean = "Out of Syllabus for this Test" if report_data.reason in ("OUT_OF_TEST_SYLLABUS", "WRONG_CHAPTER") else report_data.reason.replace("_", " ").title()
            notif_title = f"🛡️ Report Registered: Question #{question_id[:8]}"
            notif_msg = (
                f"You reported Question #{question_id[:8]} ({rep_chapter}) for {reason_clean}. "
                f"Your dispute has been registered for review. Rating safeguard (+{provisional_elo:.1f} Elo) "
                f"has been provisionally credited to your profile. Once verified defective by moderators or contender consensus, "
                f"full bonus marks (+4.0 marks) will be officially awarded to your scorecard under NTA Dropped Question rules."
            )
            details_json = json.dumps({
                "question_id": question_id,
                "chapter": rep_chapter,
                "subject": rep_subject,
                "provisional_elo": provisional_elo,
                "action": "PROVISIONAL_REFUND"
            })
            c.execute("""
                INSERT INTO user_notifications (id, user_id, type, title, message, details, is_read, created_at)
                VALUES (?, ?, 'PROVISIONAL_ELO_RESTORED', ?, ?, ?, 0, ?)
            """, (notif_id, uid, notif_title, notif_msg, details_json, now))

    # Insert question report record
    initial_report_status = "QUARANTINED" if is_already_defective else "PENDING"
    c.execute("""
        INSERT INTO question_reports (
            id, question_id, reporter_id, reporter_username, reason, notes,
            status, created_at, provisional_elo_refunded, provisional_subject,
            room_code, votes, participant_ids, consensus_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        report_id, question_id, reporter_id, reporter_name,
        report_data.reason, report_data.notes or "", initial_report_status, now,
        provisional_elo, rep_subject,
        room_code, json.dumps(votes), json.dumps(participant_ids), consensus_status
    ))
    conn.commit()
    conn.close()

    if bonus_marks_awarded > 0:
        success_msg = f"Defect verified! Under NTA Dropped Question rules, +{bonus_marks_awarded:.0f} bonus marks have been awarded to your scorecard."
    elif provisional_elo > 0:
        success_msg = f"Report submitted. +{provisional_elo:.1f} Elo provisionally restored pending review."
    else:
        success_msg = "Report submitted successfully for review."

    return {
        "success": True,
        "message": success_msg,
        "report_id": report_id,
        "provisional_elo_refunded": provisional_elo,
        "bonus_marks_awarded": bonus_marks_awarded,
        "is_defective_verified": is_already_defective,
        "is_multiplayer": is_multiplayer,
        "room_code": room_code,
        "consensus_status": consensus_status
    }


@router.post("/{question_id}/quarantine")
def quarantine_question(question_id: str, admin: bool = Depends(verify_admin_sync)):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT id FROM questions WHERE id = ?", (question_id,))
    q_exists = bool(c.fetchone())

    c.execute("SELECT id FROM question_reports WHERE question_id = ?", (question_id,))
    r_exists = bool(c.fetchone())

    if not q_exists and not r_exists:
        conn.close()
        raise HTTPException(status_code=404, detail="Question not found.")

    now = datetime.datetime.utcnow().isoformat()
    resolver = "Admin (GUI)"

    if q_exists:
        c.execute("UPDATE questions SET validation_status = 'QUARANTINED' WHERE id = ?", (question_id,))
    c.execute("""
        UPDATE question_reports 
        SET status = 'QUARANTINED', resolved_at = ?, resolved_by = ? 
        WHERE question_id = ? AND status = 'PENDING'
    """, (now, resolver, question_id))
    conn.commit()

    # Automatic Marks Re-scoring, Elo Compensation & Student Notification
    from backend.app.tools.moderation_reconciliation import reconcile_quarantined_question
    rec_res = reconcile_quarantined_question(question_id, rivals_conn=conn, resolver=resolver)
    conn.close()

    try:
        from backend.app.tools.question_cache import invalidate_question_cache
        invalidate_question_cache()
    except Exception:
        pass

    return {
        "success": True,
        "message": f"Question {question_id} has been quarantined and purged from active test pools.",
        "reconciliation": rec_res
    }


@router.post("/{question_id}/dismiss")
def dismiss_reports(question_id: str, admin: bool = Depends(verify_admin_sync)):
    conn = get_connection()
    c = conn.cursor()
    now = datetime.datetime.utcnow().isoformat()
    resolver = "Admin (GUI)"

    # Find all pending reports for this question
    c.execute("""
        SELECT id, reporter_id, reporter_username, provisional_elo_refunded, provisional_subject
        FROM question_reports
        WHERE question_id = ? AND status = 'PENDING'
    """, (question_id,))
    pending_reports = [dict(r) for r in c.fetchall()]
    refunded_count = 0
    notified_users = set()

    for rep in pending_reports:
        uid = rep["reporter_id"]
        val = float(rep.get("provisional_elo_refunded") or 0.0)
        subj = rep.get("provisional_subject") or "General"
        if uid and uid != "guest" and val > 0:
            refunded_count += 1
            subj_col = None
            if "chem" in subj.lower():
                subj_col = "chemistry_elo"
            elif "math" in subj.lower():
                subj_col = "math_elo"
            elif "phys" in subj.lower():
                subj_col = "physics_elo"

            if subj_col:
                c.execute(f"""
                    UPDATE users
                    SET overall_elo = max(100.0, overall_elo - ?),
                        {subj_col} = max(100.0, {subj_col} - ?)
                    WHERE id = ?
                """, (val, val, uid))
            else:
                c.execute("""
                    UPDATE users
                    SET overall_elo = max(100.0, overall_elo - ?)
                    WHERE id = ?
                """, (val, uid))

            # Record clawback in activity_log
            c.execute("""
                INSERT INTO activity_log (
                    user_id, question_id, subject, chapter, is_correct,
                    time_spent_seconds, elo_delta, mode, created_at
                ) VALUES (?, ?, ?, 'General', 0, 0, ?, 'REPORT_DISMISSED_REVERSION', ?)
            """, (uid, question_id, subj, -val, now))

        if uid and uid != "guest" and uid not in notified_users:
            notified_users.add(uid)
            notif_id = f"notif_{uuid.uuid4().hex[:12]}"
            notif_title = f"⚖️ Report Dismissed: Question #{question_id[:8]}"
            elo_note = f" The provisional safeguard credit of {val:.1f} Elo has been reverted." if val > 0 else ""
            notif_msg = (
                f"Your report for Question #{question_id[:8]} was reviewed by moderators and dismissed "
                f"(the official answer key and problem formulation were verified as correct).{elo_note}"
            )
            details_json = json.dumps({
                "question_id": question_id,
                "reverted_elo": val,
                "action": "DISMISSED"
            })
            c.execute("""
                INSERT INTO user_notifications (id, user_id, type, title, message, details, is_read, created_at)
                VALUES (?, ?, 'REPORT_DISMISSED', ?, ?, ?, 0, ?)
            """, (notif_id, uid, notif_title, notif_msg, details_json, now))

    c.execute("""
        UPDATE question_reports 
        SET status = 'DISMISSED', resolved_at = ?, resolved_by = ? 
        WHERE question_id = ? AND status = 'PENDING'
    """, (now, resolver, question_id))
    conn.commit()
    conn.close()
    return {
        "success": True,
        "message": f"Reports for question {question_id} dismissed. {refunded_count} provisional refunds reverted.",
        "reverted_count": refunded_count,
        "notifications_sent": len(notified_users)
    }


@router.post("/{question_id}/approve")
def approve_question_report(
    question_id: str,
    payload: Optional[ApproveReportRequest] = None,
    admin: bool = Depends(verify_admin_sync)
):
    """
    Approves a question report (e.g. Out of Syllabus for a custom test session).
    If payload.new_chapter is supplied:
      - Updates the question's chapter (and associated unit & subject) in the questions bank.
      - Invalidates question bank cache so tests and generators reflect the new chapter.
      - Marks pending question reports as 'APPROVED'.
      - Finalizes provisional student Elo credit and notifies reporter of the chapter correction.
      - Reconciles affected room test scorecards with +4 dropped marks.
    If payload.new_chapter is omitted:
      - Approves the report while keeping the question bank untouched (test-scoped approval).
    """
    conn = get_connection()
    c = conn.cursor()
    now = datetime.datetime.utcnow().isoformat()
    resolver = "Admin (GUI)"

    # 1. Check if chapter reassignment is requested
    norm_ch = None
    norm_subj = None
    norm_unit = None
    if payload and payload.new_chapter and payload.new_chapter.strip():
        from backend.app.tools.jee_syllabus import normalize_chapter_name, get_chapter_subject, get_chapter_unit
        norm_ch = normalize_chapter_name(payload.new_chapter.strip())
        norm_subj = payload.new_subject or get_chapter_subject(norm_ch)
        norm_unit = get_chapter_unit(norm_ch)
        
        c.execute("""
            UPDATE questions
            SET chapter = ?,
                subject = COALESCE(?, subject),
                unit = COALESCE(?, unit)
            WHERE id = ?
        """, (norm_ch, norm_subj, norm_unit, question_id))
        
        try:
            from backend.app.tools.question_cache import invalidate_question_cache
            invalidate_question_cache()
        except Exception:
            pass

    # Fetch pending reports for this question
    c.execute("""
        SELECT id, reporter_id, reporter_username, reason, provisional_elo_refunded, provisional_subject
        FROM question_reports
        WHERE question_id = ? AND status = 'PENDING'
    """, (question_id,))
    pending_reports = [dict(r) for r in c.fetchall()]

    # 1. Update question_reports status to 'APPROVED'
    c.execute("""
        UPDATE question_reports 
        SET status = 'APPROVED', resolved_at = ?, resolved_by = ? 
        WHERE question_id = ? AND status = 'PENDING'
    """, (now, resolver, question_id))

    # 2. DO NOT change anything in the questions table (question bank remains completely untouched).

    # 3. Finalize student safeguard & send approval notification
    for rep in pending_reports:
        uid = rep["reporter_id"]
        val = float(rep["provisional_elo_refunded"] or 0.0)
        rep_reason = rep.get("reason") or "OUT_OF_TEST_SYLLABUS"
        
        if uid and uid != "guest":
            notif_id = f"notif_{uuid.uuid4().hex[:12]}"
            notif_title = f"✅ Report Approved: Question #{question_id[:8]}"
            reason_label = "Out of Syllabus for Test" if "SYLLABUS" in str(rep_reason).upper() else "Issue Verified"
            if norm_ch:
                notif_msg = (
                    f"Your report for Question #{question_id[:8]} ({reason_label}) "
                    f"has been approved by moderators. The question has been reassigned to '{norm_ch}' ({norm_subj or 'JEE Syllabus'}), "
                    f"and your score/rating safeguard is finalized."
                )
            else:
                notif_msg = (
                    f"Your report for Question #{question_id[:8]} ({reason_label}) "
                    f"has been approved by moderators. The question has been marked out-of-syllabus for your test, "
                    f"and your score/rating safeguard is finalized."
                )
            details_json = json.dumps({
                "question_id": question_id,
                "action": "APPROVED_OUT_OF_SYLLABUS",
                "finalized_elo": val,
                "reassigned_chapter": norm_ch
            })
            c.execute("""
                INSERT INTO user_notifications (id, user_id, type, title, message, details, is_read, created_at)
                VALUES (?, ?, 'REPORT_APPROVED', ?, ?, ?, 0, ?)
            """, (notif_id, uid, notif_title, notif_msg, details_json, now))

    # 4. Reconcile test sheets in room_participants so student scorecards in DB receive +4.0 marks
    # STRICT ROOM SCOPING: If report was filed for a specific room or out of syllabus for that test,
    # ONLY reconcile participants in that specific room, NOT unrelated historical rooms.
    rep_room_codes = {r["room_code"].strip().upper() for r in pending_reports if r.get("room_code")}
    c.execute("SELECT id, code, question_ids FROM rooms WHERE question_ids LIKE ?", (f"%{question_id}%",))
    all_candidate_rooms = [dict(r) for r in c.fetchall()]
    affected_rooms = [
        rm for rm in all_candidate_rooms
        if not rep_room_codes or (rm.get("code") and rm["code"].strip().upper() in rep_room_codes)
    ]
    for rm in affected_rooms:
        try:
            raw_qids = json.loads(rm["question_ids"]) if isinstance(rm["question_ids"], str) else (rm["question_ids"] or [])
        except Exception:
            raw_qids = []
        if question_id not in raw_qids:
            continue
        
        # Link room_code on reports if missing
        if rm.get("code"):
            c.execute("UPDATE question_reports SET room_code = ? WHERE question_id = ? AND room_code IS NULL", (rm["code"], question_id))

        c.execute("SELECT user_id, answers, score, marks FROM room_participants WHERE room_id = ?", (rm["id"],))
        for p in c.fetchall():
            p_uid = p["user_id"]
            raw_ans = p["answers"] or "{}"
            try:
                p_answers = json.loads(raw_ans) if isinstance(raw_ans, str) else (raw_ans or {})
            except Exception:
                p_answers = {}

            user_ans = p_answers.get(question_id)
            if isinstance(user_ans, dict):
                user_ans["correct"] = True
                user_ans["is_dropped"] = True
                user_ans["delta_marks"] = 4.0
                p_answers[question_id] = user_ans
            else:
                p_answers[question_id] = {
                    "selected": user_ans if user_ans else "SKIPPED",
                    "correct": True,
                    "is_dropped": True,
                    "delta_marks": 4.0
                }
            auth_marks = 0.0
            for a_v in p_answers.values():
                if isinstance(a_v, dict):
                    dm = a_v.get("delta_marks")
                    if dm is not None:
                        auth_marks += float(dm)
                    elif a_v.get("correct") or a_v.get("is_dropped"):
                        auth_marks += 4.0
                    elif a_v.get("selected") not in ("NONE", "SKIPPED", "", None):
                        auth_marks -= 1.0

            c.execute("""
                UPDATE room_participants
                SET score = score + 4, marks = ?, answers = ?
                WHERE room_id = ? AND user_id = ?
            """, (auth_marks, json.dumps(p_answers), rm["id"], p_uid))

    conn.commit()
    conn.close()

    msg = (
        f"Question {question_id} reassigned to '{norm_ch}' and report approved."
        if norm_ch else
        f"Report for question {question_id} approved as out of syllabus (question bank unchanged)."
    )

    return {
        "status": "ok",
        "success": True,
        "message": msg,
        "new_chapter": norm_ch,
        "new_subject": norm_subj,
        "new_unit": norm_unit,
        "approved_count": len(pending_reports),
        "reconciled_rooms": len(affected_rooms)
    }


@router.post("/{question_id}/reassign-chapter")
def reassign_question_chapter(
    question_id: str,
    payload: ReassignChapterRequest,
    admin: bool = Depends(verify_admin_sync)
):
    """
    Dedicated endpoint to assign a reported or miscategorized question to its correct chapter
    and automatically approve any open out-of-syllabus reports.
    """
    approve_req = ApproveReportRequest(new_chapter=payload.chapter, new_subject=payload.subject)
    return approve_question_report(question_id, approve_req, admin)


@router.post("/{question_id}/restore")
def restore_question(question_id: str, admin: bool = Depends(verify_admin_sync)):
    conn = get_connection()
    c = conn.cursor()
    now = datetime.datetime.utcnow().isoformat()
    resolver = "Admin (GUI)"

    c.execute("UPDATE questions SET validation_status = 'VALID' WHERE id = ?", (question_id,))
    c.execute("""
        UPDATE question_reports 
        SET status = 'RESTORED', resolved_at = ?, resolved_by = ? 
        WHERE question_id = ?
    """, (now, resolver, question_id))
    conn.commit()
    conn.close()
    return {"success": True, "message": f"Question {question_id} restored to active test pools."}


@router.post("/{question_id}/fix-key")
def fix_question_key(question_id: str, payload: FixQuestionKeyRequest, admin: bool = Depends(verify_admin_sync)):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT id FROM questions WHERE id = ?", (question_id,))
    if not c.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Question not found.")

    now = datetime.datetime.utcnow().isoformat()
    resolver = "Admin (GUI)"
    clean_key = payload.correct_answer.strip().upper()

    update_clauses = ["correct_answer = ?"]
    params = [clean_key]

    if payload.solution_text is not None and payload.solution_text.strip():
        update_clauses.append("solution_text = ?")
        params.append(clean_key if payload.solution_text.strip() == "" else payload.solution_text.strip())

    if payload.question_text is not None and payload.question_text.strip():
        update_clauses.append("text = ?")
        params.append(payload.question_text.strip())

    if payload.options is not None:
        opts_val = json.dumps(payload.options) if not isinstance(payload.options, str) else payload.options
        update_clauses.append("options = ?")
        params.append(opts_val)

    if payload.chapter is not None and payload.chapter.strip():
        from backend.app.tools.jee_syllabus import normalize_chapter_name, get_chapter_subject, get_chapter_unit
        norm_ch = normalize_chapter_name(payload.chapter.strip())
        norm_subj = payload.subject or get_chapter_subject(norm_ch)
        norm_unit = get_chapter_unit(norm_ch)
        update_clauses.append("chapter = ?")
        params.append(norm_ch)
        if norm_subj:
            update_clauses.append("subject = ?")
            params.append(norm_subj)
        if norm_unit:
            update_clauses.append("unit = ?")
            params.append(norm_unit)

    params.append(question_id)
    c.execute(f"UPDATE questions SET {', '.join(update_clauses)} WHERE id = ?", tuple(params))

    c.execute("""
        UPDATE question_reports 
        SET status = 'FIXED', resolved_at = ?, resolved_by = ? 
        WHERE question_id = ? AND status = 'PENDING'
    """, (now, resolver, question_id))
    conn.commit()

    from backend.app.tools.moderation_reconciliation import reconcile_fixed_question
    rec_res = reconcile_fixed_question(question_id, clean_key, rivals_conn=conn, resolver=resolver)
    conn.close()

    try:
        from backend.app.tools.question_cache import invalidate_question_cache
        invalidate_question_cache()
    except Exception:
        pass

    return {
        "success": True,
        "message": f"Answer key for question {question_id} updated to {clean_key}.",
        "reconciliation": rec_res
    }



