"""
Daily Assignments Engine for JEE Rivals (LazyPriyam Exclusive).
Manages Daily Elite Capsules (3-5 problems) and Weekend Titan Sheets (10-12 problems),
sampling strictly from the aspirant's active learnt chapters.
Supports dual-track pipeline (Elite Subjective + Verified Objective),
cognitive scratchpad auto-saving, and 4-tag struggle reflection analytics.
"""

import sqlite3
import json
import uuid
import datetime
import random
from typing import Optional, List, Dict, Any, Tuple

from backend.app.tools.jee_syllabus import normalize_chapter_name, get_chapter_subject

CANONICAL_SUBJECTS = ("Physics", "Chemistry", "Mathematics")

# Canonical struggle reflection tags
VALID_REFLECTION_TAGS = {
    "BREAKTHROUGH",       # ⚡ Clean Breakthrough (<10m)
    "DEEP_DERIVATION",    # ⏳ Deep Derivation (15-25m)
    "HINT_CONSULTED",     # 🔍 Consulted Book Hint / Formula
    "CONCEPT_TRAP",       # 🛑 Stuck / Concept Trap
}

# Canonical subjective self-evaluation ratings
VALID_SELF_RATINGS = {
    "CLEAN",              # Solved cleanly without consulting solution
    "PARTIAL",            # Solved partially or with intermediate verification
    "SOLUTION_NEEDED",    # Needed full book solution / couldn't crack
}

# Bidirectional chapter alias expansion to guarantee DB queries match questions table
CHAPTER_DB_SYNONYMS: Dict[str, List[str]] = {
    "kinematics": ["Kinematics", "Kinematics 1D & 2D", "Projectile Motion", "Rectilinear Motion", "Relative Motion"],
    "kinematics 1d & 2d": ["Kinematics", "Kinematics 1D & 2D", "Projectile Motion", "Rectilinear Motion", "Relative Motion"],
    "mathematical tools": ["Mathematical Tools", "Fundamental of Mathematics"],
    "fundamental of mathematics": ["Mathematical Tools", "Fundamental of Mathematics"],
    "optical instruments": ["Optical Instruments", "Geometrical Optics"],
    "geometrical optics": ["Geometrical Optics", "Optical Instruments"],
    "some basic concepts of chemistry (mole concept)": ["Some Basic Concepts of Chemistry (Mole Concept)", "Some Basic Concepts of Chemistry", "Mole Concept"],
    "some basic concepts of chemistry": ["Some Basic Concepts of Chemistry (Mole Concept)", "Some Basic Concepts of Chemistry", "Mole Concept"],
    "chemical thermodynamics & thermochemistry": ["Chemical Thermodynamics & Thermochemistry", "Chemical Thermodynamics", "Thermodynamics"],
    "chemical bonding and molecular structure": ["Chemical Bonding and Molecular Structure", "Chemical Bonding"],
    "general organic chemistry & iupac nomenclature": ["General Organic Chemistry & IUPAC Nomenclature", "General Organic Chemistry", "GOC"],
}


def expand_chapter_candidates(ch: str) -> List[str]:
    """Expands a chapter name to all possible strings stored in questions.chapter."""
    candidates = set()
    if not ch:
        return []
    clean = ch.strip()
    candidates.add(clean)
    norm = normalize_chapter_name(clean)
    if norm:
        candidates.add(norm)
    clean_lower = clean.lower()
    norm_lower = norm.lower() if norm else clean_lower
    for k, synonyms in CHAPTER_DB_SYNONYMS.items():
        if k == clean_lower or k == norm_lower or k in clean_lower or clean_lower in k:
            candidates.update(synonyms)
    return list(candidates)


def _get_user_learnt_chapters(
    conn: sqlite3.Connection,
    user_id: str,
    override_list: Optional[List[str]] = None
) -> List[str]:
    """Retrieves and normalizes the user's active learnt chapters from override or users table."""
    raw_list = override_list
    if not raw_list:
        c = conn.cursor()
        c.execute("SELECT learnt_chapters FROM users WHERE id = ?", (user_id,))
        row = c.fetchone()
        if row and row[0]:
            try:
                raw_list = json.loads(row[0]) if isinstance(row[0], str) else row[0]
            except Exception:
                raw_list = []

    # If client passed an override list, update users table as well to keep in sync
    if override_list and len(override_list) > 0:
        try:
            c = conn.cursor()
            c.execute("UPDATE users SET learnt_chapters = ? WHERE id = ?", (json.dumps(override_list), user_id))
            conn.commit()
        except Exception:
            pass

    if not raw_list or not isinstance(raw_list, list):
        return []

    norm = []
    for ch in raw_list:
        if ch and str(ch).strip():
            nc = normalize_chapter_name(str(ch).strip())
            if nc and nc not in norm:
                norm.append(nc)
            elif str(ch).strip() not in norm:
                norm.append(str(ch).strip())
    return norm


def _row_to_dict(row: Any, col_names: List[str]) -> dict:
    """Robust conversion of a DB row (TursoRow, sqlite3.Row, or tuple) into a column-name dict."""
    if hasattr(row, "_map") and isinstance(row._map, dict):
        return dict(row._map)
    if hasattr(row, "keys") and callable(row.keys):
        return {k: row[k] for k in row.keys()}
    if hasattr(row, "_vals"):
        return dict(zip(col_names, row._vals))
    return dict(zip(col_names, row))


def _mask_question_for_session(q: dict, reflection: Optional[dict] = None) -> dict:
    """
    Returns a client-safe projection of a question for active solving.
    Subjective questions never expose answers.
    Objective questions reveal official key/solution only after reflection is logged.
    """
    q_type = str(q.get("question_type") or "SINGLE_CHOICE").upper()
    is_subjective = q_type == "SUBJECTIVE"
    has_reflected = reflection is not None and bool(reflection.get("reflection_tag") or reflection.get("self_rating"))

    safe_q = {
        "id": q.get("id"),
        "subject": q.get("subject"),
        "unit": q.get("unit"),
        "chapter": q.get("chapter"),
        "question_type": q_type,
        "text": q.get("text"),
        "options": q.get("options"),
        "has_diagram": q.get("has_diagram", 0),
        "diagram_urls": q.get("diagram_urls"),
        "difficulty_tier": q.get("difficulty_tier", "HARD"),
        "elo_rating": q.get("elo_rating", 1600),
        "source_book": q.get("source_book"),
        "source_page": q.get("source_page"),
        "source_qnum": q.get("source_qnum"),
        "source_section": q.get("source_section"),
        "is_subjective": is_subjective,
    }

    # Answer and solution masking
    if is_subjective:
        safe_q["correct_answer"] = None
        # Only expose solution text if user has reflected and solution exists
        safe_q["solution_text"] = q.get("solution_text") if has_reflected else None
    else:
        # Objective question: reveal official answer and solution if reflected
        safe_q["correct_answer"] = q.get("correct_answer") if has_reflected else None
        safe_q["solution_text"] = q.get("solution_text") if has_reflected else None

    # Attach any existing reflection
    safe_q["reflection"] = reflection
    return safe_q


def generate_daily_assignment(
    conn: sqlite3.Connection,
    user: dict,
    batch_type: str = "DAILY",
    force_new: bool = False,
    learnt_chapters_override: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    Generates a new Daily Elite Capsule or Weekend Titan Sheet,
    sampling strictly from the user's active learnt chapters.
    """
    user_id = user["id"]
    batch_type = batch_type.upper().strip()
    if batch_type not in ("DAILY", "WEEKEND"):
        batch_type = "DAILY"

    today_str = datetime.date.today().isoformat()
    c = conn.cursor()

    # 1. Check for existing active assignment today unless force_new is requested
    if not force_new:
        c.execute("""
            SELECT id, user_id, assignment_date, batch_type, title, status,
                   total_questions, completed_questions, questions_data, created_at, completed_at
            FROM daily_assignments
            WHERE user_id = ? AND assignment_date = ? AND batch_type = ? AND status = 'IN_PROGRESS'
            ORDER BY created_at DESC LIMIT 1
        """, (user_id, today_str, batch_type))
        existing_row = c.fetchone()
        if existing_row:
            active_data = get_assignment_by_id(conn, user_id, existing_row[0])
            qs = active_data.get("assignment", {}).get("questions", []) if active_data else []
            is_valid = bool(active_data and active_data.get("assignment") and len(qs) > 0 and not any(q.get("text") == "text" or q.get("chapter") == "chapter" for q in qs))
            if is_valid:
                return active_data
            else:
                c.execute("DELETE FROM daily_assignments WHERE id = ?", (existing_row[0],))
                conn.commit()

    # 2. Retrieve user's learnt chapters
    learnt_chapters = _get_user_learnt_chapters(conn, user_id, override_list=learnt_chapters_override)
    if not learnt_chapters:
        return {
            "success": False,
            "code": "NO_LEARNT_CHAPTERS",
            "message": "No chapters marked as learnt yet. Mark completed chapters in the Skill Tree to unlock Daily Assignments.",
            "assignment": None
        }

    # Group learnt chapters by canonical subject
    subj_chapters: Dict[str, List[str]] = {s: [] for s in CANONICAL_SUBJECTS}
    for ch in learnt_chapters:
        subj = get_chapter_subject(ch)
        if subj in subj_chapters:
            subj_chapters[subj].append(ch)

    active_subjects = [s for s in CANONICAL_SUBJECTS if len(subj_chapters[s]) > 0]
    if not active_subjects:
        active_subjects = list(CANONICAL_SUBJECTS)

    # 3. Determine target counts
    # Daily Capsule: 3 to 5 questions (default 4)
    # Weekend Titan: 10 to 12 questions (default 10)
    if batch_type == "DAILY":
        target_count = 4
    else:
        target_count = 10

    # Distribute quotas across subjects evenly
    quotas: Dict[str, int] = {}
    base = target_count // len(active_subjects)
    rem = target_count % len(active_subjects)
    for i, s in enumerate(active_subjects):
        quotas[s] = base + (1 if i < rem else 0)

    # 4. Fetch questions previously assigned in the last 7 days to maximize variety
    seven_days_ago = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()
    c.execute("""
        SELECT question_id FROM assignment_reflections
        WHERE user_id = ? AND created_at >= ?
    """, (user_id, seven_days_ago))
    recent_assigned_ids = {row[0] for row in c.fetchall()}

    selected_questions: List[dict] = []
    selected_ids = set()
    col_names = [
        "id", "subject", "unit", "chapter", "question_type", "text", "options",
        "has_diagram", "diagram_urls", "correct_answer", "solution_text",
        "difficulty_tier", "elo_rating", "source_book", "source_page",
        "source_qnum", "source_section"
    ]

    for subj in active_subjects:
        ch_list = subj_chapters.get(subj, [])
        if not ch_list:
            continue
        subj_quota = quotas.get(subj, 0)
        if subj_quota <= 0:
            continue

        # Expand chapter aliases to cover all DB variants (e.g. Kinematics -> Kinematics 1D & 2D)
        expanded_candidates = set()
        for ch in ch_list:
            expanded_candidates.update(expand_chapter_candidates(ch))
        cand_list = list(expanded_candidates)
        if not cand_list:
            cand_list = ch_list

        placeholders = ",".join("?" for _ in cand_list)

        # A. Fetch candidate Subjective questions for this subject & learnt chapters
        c.execute(f"""
            SELECT id, subject, unit, chapter, question_type, text, options,
                   has_diagram, diagram_urls, correct_answer, solution_text,
                   difficulty_tier, elo_rating, source_book, source_page,
                   source_qnum, source_section
            FROM questions
            WHERE subject = ? AND chapter IN ({placeholders}) AND question_type = 'SUBJECTIVE'
        """, [subj] + cand_list)
        subjective_rows = c.fetchall()
        subj_candidates = [_row_to_dict(row, col_names) for row in subjective_rows]

        # Prioritize unassigned subjective questions
        unseen_subj = [q for q in subj_candidates if q["id"] not in recent_assigned_ids and q["id"] not in selected_ids]
        if not unseen_subj and subj_candidates:
            unseen_subj = [q for q in subj_candidates if q["id"] not in selected_ids]

        # Pick at least 1 subjective problem if available (or up to 2 for weekend)
        max_subj_to_pick = 2 if batch_type == "WEEKEND" else 1
        picked_subj_count = 0
        if unseen_subj:
            random.shuffle(unseen_subj)
            for q in unseen_subj[:max_subj_to_pick]:
                selected_questions.append(q)
                selected_ids.add(q["id"])
                picked_subj_count += 1

        # B. Fill remaining quota with high-caliber Objective questions (Numerical, Multi-Choice, Single-Choice)
        needed_obj = subj_quota - picked_subj_count
        if needed_obj > 0:
            c.execute(f"""
                SELECT id, subject, unit, chapter, question_type, text, options,
                       has_diagram, diagram_urls, correct_answer, solution_text,
                       difficulty_tier, elo_rating, source_book, source_page,
                       source_qnum, source_section
                FROM questions
                WHERE subject = ? AND chapter IN ({placeholders}) AND question_type != 'SUBJECTIVE'
                  AND validation_status = 'VALIDATED'
                ORDER BY elo_rating DESC
                LIMIT 150
            """, [subj] + cand_list)
            obj_rows = c.fetchall()
            obj_candidates = [_row_to_dict(row, col_names) for row in obj_rows]

            unseen_obj = [q for q in obj_candidates if q["id"] not in recent_assigned_ids and q["id"] not in selected_ids]
            if len(unseen_obj) < needed_obj:
                unseen_obj = [q for q in obj_candidates if q["id"] not in selected_ids]

            random.shuffle(unseen_obj)
            for q in unseen_obj[:needed_obj]:
                selected_questions.append(q)
                selected_ids.add(q["id"])

    # Fallback fill: if total questions picked is less than target_count,
    # sample remaining from ANY expanded learnt chapter across subjects
    if len(selected_questions) < target_count:
        all_expanded = set()
        for ch in learnt_chapters:
            all_expanded.update(expand_chapter_candidates(ch))
        all_cand = list(all_expanded)
        if all_cand:
            needed_more = target_count - len(selected_questions)
            all_placeholders = ",".join("?" for _ in all_cand)
            c.execute(f"""
                SELECT id, subject, unit, chapter, question_type, text, options,
                       has_diagram, diagram_urls, correct_answer, solution_text,
                       difficulty_tier, elo_rating, source_book, source_page,
                       source_qnum, source_section
                FROM questions
                WHERE chapter IN ({all_placeholders})
                  AND validation_status = 'VALIDATED'
                ORDER BY elo_rating DESC
                LIMIT 200
            """, all_cand)
            fill_rows = c.fetchall()
            fill_candidates = [_row_to_dict(row, col_names) for row in fill_rows]
            unseen_fill = [q for q in fill_candidates if q["id"] not in recent_assigned_ids and q["id"] not in selected_ids]
            if len(unseen_fill) < needed_more:
                unseen_fill = [q for q in fill_candidates if q["id"] not in selected_ids]
            random.shuffle(unseen_fill)
            for q in unseen_fill[:needed_more]:
                selected_questions.append(q)
                selected_ids.add(q["id"])

    # Hard safeguard: NEVER insert a 0-question assignment
    if not selected_questions:
        return {
            "success": False,
            "code": "NO_QUESTIONS_FOUND",
            "message": f"Could not find practice questions for your current learnt chapters ({', '.join(learnt_chapters[:3])}). Please mark additional chapters in the Skill Tree.",
            "assignment": None
        }

    # Shuffle the sheet slightly so questions are interleaved across subjects
    random.shuffle(selected_questions)

    # 5. Insert new assignment record
    assignment_id = f"asgn_{uuid.uuid4().hex[:12]}"
    formatted_date = datetime.date.today().strftime("%b %d, %Y")
    title = f"Daily Elite Capsule - {formatted_date}" if batch_type == "DAILY" else f"Weekend Titan Sheet - {formatted_date}"
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()

    c.execute("""
        INSERT INTO daily_assignments (
            id, user_id, assignment_date, batch_type, title, status,
            total_questions, completed_questions, questions_data, created_at
        ) VALUES (?, ?, ?, ?, ?, 'IN_PROGRESS', ?, 0, ?, ?)
    """, (
        assignment_id,
        user_id,
        today_str,
        batch_type,
        title,
        len(selected_questions),
        json.dumps(selected_questions),
        now_iso
    ))
    conn.commit()

    return get_assignment_by_id(conn, user_id, assignment_id)


def get_assignment_by_id(conn: sqlite3.Connection, user_id: str, assignment_id: str) -> Optional[Dict[str, Any]]:
    """Fetches an assignment by ID, validates ownership, and attaches user reflections."""
    c = conn.cursor()
    c.execute("""
        SELECT id, user_id, assignment_date, batch_type, title, status,
               total_questions, completed_questions, questions_data, created_at, completed_at
        FROM daily_assignments
        WHERE id = ? AND user_id = ?
    """, (assignment_id, user_id))
    row = c.fetchone()
    if not row:
        return None

    raw_qs = []
    if row[8]:
        try:
            raw_qs = json.loads(row[8]) if isinstance(row[8], str) else row[8]
        except Exception:
            raw_qs = []

    # Fetch reflections for this assignment
    c.execute("""
        SELECT question_id, reflection_tag, self_rating, user_answer,
               scratchpad_notes, time_spent_seconds, is_correct, created_at, updated_at
        FROM assignment_reflections
        WHERE assignment_id = ? AND user_id = ?
    """, (assignment_id, user_id))
    reflections_map = {}
    for r in c.fetchall():
        reflections_map[r[0]] = {
            "question_id": r[0],
            "reflection_tag": r[1],
            "self_rating": r[2],
            "user_answer": r[3],
            "scratchpad_notes": r[4] or "",
            "time_spent_seconds": r[5] or 0,
            "is_correct": r[6],
            "created_at": r[7],
            "updated_at": r[8],
        }

    # Project masked questions for client
    projected_qs = []
    for q in raw_qs:
        ref = reflections_map.get(q.get("id"))
        projected_qs.append(_mask_question_for_session(q, ref))

    completed_count = len(reflections_map)

    return {
        "success": True,
        "assignment": {
            "id": row[0],
            "user_id": row[1],
            "assignment_date": row[2],
            "batch_type": row[3],
            "title": row[4],
            "status": row[5],
            "total_questions": row[6],
            "completed_questions": completed_count,
            "questions": projected_qs,
            "created_at": row[9],
            "completed_at": row[10],
            "is_all_reflected": completed_count >= len(projected_qs) and len(projected_qs) > 0,
        }
    }


def get_active_or_latest_assignment(conn: sqlite3.Connection, user_id: str) -> Optional[Dict[str, Any]]:
    """Returns today's active in-progress assignment or the most recent one for user."""
    c = conn.cursor()

    # Self-heal: purge any corrupted assignments (0 questions or dummy 'text' text from TursoRow bug)
    try:
        c.execute("""
            DELETE FROM daily_assignments
            WHERE user_id = ? AND (
                total_questions <= 0
                OR questions_data IS NULL
                OR questions_data = '[]'
                OR questions_data LIKE '%"text": "text"%'
                OR questions_data LIKE '%"chapter": "chapter"%'
                OR questions_data LIKE '%"question_type": "question_type"%'
            )
        """, (user_id,))
        conn.commit()
    except Exception:
        pass

    today_str = datetime.date.today().isoformat()

    # Look for active assignment today
    c.execute("""
        SELECT id FROM daily_assignments
        WHERE user_id = ? AND assignment_date = ? AND status = 'IN_PROGRESS'
        ORDER BY created_at DESC LIMIT 1
    """, (user_id, today_str))
    row = c.fetchone()
    if row:
        data = get_assignment_by_id(conn, user_id, row[0])
        qs = data.get("assignment", {}).get("questions", []) if data else []
        is_valid = bool(data and data.get("assignment") and len(qs) > 0 and not any(q.get("text") == "text" or q.get("chapter") == "chapter" for q in qs))
        if is_valid:
            return data
        else:
            # Corrupted, delete it
            c.execute("DELETE FROM daily_assignments WHERE id = ?", (row[0],))
            conn.commit()

    # Fallback to latest assignment ever
    c.execute("""
        SELECT id FROM daily_assignments
        WHERE user_id = ?
        ORDER BY created_at DESC LIMIT 1
    """, (user_id,))
    row = c.fetchone()
    if row:
        data = get_assignment_by_id(conn, user_id, row[0])
        qs = data.get("assignment", {}).get("questions", []) if data else []
        is_valid = bool(data and data.get("assignment") and len(qs) > 0 and not any(q.get("text") == "text" or q.get("chapter") == "chapter" for q in qs))
        if is_valid:
            return data
        else:
            c.execute("DELETE FROM daily_assignments WHERE id = ?", (row[0],))
            conn.commit()

    return None


def submit_question_reflection(
    conn: sqlite3.Connection,
    user_id: str,
    assignment_id: str,
    question_id: str,
    payload: dict
) -> Dict[str, Any]:
    """
    Submits or updates a question's struggle reflection, self-evaluation, and scratchpad notes.
    """
    c = conn.cursor()

    # 1. Verify assignment belongs to user
    c.execute("SELECT status, questions_data FROM daily_assignments WHERE id = ? AND user_id = ?", (assignment_id, user_id))
    asgn_row = c.fetchone()
    if not asgn_row:
        return {"success": False, "error": "Assignment not found or unauthorized"}

    asgn_status = asgn_row[0]
    questions_data = json.loads(asgn_row[1]) if asgn_row[1] else []
    target_q = next((q for q in questions_data if q.get("id") == question_id), None)
    if not target_q:
        return {"success": False, "error": "Question not found in assignment"}

    # Extract reflection fields
    reflection_tag = payload.get("reflection_tag")
    if reflection_tag and reflection_tag not in VALID_REFLECTION_TAGS:
        reflection_tag = None

    self_rating = payload.get("self_rating")
    if self_rating and self_rating not in VALID_SELF_RATINGS:
        self_rating = None

    user_answer = payload.get("user_answer")
    scratchpad_notes = payload.get("scratchpad_notes", "")
    time_spent_seconds = max(0, int(payload.get("time_spent_seconds", 0)))

    # Determine correctness
    q_type = str(target_q.get("question_type") or "SINGLE_CHOICE").upper()
    is_correct = None
    if q_type == "SUBJECTIVE":
        if self_rating == "CLEAN":
            is_correct = 1
        elif self_rating == "SOLUTION_NEEDED":
            is_correct = 0
    else:
        # Objective check (Single Choice, Multi Choice, Numerical)
        corr = str(target_q.get("correct_answer") or "").strip().upper()
        if user_answer and corr:
            u_clean = str(user_answer).strip().upper()
            if u_clean == corr:
                is_correct = 1
            else:
                # Check multi-choice set equivalence e.g. "A, B" vs "B, A"
                u_set = {x.strip() for x in u_clean.replace(";", ",").split(",") if x.strip()}
                c_set = {x.strip() for x in corr.replace(";", ",").split(",") if x.strip()}
                if len(u_set) > 0 and u_set == c_set:
                    is_correct = 1
                else:
                    # Check numerical float tolerance
                    try:
                        u_val = float(u_clean)
                        c_val = float(corr)
                        tol = float(target_q.get("numerical_tolerance") or 0.05)
                        is_correct = 1 if abs(u_val - c_val) <= max(tol, 0.05) else 0
                    except (ValueError, TypeError):
                        is_correct = 0

    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    reflection_id = f"refl_{uuid.uuid4().hex[:12]}"

    # Upsert reflection
    c.execute("""
        INSERT INTO assignment_reflections (
            id, assignment_id, user_id, question_id, subject, chapter,
            question_type, reflection_tag, self_rating, user_answer,
            scratchpad_notes, time_spent_seconds, is_correct, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(assignment_id, question_id) DO UPDATE SET
            reflection_tag = excluded.reflection_tag,
            self_rating = excluded.self_rating,
            user_answer = excluded.user_answer,
            scratchpad_notes = excluded.scratchpad_notes,
            time_spent_seconds = excluded.time_spent_seconds,
            is_correct = excluded.is_correct,
            updated_at = excluded.updated_at
    """, (
        reflection_id,
        assignment_id,
        user_id,
        question_id,
        target_q.get("subject", "Physics"),
        target_q.get("chapter", "General"),
        q_type,
        reflection_tag,
        self_rating,
        user_answer,
        scratchpad_notes,
        time_spent_seconds,
        is_correct,
        now_iso,
        now_iso
    ))

    # Update completed_questions count
    c.execute("SELECT COUNT(*) FROM assignment_reflections WHERE assignment_id = ?", (assignment_id,))
    total_reflected = c.fetchone()[0]

    c.execute("""
        UPDATE daily_assignments
        SET completed_questions = ?
        WHERE id = ?
    """, (total_reflected, assignment_id))
    conn.commit()

    return {
        "success": True,
        "reflection": {
            "assignment_id": assignment_id,
            "question_id": question_id,
            "reflection_tag": reflection_tag,
            "self_rating": self_rating,
            "user_answer": user_answer,
            "scratchpad_notes": scratchpad_notes,
            "time_spent_seconds": time_spent_seconds,
            "is_correct": is_correct,
            "updated_at": now_iso
        },
        "solution_text": target_q.get("solution_text"),
        "correct_answer": target_q.get("correct_answer") if q_type != "SUBJECTIVE" else None,
        "completed_questions": total_reflected,
        "total_questions": len(questions_data)
    }


def complete_assignment(conn: sqlite3.Connection, user_id: str, assignment_id: str) -> Dict[str, Any]:
    """Marks assignment as completed and returns summary struggle statistics."""
    c = conn.cursor()
    c.execute("SELECT id, status, total_questions FROM daily_assignments WHERE id = ? AND user_id = ?", (assignment_id, user_id))
    row = c.fetchone()
    if not row:
        return {"success": False, "error": "Assignment not found"}

    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    c.execute("""
        UPDATE daily_assignments
        SET status = 'COMPLETED', completed_at = ?
        WHERE id = ?
    """, (now_iso, assignment_id))
    conn.commit()

    # Calculate summary reflections
    c.execute("""
        SELECT reflection_tag, time_spent_seconds, is_correct
        FROM assignment_reflections
        WHERE assignment_id = ?
    """, (assignment_id,))
    rows = c.fetchall()

    tag_counts = {"BREAKTHROUGH": 0, "DEEP_DERIVATION": 0, "HINT_CONSULTED": 0, "CONCEPT_TRAP": 0}
    total_time = 0
    correct_count = 0
    for r in rows:
        tag = r[0]
        if tag in tag_counts:
            tag_counts[tag] += 1
        total_time += (r[1] or 0)
        if r[2] == 1:
            correct_count += 1

    total_reflected = len(rows)
    breakthrough_rate = round((tag_counts["BREAKTHROUGH"] / total_reflected * 100), 1) if total_reflected > 0 else 0.0

    return {
        "success": True,
        "assignment_id": assignment_id,
        "status": "COMPLETED",
        "completed_at": now_iso,
        "stats": {
            "total_questions": row[2],
            "reflected_questions": total_reflected,
            "correct_count": correct_count,
            "total_time_seconds": total_time,
            "breakthrough_rate": breakthrough_rate,
            "tag_counts": tag_counts
        }
    }


def get_assignment_history(conn: sqlite3.Connection, user_id: str, limit: int = 50) -> Dict[str, Any]:
    """Returns past assignments with struggle breakdown and global statistics."""
    c = conn.cursor()
    c.execute("""
        SELECT id, assignment_date, batch_type, title, status,
               total_questions, completed_questions, created_at, completed_at
        FROM daily_assignments
        WHERE user_id = ?
        ORDER BY created_at DESC
        LIMIT ?
    """, (user_id, limit))
    rows = c.fetchall()

    # Query aggregate reflection metrics per assignment
    c.execute("""
        SELECT assignment_id,
               COUNT(*) as total_refl,
               SUM(CASE WHEN reflection_tag = 'BREAKTHROUGH' THEN 1 ELSE 0 END) as breakthroughs,
               SUM(CASE WHEN reflection_tag = 'DEEP_DERIVATION' THEN 1 ELSE 0 END) as derivations,
               SUM(CASE WHEN reflection_tag = 'HINT_CONSULTED' THEN 1 ELSE 0 END) as hints,
               SUM(CASE WHEN reflection_tag = 'CONCEPT_TRAP' THEN 1 ELSE 0 END) as traps,
               SUM(CASE WHEN is_correct = 1 THEN 1 ELSE 0 END) as correct_count,
               SUM(COALESCE(time_spent_seconds, 0)) as total_time
        FROM assignment_reflections
        WHERE user_id = ?
        GROUP BY assignment_id
    """, (user_id,))
    refl_rows = c.fetchall()
    refl_map = {}
    for r in refl_rows:
        refl_map[r[0]] = {
            "total_reflections": r[1] or 0,
            "breakthroughs": r[2] or 0,
            "derivations": r[3] or 0,
            "hints": r[4] or 0,
            "traps": r[5] or 0,
            "correct_count": r[6] or 0,
            "total_time_seconds": r[7] or 0,
        }

    history = []
    total_time_all = 0
    total_breakthroughs_all = 0
    total_reflections_all = 0
    completed_assignments_count = 0

    for r in rows:
        asgn_id = r[0]
        st = r[4]
        if st == "COMPLETED":
            completed_assignments_count += 1

        asgn_metrics = refl_map.get(asgn_id, {
            "total_reflections": 0,
            "breakthroughs": 0,
            "derivations": 0,
            "hints": 0,
            "traps": 0,
            "correct_count": 0,
            "total_time_seconds": 0
        })

        total_time_all += asgn_metrics["total_time_seconds"]
        total_breakthroughs_all += asgn_metrics["breakthroughs"]
        total_reflections_all += asgn_metrics["total_reflections"]

        history.append({
            "id": asgn_id,
            "assignment_date": r[1],
            "batch_type": r[2],
            "title": r[3],
            "status": st,
            "total_questions": r[5],
            "completed_questions": r[6],
            "created_at": r[7],
            "completed_at": r[8],
            "metrics": asgn_metrics
        })

    overall_breakthrough_rate = round((total_breakthroughs_all / total_reflections_all * 100), 1) if total_reflections_all > 0 else 0.0

    global_stats = {
        "total_assignments": len(rows),
        "completed_assignments": completed_assignments_count,
        "total_problems_reflected": total_reflections_all,
        "overall_breakthrough_rate": overall_breakthrough_rate,
        "total_time_seconds": total_time_all
    }

    return {
        "history": history,
        "stats": global_stats
    }


def delete_assignment(conn: sqlite3.Connection, user_id: str, assignment_id: str) -> Dict[str, Any]:
    """Permanently deletes an assignment and its associated reflections."""
    c = conn.cursor()
    c.execute("SELECT id FROM daily_assignments WHERE id = ? AND user_id = ?", (assignment_id, user_id))
    if not c.fetchone():
        return {"success": False, "error": "Assignment not found"}

    c.execute("DELETE FROM assignment_reflections WHERE assignment_id = ? AND user_id = ?", (assignment_id, user_id))
    c.execute("DELETE FROM daily_assignments WHERE id = ? AND user_id = ?", (assignment_id, user_id))
    conn.commit()
    return {"success": True, "message": "Assignment deleted successfully"}


def archive_or_leave_assignment(conn: sqlite3.Connection, user_id: str, assignment_id: str) -> Dict[str, Any]:
    """Archives or leaves an active assignment so it no longer locks the active solving session."""
    c = conn.cursor()
    c.execute("SELECT id, status FROM daily_assignments WHERE id = ? AND user_id = ?", (assignment_id, user_id))
    row = c.fetchone()
    if not row:
        return {"success": False, "error": "Assignment not found"}

    new_status = "ARCHIVED" if row[1] != "COMPLETED" else "COMPLETED"
    c.execute("UPDATE daily_assignments SET status = ? WHERE id = ? AND user_id = ?", (new_status, assignment_id, user_id))
    conn.commit()
    return {"success": True, "status": new_status, "message": "Batch archived successfully"}


def reset_assignment(conn: sqlite3.Connection, user_id: str, assignment_id: str) -> Dict[str, Any]:
    """Resets reflections for an assignment so it can be re-attempted from scratch."""
    c = conn.cursor()
    c.execute("SELECT id FROM daily_assignments WHERE id = ? AND user_id = ?", (assignment_id, user_id))
    if not c.fetchone():
        return {"success": False, "error": "Assignment not found"}

    c.execute("DELETE FROM assignment_reflections WHERE assignment_id = ? AND user_id = ?", (assignment_id, user_id))
    c.execute("""
        UPDATE daily_assignments
        SET status = 'IN_PROGRESS', completed_questions = 0, completed_at = NULL
        WHERE id = ? AND user_id = ?
    """, (assignment_id, user_id))
    conn.commit()
    return {"success": True, "message": "Assignment reset successfully"}


def get_assignment_insights(conn: sqlite3.Connection, user_id: str) -> Dict[str, Any]:
    """
    Computes struggle analytics:
    - Breakthrough rate
    - Average deep derivation time
    - Vulnerability Radar (chapters where hints/traps occurred most)
    - Self-eval distribution for subjective problems
    """
    c = conn.cursor()
    c.execute("""
        SELECT reflection_tag, self_rating, time_spent_seconds, subject, chapter, question_type
        FROM assignment_reflections
        WHERE user_id = ?
    """, (user_id,))
    rows = c.fetchall()

    if not rows:
        return {
            "total_reflected": 0,
            "breakthrough_rate": 0.0,
            "average_derivation_seconds": 0,
            "tag_counts": {"BREAKTHROUGH": 0, "DEEP_DERIVATION": 0, "HINT_CONSULTED": 0, "CONCEPT_TRAP": 0},
            "self_rating_counts": {"CLEAN": 0, "PARTIAL": 0, "SOLUTION_NEEDED": 0},
            "vulnerable_chapters": [],
        }

    tag_counts = {"BREAKTHROUGH": 0, "DEEP_DERIVATION": 0, "HINT_CONSULTED": 0, "CONCEPT_TRAP": 0}
    self_rating_counts = {"CLEAN": 0, "PARTIAL": 0, "SOLUTION_NEEDED": 0}
    deep_derivation_times = []
    trap_chapters: Dict[str, Dict[str, Any]] = {}

    for r in rows:
        tag, rating, t_spent, subj, chap, q_type = r[0], r[1], r[2] or 0, r[3], r[4], r[5]
        if tag in tag_counts:
            tag_counts[tag] += 1
        if rating in self_rating_counts:
            self_rating_counts[rating] += 1

        if tag == "DEEP_DERIVATION" and t_spent > 0:
            deep_derivation_times.append(t_spent)

        # Flag chapters where student needed a hint or got trapped
        if tag in ("HINT_CONSULTED", "CONCEPT_TRAP") or rating == "SOLUTION_NEEDED":
            if chap not in trap_chapters:
                trap_chapters[chap] = {"chapter": chap, "subject": subj, "friction_count": 0, "traps": 0, "hints": 0}
            trap_chapters[chap]["friction_count"] += 1
            if tag == "CONCEPT_TRAP":
                trap_chapters[chap]["traps"] += 1
            elif tag == "HINT_CONSULTED":
                trap_chapters[chap]["hints"] += 1

    total_reflected = len(rows)
    breakthrough_rate = round((tag_counts["BREAKTHROUGH"] / total_reflected * 100), 1) if total_reflected > 0 else 0.0
    avg_derivation_sec = int(sum(deep_derivation_times) / len(deep_derivation_times)) if deep_derivation_times else 0

    sorted_traps = sorted(trap_chapters.values(), key=lambda x: x["friction_count"], reverse=True)

    return {
        "total_reflected": total_reflected,
        "breakthrough_rate": breakthrough_rate,
        "average_derivation_seconds": avg_derivation_sec,
        "tag_counts": tag_counts,
        "self_rating_counts": self_rating_counts,
        "vulnerable_chapters": sorted_traps[:6],
    }


# ==============================================================================
# INTELLIGENT ASPIRANT ANALYZER, LECTURE TRACKER & DPP COMPOSER
# ==============================================================================

VALID_LECTURE_STATUSES = {"NOT_STARTED", "ONGOING", "FINISHED"}


def _ensure_lecture_status_column(conn: sqlite3.Connection):
    """Self-heals users.chapter_lecture_status column if missing."""
    try:
        c = conn.cursor()
        c.execute("PRAGMA table_info(users)")
        cols = {r[1] if isinstance(r, (list, tuple)) else r["name"] for r in c.fetchall()}
        if "chapter_lecture_status" not in cols:
            c.execute("ALTER TABLE users ADD COLUMN chapter_lecture_status TEXT DEFAULT '{}'")
            conn.commit()
    except Exception:
        pass


def get_chapter_lecture_status(conn: sqlite3.Connection, user_id: str) -> Dict[str, str]:
    """
    Returns {canonical_chapter: 'NOT_STARTED' | 'ONGOING' | 'FINISHED'}.
    Auto-seeds any chapter in users.learnt_chapters as 'FINISHED' if not explicitly set.
    """
    _ensure_lecture_status_column(conn)
    c = conn.cursor()
    c.execute("SELECT learnt_chapters, chapter_lecture_status FROM users WHERE id = ?", (user_id,))
    row = c.fetchone()
    if not row:
        return {}

    raw_learnt = row[0] if isinstance(row, (list, tuple)) else row["learnt_chapters"]
    raw_status = row[1] if isinstance(row, (list, tuple)) else row["chapter_lecture_status"]

    try:
        learnt_list = json.loads(raw_learnt) if isinstance(raw_learnt, str) and raw_learnt.strip() else (raw_learnt or [])
    except Exception:
        learnt_list = []

    try:
        status_map = json.loads(raw_status) if isinstance(raw_status, str) and raw_status.strip() else (raw_status or {})
    except Exception:
        status_map = {}

    if not isinstance(status_map, dict):
        status_map = {}

    for ch in learnt_list:
        nc = normalize_chapter_name(str(ch))
        if nc and nc not in status_map:
            status_map[nc] = "FINISHED"

    return {k: v for k, v in status_map.items() if v in VALID_LECTURE_STATUSES}


def set_chapter_lecture_status(
    conn: sqlite3.Connection,
    user_id: str,
    chapter: str,
    status: str,
) -> Dict[str, str]:
    """Updates lecture status for a chapter and keeps learnt_chapters in sync."""
    norm_status = str(status or "").strip().upper()
    if norm_status not in VALID_LECTURE_STATUSES:
        raise ValueError(f"Invalid lecture status '{status}'. Must be one of {sorted(VALID_LECTURE_STATUSES)}.")

    _ensure_lecture_status_column(conn)
    nc = normalize_chapter_name(chapter) or chapter.strip()
    status_map = get_chapter_lecture_status(conn, user_id)

    if norm_status == "NOT_STARTED":
        status_map.pop(nc, None)
    else:
        status_map[nc] = norm_status

    c = conn.cursor()
    c.execute("SELECT learnt_chapters FROM users WHERE id = ?", (user_id,))
    row = c.fetchone()
    raw_learnt = (row[0] if isinstance(row, (list, tuple)) else row["learnt_chapters"]) if row else "[]"
    try:
        learnt_list = json.loads(raw_learnt) if isinstance(raw_learnt, str) and raw_learnt.strip() else (raw_learnt or [])
    except Exception:
        learnt_list = []

    learnt_set = {normalize_chapter_name(str(x)) for x in learnt_list if x}
    if norm_status == "FINISHED":
        learnt_set.add(nc)
    elif norm_status == "NOT_STARTED":
        learnt_set.discard(nc)

    c.execute(
        "UPDATE users SET chapter_lecture_status = ?, learnt_chapters = ? WHERE id = ?",
        (json.dumps(status_map), json.dumps(sorted(learnt_set)), user_id),
    )
    conn.commit()
    return status_map


def analyze_aspirant_profile(conn: sqlite3.Connection, user_id: str) -> Dict[str, Any]:
    """
    Fuses user_chapter_elo, activity_log, user_fsrs_states, assignment_reflections,
    and lecture status to identify strengths, weaknesses, rusty chapters, and top struggles.
    """
    c = conn.cursor()
    lecture_map = get_chapter_lecture_status(conn, user_id)

    # 1. Per-chapter Elo
    elo_map: Dict[str, float] = {}
    try:
        c.execute("SELECT chapter, elo_rating FROM user_chapter_elo WHERE user_id = ?", (user_id,))
        for r in c.fetchall():
            ch = normalize_chapter_name(str(r[0]))
            if ch:
                elo_map[ch] = float(r[1] or 1500.0)
    except Exception:
        pass

    # 2. Activity log (accuracy + time ratio + question_type)
    ch_agg: Dict[str, Dict[str, Any]] = {}
    qtype_agg: Dict[Tuple[str, str], Dict[str, Any]] = {}
    try:
        c.execute("""
            SELECT a.is_correct, a.time_spent_seconds,
                   COALESCE(q.chapter, a.chapter) AS chap,
                   COALESCE(q.subject, a.subject) AS subj,
                   COALESCE(q.question_type, 'SINGLE_CHOICE') AS qtype,
                   COALESCE(q.estimated_time_seconds, 120) AS est_sec
            FROM activity_log a
            LEFT JOIN questions q ON a.question_id = q.id
            WHERE a.user_id = ?
              AND COALESCE(a.mode, '') NOT IN ('REPORT_DISMISSED_REVERSION')
        """, (user_id,))
        for r in c.fetchall():
            is_corr = int(r[0] or 0)
            t_spent = float(r[1] or 0.0)
            chap = normalize_chapter_name(str(r[2] or "General"))
            subj = str(r[3] or get_chapter_subject(chap) or "Physics")
            qtype = str(r[4] or "SINGLE_CHOICE").upper()
            est = max(30.0, float(r[5] or 120.0))
            if not chap or chap == "General":
                continue

            d = ch_agg.setdefault(chap, {"chapter": chap, "subject": subj, "attempts": 0, "correct": 0, "time_ratios": []})
            d["attempts"] += 1
            d["correct"] += is_corr
            if t_spent > 0:
                d["time_ratios"].append(min(4.0, t_spent / est))

            qt_key = (chap, qtype)
            qd = qtype_agg.setdefault(qt_key, {"chapter": chap, "subject": subj, "question_type": qtype, "attempts": 0, "correct": 0, "slow_wrong": 0})
            qd["attempts"] += 1
            qd["correct"] += is_corr
            if not is_corr and t_spent > est * 1.5:
                qd["slow_wrong"] += 1
    except Exception:
        pass

    # 3. FSRS states (lapses / due)
    fsrs_map: Dict[str, Dict[str, Any]] = {}
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        c.execute("SELECT chapter, lapses, due_date, stability FROM user_fsrs_states WHERE user_id = ?", (user_id,))
        for r in c.fetchall():
            ch = normalize_chapter_name(str(r[0] or ""))
            if not ch:
                continue
            f = fsrs_map.setdefault(ch, {"lapses": 0, "due_count": 0})
            f["lapses"] += int(r[1] or 0)
            if r[2] and str(r[2]) <= now_iso:
                f["due_count"] += 1
    except Exception:
        pass

    # 4. Assignment reflections (traps / hints / solution_needed)
    trap_map: Dict[str, int] = {}
    try:
        c.execute("""
            SELECT chapter, reflection_tag, self_rating
            FROM assignment_reflections
            WHERE user_id = ?
        """, (user_id,))
        for r in c.fetchall():
            ch = normalize_chapter_name(str(r[0] or ""))
            if not ch:
                continue
            if r[1] in ("CONCEPT_TRAP", "HINT_CONSULTED") or r[2] == "SOLUTION_NEEDED":
                trap_map[ch] = trap_map.get(ch, 0) + 1
    except Exception:
        pass

    all_chapters = set(lecture_map.keys()) | set(elo_map.keys()) | set(ch_agg.keys())
    chapter_stats: List[Dict[str, Any]] = []
    for ch in sorted(all_chapters):
        agg = ch_agg.get(ch, {"attempts": 0, "correct": 0, "time_ratios": [], "subject": get_chapter_subject(ch) or "Physics"})
        attempts = agg["attempts"]
        acc = (agg["correct"] / attempts * 100.0) if attempts > 0 else 50.0
        avg_tr = (sum(agg["time_ratios"]) / len(agg["time_ratios"])) if agg["time_ratios"] else 1.0
        elo = elo_map.get(ch, 1500.0)
        lapses = fsrs_map.get(ch, {}).get("lapses", 0)
        due_cnt = fsrs_map.get(ch, {}).get("due_count", 0)
        traps = trap_map.get(ch, 0)
        lec_status = lecture_map.get(ch, "NOT_STARTED")

        # Composite Strength Score (0-100)
        elo_norm = max(0.0, min(100.0, (elo - 1100.0) / 8.0))
        time_penalty = max(0.0, (avg_tr - 1.2) * 12.0)
        trap_penalty = min(25.0, traps * 4.0 + lapses * 2.0)
        strength_score = round(max(0.0, min(100.0, 0.50 * elo_norm + 0.50 * acc - time_penalty - trap_penalty)), 1)

        if due_cnt > 0 and strength_score >= 60.0:
            bucket = "RUSTY"
        elif strength_score < 52.0 or (attempts >= 3 and acc < 50.0) or traps >= 3:
            bucket = "WEAK"
        elif strength_score >= 72.0 and attempts >= 3:
            bucket = "STRONG"
        else:
            bucket = "DEVELOPING"

        chapter_stats.append({
            "chapter": ch,
            "subject": agg.get("subject") or get_chapter_subject(ch) or "Physics",
            "lecture_status": lec_status,
            "elo": round(elo),
            "attempts": attempts,
            "accuracy": round(acc, 1),
            "avg_time_ratio": round(avg_tr, 2),
            "traps": traps,
            "lapses": lapses,
            "due_count": due_cnt,
            "strength_score": strength_score,
            "bucket": bucket,
        })

    # Top struggles (chapter + question_type bottlenecks)
    top_struggles: List[Dict[str, Any]] = []
    for (ch, qtype), qd in qtype_agg.items():
        if qd["attempts"] < 2:
            continue
        q_acc = qd["correct"] / qd["attempts"] * 100.0
        if q_acc < 60.0 or qd["slow_wrong"] > 0:
            severity = round((100.0 - q_acc) + qd["slow_wrong"] * 15.0 + trap_map.get(ch, 0) * 8.0, 1)
            top_struggles.append({
                "chapter": ch,
                "subject": qd["subject"],
                "question_type": qtype,
                "attempts": qd["attempts"],
                "accuracy": round(q_acc, 1),
                "slow_wrong": qd["slow_wrong"],
                "traps": trap_map.get(ch, 0),
                "severity": severity,
            })
    top_struggles.sort(key=lambda x: x["severity"], reverse=True)

    strengths = sorted([s for s in chapter_stats if s["bucket"] == "STRONG"], key=lambda x: x["strength_score"], reverse=True)
    weaknesses = sorted([s for s in chapter_stats if s["bucket"] == "WEAK"], key=lambda x: x["strength_score"])
    rusty = sorted([s for s in chapter_stats if s["bucket"] == "RUSTY"], key=lambda x: x["due_count"], reverse=True)
    ongoing = [s["chapter"] for s in chapter_stats if s["lecture_status"] == "ONGOING"]
    finished = [s["chapter"] for s in chapter_stats if s["lecture_status"] == "FINISHED"]

    return {
        "strengths": strengths,
        "weaknesses": weaknesses,
        "rusty": rusty,
        "ongoing_chapters": ongoing,
        "finished_chapters": finished,
        "top_struggles": top_struggles[:8],
        "chapter_stats": chapter_stats,
        "lecture_status_map": lecture_map,
    }


def generate_intelligent_dpp(
    conn: sqlite3.Connection,
    user_id: str,
    batch_type: str = "DAILY",
    force_new: bool = False,
    count: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Generates an intelligent, personalized DPP using:
      - 40% Weakness & Struggle Repair
      - 30% Ongoing Lecture Reinforcement (EASY/MEDIUM)
      - 20% Spaced Repetition (FINISHED / RUSTY chapters)
      - 10% Peak Stretch (HARD / SUBJECTIVE from STRONG chapters)
    """
    from backend.app.tools.mock_selector import _dedup_key

    b_type = str(batch_type or "DAILY").upper()
    if b_type not in ("DAILY", "WEEKEND_TITAN"):
        b_type = "DAILY"
    target_total = count if (count and 3 <= count <= 30) else (12 if b_type == "WEEKEND_TITAN" else 10)

    if not force_new:
        existing = get_active_or_latest_assignment(conn, user_id)
        if existing and existing.get("status") == "IN_PROGRESS" and existing.get("batch_type") == b_type:
            return {"success": True, "assignment": existing, "reused": True}

    profile = analyze_aspirant_profile(conn, user_id)
    eligible_chapters = list(dict.fromkeys(profile["ongoing_chapters"] + profile["finished_chapters"]))
    if not eligible_chapters:
        eligible_chapters = _get_user_learnt_chapters(conn, user_id)

    if not eligible_chapters:
        return {
            "success": False,
            "error": "No ongoing or finished chapters marked yet. Mark at least 1 chapter as Ongoing or Finished to generate a DPP."
        }

    c = conn.cursor()
    c.execute("SELECT DISTINCT question_id FROM activity_log WHERE user_id = ?", (user_id,))
    seen_ids = {str(r[0]) for r in c.fetchall() if r[0]}
    seen_keys: set = set()

    # Expand all eligible chapter names
    ch_candidates: Dict[str, List[str]] = {ch: expand_chapter_candidates(ch) for ch in eligible_chapters}
    all_ch_names = sorted({n for names in ch_candidates.values() for n in names})
    placeholders = ",".join("?" for _ in all_ch_names)

    c.execute(f"""
        SELECT id, subject, unit, chapter, question_type, text, options,
               has_diagram, diagram_urls, correct_answer, solution_text,
               key_formulas, common_pitfall, difficulty_tier, elo_rating,
               target_exam, source_book, source_page, source_qnum
        FROM questions
        WHERE chapter IN ({placeholders})
          AND (validation_status IS NULL OR validation_status NOT IN ('QUARANTINED', 'SUPERSEDED_BY_SUBQUESTIONS'))
          AND text IS NOT NULL AND text != ''
          AND id NOT LIKE 'q-cross-%'
          AND id NOT LIKE 'test-%'
    """, tuple(all_ch_names))

    col_names = [d[0] for d in c.description]
    pool_by_ch: Dict[str, List[dict]] = {ch: [] for ch in eligible_chapters}
    for row in c.fetchall():
        q = _row_to_dict(row, col_names)
        if q["id"] in seen_ids:
            continue
        if q.get("has_diagram") and (not q.get("diagram_urls") or q.get("diagram_urls") == "[]"):
            continue
        q_ch_norm = normalize_chapter_name(str(q.get("chapter") or ""))
        for ech in eligible_chapters:
            if q_ch_norm == ech or q.get("chapter") in ch_candidates[ech]:
                pool_by_ch[ech].append(q)
                break

    picked: List[dict] = []
    reasons_map: Dict[str, str] = {}

    def _pick_from(chapters_list: List[str], quota: int, label: str, allowed_tiers: Optional[set] = None, prefer_types: Optional[set] = None):
        if quota <= 0 or not chapters_list:
            return
        cands = []
        for ch in chapters_list:
            for q in pool_by_ch.get(ch, []):
                if q["id"] in seen_ids:
                    continue
                dt = str(q.get("difficulty_tier") or "MEDIUM").upper()
                if allowed_tiers and dt not in allowed_tiers:
                    continue
                cands.append((ch, q))
        random.shuffle(cands)
        if prefer_types:
            cands.sort(key=lambda item: 0 if str(item[1].get("question_type") or "").upper() in prefer_types else 1)

        added = 0
        for ch, q in cands:
            if added >= quota or len(picked) >= target_total:
                break
            dkey = _dedup_key(q)
            if dkey and dkey in seen_keys:
                continue
            seen_ids.add(q["id"])
            if dkey:
                seen_keys.add(dkey)
            picked.append(q)
            reasons_map[q["id"]] = f"{label}: {ch}"
            added += 1

    weak_chs = [w["chapter"] for w in profile["weaknesses"] if w["chapter"] in eligible_chapters]
    struggle_types = {s["question_type"] for s in profile["top_struggles"][:3]}
    ongoing_chs = profile["ongoing_chapters"]
    rusty_chs = [r["chapter"] for r in profile["rusty"] if r["chapter"] in profile["finished_chapters"]]
    if not rusty_chs:
        rusty_chs = profile["finished_chapters"]
    strong_chs = [s["chapter"] for s in profile["strengths"] if s["chapter"] in profile["finished_chapters"]] or profile["finished_chapters"]

    q_weak = max(1, round(target_total * 0.40))
    q_ongoing = max(1, round(target_total * 0.30)) if ongoing_chs else 0
    q_rusty = max(1, round(target_total * 0.20)) if rusty_chs else 0
    q_stretch = max(1, target_total - (q_weak + q_ongoing + q_rusty))

    _pick_from(weak_chs, q_weak, "Weakness Repair", prefer_types=struggle_types or None)
    _pick_from(ongoing_chs, q_ongoing, "Ongoing Lecture", allowed_tiers={"EASY", "MEDIUM"})
    _pick_from(rusty_chs, q_rusty, "Spaced Repetition")
    _pick_from(strong_chs, q_stretch, "Peak Stretch", allowed_tiers={"HARD"}, prefer_types={"SUBJECTIVE", "NUMERICAL", "MULTIPLE_CHOICE"})

    if len(picked) < target_total:
        _pick_from(eligible_chapters, target_total - len(picked), "Core Practice")

    if not picked:
        return {"success": False, "error": "No unseen verified questions available in your Ongoing/Finished chapters."}

    asgn_id = f"dpp_{uuid.uuid4().hex[:12]}"
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    today_ist = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")
    title = f"Intelligent DPP ({today_ist})" if b_type == "DAILY" else f"Weekend Titan DPP ({today_ist})"
    q_ids = [q["id"] for q in picked]

    c.execute("""
        INSERT INTO daily_assignments (
            id, user_id, assignment_date, batch_type, title,
            question_ids, total_questions, completed_questions, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'IN_PROGRESS', ?)
    """, (asgn_id, user_id, today_ist, b_type, title, json.dumps(q_ids), len(q_ids), now_iso))
    conn.commit()

    asgn = get_assignment_by_id(conn, user_id, asgn_id)
    if asgn and isinstance(asgn.get("questions"), list):
        for q_item in asgn["questions"]:
            q_item["selection_reason"] = reasons_map.get(q_item.get("id"), "Targeted Practice")
    return {"success": True, "assignment": asgn, "reused": False, "selection_reasons": reasons_map}
