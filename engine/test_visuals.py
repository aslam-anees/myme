import json
import unittest
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

import worker
from visuals import visual_turn, sample


class VisualTests(unittest.TestCase):
    def scene(self, question, lead=None):
        reply, data = visual_turn(question, lead)
        self.assertTrue(reply)
        self.assertIsNotNone(data)
        self.assertLessEqual(len(json.dumps(data, separators=(",", ":"))), 180000)
        self.assertTrue(0 < len(data["points"]) <= 6500)
        for x, y, *rgb in data["points"]:
            self.assertTrue(
                abs(x) <= 92 and abs(y) <= 75 and all(0 <= v <= 255 for v in rgb)
            )
        return data

    def test_globe(self):
        route = self.scene("how far is tokyo from paris")
        self.assertTrue(9650 < int(route["title"].split()[0].replace(",", "")) < 9800)
        self.assertEqual(route["pins"][0], route["points"][-100][:2])
        self.assertEqual(route["pins"][1], route["points"][-1][:2])
        self.assertEqual(
            self.scene("distance between paris and tokyo")["title"], route["title"]
        )
        self.assertEqual(self.scene("distance from tokyo to tokyo")["title"], "0 km")
        self.assertEqual(self.scene("show me london on the globe")["caption"], "GB")
        self.assertIsNone(visual_turn("show zzunknowncity on the globe")[1])

    def test_plot(self):
        curve = self.scene("plot x squared")
        self.assertTrue(curve["axes"])
        self.assertEqual(curve["points"][180][1], 0)
        self.assertEqual(curve["points"][0][1], curve["points"][-1][1])
        self.assertEqual(
            self.scene("plot sign of x times cosine of y"),
            self.scene("plot sin(x) * cos(y)"),
        )
        for text in ("1/x", "sqrt(x)", "tan(x)", "exp(x+y)", "2x plus 1"):
            self.scene("graph " + text)
        for invalid in ("open(x)", "x.__class__", "x/0", "x**99999", "(" * 40 + "x"):
            self.assertIsNone(visual_turn("plot " + invalid)[1])
        self.assertIsNone(visual_turn("plot of a movie"))

    def test_edit_reuses_samples_without_network(self):
        # A luminance ramp exercises the same crop and color transform as a thumbnail.
        raw = bytes(range(180)) * 180 * 3
        lead = SimpleNamespace(artwork=("sunset", sample(raw.hex()), "orange", 1.0))
        first = self.scene("make it orange", lead)
        dark = self.scene("same but darker", lead)
        self.assertNotEqual(first["caption"], dark["caption"])
        self.assertEqual(
            [p[:2] for p in first["points"]], [p[:2] for p in dark["points"]]
        )
        self.assertLess(
            sum(sum(p[2:]) for p in dark["points"]),
            sum(sum(p[2:]) for p in first["points"]),
        )
        self.assertIsNone(visual_turn("start a timer", lead))
        self.assertIsNone(visual_turn("same but darker", lead))
        self.assertIsNone(visual_turn("do not draw a fox"))
        self.assertIsNone(visual_turn("generate a shopping list"))
        self.assertIsNone(sample("bad pixels"))

    def test_image_privacy_and_missing_source(self):
        queries = []
        for q, options in [
            ("draw a fox", {}),
            ("draw my phone", dict(public_search=True)),
            ("draw a fox", dict(public_search=True, memories=["My friend is Fox"])),
            ("draw a fox", dict(public_search=True, visual_display=False)),
            ("draw a fox and send my email", dict(public_search=True)),
        ]:
            self.assertIsNone(visual_turn(q, None, options, queries.append)[1])
        self.assertEqual(queries, [])
        for q in ("draw a fox", "show me a picture of a red panda", "sunset orange"):
            self.assertIsNone(
                visual_turn(q, None, dict(public_search=True), queries.append)[1]
            )
        self.assertEqual(queries, ["fox", "red panda", "sunset"])

    def test_worker_routes_only_to_desktop(self):
        for desktop in (True, False):
            with patch.object(
                worker, "listen", return_value="Plot x squared."
            ), patch.object(worker, "emit") as emit, patch.object(
                worker, "answer"
            ) as answer, patch.object(
                worker.needle, "plan"
            ) as plan:
                worker.handle(
                    object(), dict(id=3, op="listen", visual_display=desktop), Event()
                )
                plan.assert_not_called()
                scenes = [
                    c.args[2] for c in emit.call_args_list if c.args[1] == "scene"
                ]
                self.assertEqual(len(scenes), int(desktop))
                if scenes:
                    self.assertEqual(json.loads(scenes[0])["title"], "x^2")
                self.assertNotIn("points", answer.call_args.kwargs["reading"])
