"""Run from the project folder:  python3 -m unittest discover -s tests"""
import json
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import engine as E  # noqa: E402

# Rule tests use the Sasha's Sweet 16 key (it has Sasha questions, Team Blaze, etc.).
with open(os.path.join(ROOT, "data", "editions", "sasha-sweet16.json"), encoding="utf-8") as f:
    RAW_KEY = json.load(f)
with open(os.path.join(ROOT, "data", "answer_key.json"), encoding="utf-8") as f:
    LIVE_KEY = json.load(f)
SHUFFLED = E.normalize_key(RAW_KEY)                    # how the party runs: random rounds
# Fixed rounds (each team's first 3 questions, the Director Guide set) so play tests are predictable.
KEY = E.normalize_key(dict(RAW_KEY, shuffle=False,
                           teams=[dict(t, questions=t["questions"][:3]) for t in RAW_KEY["teams"]]))
BLAZE = "team-blaze"
T0 = 1_000_000  # a fake "now" in ms


def game():
    return E.new_state()


def act(s, action, now=T0, **p):
    E.apply(s, KEY, action, p, now)
    return s


def started(team=BLAZE):
    s = act(game(), "start_team", team=team)
    act(s, "start_clock")
    return s


class BoardPoints(unittest.TestCase):
    def test_every_question_in_key_sums_to_100(self):
        for t in KEY["teams"]:
            for q in t["questions"]:
                pts = E.board_points([a["votes"] for a in q["answers"]])
                self.assertEqual(sum(pts), 100, q["text"])

    def test_rank_order_preserved(self):
        """More votes never earns fewer points, on every board in the key and on awkward splits."""
        cases = [[a["votes"] for a in q["answers"]] for t in KEY["teams"] for q in t["questions"]]
        cases += [[1] * 7, [2, 2, 2], [5, 4, 4, 2], [99, 1], [1, 1, 1, 1, 1, 1, 1, 1], [3, 3, 1]]
        for v in cases:
            p = E.board_points(v)
            self.assertEqual(sum(p), 100, v)
            for i in range(len(v) - 1):
                self.assertGreaterEqual(p[i], p[i + 1], v)
                if v[i] > v[i + 1]:
                    self.assertGreater(p[i], p[i + 1], v)

    def test_largest_remainder_examples(self):
        self.assertEqual(E.board_points([5, 4, 4, 2]), [33, 27, 27, 13])   # 33.3, 26.7, 26.7, 13.3
        self.assertEqual(E.board_points([2, 2, 2]), [34, 33, 33])          # leftover point goes to the top answer
        self.assertEqual(E.board_points([3]), [100])
        self.assertEqual(E.board_points([1, 1]), [50, 50])
        self.assertEqual(E.board_points([15, 2, 2]), [79, 11, 10])         # 78.9, 10.5, 10.5

    def test_board_shows_scaled_points(self):
        s = started()
        act(s, "reveal", index=0)
        act(s, "end_question")
        act(s, "reveal_rest")
        board = E.board_view(s, KEY, T0)["run"]
        self.assertEqual([a["points"] for a in board["answers"]], [33, 27, 27, 13])
        self.assertEqual(board["pips"][0]["max"], 100)
        self.assertEqual(board["max"], 300)
        host = E.host_view(s, KEY, T0)["run"]
        self.assertEqual([(a["points"], a["votes"]) for a in host["answers"]], [(33, 5), (27, 4), (27, 4), (13, 2)])

    def test_key_keeps_raw_votes(self):
        s = started()
        self.assertNotIn("points", KEY["teams"][0]["questions"][0]["answers"][0])
        self.assertEqual(s["run"]["questions"][0]["answers"][0]["votes"], 5)

    def test_fixed_order_max_is_100_per_question(self):
        s = act(game(), "start_team", team=BLAZE)
        self.assertEqual(s["run"]["max"], 300)
        self.assertIsNone(next(t for t in E.host_view(E.new_state(), SHUFFLED, T0)["teams"])["max"])


class AnswerKey(unittest.TestCase):
    def test_matches_director_guide_totals(self):
        maxes = {t["name"]: E.team_max(t["questions"]) for t in KEY["teams"]}
        self.assertEqual(maxes, {"Team Blaze": 300, "Team Tzatziki Sauce": 300, "Team Malcolm Todd": 300,
                                 "Team Anime": 300, "Team ASMR": 300})  # 3 boards x 100 points
        self.assertEqual([len(t["questions"]) for t in KEY["teams"]], [3, 3, 3, 3, 3])
        self.assertEqual(KEY["surveySize"], 22)

    def test_answers_ranked_by_votes(self):
        for t in KEY["teams"]:
            for q in t["questions"]:
                v = [a["votes"] for a in q["answers"]]
                self.assertEqual(v, sorted(v, reverse=True), q["text"])

    def test_rounding_matches_guide(self):
        self.assertEqual(E.round_half_up(100 * 35, 46), 76)   # the guide's worked example
        self.assertEqual(E.round_half_up(100 * 12, 22), 55)   # 54.5 -> 55 (halves go up)
        self.assertEqual(E.round_half_up(100 * 5, 22), 23)
        self.assertEqual(E.round_half_up(100 * 46, 46), 100)

    def test_validation(self):
        bad = [
            {"surveySize": 0, "teams": [{"name": "A", "questions": [{"text": "Q", "answers": [{"text": "a", "votes": 1}]}]}]},
            {"surveySize": 5, "teams": []},
            {"surveySize": 5, "teams": [{"name": "A", "questions": []}]},
            {"surveySize": 5, "teams": [{"name": "A", "questions": [{"text": "Q", "answers": [{"text": "a", "votes": 9}]}]}]},
            {"surveySize": 5, "teams": [{"name": "A", "questions": [{"text": "Q", "answers": [{"text": "a", "votes": 1}]}]},
                                        {"name": "a", "questions": [{"text": "Q", "answers": [{"text": "a", "votes": 1}]}]}]},
            {"surveySize": 5, "teams": [{"name": "A", "questions": [{"text": "Q", "answers": [{"text": "a", "votes": 0}]}]}]},
        ]
        for b in bad:
            with self.assertRaises(E.GameError, msg=str(b)):
                E.normalize_key(b)


class Clock(unittest.TestCase):
    def test_ready_until_started(self):
        s = act(game(), "start_team", team=BLAZE)
        self.assertEqual(s["run"]["q"]["phase"], "ready")
        with self.assertRaises(E.GameError):
            act(s, "reveal", index=0)
        with self.assertRaises(E.GameError):
            act(s, "wrong")
        self.assertEqual(E.board_view(s, KEY, T0 + 5000)["run"]["remainingMs"], 60000, "clock doesn't run before Start")

    def test_countdown_pause_resume(self):
        s = started()
        self.assertEqual(E.board_view(s, KEY, T0 + 15000)["run"]["remainingMs"], 45000)
        act(s, "pause", now=T0 + 20000)
        self.assertEqual(E.board_view(s, KEY, T0 + 99000)["run"]["remainingMs"], 40000, "paused clock holds")
        act(s, "resume", now=T0 + 99000)
        self.assertEqual(E.board_view(s, KEY, T0 + 109000)["run"]["remainingMs"], 30000)

    def test_time_runs_out(self):
        s = started()
        self.assertFalse(E.tick(s, T0 + 59999))
        self.assertTrue(E.tick(s, T0 + 60000))
        q = s["run"]["q"]
        self.assertEqual((q["phase"], q["end"]), ("over", "time"))
        self.assertEqual(s["flash"]["kind"], "timeup")

    def test_late_action_after_expiry_is_refused(self):
        s = started()
        with self.assertRaises(E.GameError):
            act(s, "wrong", now=T0 + 61000)  # server ticks first; question is over

    def test_reveal_at_buzzer_keeps_answer_hidden_until_adjudicated(self):
        before = started()
        act(before, "reveal", now=T0 + 59999, index=0)
        self.assertEqual(before["run"]["q"]["found"], [0])

        for delay in (0, 1):
            for credit in (True, False):
                with self.subTest(delay=delay, credit=credit):
                    s = started()
                    now = T0 + 60000 + delay
                    with self.assertRaisesRegex(E.GameError, "Tap the answer again"):
                        act(s, "reveal", now=now, index=0)
                    q = s["run"]["q"]
                    self.assertEqual((q["phase"], q["end"]), ("over", "time"))
                    self.assertEqual(s["flash"]["kind"], "timeup")
                    self.assertEqual(E.board_view(s, KEY, now)["run"]["answers"][0]["state"], "hidden")
                    act(s, "reveal", now=now, index=0, credit=credit)
                    self.assertEqual(q["found"], [0] if credit else [])
                    self.assertEqual(q["late"], [0] if credit else [])
                    self.assertEqual(q["shown"], [] if credit else [0])
                    self.assertEqual(E.run_score(s["run"]), 33 if credit else 0)

    def test_late_credit_only_after_time_up(self):
        s = started()
        E.tick(s, T0 + 60000)
        act(s, "reveal", now=T0 + 61000, index=0, credit=True)
        self.assertIn(0, s["run"]["q"]["found"])
        self.assertIn(0, s["run"]["q"]["late"])
        self.assertEqual(s["run"]["lastGain"], 33)  # 5 of the 15 votes on a 100-point board -> 33 points


class Play(unittest.TestCase):
    def test_correct_answers_score_live(self):
        s = started()
        act(s, "reveal", index=0)  # Cranberry sauce 5 votes
        v = E.board_view(s, KEY, T0)["run"]
        self.assertEqual(v["score"], 33)
        self.assertEqual(v["answers"][0], {"n": 1, "state": "found", "text": "Cranberry sauce", "points": 33})
        self.assertEqual(v["answers"][1], {"n": 2, "state": "hidden"})

    def test_three_strikes_ends_question(self):
        s = started()
        act(s, "wrong"); act(s, "wrong")
        self.assertEqual(s["run"]["q"]["phase"], "live")
        act(s, "wrong")
        self.assertEqual((s["run"]["q"]["phase"], s["run"]["q"]["end"]), ("over", "strikes"))
        self.assertEqual(s["flash"]["kind"], "strikesout")
        with self.assertRaises(E.GameError):
            act(s, "wrong")

    def test_finding_everything_ends_question(self):
        s = started()
        for i in range(4):
            act(s, "reveal", index=i)
        self.assertEqual(s["run"]["q"]["end"], "all")

    def test_repeat_answer_cannot_score_twice(self):
        s = started()
        act(s, "reveal", index=0)
        with self.assertRaises(E.GameError):
            act(s, "reveal", index=0)

    def test_reveal_rest_scores_nothing(self):
        s = started()
        act(s, "reveal", index=0)
        act(s, "end_question")
        act(s, "reveal", index=1)  # host reveals for fun after the question
        act(s, "reveal_rest")
        r = E.board_view(s, KEY, T0)["run"]
        self.assertEqual(r["score"], 33)
        self.assertEqual([a["state"] for a in r["answers"]], ["found", "shown", "shown", "shown"])

    def test_no_late_credit_after_strikes(self):
        s = started()
        for _ in range(3):
            act(s, "wrong")
        act(s, "reveal", index=0, credit=True)  # credit ignored: question ended on strikes
        self.assertEqual(s["run"]["q"]["found"], [])

    def test_guide_example_full_team(self):
        """Blaze finds 35 of 46 survey votes -> 228 of 300 points (every board is worth 100)."""
        s = started()
        for i in range(4):                      # Q1: all 15 votes = 100 points
            act(s, "reveal", index=i)
        act(s, "next_question"); act(s, "start_clock")
        for i in (0, 1, 2, 4):                  # Q2: 23+18+18+12 = 71 of 100
            act(s, "reveal", index=i)
        act(s, "end_question"); act(s, "next_question"); act(s, "start_clock")
        act(s, "reveal", index=0)               # Q3: 8 of 14 votes = 57
        for _ in range(3):
            act(s, "wrong")
        act(s, "next_question")
        self.assertEqual(s["phase"], "final")
        r = s["results"][BLAZE]
        self.assertEqual((r["votes"], r["max"], r["score"]), (228, 300, 228))
        self.assertEqual([q["votes"] for q in r["questions"]], [100, 71, 57])
        self.assertEqual([q["max"] for q in r["questions"]], [100, 100, 100])
        act(s, "finish_team")
        self.assertEqual(s["phase"], "idle")


class Station(unittest.TestCase):
    def play_team(self, s, team, found_per_q):
        act(s, "start_team", team=team)
        for idxs in found_per_q:
            act(s, "start_clock")
            for i in idxs:
                act(s, "reveal", index=i)
            if s["run"]["q"]["phase"] != "over":
                act(s, "end_question")
            act(s, "next_question")
        act(s, "finish_team")

    def test_leaderboard_ranks_and_ties(self):
        s = game()
        self.play_team(s, "team-blaze", [[0], [0], []])          # 33 + 23 = 56 points
        self.play_team(s, "team-asmr", [[0], [], []])            # 23
        self.play_team(s, "team-anime", [[], [], [3]])           # 15
        self.play_team(s, "team-malcolm-todd", [[0], [], []])    # 37
        lb = E.leaderboard(s, KEY)
        self.assertEqual([(r["name"], r["score"], r["rank"]) for r in lb[:4]],
                         [("Team Blaze", 56, 1), ("Team Malcolm Todd", 37, 2), ("Team ASMR", 23, 3), ("Team Anime", 15, 4)])
        self.assertEqual(lb[4]["status"], "waiting")

    def test_shared_rank_on_tie(self):
        s = game()
        self.play_team(s, "team-malcolm-todd", [[0], [], []])     # 4 of 11 votes -> 37
        self.play_team(s, "team-asmr", [[], [0], []])             # 4 of 11 votes -> 37
        lb = E.leaderboard(s, KEY)
        self.assertEqual([(r["score"], r["rank"]) for r in lb[:2]], [(37, 1), (37, 1)])

    def test_team_plays_once_unless_reset(self):
        s = game()
        self.play_team(s, BLAZE, [[0], [], []])
        with self.assertRaises(E.GameError):
            act(s, "start_team", team=BLAZE)
        act(s, "reset_team", team=BLAZE)
        act(s, "start_team", team=BLAZE)

    def test_one_team_at_a_time(self):
        s = act(game(), "start_team", team=BLAZE)
        with self.assertRaises(E.GameError):
            act(s, "start_team", team="team-asmr")

    def test_abandon_discards_partial(self):
        s = started()
        act(s, "reveal", index=0)
        act(s, "abandon_team")
        self.assertEqual((s["phase"], s["results"]), ("idle", {}))

    def test_board_never_leaks(self):
        s = started()
        v = E.board_view(s, KEY, T0)
        text = json.dumps(v)
        self.assertNotIn("Turkey", text, "unrevealed answer")
        self.assertNotIn("votes\": 4", text)
        self.assertNotIn("phone were taken away", text, "this team's next question")
        self.assertNotIn("Leave early", text, "another team's answers")
        self.assertNotIn("Thanksgiving dinner", text, "another team's question")

    def test_key_edits_do_not_change_running_team(self):
        s = started()
        key2 = json.loads(json.dumps(KEY))
        key2["teams"][0]["questions"][0]["answers"][0]["votes"] = 1
        E.apply(s, key2, "reveal", {"index": 0}, T0)
        self.assertEqual(s["run"]["lastGain"], 33, "uses the snapshot taken at start")

    def test_new_game_works_mid_team(self):
        s = started()
        act(s, "reveal", index=0)
        act(s, "new_game")
        self.assertEqual((s["phase"], s["run"], s["results"]), ("idle", None, {}))

    def test_new_game(self):
        s = game()
        self.play_team(s, BLAZE, [[0], [], []])
        act(s, "new_game")
        self.assertEqual(s["results"], {})


class RandomRounds(unittest.TestCase):
    def start(self, s, team, seed):
        E.apply(s, SHUFFLED, "start_team", {"team": team}, T0, rng=random.Random(seed))
        return s["run"]["questions"]

    def finish(self, s):
        while True:
            E.apply(s, SHUFFLED, "start_clock", {}, T0)
            E.apply(s, SHUFFLED, "end_question", {}, T0)
            E.apply(s, SHUFFLED, "next_question", {}, T0)
            if s["phase"] == "final":
                break
        E.apply(s, SHUFFLED, "finish_team", {}, T0)

    def test_random_by_default(self):
        self.assertTrue(SHUFFLED["shuffle"])

    def test_round_is_seven_with_three_about_sasha(self):
        for seed in range(50):
            qs = self.start(E.new_state(), BLAZE, seed)
            self.assertEqual(len(qs), 7)
            self.assertEqual(len({q["text"] for q in qs}), 7, "no repeats inside a round")
            self.assertGreaterEqual(sum(E.is_sasha(q) for q in qs), 3)

    def test_order_is_random(self):
        orders = {tuple(q["text"] for q in self.start(E.new_state(), BLAZE, seed)) for seed in range(10)}
        self.assertGreater(len(orders), 1)

    def test_every_question_gets_used(self):
        pool = {q["text"] for q in E.question_pool(SHUFFLED)}
        for seed in range(20):
            s, seen = E.new_state(), set()
            for team in ("team-blaze", "team-tzatziki-sauce", "team-malcolm-todd", "team-anime", "team-asmr"):
                seen |= {q["text"] for q in self.start(s, team, seed * 7 + len(seen))}
                self.finish(s)
            self.assertEqual(seen, pool, "5 rounds x 7 covers the %d-question pool" % len(pool))

    def test_every_round_question_is_worth_100(self):
        for seed in range(20):
            qs = self.start(E.new_state(), BLAZE, seed)
            self.assertEqual([E.q_points(q) for q in qs], [100] * len(qs))


    def test_sasha_questions_detected(self):
        self.assertEqual(len(E.question_pool(SHUFFLED)), 24)
        self.assertEqual(sum(E.is_sasha(q) for q in E.question_pool(SHUFFLED)), 6)

    def test_new_game_forgets_used(self):
        s = E.new_state()
        self.start(s, BLAZE, 1)
        self.assertEqual(len(s["used"]), 7)
        E.apply(s, SHUFFLED, "abandon_team", {}, T0)
        E.apply(s, SHUFFLED, "new_game", {}, T0)
        self.assertEqual(s["used"], [])


class Fixes(unittest.TestCase):
    def play(self, s, team, seed):
        E.apply(s, SHUFFLED, "start_team", {"team": team}, T0, rng=random.Random(seed))
        return [q["text"] for q in s["run"]["questions"]]

    def test_abandon_releases_unplayed_questions(self):
        s = E.new_state()
        self.play(s, BLAZE, 3)
        E.apply(s, SHUFFLED, "start_clock", {}, T0)  # question 1 is now in play
        E.apply(s, SHUFFLED, "abandon_team", {}, T0)
        self.assertEqual(len(s["used"]), 1)

    def test_abandon_before_clock_releases_all(self):
        s = E.new_state()
        self.play(s, BLAZE, 3)
        E.apply(s, SHUFFLED, "abandon_team", {}, T0)
        self.assertEqual(s["used"], [])

    def test_abandon_only_while_playing(self):
        with self.assertRaises(E.GameError):
            E.apply(E.new_state(), SHUFFLED, "abandon_team", {}, T0)
        s = E.new_state()
        s["phase"] = "final"
        s["run"] = {"team": BLAZE}
        with self.assertRaises(E.GameError):
            E.apply(s, SHUFFLED, "abandon_team", {}, T0)

    def test_reset_team_releases_its_round(self):
        s = E.new_state()
        self.play(s, BLAZE, 5)
        s["results"][BLAZE] = {"name": "Team Blaze", "score": 0, "order": 1,
                               "questions": [{"text": t} for t in s["used"]]}
        s["phase"], s["run"] = "idle", None
        E.apply(s, SHUFFLED, "reset_team", {"team": BLAZE}, T0)
        self.assertEqual(s["used"], [])

    def test_reset_keeps_questions_other_teams_played(self):
        s = E.new_state()
        s["used"] = ["A", "B"]
        s["results"] = {"x": {"questions": [{"text": "a"}, {"text": "B"}], "order": 1, "score": 0},
                        "y": {"questions": [{"text": "A"}], "order": 2, "score": 0}}
        E.apply(s, SHUFFLED, "reset_team", {"team": "y"}, T0)
        self.assertEqual(s["used"], ["A", "B"])

    def test_sasha_extras_do_not_land_in_early_rounds(self):
        # With 6 Sasha questions: round 1 takes exactly 3 and fills the other 4 slots with non-Sasha.
        for seed in range(100):
            s = E.new_state()
            qs = E.pick_round(SHUFFLED, [], random.Random(seed))
            self.assertEqual(sum(E.is_sasha(q) for q in qs), 3)
            self.assertEqual(len(qs), 7)

    def test_fewer_repeats_over_five_teams(self):
        repeats = 0
        for seed in range(300):
            rng, used, seen = random.Random(seed), [], set()
            for _ in range(5):
                qs = [q["text"] for q in E.pick_round(SHUFFLED, used, rng)]
                repeats += sum(1 for t in qs if t in seen)
                seen.update(qs)
                used += qs
        self.assertLessEqual(repeats / 300, 11.01)  # 35 draws from 24: 11 repeats is the minimum

    def test_unplayed_count_is_case_insensitive(self):
        s = E.new_state()
        s["used"] = [q["text"].upper() for q in E.question_pool(SHUFFLED)[:4]]
        v = E.host_view(s, SHUFFLED, T0)
        self.assertEqual(v["pool"]["unplayed"], 20)

    def test_non_dict_payload_rejected(self):
        for bad in ([], "x", 5):
            with self.assertRaises(E.GameError):
                E.apply(E.new_state(), SHUFFLED, "start_team", bad, T0)

    def test_numeric_team_id_is_coerced(self):
        with self.assertRaises(E.GameError):  # "No such team", not a crash
            E.apply(E.new_state(), SHUFFLED, "start_team", {"team": 5}, T0)

    def test_future_pips_hide_category_and_max(self):
        s = started()
        pips = E.board_view(s, KEY, T0)["run"]["pips"]
        self.assertEqual(pips[0]["state"], "now")
        self.assertIn("max", pips[0])
        for p in pips[1:]:
            self.assertEqual(p, {"state": "todo"})


class Editions(unittest.TestCase):
    """Every saved edition loads; Soulful Christmas has six full rounds of 100-point boards."""

    @staticmethod
    def load(name):
        with open(os.path.join(ROOT, "data", "editions", name + ".json"), encoding="utf-8") as f:
            return E.normalize_key(json.load(f))

    def test_soulful_christmas_key(self):
        k = self.load("soulful-christmas")
        self.assertEqual(k["edition"], {"skin": "soulful-christmas", "title": "Soulful Christmas",
                                        "tagline": "Holiday Edition"})
        pool = E.question_pool(k)
        self.assertEqual((len(k["teams"]), k["roundSize"], len(pool)), (6, 5, 30))
        for q in pool:
            v = [a["votes"] for a in q["answers"]]
            self.assertEqual(sum(v), 100, q["text"])
            names = [a["text"].lower() for a in q["answers"]]
            self.assertEqual(len(set(names)), len(names), q["text"])

    def test_live_key_is_soulful_christmas(self):
        self.assertEqual(E.normalize_key(LIVE_KEY), self.load("soulful-christmas"))

    def test_key_without_edition_is_neighborhood(self):
        k = E.normalize_key({x: y for x, y in LIVE_KEY.items() if x != "edition"})
        self.assertEqual(k["edition"], E.DEFAULT_EDITION)
        self.assertEqual(self.load("neighborhood")["edition"], E.DEFAULT_EDITION)

    def test_edition_survives_a_save_and_reaches_the_screens(self):
        k = E.normalize_key(self.load("soulful-christmas"))
        self.assertEqual(E.board_view(E.new_state(), k, T0)["edition"]["title"], "Soulful Christmas")

    def test_bad_edition_rejected(self):
        for bad in ("x", {"skin": 'a"b'}):
            with self.assertRaises(E.GameError):
                E.normalize_key(dict(LIVE_KEY, edition=bad))


if __name__ == "__main__":
    unittest.main()


class NeighborhoodEdition(unittest.TestCase):
    """The Neighborhood key: 15 questions whose points already add up to 100 per board."""
    K = Editions.load("neighborhood")

    def test_neighborhood_key_settings(self):
        self.assertEqual(self.K["roundSize"], 5)
        self.assertEqual(self.K["featuredMin"], 0)
        self.assertTrue(self.K["votesArePoints"])
        self.assertEqual(len(E.question_pool(self.K)), 15)

    def test_points_match_the_spreadsheet(self):
        for q in E.question_pool(self.K):
            v = [a["votes"] for a in q["answers"]]
            self.assertEqual(sum(v), 100, q["text"])
            self.assertEqual(E.board_points(v), v, q["text"])

    def test_round_uses_round_size_and_no_sasha(self):
        s = E.new_state()
        tid = self.K["teams"][0]["id"]
        E.apply(s, self.K, "start_team", {"team": tid}, T0, random.Random(1))
        self.assertEqual(len(s["run"]["questions"]), 5)

    def test_three_teams_cover_all_15(self):
        used, rng = [], random.Random(7)
        for _ in range(3):
            used += [q["text"] for q in E.pick_round(self.K, used, rng, size=5, sasha_min=0)]
        self.assertEqual(len(set(u.lower() for u in used)), 15)

    def test_host_view_exposes_settings(self):
        v = E.host_view(E.new_state(), self.K, T0)
        self.assertTrue(v["key"]["votesArePoints"])
        self.assertEqual(v["pool"]["roundSize"], 5)
        self.assertEqual(v["teams"][0]["questions"], 5)

    def test_old_keys_keep_defaults(self):
        self.assertEqual(KEY["roundSize"], E.ROUND_SIZE)
        self.assertEqual(KEY["featuredMin"], E.SASHA_MIN)
        self.assertFalse(KEY["votesArePoints"])

    def test_bad_round_size_rejected(self):
        with self.assertRaises(E.GameError):
            E.normalize_key(dict(LIVE_KEY, roundSize=0))
