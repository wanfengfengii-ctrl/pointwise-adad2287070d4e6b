"""Public HTTP scenarios for the relay feature once implemented."""
import unittest
from http.client import RemoteDisconnected
from tempfile import TemporaryDirectory

from tests.test_relay_topology import call, dual_lamps, lamp_call, seed


class RelayBehavior(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix="rehearsal-relay-"))
        self.rig = self.enterContext(dual_lamps(directory))
        self.tables = seed(self.rig)
        self.binding = {"relay": "R", "lead_session": "lead", "lead_beat": "a",
                        "follow_session": "follow", "follow_beat": "b", "gap": 4}
        self.assertEqual(call(self.rig.desk, "POST", "/relays", self.binding), (200, self.binding))

    def change(self, request="T", lead_tick=16, *, via_wire=False):
        desk = self.rig.desk_url if via_wire else self.rig.desk
        return call(desk, "POST", "/relays/R/tempo", {"request": request, "lead_tick": lead_tick})

    def advance(self, side, tick):
        return lamp_call(getattr(self.rig, side), side, "advance", {"target": tick})

    def lights(self, side):
        status, run = lamp_call(getattr(self.rig, side), side, "run")
        self.assertEqual(status, 200)
        return run["lights"]

    def assert_pair(self, lead_tick, follow_tick):
        lead, follow = self.lights("lead"), self.lights("follow")
        self.assertEqual([(r["beat_id"], r["actual_tick"]) for r in lead], [("a", lead_tick)])
        self.assertEqual([(r["beat_id"], r["actual_tick"]) for r in follow],
                         [("ordinary", 10), ("b", follow_tick)])
        self.assertEqual((follow[-1]["relay"], follow[-1]["lead_light_id"]), ("R", lead[0]["light_id"]))

    def test_follower_already_past_new_tick(self):
        self.assertEqual(self.advance("lead", 10)[0], 200)
        self.rig.follow_wire.offline = True
        try:
            status, result = self.advance("follow", 22)
            self.assertEqual((status, result["clock"]), (200, 22))
            self.assertEqual([r["beat_id"] for r in result["lights"]], ["ordinary"])
        finally:
            self.rig.follow_wire.offline = False
        self.assertEqual(self.change(), (200, {"status": "rejected"}))
        self.assertEqual(self.change(), (200, {"status": "rejected"}))
        self.assertEqual(self.advance("lead", 20)[0], 200)
        self.assertEqual(self.advance("follow", 24)[0], 200)
        self.assert_pair(20, 24)

    def test_reschedule_lost_reply_and_resume(self):
        self.assertEqual(self.advance("follow", 19)[0], 200)
        self.rig.desk_wire.drop_reply = lambda method, path, status, raw: (
            method == "POST" and path == "/relays/R/tempo" and status == 200)
        try:
            with self.assertRaises(RemoteDisconnected):
                self.change(via_wire=True)
        finally:
            self.rig.desk_wire.drop_reply = None
        self.rig.reopen()
        self.assertEqual(self.change(), (200, {"status": "confirmed"}))
        self.assertEqual(self.change(lead_tick=17)[0], 409)
        self.assertEqual(self.change("other")[0], 409)
        status, result = self.advance("follow", 22)
        self.assertEqual((status, result["clock"], result["lights"]), (202, 19, []))
        self.assertEqual(self.advance("lead", 16)[0], 200)
        status, result = self.advance("follow", 22)
        self.assertEqual((status, result["clock"]), (200, 22))
        self.assertEqual([r["actual_tick"] for r in result["lights"]], [20])
        self.assertEqual(self.advance("follow", 24)[0], 200)
        lamp_call(self.rig.follow, "follow", "deliveries", {
            "beat_id": "b", "tick": 24, "table_ref": self.tables["follow"]["ref"]})
        self.assert_pair(16, 20)

    def test_leader_already_lit(self):
        self.assertEqual(self.advance("follow", 19)[0], 200)
        self.assertEqual(self.advance("lead", 20)[0], 200)
        self.assertEqual(self.change(), (200, {"status": "rejected"}))
        self.assertEqual(self.advance("follow", 24)[0], 200)
        self.assert_pair(20, 24)


if __name__ == "__main__":
    unittest.main()
