"""HUD delivery status must not confuse a held receipt with a stopped engine."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import hud
import desktop_native_relay as native


class NativeHudDeliveryStatusTests(unittest.TestCase):
    def snapshot(self,phase,delivery_phase,blocked=True,armed=True):
        report={"native_running":True,"native_armed":armed,"native_off":False,
                "phase":phase,"last_action":"test-id","last_result":"SUBMIT_UNCERTAIN",
                "delivery_blocked":blocked,"last_delivery_error":"SUBMIT_ONLY_UNCONFIRMED"}
        state={"last_action":{"id":"test-id","command":"echo test","shell":"cmd"},
               "outbound_deliveries":{"test-id":{"phase":delivery_phase}}}
        with mock.patch.object(native,"get_status",return_value=report), \
             mock.patch.object(hud,"read_json",return_value=state):
            return hud.native_snapshot()

    def test_unconfirmed_receipt_does_not_stall_reader(self):
        snap=self.snapshot("DELIVERY_UNCERTAIN","SUBMIT_UNCERTAIN")
        self.assertEqual(snap["title"],"READY")
        self.assertEqual(snap["native_delivery_phase"],"SUBMIT_UNCERTAIN")
        self.assertIn("Delivery unconfirmed",snap["phase"])
        self.assertIn("SUBMIT_ONLY_UNCONFIRMED",snap["exact"])

    def test_confirmed_receipt_overrides_stale_sender_latch(self):
        snap=self.snapshot("DELIVERY_UNCERTAIN","SUBMITTED")
        self.assertEqual(snap["title"],"READY")
        self.assertEqual(snap["phase"],"Delivery confirmed")
        self.assertEqual(snap["outbound_unresolved_count"],0)

    def test_real_engine_error_is_stalled(self):
        self.assertEqual(self.snapshot("ERROR","SUBMITTED")["title"],"STALLED")

    def test_active_execution_has_priority(self):
        self.assertEqual(self.snapshot("EXECUTING","SUBMIT_UNCERTAIN")["title"],"RUNNING")

    def test_pending_send_stays_visible(self):
        snap=self.snapshot("DELIVERY_UNCERTAIN","SEND_PENDING",False)
        self.assertEqual(snap["title"],"READY")
        self.assertIn("Send pending",snap["phase"])

    def test_operator_stop_stays_visible(self):
        self.assertEqual(self.snapshot("DELIVERY_UNCERTAIN","SUBMIT_UNCERTAIN",armed=False)["title"],"STOPPED")


if __name__=="__main__":
    unittest.main()
