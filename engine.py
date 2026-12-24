"""Family Feudin' - station-mode game engine (shared by every edition).

Each team plays alone: a countdown clock per question,
up to 3 strikes. A question ends on 3 strikes, when time runs out, or when every
answer is found. Remaining answers can then be revealed for no points.

Questions: every team's questions form one shared pool. When a team starts, it
draws the key's "roundSize" (default ROUND_SIZE, 7) random questions, at least
"featuredMin" (default SASHA_MIN, 3) of them about Sasha when the key has any,
preferring questions no team has played yet this game, so the whole pool gets used.
Rounds may repeat questions once the pool runs out of unplayed ones.
(Set "shuffle": false in the key to give each team its own listed questions instead.)

Scoring is in points, TV-show style: every question's board is worth exactly 100
points, split by its answers' share of the votes on that board (largest-remainder
rounding, so the board adds up to 100 and more votes never earns fewer points).
Cranberry sauce, 5 of the 15 votes on its board -> 33 points. The answer key keeps
the raw vote counts; points are worked out when a team starts. A team's score is
the total points it found.

No networking here; times are passed in as milliseconds, so it's easy to test.
"""
import copy
import random
import re

MAX_ANSWERS = 8
MAX_QUESTIONS = 5
MAX_TEAMS = 10
DEFAULT_SECONDS = 60
DEFAULT_STRIKES = 3
ROUND_SIZE = 7
SASHA_MIN = 3


# How an edition looks and what it's called. "skin" picks the colors in public/skins.css
# ("neighborhood" is the base look). Keys saved before editions had names get this one.
DEFAULT_EDITION = {"skin": "neighborhood", "title": "Neighborhood", "tagline": "Neighborhood Party Edition"}


class GameError(Exception):
    """An action that isn't allowed right now. The message is shown to the host."""


def round_half_up(num, den):
    """round(num / den) with .5 going up, in exact integer maths."""
    return (2 * num + den) // (2 * den) if den else 0


def clean_text(s, limit=200):
    return re.sub(r"\s+", " ", str(s or "")).strip()[:limit]


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:30] or "team"


# ------------------------------------------------------------ answer key
def normalize_question(q, where):
    if not isinstance(q, dict):
        raise GameError("%s is not valid" % where)
    text = clean_text(q.get("text"), 300)
    if not text:
        raise GameError("%s has no question text" % where)
    answers = []
    for j, a in enumerate(q.get("answers") or []):
        if not isinstance(a, dict):
            continue
        atext = clean_text(a.get("text"), 80)
        if not atext:
            continue
        try:
            votes = int(a.get("votes", 0))
        except (TypeError, ValueError):
            raise GameError('%s, "%s": votes must be a whole number' % (where, atext))
        if votes < 1:
            raise GameError('%s, "%s": needs at least 1 vote' % (where, atext))
        item = {"text": atext, "votes": votes, "_o": j}
        acc = clean_text(a.get("accept"), 160)
        if acc:
            item["accept"] = acc
        answers.append(item)
    if not answers:
        raise GameError("%s needs at least one answer" % where)
    if len(answers) > MAX_ANSWERS:
        raise GameError("%s has %d answers; the board holds %d" % (where, len(answers), MAX_ANSWERS))
    answers.sort(key=lambda a: (-a["votes"], a["_o"]))  # rank: most votes first
    for a in answers:
        del a["_o"]
    out = {"text": text, "answers": answers}
    cat = clean_text(q.get("category"), 60)
    if cat:
        out["category"] = cat
    return out


def normalize_edition(raw):
    if raw is None:
        return dict(DEFAULT_EDITION)
    if not isinstance(raw, dict):
        raise GameError("Edition must be an object")
    out = {"skin": clean_text(raw.get("skin"), 40) or DEFAULT_EDITION["skin"],
           "title": clean_text(raw.get("title"), 30) or DEFAULT_EDITION["title"],
           "tagline": clean_text(raw.get("tagline"), 40) or DEFAULT_EDITION["tagline"]}
    if not re.fullmatch(r"[a-z0-9-]+", out["skin"]):
        raise GameError("Edition skin may only use a-z, 0-9 and dashes")
    return out


def normalize_key(raw):
    """Validate the whole answer key: survey size, clock, and each team's questions."""
    if not isinstance(raw, dict):
        raise GameError("Answer key must be an object")
    try:
        survey = int(raw.get("surveySize", 0))
        seconds = int(raw.get("seconds", DEFAULT_SECONDS))
        strikes = int(raw.get("strikes", DEFAULT_STRIKES))
    except (TypeError, ValueError):
        raise GameError("Survey size, seconds and strikes must be whole numbers")
    if not 1 <= survey <= 10000:
        raise GameError("Survey size must be at least 1 (how many people answered the survey)")
    if not 10 <= seconds <= 600:
        raise GameError("Clock must be 10 to 600 seconds")
    if not 1 <= strikes <= 9:
        raise GameError("Strikes must be 1 to 9")
    try:
        round_size = int(raw.get("roundSize", ROUND_SIZE))
        featured_min = int(raw.get("featuredMin", SASHA_MIN))
    except (TypeError, ValueError):
        raise GameError("Questions per team must be a whole number")
    if not 1 <= round_size <= 20:
        raise GameError("Questions per team must be 1 to 20")
    if not 0 <= featured_min <= 20:
        raise GameError("Featured questions per team must be 0 to 20")
    teams_in = raw.get("teams")
    if not isinstance(teams_in, list) or not teams_in:
        raise GameError("Add at least one team")
    if len(teams_in) > MAX_TEAMS:
        raise GameError("At most %d teams" % MAX_TEAMS)
    teams, ids, names = [], set(), set()
    for ti, t in enumerate(teams_in):
        if not isinstance(t, dict):
            raise GameError("Team %d is not valid" % (ti + 1))
        name = clean_text(t.get("name"), 40)
        if not name:
            raise GameError("Team %d needs a name" % (ti + 1))
        if name.lower() in names:
            raise GameError('Two teams are called "%s"' % name)
        names.add(name.lower())
        tid = clean_text(t.get("id"), 40) or slug(name)
        base, n = tid, 2
        while tid in ids:
            tid = "%s-%d" % (base, n)
            n += 1
        ids.add(tid)
        qs = t.get("questions") or []
        if not qs:
            raise GameError("%s needs at least one question" % name)
        if len(qs) > MAX_QUESTIONS:
            raise GameError("%s has %d questions; max %d" % (name, len(qs), MAX_QUESTIONS))
        questions = [normalize_question(q, "%s Q%d" % (name, qi + 1)) for qi, q in enumerate(qs)]
        for q in questions:
            if sum(a["votes"] for a in q["answers"]) > survey:
                raise GameError('%s: "%s" has more votes than people surveyed (%d)' % (name, q["text"][:40], survey))
        teams.append({"id": tid, "name": name, "questions": questions})
    out = {"surveySize": survey, "seconds": seconds, "strikes": strikes, "teams": teams,
           "shuffle": raw.get("shuffle", True) is not False,
           "roundSize": round_size, "featuredMin": featured_min,
           # True when the key's "votes" are already game points (each board adds up to 100).
           "votesArePoints": raw.get("votesArePoints") is True,
           "edition": normalize_edition(raw.get("edition"))}
    return out


def team_max(questions):
    return BOARD_POINTS * len(questions)


BOARD_POINTS = 100


def board_points(votes, total=BOARD_POINTS):
    """Split `total` points across answers in proportion to their votes.

    `votes` is in rank order (most votes first). Each answer gets the whole part of
    its share; the points left over go to the biggest fractions, ties to the higher
    rank. The result always adds up to `total`, and an answer never gets fewer
    points than one ranked below it with fewer votes.
    """
    n = sum(votes)
    if n <= 0:
        return [0] * len(votes)
    base = [total * v // n for v in votes]
    left = total - sum(base)
    order = sorted(range(len(votes)), key=lambda i: (-(total * votes[i] % n), i))
    for i in order[:left]:
        base[i] += 1
    return base


def score_question(q):
    """Give each answer of a (ranked) question its share of the 100-point board."""
    for a, p in zip(q["answers"], board_points([a["votes"] for a in q["answers"]])):
        a["points"] = p
    return q


def pts(a):
    return a.get("points", a["votes"])


def q_points(q):
    return sum(pts(a) for a in q["answers"])


def is_sasha(q):
    """A question about Sasha (or her family, e.g. Blaze): by category, or Sasha named in it."""
    return "sasha" in (q.get("category") or "").lower() or "sasha" in q["text"].lower()


def question_pool(key):
    """Every question in the key once (the same text under two teams counts once)."""
    pool, seen = [], set()
    for t in key["teams"]:
        for q in t["questions"]:
            if q["text"].lower() not in seen:
                seen.add(q["text"].lower())
                pool.append(q)
    return pool


def pick_round(key, used, rng=None, size=ROUND_SIZE, sasha_min=SASHA_MIN):
    """Draw one team's questions: `size` at random, at least `sasha_min` about Sasha.
    Questions whose text is not in `used` (not yet played this game) are taken first."""
    rng = rng or random.SystemRandom()
    used = {u.lower() for u in used}

    def draw(cands, n):
        fresh = [q for q in cands if q["text"].lower() not in used]
        old = [q for q in cands if q["text"].lower() in used]
        rng.shuffle(fresh)
        rng.shuffle(old)
        return (fresh + old)[:max(0, n)]

    pool = question_pool(key)
    sasha = draw([q for q in pool if is_sasha(q)], min(sasha_min, size))
    # Fill the rest from unplayed non-Sasha questions first, then unplayed Sasha, then used ones.
    left = [q for q in pool if q not in sasha]
    tiers = [[q for q in left if q["text"].lower() not in used and not is_sasha(q)],
             [q for q in left if q["text"].lower() not in used and is_sasha(q)],
             [q for q in left if q["text"].lower() in used and not is_sasha(q)],
             [q for q in left if q["text"].lower() in used and is_sasha(q)]]
    rest = []
    for tier in tiers:
        rng.shuffle(tier)
        rest += tier
    rest = rest[:max(0, size - len(sasha))]
    picked = sasha + rest
    rng.shuffle(picked)
    return picked


# ----------------------------------------------------------------- state
def new_state():
    return {
        "phase": "idle",   # idle (leaderboard) | playing | final (score reveal)
        "run": None,       # the team currently at the station
        "results": {},     # teamId -> finished result
        "used": [],        # question texts already played this game (so every question gets a turn)
        "flash": {"id": 0, "kind": None, "n": 0},
    }


def _flash(state, kind, n=0):
    state["flash"] = {"id": state["flash"]["id"] + 1, "kind": kind, "n": n}


def _new_q(run, i):
    run["qi"] = i
    run["q"] = {"phase": "ready", "remaining": run["seconds"] * 1000, "deadline": None,
                "strikes": 0, "found": [], "shown": [], "late": [], "end": None}


def run_votes(run):
    """Votes found so far, per question (current question included)."""
    out = []
    for i, q in enumerate(run["questions"]):
        if i < run["qi"]:
            out.append(run["done"][i]["votes"])
        elif i == run["qi"]:
            out.append(sum(pts(q["answers"][k]) for k in run["q"]["found"]))
        else:
            out.append(0)
    return out


def run_score(run):
    return sum(run_votes(run))


def remaining_ms(run, now):
    q = run["q"]
    if q["phase"] == "live":
        return max(0, q["deadline"] - now)
    return max(0, q["remaining"])


def _end_q(state, reason, now):
    q = state["run"]["q"]
    if q["phase"] == "live":
        q["remaining"] = max(0, q["deadline"] - now)
    q["phase"] = "over"
    q["deadline"] = None
    q["end"] = reason
    _flash(state, {"time": "timeup", "strikes": "strikesout", "all": "cleared", "host": "ended"}[reason])


def tick(state, now):
    """Called often by the server. Ends the question when the clock runs out."""
    run = state["run"]
    if run and state["phase"] == "playing" and run["q"]["phase"] == "live" and now >= run["q"]["deadline"]:
        run["q"]["remaining"] = 0
        _end_q(state, "time", now)
        return True
    return False


def _team(key, tid):
    t = next((t for t in key["teams"] if t["id"] == tid), None)
    if t is None:
        raise GameError("No such team")
    return t


def _release(state, texts, keep=()):
    """Mark questions as unplayed again (unless another finished team played them)."""
    held = {t.lower() for t in keep}
    for r in state["results"].values():
        held.update(qq["text"].lower() for qq in r.get("questions", []))
    drop = {t.lower() for t in texts} - held
    state["used"] = [u for u in state.get("used", []) if u.lower() not in drop]


def apply(state, key, action, p, now, rng=None):
    if p is None:
        p = {}
    if not isinstance(p, dict):
        raise GameError("Bad request")
    tick(state, now)  # a clock that already ran out must not accept a late action
    run = state["run"]

    if action == "start_team":
        if state["phase"] != "idle":
            raise GameError("Another team is still playing - finish it first")
        t = _team(key, str(p.get("team")))
        if t["id"] in state["results"]:
            raise GameError("%s already played. Use Reset to let them play again." % t["name"])
        used = state.setdefault("used", [])
        src = (pick_round(key, used, rng, size=key.get("roundSize", ROUND_SIZE),
                          sasha_min=key.get("featuredMin", SASHA_MIN))
               if key.get("shuffle", True) else t["questions"])
        qs = copy.deepcopy(src)  # later edits to the key don't change a running game
        for qq in qs:
            score_question(qq)
        used.extend(q["text"] for q in qs if q["text"] not in used)
        state["run"] = run = {"team": t["id"], "name": t["name"], "questions": qs, "done": [],
                              "max": sum(q_points(q) for q in qs), "seconds": key["seconds"], "strikesMax": key["strikes"],
                              "survey": key["surveySize"], "lastGain": 0}
        _new_q(run, 0)
        state["phase"] = "playing"
        _flash(state, "newteam")
        return

    if action == "reset_team":
        if state["phase"] != "idle":
            raise GameError("Finish the current team first")
        tid = str(p.get("team"))
        if tid not in state["results"]:
            raise GameError("That team hasn't played yet")
        gone = state["results"].pop(tid)
        _release(state, [qq["text"] for qq in gone.get("questions", [])])
        return

    if action == "new_game":  # allowed any time, even mid-team: the host confirms on the phone first
        fid = state["flash"]["id"]
        state.clear()
        state.update(new_state())
        state["flash"]["id"] = fid + 1
        return

    if action == "finish_team":
        if state["phase"] != "final":
            raise GameError("The team hasn't finished yet")
        state["run"] = None
        state["phase"] = "idle"
        _flash(state, "leaderboard")
        return

    if action == "abandon_team":
        if state["phase"] != "playing":
            raise GameError("No team is playing")
        state["results"].pop(run["team"], None)
        played = run["qi"] + (0 if run["q"]["phase"] == "ready" else 1)
        _release(state, [qq["text"] for qq in run["questions"][played:]])
        state["run"] = None
        state["phase"] = "idle"
        return

    if state["phase"] != "playing":
        raise GameError("No question in progress")
    q = run["q"]
    ph = q["phase"]

    if action == "start_clock":
        if ph != "ready":
            raise GameError("The clock already started")
        q["phase"] = "live"
        q["deadline"] = now + q["remaining"]
        _flash(state, "go")

    elif action == "pause":
        if ph != "live":
            raise GameError("The clock isn't running")
        q["remaining"] = max(0, q["deadline"] - now)
        q["deadline"] = None
        q["phase"] = "paused"

    elif action == "resume":
        if ph != "paused":
            raise GameError("The clock isn't paused")
        q["phase"] = "live"
        q["deadline"] = now + q["remaining"]

    elif action == "reveal":
        try:
            i = int(p.get("index"))
        except (TypeError, ValueError):
            raise GameError("Pick an answer")
        answers = run["questions"][run["qi"]]["answers"]
        if not 0 <= i < len(answers):
            raise GameError("No such answer")
        if i in q["found"] or i in q["shown"]:
            raise GameError('"%s" is already on the board' % answers[i]["text"])
        if ph == "ready":
            raise GameError("Start the clock first")
        if ph == "over" and q["end"] == "time" and "credit" not in p:
            raise GameError("Time's up. Tap the answer again to choose whether it counts.")
        credit = ph in ("live", "paused") or (ph == "over" and bool(p.get("credit")) and q["end"] == "time")
        if credit:
            before = run_score(run)
            q["found"].append(i)
            if ph == "over":
                q["late"].append(i)  # said before the buzzer, tapped just after it
            run["lastGain"] = run_score(run) - before
            _flash(state, "reveal", i)
            if len(q["found"]) == len(answers) and ph != "over":
                _end_q(state, "all", now)
        else:
            q["shown"].append(i)  # reveal for fun: no points
            _flash(state, "show", i)

    elif action == "reveal_rest":
        if ph != "over":
            raise GameError("Finish the question first")
        n = len(run["questions"][run["qi"]]["answers"])
        q["shown"] = [i for i in range(n) if i not in q["found"]]
        _flash(state, "showall")

    elif action == "wrong":
        if ph not in ("live", "paused"):
            raise GameError("Start the clock first" if ph == "ready" else "This question is over")
        q["strikes"] += 1
        _flash(state, "strike", q["strikes"])
        if q["strikes"] >= run["strikesMax"]:
            _end_q(state, "strikes", now)
            state["flash"]["n"] = q["strikes"]

    elif action == "end_question":
        if ph == "over":
            raise GameError("This question is already over")
        _end_q(state, "host", now)

    elif action == "next_question":
        if ph != "over":
            raise GameError("Finish this question first")
        answers = run["questions"][run["qi"]]["answers"]
        run["done"].append({"votes": sum(pts(answers[k]) for k in q["found"]),
                            "max": sum(pts(a) for a in answers),
                            "found": list(q["found"]), "strikes": q["strikes"], "end": q["end"]})
        run["lastGain"] = 0
        if run["qi"] + 1 < len(run["questions"]):
            _new_q(run, run["qi"] + 1)
            _flash(state, "nextq", run["qi"])
        else:
            votes = sum(d["votes"] for d in run["done"])
            state["results"][run["team"]] = {
                "name": run["name"], "votes": votes, "max": run["max"],
                "score": votes,
                "questions": [{"text": qq["text"], "category": qq.get("category"), "votes": d["votes"],
                               "max": d["max"], "strikes": d["strikes"]}
                              for qq, d in zip(run["questions"], run["done"])],
                "order": max([r["order"] for r in state["results"].values()] + [0]) + 1,
            }
            state["phase"] = "final"
            _flash(state, "final")
    else:
        raise GameError("Unknown action")


# ---------------------------------------------------------------- ranking
def leaderboard(state, key):
    """Finished teams by score (ties share a rank), then everyone still to play."""
    done = sorted(state["results"].items(), key=lambda x: (-x[1]["score"], x[1]["order"]))
    rows, last, rank = [], None, 0
    for i, (tid, r) in enumerate(done):
        if r["score"] != last:
            rank, last = i + 1, r["score"]
        rows.append({"team": tid, "name": r["name"], "score": r["score"], "rank": rank, "status": "done"})
    playing = state["run"]["team"] if state["run"] and state["phase"] == "playing" else None
    for t in key["teams"]:
        if t["id"] not in state["results"]:
            rows.append({"team": t["id"], "name": t["name"], "score": None, "rank": None,
                         "status": "playing" if t["id"] == playing else "waiting"})
    return rows


# ------------------------------------------------------------------ views
def board_view(state, key, now):
    """What the TV may know: never an unrevealed answer, never another team's questions."""
    v = {"phase": state["phase"], "flash": state["flash"], "leaderboard": leaderboard(state, key),
         "edition": key.get("edition", DEFAULT_EDITION), "teamsTotal": len(key["teams"]), "seconds": key["seconds"], "run": None}
    run = state["run"]
    if run:
        qd = run["questions"][run["qi"]]
        q = run["q"]
        votes = run_votes(run)
        r = v["run"] = {
            "team": run["team"], "name": run["name"], "qi": run["qi"], "qCount": len(run["questions"]),
            "question": qd["text"], "category": qd.get("category"), "answerCount": len(qd["answers"]),
            "qphase": q["phase"], "end": q["end"], "remainingMs": remaining_ms(run, now),
            "seconds": run["seconds"], "strikes": q["strikes"], "strikesMax": run["strikesMax"],
            "score": run_score(run), "lastGain": run["lastGain"], "survey": run["survey"],
            "votes": sum(votes), "max": run["max"],
            "pips": [{"votes": votes[i], "max": q_points(qq),
                      "state": "done" if i < run["qi"] else "now",
                      "category": qq.get("category")} if i <= run["qi"] else {"state": "todo"}
                     for i, qq in enumerate(run["questions"])],
            "answers": [],
        }
        for i, src in enumerate(qd["answers"]):
            st = "found" if i in q["found"] else "shown" if i in q["shown"] else "hidden"
            a = {"n": i + 1, "state": st}
            if st != "hidden":
                a["text"] = src["text"]
                a["points"] = pts(src)
            r["answers"].append(a)
        if state["phase"] == "final":
            v["result"] = state["results"].get(run["team"])
    return v


def host_view(state, key, now):
    v = board_view(state, key, now)
    run = state["run"]
    if run:
        q = run["q"]
        for i, a in enumerate(v["run"]["answers"]):
            src = run["questions"][run["qi"]]["answers"][i]
            a.update({"text": src["text"], "votes": src["votes"], "accept": src.get("accept", ""),
                      "points": pts(src), "late": i in q["late"]})
    shuffle = key.get("shuffle", True)
    pool = question_pool(key)
    v["teams"] = [{"id": t["id"], "name": t["name"],
                   "questions": min(key.get("roundSize", ROUND_SIZE), len(pool)) if shuffle else len(t["questions"]),
                   "max": None if shuffle else team_max(t["questions"]),
                   "played": t["id"] in state["results"]} for t in key["teams"]]
    v["pool"] = {"total": len(pool), "sasha": sum(1 for q in pool if is_sasha(q)),
                 "unplayed": sum(1 for q in pool if q["text"].lower() not in {u.lower() for u in state.get("used", [])}),
                 "shuffle": shuffle, "roundSize": key.get("roundSize", ROUND_SIZE),
                 "sashaMin": key.get("featuredMin", SASHA_MIN)}
    v["results"] = state["results"]
    v["key"] = {"surveySize": key["surveySize"], "seconds": key["seconds"], "strikes": key["strikes"],
                "votesArePoints": key.get("votesArePoints", False)}
    return v


def buzz_open(state):
    """Station mode has no face-off, so buzzers never decide anything (test presses only)."""
    return False


def snapshot(state):
    return copy.deepcopy(state)
