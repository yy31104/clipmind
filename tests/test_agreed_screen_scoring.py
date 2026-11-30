import unittest

from scripts.agreed_screen_scoring import clock_score, score_times


class AgreedScreenScoringTests(unittest.TestCase):
    def setUp(self):
        self.run = {"start": 0.0, "end": 10.0, "reference": [2.0], "disputed": [2.5]}

    def test_required_match_wins_and_neutralization_is_one_to_one(self):
        result = score_times(self.run, [2.0, 2.5, 2.6, 8.0])
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["neutralized_count"], 1)
        self.assertEqual(result["prediction_count"], 3)
        self.assertEqual(result["raw_prediction_count"], 4)

    def test_a_single_prediction_cannot_cover_two_disputes(self):
        run = self.run | {"disputed": [4.5, 5.0]}
        result = score_times(run, [0.0, 2.0, 5.0, 10.0])
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["neutralized_count"], 1)
        self.assertEqual(result["raw_prediction_count"], 2)

    def test_clock_has_the_same_raw_count_after_dispute_adjustment(self):
        score = clock_score(self.run, 6, phases=256)
        self.assertEqual(score["raw_prediction_count"], 6)
        self.assertEqual(score["prediction_count"] + score["neutralized_count"], 6)
        self.assertGreater(score["neutralized_count"], 0)
