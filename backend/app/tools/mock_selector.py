"""
Authentic JEE (Main & Advanced) Mock Test and Battle Room Question Selector.
Enforces:
  1. Equal number of questions across all included subjects (Physics, Chemistry, Mathematics).
  2. Chapter-level question allocation proportional to official JEE Chapter Weightage (DEFAULT_CHAPTER_WEIGHTAGE).
  3. Authentic JEE Main Paper Structure (Section A: 80% Single Choice MCQ + Section B: 20% Numerical Value).
  4. Authentic JEE Advanced Paper Structure (Section 1: Multi-Correct, Section 2: Numerical,
     Section 3: Comprehension Passages, Section 4: Matrix Match, with chapter-weighted Advanced backfill).
  5. 0ms In-Memory selection from hot question cache with real-time structural verification.
"""

import json
import logging
import math
import random
import statistics
import datetime
from typing import List, Dict, Optional, Set, Any, Tuple

logger = logging.getLogger("jee_rivals.mock_selector")

def _parse_iso_to_ts(val: Any) -> float:
    if not val:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    val_str = str(val).strip()
    try:
        dt = datetime.datetime.fromisoformat(val_str.replace("Z", "+00:00"))
        return dt.timestamp()
    except Exception:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(val_str, fmt).timestamp()
        except Exception:
            pass
    return 0.0

from backend.app.tools.jee_syllabus import (
    JEE_SYLLABUS,
    ALL_CANONICAL_CHAPTERS,
    normalize_chapter_name,
    get_chapter_weightage,
    get_chapter_subject,
    distribute_counts,
    distribute_weighted_counts,
    build_selected_chapters_set,
    question_matches_selected_chapters,
)
from backend.app.tools.question_cache import get_all_questions_cached
from backend.app.tools.question_verifier import audit_and_heal_question

CANONICAL_SUBJECTS = ["Physics", "Chemistry", "Mathematics"]


def _normalize_subject(subj: Optional[str]) -> Optional[str]:
    if not subj:
        return None
    s = subj.strip().lower()
    if "phys" in s or s == "p":
        return "Physics"
    if "chem" in s or s == "c":
        return "Chemistry"
    if "math" in s or s == "m":
        return "Mathematics"
    return None


def _normalize_qtype(qt: Optional[str]) -> str:
    qtu = (qt or "SINGLE_CHOICE").strip().upper()
    if qtu in ("MCQ", "SINGLE_CHOICE", "SCQ"):
        return "SINGLE_CHOICE"
    if qtu in ("NUMERICAL", "INTEGER", "NVQ"):
        return "NUMERICAL"
    if qtu in ("MULTIPLE_CHOICE", "MULTI_CORRECT", "MULTIPLE", "MCQ_MULTI"):
        return "MULTIPLE_CHOICE"
    if qtu in ("COMPREHENSION", "PARAGRAPH", "PASSAGE"):
        return "COMPREHENSION"
    if qtu in ("MATRIX_MATCH", "MATCHING", "MATRIX"):
        return "MATRIX_MATCH"
    if qtu == "SUBJECTIVE":
        return "SUBJECTIVE"
    return qtu


def is_exam_match(q_target_exam: Optional[str], exam_filter: str) -> bool:
    """
    Checks whether a question's target exam matches the requested exam filter:
    - 'MAIN': strictly matches 'JEE_MAIN', 'MAIN', or foundational 'MIXED' (never 'ADVANCED').
    - 'ADVANCED': strictly matches 'JEE_ADVANCED', 'ADVANCED', or 'MIXED' (never 'MAIN').
    - 'MIXED' or 'ALL': matches any exam.
    """
    qte = (q_target_exam or "").upper().strip()
    ef = (exam_filter or "").upper().strip()
    if ef in ("ALL", "MIXED", ""):
        return True
    if ef in ("MAIN", "JEE_MAIN", "JEE-MAIN"):
        return ("MAIN" in qte) or (qte == "MIXED") or (not qte)
    if ef in ("ADV", "ADVANCED", "JEE_ADV", "JEE_ADVANCED", "JEE-ADVANCED"):
        return ("ADV" in qte) or (qte == "MIXED")
    return True


def _dedup_key(q: dict) -> str:
    """Computes a normalized content key to prevent duplicate questions with different IDs."""
    txt = " ".join(str(q.get("text") or "").lower().split())
    if len(txt) >= 80 and "match the following" not in txt and "column-i" not in txt:
        return txt[:200]
    opts_raw = q.get("options") or ""
    if not isinstance(opts_raw, str):
        opts_raw = json.dumps(opts_raw, sort_keys=True)
    diag_raw = q.get("diagram_urls") or ""
    if not isinstance(diag_raw, str):
        diag_raw = json.dumps(diag_raw, sort_keys=True)
    return f"{txt}|{opts_raw}|{diag_raw}"


def _get_verified_pool(all_qs: List[dict]) -> List[dict]:
    """Filters and heals candidate pool using fast in-memory verification."""
    verified = []
    for q in all_qs:
        qid = str(q.get("id") or "")
        if qid.startswith(("q-cross-", "test-")):
            continue
        # Quarantine: Subjective questions are strictly reserved for Daily Assignments
        if str(q.get("question_type") or "").strip().upper() == "SUBJECTIVE":
            continue
        is_ok, healed, _ = audit_and_heal_question(q)
        if is_ok and healed:
            verified.append(healed)
    return verified


def _build_passage_groups(pool: List[dict]) -> Dict[str, List[dict]]:
    """Groups comprehension questions by passage_id in contiguous subquestion_index order."""
    groups: Dict[str, List[dict]] = {}
    for q in pool:
        pid = q.get("passage_id")
        if pid:
            groups.setdefault(pid, []).append(q)
    for pid, members in groups.items():
        members.sort(key=lambda x: (x.get("subquestion_index") or 0, x.get("id") or ""))
    return groups


def get_participants_seen_question_map(
    cursor,
    user_ids: Optional[List[str]],
    exclude_room_id: Optional[str] = None,
) -> Tuple[Dict[str, int], Dict[str, float]]:
    """
    Returns (seen_counts, seen_last_ts):
      - seen_counts: {question_id: count of participants who attempted it}
      - seen_last_ts: {question_id: epoch timestamp when question was most recently attempted}
    A question is considered seen by a user if:
      1. It appears in `activity_log` for that user.
      2. It was answered in `room_participants.answers` for any room that the user
         participated in (excluding `exclude_room_id`) where the user actually selected
         an answer (selected not in ("NONE", "SKIPPED", "", None)).
      Unattempted / skipped questions in generated mock tests are NEVER marked as seen.
    """
    if not cursor or not user_ids:
        return {}, {}

    valid_uids = list({str(u).strip() for u in user_ids if u and str(u).strip()})
    if not valid_uids:
        return {}, {}

    user_seen: Dict[str, Set[str]] = {uid: set() for uid in valid_uids}
    seen_last_ts: Dict[str, float] = {}
    placeholders = ",".join("?" for _ in valid_uids)

    # 1. Fetch attempted questions from activity_log
    try:
        cursor.execute(
            f"SELECT user_id, question_id, created_at FROM activity_log WHERE user_id IN ({placeholders})",
            valid_uids,
        )
        for row in cursor.fetchall():
            try:
                uid = row["user_id"]
            except Exception:
                uid = row[0] if hasattr(row, "__getitem__") else None
            try:
                qid = row["question_id"]
            except Exception:
                qid = row[1] if hasattr(row, "__getitem__") else None
            try:
                cat = row["created_at"]
            except Exception:
                cat = row[2] if hasattr(row, "__getitem__") and len(row) > 2 else None

            if uid in user_seen and qid:
                clean_qid = str(qid).strip()
                user_seen[uid].add(clean_qid)
                ts = _parse_iso_to_ts(cat)
                if ts > 0:
                    seen_last_ts[clean_qid] = max(seen_last_ts.get(clean_qid, 0.0), ts)
    except Exception as e:
        logger.warning(f"Error querying activity_log for seen questions: {e}")

    # 2. Fetch actually attempted questions from room_participants answers
    try:
        sql = f"""
            SELECT rp.user_id, rp.answers, r.completed_at, r.created_at, rp.finished_at
            FROM room_participants rp
            JOIN rooms r ON rp.room_id = r.id
            WHERE rp.user_id IN ({placeholders})
        """
        params: List[Any] = list(valid_uids)
        if exclude_room_id:
            sql += " AND r.id != ?"
            params.append(exclude_room_id)

        cursor.execute(sql, params)
        for row in cursor.fetchall():
            try:
                uid = row["user_id"]
            except Exception:
                uid = row[0] if hasattr(row, "__getitem__") else None
            try:
                answers_raw = row["answers"]
            except Exception:
                answers_raw = row[1] if hasattr(row, "__getitem__") else None

            if uid not in user_seen or not answers_raw:
                continue

            room_ts = 0.0
            for k in ("completed_at", "finished_at", "created_at"):
                val = row.get(k) if hasattr(row, "get") else None
                if val:
                    room_ts = _parse_iso_to_ts(val)
                    if room_ts > 0:
                        break

            # Parse answers dict from room_participants: ONLY count questions the user actually attempted/answered
            try:
                ans_map = json.loads(answers_raw) if isinstance(answers_raw, str) else answers_raw
                if isinstance(ans_map, dict):
                    for qid, ans_val in ans_map.items():
                        if not qid or str(qid).startswith("__"):
                            continue
                        selected = None
                        if isinstance(ans_val, dict):
                            selected = ans_val.get("selected")
                        elif isinstance(ans_val, (str, int)):
                            selected = ans_val

                        if selected is not None and str(selected).strip().upper() not in ("NONE", "SKIPPED", ""):
                            clean_qid = str(qid).strip()
                            user_seen[uid].add(clean_qid)
                            if room_ts > 0:
                                seen_last_ts[clean_qid] = max(seen_last_ts.get(clean_qid, 0.0), room_ts)
            except Exception:
                pass
    except Exception as e:
        logger.warning(f"Error querying room_participants for seen questions: {e}")

    # Aggregate seen_counts: question_id -> count of participants who have seen it
    seen_counts: Dict[str, int] = {}
    for uid, qids in user_seen.items():
        for qid in qids:
            seen_counts[qid] = seen_counts.get(qid, 0) + 1

    return seen_counts, seen_last_ts


def get_effective_chapter_elos(
    cursor,
    user_ids: Optional[List[str]] = None,
) -> Dict[str, float]:
    """
    Computes effective baseline chapter Elo ratings for question selection.
    If multiple user_ids are provided, uses the room median for each chapter.
    Falls back gracefully:
    Chapter Elo -> Subject Elo -> Overall Elo -> Baseline 1200.0.
    """
    default_base = 1200.0
    effective_elos: Dict[str, float] = {}

    if not cursor or not user_ids:
        for ch in ALL_CANONICAL_CHAPTERS:
            effective_elos[ch] = default_base
        return effective_elos

    valid_uids = [str(uid) for uid in user_ids if uid and not str(uid).startswith("bot_")]
    if not valid_uids:
        for ch in ALL_CANONICAL_CHAPTERS:
            effective_elos[ch] = default_base
        return effective_elos

    placeholders = ",".join("?" for _ in valid_uids)
    try:
        cursor.execute(f"""
            SELECT id, overall_elo, physics_elo, chemistry_elo, math_elo
            FROM users WHERE id IN ({placeholders})
        """, valid_uids)
        user_rows = [dict(r) for r in cursor.fetchall()]
    except Exception as e:
        logger.warning(f"Error fetching user baseline ratings: {e}")
        user_rows = []

    overall_list = [float(u.get("overall_elo") or default_base) for u in user_rows]
    phys_list = [float(u.get("physics_elo") or default_base) for u in user_rows]
    chem_list = [float(u.get("chemistry_elo") or default_base) for u in user_rows]
    math_list = [float(u.get("math_elo") or default_base) for u in user_rows]

    overall_median = statistics.median(overall_list) if overall_list else default_base
    phys_median = statistics.median(phys_list) if phys_list else default_base
    chem_median = statistics.median(chem_list) if chem_list else default_base
    math_median = statistics.median(math_list) if math_list else default_base

    subj_medians = {
        "Physics": phys_median,
        "Chemistry": chem_median,
        "Mathematics": math_median
    }

    try:
        cursor.execute(f"""
            SELECT user_id, chapter, elo
            FROM user_chapter_elo
            WHERE user_id IN ({placeholders})
        """, valid_uids)
        ch_rows = [dict(r) for r in cursor.fetchall()]
    except Exception as e:
        logger.warning(f"Error fetching user chapter elos: {e}")
        ch_rows = []

    chap_ratings: Dict[str, List[float]] = {}
    for r in ch_rows:
        cn = normalize_chapter_name(r.get("chapter") or "")
        e = float(r.get("elo") or 0.0)
        if e > 0:
            chap_ratings.setdefault(cn, []).append(e)

    for ch in ALL_CANONICAL_CHAPTERS:
        if ch in chap_ratings and chap_ratings[ch]:
            effective_elos[ch] = round(statistics.median(chap_ratings[ch]), 1)
        else:
            # Cold-start chapter (never attempted by user):
            # Guard against throwing high-difficulty questions at a student in an unpracticed chapter.
            # Start at Foundation / Stage 1 baseline (1250.0) instead of inheriting peak overall Elo.
            effective_elos[ch] = 1250.0

    return effective_elos


def _pick_from_chapters_weighted(
    candidates: List[dict],
    quota: int,
    ch_quotas: Dict[str, int],
    weights_map: Dict[str, float],
    seen_ids: Set[str],
    seen_passages: Set[str],
    passage_groups: Dict[str, List[dict]],
    prefer_advanced: bool = False,
    seen_counts: Optional[Dict[str, int]] = None,
    seen_last_ts: Optional[Dict[str, float]] = None,
    target_chapter_elos: Optional[Dict[str, float]] = None,
    target_exam: str = "MAIN",
    tier_counts: Optional[Dict[str, int]] = None,
    tier_targets: Optional[Dict[str, int]] = None,
    is_authentic_mock: bool = True,
    seen_text_keys: Optional[Set[str]] = None,
) -> List[dict]:
    """
    Selects up to `quota` questions from `candidates`, guided by `ch_quotas` and `weights_map`.
    Decrements `ch_quotas[ch]` as questions are picked so total chapter allocation stays true to weightage.
    Preserves comprehension passage groups atomically.
    Soft-forces unseen questions (seen_count == 0 across participants) before smoothly falling back
    to questions seen by the fewest participants if unseen bank supply is exhausted.
    
    Difficulty Architecture:
      - Pillar A (Authentic Exam Mocks): Enforces fixed NTA (JEE Main) and IIT (JEE Advanced) canonical
        bell curve distributions (Anchor, Frontier, Peak) calibrated to real exam difficulty, with zero
        dynamic Elo distortion so students never lose touch with genuine exam standards.
      - Pillar B (Adaptive Scaffolding): When used in adaptive practice, calibrates dynamically with
        difficulty floor protection so mistakes don't collapse questions below the exam threshold.
    """
    if quota <= 0 or not candidates:
        return []

    picked: List[dict] = []
    is_adv = prefer_advanced or (target_exam or "").upper().strip() in ("ADVANCED", "JEE_ADVANCED", "ADV")

    def _get_q_seen(q: dict) -> int:
        if not seen_counts:
            return 0
        pid = q.get("passage_id")
        if pid and pid in passage_groups:
            # Maximum seen count among all siblings of this passage
            return max(seen_counts.get(s["id"], 0) for s in passage_groups[pid])
        return seen_counts.get(q["id"], 0)

    def _get_q_last_seen(q: dict) -> float:
        if not seen_last_ts:
            return 0.0
        pid = q.get("passage_id")
        if pid and pid in passage_groups:
            return max(seen_last_ts.get(s["id"], 0.0) for s in passage_groups[pid])
        return seen_last_ts.get(q["id"], 0.0)

    def _get_q_tier_and_dist(q: dict) -> Tuple[str, float]:
        qe = float(q.get("elo_rating") or 1500.0)

        if is_authentic_mock:
            # Pillar A: Authentic National Exam Distribution (Canonical Difficulty Tiers)
            # Enforces official NTA (JEE Main: 40% Easy, 45% Medium, 15% Hard) and
            # IIT (JEE Advanced: 25% Easy, 50% Medium, 25% Hard) distributions.
            dt = str(q.get("difficulty_tier") or "").strip().upper()
            if dt in ("EASY", "ANCHOR"):
                tier = "ANCHOR"
                target_e = 1650.0 if is_adv else 1350.0
            elif dt in ("MEDIUM", "FRONTIER"):
                tier = "FRONTIER"
                target_e = 1900.0 if is_adv else 1550.0
            elif dt in ("HARD", "PEAK"):
                tier = "PEAK"
                target_e = 2200.0 if is_adv else 1750.0
            else:
                # Fallback to Elo rating only if difficulty_tier is missing or unrecognized
                if is_adv:
                    if qe < 1750.0:
                        tier = "ANCHOR"
                        target_e = 1650.0
                    elif qe < 2050.0:
                        tier = "FRONTIER"
                        target_e = 1900.0
                    else:
                        tier = "PEAK"
                        target_e = 2200.0
                else:
                    if qe < 1450.0:
                        tier = "ANCHOR"
                        target_e = 1350.0
                    elif qe < 1700.0:
                        tier = "FRONTIER"
                        target_e = 1550.0
                    else:
                        tier = "PEAK"
                        target_e = 1750.0
            dist = abs(qe - target_e)
            return tier, dist

        # Pillar B: Dynamic Adaptive Scaffolding (Used when mode == "ADAPTIVE")
        ch = normalize_chapter_name(q.get("chapter") or "")
        base_e = target_chapter_elos.get(ch, 1250.0) if target_chapter_elos else 1250.0

        # Enforce Difficulty Floor Protection:
        if is_adv:
            base_e = max(1650.0, base_e)
        elif base_e >= 1400.0:
            base_e = max(1350.0, base_e)
        else:
            base_e = max(1150.0, base_e)

        d = qe - base_e

        if is_adv:
            if d < 30:
                tier = "ANCHOR"
                target_e = base_e - 15.0
            elif d < 180:
                tier = "FRONTIER"
                target_e = base_e + 120.0
            else:
                tier = "PEAK"
                target_e = base_e + 240.0
        else:
            if d < 20:
                tier = "ANCHOR"
                target_e = base_e - 25.0
            elif d < 110:
                tier = "FRONTIER"
                target_e = base_e + 65.0
            else:
                tier = "PEAK"
                target_e = base_e + 140.0

        dist = abs(qe - target_e)
        return tier, dist

    # Group candidates by normalized chapter
    by_chapter: Dict[str, List[dict]] = {}
    for q in candidates:
        if q["id"] in seen_ids:
            continue
        ch_norm = normalize_chapter_name(q.get("chapter") or "")
        by_chapter.setdefault(ch_norm, []).append(q)

    def _sort_chapter_cands(c_list: List[dict]) -> List[dict]:
        shuffled = list(c_list)
        random.shuffle(shuffled)

        def _sort_key(x: dict):
            seen = _get_q_seen(x)
            tier, dist = _get_q_tier_and_dist(x)
            deficit = (tier_targets.get(tier, 0) - tier_counts.get(tier, 0)) if (tier_targets and tier_counts) else 0

            exam_rank = 0
            if prefer_advanced or is_adv:
                e_tag = (x.get("target_exam") or "").upper()
                exam_rank = 0 if "ADV" in e_tag else (1 if "MIX" in e_tag else 2)
            else:
                e_tag = (x.get("target_exam") or "").upper()
                exam_rank = 0 if ("MAIN" in e_tag or not e_tag) else (1 if "MIX" in e_tag else 2)

            return (
                exam_rank,
                seen,
                -deficit,
                dist + random.uniform(0, 15.0)
            )

        shuffled.sort(key=_sort_key)
        return shuffled

    if seen_text_keys is None:
        seen_text_keys = set()

    def _try_add_question(q: dict, max_total: int, enforce_tier_cap: bool = False) -> int:
        if q["id"] in seen_ids:
            return 0
        if str(q["id"]).startswith(("q-cross-", "test-")):
            return 0
        dkey = _dedup_key(q)
        if dkey and dkey in seen_text_keys:
            return 0
        qt, _ = _get_q_tier_and_dist(q)
        if enforce_tier_cap and tier_targets and tier_counts and is_authentic_mock:
            if tier_counts.get(qt, 0) >= tier_targets.get(qt, 0):
                return 0

        pid = q.get("passage_id")
        if pid and pid in passage_groups:
            if pid in seen_passages:
                return 0
            siblings = [
                s for s in passage_groups[pid]
                if s["id"] not in seen_ids
                and not str(s["id"]).startswith(("q-cross-", "test-"))
                and (_dedup_key(s) not in seen_text_keys)
            ]
            if not siblings:
                return 0
            if len(picked) + len(siblings) > max_total and len(siblings) > 1:
                return 0
            if enforce_tier_cap and tier_targets and tier_counts and is_authentic_mock:
                sib_tiers = [_get_q_tier_and_dist(s)[0] for s in siblings]
                for st in set(sib_tiers):
                    if tier_counts.get(st, 0) + sib_tiers.count(st) > tier_targets.get(st, 0):
                        return 0
            seen_passages.add(pid)
            for s in siblings:
                seen_ids.add(s["id"])
                sk = _dedup_key(s)
                if sk:
                    seen_text_keys.add(sk)
                picked.append(s)
                if tier_counts is not None:
                    st, _ = _get_q_tier_and_dist(s)
                    tier_counts[st] = tier_counts.get(st, 0) + 1
            return len(siblings)
        else:
            if len(picked) + 1 > max_total:
                return 0
            seen_ids.add(q["id"])
            if dkey:
                seen_text_keys.add(dkey)
            picked.append(q)
            if tier_counts is not None:
                tier_counts[qt] = tier_counts.get(qt, 0) + 1
            return 1

    # Pass 1A: Draw UNSEEN questions (_get_q_seen == 0) from chapters that have positive quota (ch_quotas[ch] > 0)
    # Strictly enforce tier caps so we NEVER overfill a tier with unseen questions at the expense of deficit tiers
    ordered_chapters = sorted(
        by_chapter.keys(),
        key=lambda c: (
            ch_quotas.get(c, 0) > 0,
            any(_get_q_seen(q) == 0 for q in by_chapter[c] if q["id"] not in seen_ids),
            weights_map.get(c, 2.0) + random.uniform(0, 0.3),
        ),
        reverse=True,
    )

    for ch in ordered_chapters:
        if len(picked) >= quota:
            break
        ch_rem = ch_quotas.get(ch, 0)
        if ch_rem <= 0:
            continue
        added_in_ch = 0
        live_cands = _sort_chapter_cands(by_chapter[ch])
        for q in live_cands:
            if len(picked) >= quota or added_in_ch >= ch_rem:
                break
            # In Pass 1A, only draw questions unseen by all participants
            if _get_q_seen(q) > 0:
                continue
            added = _try_add_question(q, quota, enforce_tier_cap=True)
            if added > 0:
                added_in_ch += added
                ch_quotas[ch] = max(0, ch_quotas.get(ch, 0) - added)

    # Pass 1B: If quota still not met, draw remaining UNSEEN questions from other chapters ordered by weightage
    # Still strictly enforcing tier caps so we preserve quota slots for deficit tiers
    if len(picked) < quota:
        unseen_chapters = sorted(
            [c for c in by_chapter.keys() if any(_get_q_seen(q) == 0 for q in by_chapter[c] if q["id"] not in seen_ids)],
            key=lambda c: weights_map.get(c, 2.0) + random.uniform(0, 0.5),
            reverse=True,
        )
        for ch in unseen_chapters:
            if len(picked) >= quota:
                break
            live_cands = _sort_chapter_cands(by_chapter[ch])
            for q in live_cands:
                if len(picked) >= quota:
                    break
                if _get_q_seen(q) > 0:
                    continue
                added = _try_add_question(q, quota, enforce_tier_cap=True)
                if added > 0:
                    ch_quotas[ch] = max(0, ch_quotas.get(ch, 0) - added)

    # Pass 2: Targeted Tier Deficit Backfill from SEEN pool (Least Seen & Distant Past Recycled)
    # If any tier is still below target (e.g. Anchor 40% has only 2 unseen questions in this subject pool),
    # pull from SEEN questions of that EXACT tier rather than substituting harder or easier questions.
    # Prioritizes:
    #   1. Least times seen (seen_count ascending: 1, 2, 3...)
    #   2. Distant past (last_seen_ts ascending: oldest timestamp first)
    #   3. Canonical tier target proximity
    if len(picked) < quota and tier_targets and tier_counts and is_authentic_mock:
        tier_keys = ["ANCHOR", "FRONTIER", "PEAK"] if not is_adv else ["FRONTIER", "PEAK", "ANCHOR"]
        for t in tier_keys:
            if len(picked) >= quota:
                break
            t_deficit = tier_targets.get(t, 0) - tier_counts.get(t, 0)
            if t_deficit <= 0:
                continue

            tier_seen_cands = [
                q for q in candidates
                if q["id"] not in seen_ids
                and _get_q_tier_and_dist(q)[0] == t
            ]

            def _tier_seen_sort_key(x):
                seen = _get_q_seen(x)
                last_ts = _get_q_last_seen(x)
                ch = normalize_chapter_name(x.get("chapter") or "")
                w = weights_map.get(ch, 1.0)
                _, dist = _get_q_tier_and_dist(x)
                return (seen, last_ts, -w, dist + random.uniform(0, 5.0))

            tier_seen_cands.sort(key=_tier_seen_sort_key)

            for q in tier_seen_cands:
                if len(picked) >= quota or tier_counts.get(t, 0) >= tier_targets.get(t, 0):
                    break
                added = _try_add_question(q, quota, enforce_tier_cap=True)
                if added > 0:
                    ch = normalize_chapter_name(q.get("chapter") or "")
                    ch_quotas[ch] = max(0, ch_quotas.get(ch, 0) - added)

    # Pass 3: Soft force fallback when bank supply of deficit tier questions is truly exhausted.
    # Draw from remaining candidates prioritizing the nearest tier to deficit, least seen count, distant past.
    if len(picked) < quota:
        rem_deficit_tiers = [t for t in ("ANCHOR", "FRONTIER", "PEAK") if (tier_targets and tier_counts and tier_counts.get(t, 0) < tier_targets.get(t, 0))]
        all_remaining = [q for q in candidates if q["id"] not in seen_ids]

        def _fallback_sort_key(x):
            seen = _get_q_seen(x)
            last_ts = _get_q_last_seen(x)
            xt, dist = _get_q_tier_and_dist(x)
            ch = normalize_chapter_name(x.get("chapter") or "")
            w = weights_map.get(ch, 1.0)
            tier_penalty = 0 if xt in rem_deficit_tiers else (1 if xt == "FRONTIER" else 2)
            return (tier_penalty, seen, last_ts, -w, dist)

        all_remaining.sort(key=_fallback_sort_key)
        for q in all_remaining:
            if len(picked) >= quota:
                break
            added = _try_add_question(q, quota, enforce_tier_cap=False)
            if added > 0:
                ch = normalize_chapter_name(q.get("chapter") or "")
                ch_quotas[ch] = max(0, ch_quotas.get(ch, 0) - added)

    return picked


def order_subject_questions_jee_main(subj_qs: List[dict]) -> List[dict]:
    """
    Orders a single subject's questions in authentic NTA JEE Main sequence:
      - Section A: Single Choice Questions (SINGLE_CHOICE), shuffled across chapters
      - Section B: Numerical Value Questions (NUMERICAL / INTEGER), shuffled across chapters
    """
    sec_a = []
    sec_b = []
    for q in subj_qs:
        if _normalize_qtype(q.get("question_type")) == "NUMERICAL":
            sec_b.append(q)
        else:
            sec_a.append(q)

    # Shuffle within each section so questions from the same chapter are not clustered together
    random.shuffle(sec_a)
    random.shuffle(sec_b)

    return sec_a + sec_b


def order_subject_questions_jee_advanced(subj_qs: List[dict]) -> List[dict]:
    """
    Orders a single subject's questions in authentic JEE Advanced section sequence:
      - Section 1: Multiple Choice (One or More Than One Correct)
      - Section 2: Single Choice Advanced (if present)
      - Section 3: Numerical Value Questions
      - Section 4: Comprehension / Paragraph Passages (contiguous by passage_id & subquestion_index)
      - Section 5: Matrix Match / Matching Lists
    """
    sec_multi = []
    sec_single = []
    sec_num = []
    sec_comp = []
    sec_mat = []
    sec_other = []

    for q in subj_qs:
        qt = _normalize_qtype(q.get("question_type"))
        if qt == "MULTIPLE_CHOICE":
            sec_multi.append(q)
        elif qt == "SINGLE_CHOICE":
            sec_single.append(q)
        elif qt == "NUMERICAL":
            sec_num.append(q)
        elif qt == "COMPREHENSION" or q.get("passage_id"):
            sec_comp.append(q)
        elif qt == "MATRIX_MATCH":
            sec_mat.append(q)
        else:
            sec_other.append(q)

    # Shuffle non-passage sections so chapters are not clustered
    random.shuffle(sec_multi)
    random.shuffle(sec_single)
    random.shuffle(sec_num)
    random.shuffle(sec_mat)
    random.shuffle(sec_other)

    # Ensure comprehension passages stay strictly contiguous by passage_id and subquestion_index
    sec_comp.sort(key=lambda x: (x.get("passage_id") or x.get("id") or "", x.get("subquestion_index") or 0))

    return sec_multi + sec_single + sec_num + sec_comp + sec_mat + sec_other


def compute_exam_tier_targets(
    target_count: int,
    active_subjects: List[str],
    is_jee_advanced: bool = False,
    difficulty_tier: Optional[str] = "MIXED"
) -> Dict[str, Dict[str, int]]:
    """
    Computes exact, mathematically robust question quotas per subject and tier.
    Guarantees:
      1. For every subject s: sum(tier_targets[s].values()) == subj_targets[s]
      2. Across all subjects: sum(tier_targets[s][t]) == global_tier_target[t]
      3. Global tier targets follow 40% Anchor (Easy), 45% Frontier (Medium), 15% Peak (Hard)
         for JEE Main, and 25% / 50% / 25% for JEE Advanced, using Largest Remainder Method.
      4. Total questions across all subjects and tiers == target_count.
    """
    num_subjs = len(active_subjects)
    if num_subjs == 0 or target_count <= 0:
        return {}

    base_subj_q = target_count // num_subjs
    rem_subj = target_count % num_subjs
    subj_targets = {}
    for i, s in enumerate(active_subjects):
        subj_targets[s] = base_subj_q + (1 if i < rem_subj else 0)

    diff_f = (difficulty_tier or "MIXED").strip().upper()
    if diff_f not in ("ALL", "MIXED", "BALANCED", "STANDARD", "CANONICAL", ""):
        target_t = "ANCHOR" if diff_f in ("EASY", "ANCHOR") else (
            "PEAK" if diff_f in ("HARD", "PEAK") else "FRONTIER"
        )
        return {s: {"ANCHOR": subj_targets[s] if target_t == "ANCHOR" else 0,
                    "FRONTIER": subj_targets[s] if target_t == "FRONTIER" else 0,
                    "PEAK": subj_targets[s] if target_t == "PEAK" else 0}
                for s in active_subjects}

    if is_jee_advanced:
        tier_props = [("FRONTIER", 0.50), ("ANCHOR", 0.25), ("PEAK", 0.25)]
    else:
        tier_props = [("ANCHOR", 0.40), ("FRONTIER", 0.45), ("PEAK", 0.15)]

    raw_shares = {t: target_count * p for t, p in tier_props}
    floor_shares = {t: int(math.floor(raw_shares[t])) for t, _ in tier_props}
    remainders = {t: raw_shares[t] - floor_shares[t] for t, _ in tier_props}

    if target_count >= 3:
        for t, _ in tier_props:
            if floor_shares[t] == 0:
                floor_shares[t] = 1

    current_sum = sum(floor_shares.values())
    if current_sum < target_count:
        deficit = target_count - current_sum
        sorted_by_rem = sorted(tier_props, key=lambda x: remainders[x[0]], reverse=True)
        for i in range(deficit):
            t = sorted_by_rem[i % len(sorted_by_rem)][0]
            floor_shares[t] += 1
    elif current_sum > target_count:
        excess = current_sum - target_count
        sorted_by_rem = sorted(tier_props, key=lambda x: remainders[x[0]])
        for i in range(excess):
            t = sorted_by_rem[i % len(sorted_by_rem)][0]
            if floor_shares[t] > 1:
                floor_shares[t] -= 1

    global_targets = floor_shares
    subj_tier_targets = {s: {"ANCHOR": 0, "FRONTIER": 0, "PEAK": 0} for s in active_subjects}

    for t in ["ANCHOR", "FRONTIER", "PEAK"]:
        g_t = global_targets[t]
        t_base = g_t // num_subjs
        t_rem = g_t % num_subjs
        for i, s in enumerate(active_subjects):
            subj_tier_targets[s][t] = t_base + (1 if i < t_rem else 0)

    for s in active_subjects:
        diff = sum(subj_tier_targets[s].values()) - subj_targets[s]
        if diff > 0:
            for other_s in active_subjects:
                if other_s == s:
                    continue
                other_diff = subj_targets[other_s] - sum(subj_tier_targets[other_s].values())
                if other_diff > 0:
                    transfer_amt = min(diff, other_diff)
                    for t in ["FRONTIER", "PEAK", "ANCHOR"]:
                        if subj_tier_targets[s][t] > 1 and transfer_amt > 0:
                            subj_tier_targets[s][t] -= 1
                            subj_tier_targets[other_s][t] += 1
                            diff -= 1
                            transfer_amt -= 1
                        if diff == 0:
                            break
                if diff == 0:
                    break

    return subj_tier_targets


def select_mock_and_room_questions(
    cursor,
    target_count: int,
    filter_subjects: Optional[List[str]] = None,
    filter_chapters: Optional[List[str]] = None,
    target_exam: str = "MAIN",
    difficulty_tier: Optional[str] = "MIXED",
    question_types: Optional[List[str]] = None,
    question_type_filter: Optional[str] = "ALL",
    mode: str = "MOCK_TEST",
    user_ids: Optional[List[str]] = None,
    exclude_room_id: Optional[str] = None,
    cumulative_mode: Optional[bool] = False,
    cumulative_buckets: Optional[Dict[str, List[str]]] = None,
    allowed_linked_chapters: Optional[List[str]] = None,
) -> List[dict]:
    """
    Master question selector for Mock Tests and Battle Rooms:
      1. Splits `target_count` equally across all active subjects (Physics -> Chemistry -> Mathematics).
      2. Within each subject, distributes question quotas across chapters proportionally to
         their canonical JEE Chapter Weightages (`DEFAULT_CHAPTER_WEIGHTAGE`).
      3. Enforces JEE Main Format (80% Single Choice Section A + 20% Numerical Section B)
         or JEE Advanced Format (Multi-Correct, Numerical, Comprehension Passages, Matrix Match,
         with intelligent chapter-weighted Advanced backfill).
      4. Soft-forces unseen questions so that solo tests and multiplayer rooms prioritize questions
         that none of the participants have previously seen, falling back seamlessly if bank is exhausted.
    """
    all_cached = get_all_questions_cached(cursor=cursor)
    if not all_cached:
        return []

    # Build participant seen counts map for soft-force prioritization
    seen_counts, seen_last_ts = get_participants_seen_question_map(
        cursor=cursor,
        user_ids=user_ids,
        exclude_room_id=exclude_room_id,
    )

    # Compute effective baseline chapter ratings for adaptive cognitive tiers
    target_chapter_elos = get_effective_chapter_elos(
        cursor=cursor,
        user_ids=user_ids,
    )

    # 1. Resolve active subjects in canonical order (Physics -> Chemistry -> Mathematics)
    norm_chapters: List[str] = []
    if filter_chapters:
        for ch in filter_chapters:
            if ch and str(ch).strip():
                nc = normalize_chapter_name(str(ch).strip())
                if nc and nc not in norm_chapters:
                    norm_chapters.append(nc)

    norm_subjects: List[str] = []
    if filter_subjects:
        for s in filter_subjects:
            ns = _normalize_subject(s)
            if ns and ns not in norm_subjects:
                norm_subjects.append(ns)

    if norm_chapters:
        # Only include subjects that actually have selected chapters (or match norm_subjects)
        ch_subjs = []
        for ch in norm_chapters:
            cs = get_chapter_subject(ch)
            if cs and cs not in ch_subjs:
                ch_subjs.append(cs)
        if ch_subjs:
            active_subjects = [s for s in CANONICAL_SUBJECTS if s in ch_subjs]
        else:
            active_subjects = [s for s in CANONICAL_SUBJECTS if s in norm_subjects] or list(CANONICAL_SUBJECTS)
    elif norm_subjects:
        active_subjects = [s for s in CANONICAL_SUBJECTS if s in norm_subjects]
    else:
        active_subjects = list(CANONICAL_SUBJECTS)

    if not active_subjects:
        active_subjects = list(CANONICAL_SUBJECTS)

    # Equal number of questions per subject
    subj_targets = distribute_counts(target_count, active_subjects)

    # Determine exam mode
    te = (target_exam or "").upper().strip()
    is_jee_advanced = te in ("ADVANCED", "JEE_ADVANCED", "ADV")
    is_jee_main = not is_jee_advanced

    # Determine explicit user type filters if any
    explicit_types: Set[str] = set()
    if question_types and len(question_types) > 0 and "ALL" not in [qt.upper() for qt in question_types]:
        for qt in question_types:
            explicit_types.add(_normalize_qtype(qt))
    elif question_type_filter and question_type_filter.upper() not in ("ALL", "MIXED"):
        explicit_types.add(_normalize_qtype(question_type_filter))

    # Difficulty filter
    diff_f = (difficulty_tier or "MIXED").strip().upper()
    has_diff_filter = diff_f not in ("ALL", "MIXED", "BALANCED", "STANDARD", "CANONICAL", "")

    # Pre-group all non-quarantined questions by subject
    by_subject_raw: Dict[str, List[dict]] = {s: [] for s in active_subjects}
    norm_chapters_set = build_selected_chapters_set(norm_chapters or filter_chapters)
    allowed_linked_set = build_selected_chapters_set(allowed_linked_chapters)

    for q in all_cached:
        if str(q.get("id") or "").startswith(("q-cross-", "test-")):
            continue
        if str(q.get("question_type") or "").strip().upper() == "SUBJECTIVE":
            continue
        q_subj = _normalize_subject(q.get("subject"))
        if q_subj not in by_subject_raw:
            continue
        if norm_chapters_set:
            if not question_matches_selected_chapters(
                q, norm_chapters_set, allowed_linked_chapters_set=allowed_linked_set
            ):
                continue
        by_subject_raw[q_subj].append(q)

    passage_groups = _build_passage_groups(all_cached)
    seen_ids: Set[str] = set()
    seen_passages: Set[str] = set()
    seen_text_keys: Set[str] = set()
    final_questions: List[dict] = []

    # Proportional multi-subject tier targets (40% Easy, 45% Medium, 15% Hard for Main)
    subj_tier_targets_map = compute_exam_tier_targets(
        target_count=target_count,
        active_subjects=active_subjects,
        is_jee_advanced=is_jee_advanced,
        difficulty_tier=difficulty_tier,
    )

    # Resolve cumulative retention buckets if cumulative_mode is active
    bucket_recent_set: Set[str] = set()
    bucket_consol_set: Set[str] = set()
    bucket_fortress_set: Set[str] = set()

    if cumulative_mode:
        if cumulative_buckets and isinstance(cumulative_buckets, dict):
            bucket_recent_set = {normalize_chapter_name(str(c)).lower() for c in (cumulative_buckets.get("recent") or []) if c}
            bucket_consol_set = {normalize_chapter_name(str(c)).lower() for c in (cumulative_buckets.get("consolidation") or []) if c}
            bucket_fortress_set = {normalize_chapter_name(str(c)).lower() for c in (cumulative_buckets.get("fortress") or []) if c}

        if not (bucket_recent_set or bucket_consol_set or bucket_fortress_set) and user_ids and cursor:
            from backend.app.tools.cumulative_engine import classify_user_chapters_cumulative
            cls = classify_user_chapters_cumulative(cursor, user_ids[0], chapters=norm_chapters, subjects=norm_subjects)
            b = cls.get("buckets", {})
            bucket_recent_set = {normalize_chapter_name(it["chapter"]).lower() for it in b.get("recent", [])}
            bucket_consol_set = {normalize_chapter_name(it["chapter"]).lower() for it in b.get("consolidation", [])}
            bucket_fortress_set = {normalize_chapter_name(it["chapter"]).lower() for it in b.get("fortress", [])}

    for s in active_subjects:
        s_target = subj_targets.get(s, 0)
        if s_target <= 0:
            continue

        s_pool_raw = by_subject_raw.get(s, [])
        s_pool = _get_verified_pool(s_pool_raw)

        # Strict Exam Isolation (Quarantine out conflicting exams):
        # When JEE Main is selected: strictly isolate to MAIN (and foundational MIXED <= 1950 Elo).
        # When JEE Advanced is selected: strictly isolate to ADVANCED (and MIXED).
        if is_jee_main and te not in ("MIXED", "ALL", ""):
            exam_pool = [
                q for q in s_pool
                if is_exam_match(q.get("target_exam"), "MAIN") and float(q.get("elo_rating") or 1500.0) <= 1950.0
            ]
            if exam_pool:
                s_pool = exam_pool
        elif is_jee_advanced:
            exam_pool = [
                q for q in s_pool
                if is_exam_match(q.get("target_exam"), "ADVANCED")
            ]
            if exam_pool:
                s_pool = exam_pool

        # If chapter filter was too restrictive and yielded < s_target in this subject, expand to full subject pool as fallback
        if len(s_pool) < s_target and norm_chapters_set:
            full_subj_raw = [q for q in all_cached if _normalize_subject(q.get("subject")) == s]
            s_pool_fallback = _get_verified_pool(full_subj_raw)
            if is_jee_main and te not in ("MIXED", "ALL", ""):
                s_pool_fallback = [
                    q for q in s_pool_fallback
                    if is_exam_match(q.get("target_exam"), "MAIN") and float(q.get("elo_rating") or 1500.0) <= 1950.0
                ]
            elif is_jee_advanced:
                s_pool_fallback = [
                    q for q in s_pool_fallback
                    if is_exam_match(q.get("target_exam"), "ADVANCED")
                ]
        else:
            s_pool_fallback = []

        # Discover active chapters in this subject pool and compute their official JEE weightages
        avail_chapters = sorted({normalize_chapter_name(q.get("chapter") or "") for q in s_pool if q.get("chapter")})
        if not avail_chapters and s_pool_fallback:
            avail_chapters = sorted({normalize_chapter_name(q.get("chapter") or "") for q in s_pool_fallback if q.get("chapter")})

        weights_map = {ch: get_chapter_weightage(ch) for ch in avail_chapters}
        if cumulative_mode and (bucket_recent_set or bucket_consol_set or bucket_fortress_set):
            for ch in avail_chapters:
                norm_c = normalize_chapter_name(ch).lower()
                b_mult = 1.0
                if norm_c in bucket_recent_set:
                    b_mult = 4.0  # ~60% weight
                elif norm_c in bucket_consol_set:
                    b_mult = 1.7  # ~25% weight
                elif norm_c in bucket_fortress_set:
                    b_mult = 1.0  # ~15% weight
                weights_map[ch] = max(0.1, weights_map[ch] * b_mult)

        ch_quotas = distribute_weighted_counts(s_target, weights_map)

        # Apply optional difficulty preference
        if has_diff_filter:
            diff_matched_pool = [q for q in s_pool if (q.get("difficulty_tier") or "MEDIUM").upper() == diff_f]
            other_pool = [q for q in s_pool if (q.get("difficulty_tier") or "MEDIUM").upper() != diff_f]
            if is_jee_advanced or len(diff_matched_pool) < s_target:
                # Keep difficulty-matched first, plus remaining as fallback so per-type quotas (e.g. Numerical) are met
                working_pool = diff_matched_pool + other_pool
            else:
                working_pool = diff_matched_pool
        else:
            working_pool = s_pool

        subj_selected: List[dict] = []
        is_authentic_mock = (mode not in ("ADAPTIVE", "ADAPTIVE_PRACTICE"))

        # Cognitive Tier Targets for this subject (Authentic NTA / IIT Bell Curves):
        # Enforces exact 40% Anchor (Easy), 45% Frontier (Medium), 15% Peak (Hard) across the paper
        tier_counts: Dict[str, int] = {"ANCHOR": 0, "FRONTIER": 0, "PEAK": 0}
        tier_targets = dict(subj_tier_targets_map.get(s, {"ANCHOR": 0, "FRONTIER": 0, "PEAK": 0}))

        if is_jee_main:
            # ─────────────────────────────────────────────────────────────
            # JEE MAIN FORMAT:
            # Strictly Single Choice (Section A: 80%) + Numerical (Section B: 20%)
            # ─────────────────────────────────────────────────────────────
            scq_pool = [q for q in working_pool if _normalize_qtype(q.get("question_type")) == "SINGLE_CHOICE"]
            nvq_pool = [q for q in working_pool if _normalize_qtype(q.get("question_type")) == "NUMERICAL"]

            if explicit_types == {"SINGLE_CHOICE"}:
                target_nvq = 0
                target_scq = s_target
            elif explicit_types == {"NUMERICAL"}:
                target_nvq = s_target
                target_scq = 0
            else:
                if s_target == 25:
                    target_nvq = 5
                    target_scq = 20
                elif s_target >= 4:
                    target_nvq = max(1, round(s_target * 0.20))
                    target_scq = s_target - target_nvq
                elif s_target == 3:
                    target_nvq = 1
                    target_scq = 2
                else:
                    target_nvq = 0
                    target_scq = s_target

            # Determine balanced NVQ tier targets so NVQ Section B does not monopolize any tier
            if target_nvq > 0:
                if has_diff_filter:
                    nvq_tier_targets = {t: (target_nvq if tier_targets.get(t, 0) > 0 else 0) for t in ("ANCHOR", "FRONTIER", "PEAK")}
                else:
                    nvq_t_anchor = max(0, min(tier_targets.get("ANCHOR", 0), round(target_nvq * 0.40)))
                    nvq_t_frontier = max(0, min(tier_targets.get("FRONTIER", 0), round(target_nvq * 0.40)))
                    nvq_t_peak = max(0, target_nvq - (nvq_t_anchor + nvq_t_frontier))
                    nvq_tier_targets = {
                        "ANCHOR": nvq_t_anchor,
                        "FRONTIER": nvq_t_frontier,
                        "PEAK": nvq_t_peak,
                    }

                # 1. Pick Section B (Numerical Value Questions) across weighted chapters
                picked_nvq = _pick_from_chapters_weighted(
                    candidates=nvq_pool,
                    quota=target_nvq,
                    ch_quotas=ch_quotas,
                    weights_map=weights_map,
                    seen_ids=seen_ids,
                    seen_passages=seen_passages,
                    passage_groups=passage_groups,
                    prefer_advanced=False,
                    seen_counts=seen_counts,
                    seen_last_ts=seen_last_ts,
                    target_chapter_elos=target_chapter_elos,
                    target_exam=target_exam,
                    tier_counts=tier_counts,
                    tier_targets=nvq_tier_targets,
                    is_authentic_mock=is_authentic_mock,
                    seen_text_keys=seen_text_keys,
                )
            else:
                picked_nvq = []

            # Backfill any NVQ shortfall into Section A (Single Choice)
            nvq_shortfall = max(0, target_nvq - len(picked_nvq))
            eff_target_scq = target_scq + nvq_shortfall

            # 2. Pick Section A (Single Choice Questions) fulfilling remaining chapter weightage quotas
            picked_scq = _pick_from_chapters_weighted(
                candidates=scq_pool,
                quota=eff_target_scq,
                ch_quotas=ch_quotas,
                weights_map=weights_map,
                seen_ids=seen_ids,
                seen_passages=seen_passages,
                passage_groups=passage_groups,
                prefer_advanced=False,
                seen_counts=seen_counts,
                seen_last_ts=seen_last_ts,
                target_chapter_elos=target_chapter_elos,
                target_exam=target_exam,
                tier_counts=tier_counts,
                tier_targets=tier_targets,
                is_authentic_mock=is_authentic_mock,
                seen_text_keys=seen_text_keys,
            )

            subj_selected.extend(picked_scq)
            subj_selected.extend(picked_nvq)

            # 3. If still short (e.g. single small chapter selected), backfill from scq_pool / nvq_pool or subject fallback
            if len(subj_selected) < s_target:
                rem = s_target - len(subj_selected)
                extra_pool = [q for q in (working_pool + s_pool_fallback) if _normalize_qtype(q.get("question_type")) in ("SINGLE_CHOICE", "NUMERICAL")]
                extra = _pick_from_chapters_weighted(
                    candidates=extra_pool,
                    quota=rem,
                    ch_quotas=ch_quotas,
                    weights_map=weights_map,
                    seen_ids=seen_ids,
                    seen_passages=seen_passages,
                    passage_groups=passage_groups,
                    prefer_advanced=False,
                    seen_counts=seen_counts,
                    seen_last_ts=seen_last_ts,
                    target_chapter_elos=target_chapter_elos,
                    target_exam=target_exam,
                    tier_counts=tier_counts,
                    tier_targets=tier_targets,
                    is_authentic_mock=is_authentic_mock,
                    seen_text_keys=seen_text_keys,
                )
                subj_selected.extend(extra)

            subj_selected = order_subject_questions_jee_main(subj_selected)

        else:
            # ─────────────────────────────────────────────────────────────
            # JEE ADVANCED FORMAT:
            # Section 1: Multiple Choice (One or More Than One Correct) (~33%)
            # Section 2: Numerical Value (~33%)
            # Section 3: Comprehension Passages (~22%)
            # Section 4: Matrix Match (~12%)
            # With chapter-weighted Advanced backfill so all 3 subjects have equal count
            # ─────────────────────────────────────────────────────────────
            multi_pool = [q for q in working_pool if _normalize_qtype(q.get("question_type")) == "MULTIPLE_CHOICE"]
            num_pool = [q for q in working_pool if _normalize_qtype(q.get("question_type")) == "NUMERICAL"]
            comp_pool = [q for q in working_pool if (_normalize_qtype(q.get("question_type")) == "COMPREHENSION" or q.get("passage_id")) and (q.get("options") and q.get("options") not in ("[]", "", "null"))]
            mat_pool = [q for q in working_pool if _normalize_qtype(q.get("question_type")) == "MATRIX_MATCH" and (q.get("options") and q.get("options") not in ("[]", "", "null"))]
            scq_adv_pool = [q for q in working_pool if _normalize_qtype(q.get("question_type")) == "SINGLE_CHOICE"]

            if explicit_types and len(explicit_types) < 5:
                # Respect explicit question type selection in Custom Generator while weighting by chapter
                filtered_adv = [q for q in working_pool if _normalize_qtype(q.get("question_type")) in explicit_types]
                picked_custom = _pick_from_chapters_weighted(
                    candidates=filtered_adv,
                    quota=s_target,
                    ch_quotas=ch_quotas,
                    weights_map=weights_map,
                    seen_ids=seen_ids,
                    seen_passages=seen_passages,
                    passage_groups=passage_groups,
                    prefer_advanced=True,
                    seen_counts=seen_counts,
                    seen_last_ts=seen_last_ts,
                    target_chapter_elos=target_chapter_elos,
                    target_exam=target_exam,
                    tier_counts=tier_counts,
                    tier_targets=tier_targets,
                    is_authentic_mock=is_authentic_mock,
                    seen_text_keys=seen_text_keys,
                )
                subj_selected.extend(picked_custom)
            else:
                if s_target == 18:
                    t_multi, t_num, t_comp, t_mat = 6, 6, 4, 2
                else:
                    t_multi = max(1, round(s_target * 0.33)) if s_target >= 3 else 1
                    t_num = max(1, round(s_target * 0.33)) if s_target >= 3 else (1 if s_target >= 2 else 0)
                    t_comp = max(2, round(s_target * 0.22)) if s_target >= 6 else 0
                    t_mat = max(1, s_target - (t_multi + t_num + t_comp)) if s_target >= 5 else 0
                    diff_sum = s_target - (t_multi + t_num + t_comp + t_mat)
                    if diff_sum > 0:
                        t_num += diff_sum

                # 1. Comprehension passages first (since passages come in pairs/triplets)
                picked_comp = _pick_from_chapters_weighted(
                    candidates=comp_pool,
                    quota=t_comp,
                    ch_quotas=ch_quotas,
                    weights_map=weights_map,
                    seen_ids=seen_ids,
                    seen_passages=seen_passages,
                    passage_groups=passage_groups,
                    prefer_advanced=True,
                    seen_counts=seen_counts,
                    seen_last_ts=seen_last_ts,
                    target_chapter_elos=target_chapter_elos,
                    target_exam=target_exam,
                    tier_counts=tier_counts,
                    tier_targets=tier_targets,
                    is_authentic_mock=is_authentic_mock,
                    seen_text_keys=seen_text_keys,
                )
                subj_selected.extend(picked_comp)

                # 2. Multiple Choice (One or More Than One Correct)
                picked_multi = _pick_from_chapters_weighted(
                    candidates=multi_pool,
                    quota=t_multi,
                    ch_quotas=ch_quotas,
                    weights_map=weights_map,
                    seen_ids=seen_ids,
                    seen_passages=seen_passages,
                    passage_groups=passage_groups,
                    prefer_advanced=True,
                    seen_counts=seen_counts,
                    seen_last_ts=seen_last_ts,
                    target_chapter_elos=target_chapter_elos,
                    target_exam=target_exam,
                    tier_counts=tier_counts,
                    tier_targets=tier_targets,
                    is_authentic_mock=is_authentic_mock,
                    seen_text_keys=seen_text_keys,
                )
                subj_selected.extend(picked_multi)

                # 3. Matrix Match
                picked_mat = _pick_from_chapters_weighted(
                    candidates=mat_pool,
                    quota=t_mat,
                    ch_quotas=ch_quotas,
                    weights_map=weights_map,
                    seen_ids=seen_ids,
                    seen_passages=seen_passages,
                    passage_groups=passage_groups,
                    prefer_advanced=True,
                    seen_counts=seen_counts,
                    seen_last_ts=seen_last_ts,
                    target_chapter_elos=target_chapter_elos,
                    target_exam=target_exam,
                    tier_counts=tier_counts,
                    tier_targets=tier_targets,
                    is_authentic_mock=is_authentic_mock,
                    seen_text_keys=seen_text_keys,
                )
                subj_selected.extend(picked_mat)

                # 4. Numerical Value (absorbs any shortfall from Multi/Comp/Matrix first)
                rem_for_num = max(t_num, s_target - len(subj_selected))
                # Cap numericals at ~45% of subject unless needed as final fallback so we don't flood with only numericals
                max_num_desired = max(t_num, round(s_target * 0.45))
                picked_num = _pick_from_chapters_weighted(
                    candidates=num_pool,
                    quota=min(rem_for_num, max_num_desired),
                    ch_quotas=ch_quotas,
                    weights_map=weights_map,
                    seen_ids=seen_ids,
                    seen_passages=seen_passages,
                    passage_groups=passage_groups,
                    prefer_advanced=True,
                    seen_counts=seen_counts,
                    seen_last_ts=seen_last_ts,
                    target_chapter_elos=target_chapter_elos,
                    target_exam=target_exam,
                    tier_counts=tier_counts,
                    tier_targets=tier_targets,
                    is_authentic_mock=is_authentic_mock,
                    seen_text_keys=seen_text_keys,
                )
                subj_selected.extend(picked_num)

            # 5. Chapter-Weighted Backfill to guarantee exact `s_target` per subject
            if len(subj_selected) < s_target:
                rem = s_target - len(subj_selected)
                # First try any remaining genuine non-numerical Advanced types (Multi, Matrix, Comp)
                adv_rem_pool = multi_pool + mat_pool + comp_pool
                picked_adv_rem = _pick_from_chapters_weighted(
                    candidates=adv_rem_pool,
                    quota=rem,
                    ch_quotas=ch_quotas,
                    weights_map=weights_map,
                    seen_ids=seen_ids,
                    seen_passages=seen_passages,
                    passage_groups=passage_groups,
                    prefer_advanced=True,
                    seen_counts=seen_counts,
                    seen_last_ts=seen_last_ts,
                    target_chapter_elos=target_chapter_elos,
                    target_exam=target_exam,
                    tier_counts=tier_counts,
                    tier_targets=tier_targets,
                    is_authentic_mock=is_authentic_mock,
                    seen_text_keys=seen_text_keys,
                )
                subj_selected.extend(picked_adv_rem)

            if len(subj_selected) < s_target:
                rem = s_target - len(subj_selected)
                # Next backfill with Hard/Medium Single Choice from the same subject following chapter weightages
                picked_scq_adv = _pick_from_chapters_weighted(
                    candidates=scq_adv_pool,
                    quota=rem,
                    ch_quotas=ch_quotas,
                    weights_map=weights_map,
                    seen_ids=seen_ids,
                    seen_passages=seen_passages,
                    passage_groups=passage_groups,
                    prefer_advanced=True,
                    seen_counts=seen_counts,
                    seen_last_ts=seen_last_ts,
                    target_chapter_elos=target_chapter_elos,
                    target_exam=target_exam,
                    tier_counts=tier_counts,
                    tier_targets=tier_targets,
                    is_authentic_mock=is_authentic_mock,
                    seen_text_keys=seen_text_keys,
                )
                subj_selected.extend(picked_scq_adv)

            if len(subj_selected) < s_target and s_pool_fallback:
                rem = s_target - len(subj_selected)
                picked_fb = _pick_from_chapters_weighted(
                    candidates=s_pool_fallback,
                    quota=rem,
                    ch_quotas=ch_quotas,
                    weights_map=weights_map,
                    seen_ids=seen_ids,
                    seen_passages=seen_passages,
                    passage_groups=passage_groups,
                    prefer_advanced=True,
                    seen_counts=seen_counts,
                    seen_last_ts=seen_last_ts,
                    target_chapter_elos=target_chapter_elos,
                    target_exam=target_exam,
                    tier_counts=tier_counts,
                    tier_targets=tier_targets,
                    is_authentic_mock=is_authentic_mock,
                    seen_text_keys=seen_text_keys,
                )
                subj_selected.extend(picked_fb)

            subj_selected = order_subject_questions_jee_advanced(subj_selected)

        final_questions.extend(subj_selected[:s_target])

    return final_questions
