import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import desktop_native_relay as native


class QueueActions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.token = "a"*32
        self.receipt = self.home/"queue-receipts"/(self.token+".json")
        for name, value in dict(HOME=self.home, DELIVERY_HOLDS=self.home/"holds",
                                stop_requested=lambda:False, status_update=lambda **k:None).items():
            p = patch.object(native,name,value)
            p.start()
            self.addCleanup(p.stop)
        self.state = native.wr.State(self.home/"state.json")
        self.d = {"phase":"SUBMIT_UNCERTAIN","has_attachments":False,"attempt_count":1}
        self.state.data.update(armed=True, outbound_owner="windows",
            outbound_deliveries={"draft":self.d, "other":{"phase":"READY"},
                                 "done":{"phase":"SUBMITTED"}})
        self.state.save()

    def request(self, kind):
        native.write_json(self.home/"queue-actions"/(self.token+".json"),
                          {"selection":{"draft":native.queue_version(self.d)},
                           "kind":kind,"expires":time.time()+30})

    def take(self):
        return native.take_queue_action(self.state,dict(armed=True,auto_send=True))

    def test_export_selection_only(self):
        self.request("export")
        self.take()
        log = Path(json.loads(self.receipt.read_text())["log"])
        self.assertEqual(json.loads(log.read_text())["deliveries"]["draft"]["phase"],"SUBMIT_UNCERTAIN")
        self.assertEqual(self.d["phase"],"ABORTED")
        self.assertEqual(self.state.outbound_lookup("other")["phase"],"READY")
        self.assertEqual(self.state.outbound_lookup("done")["phase"],"SUBMITTED")

    def test_export_failure_preserves_queue(self):
        self.request("export")
        (self.home/"queue-exports").write_text("blocked")
        self.take()
        self.assertIn("error",json.loads(self.receipt.read_text()))
        self.assertEqual(self.d["phase"],"SUBMIT_UNCERTAIN")

    def test_stale_selection(self):
        self.request("export")
        self.d["phase"]="SUBMITTED"
        self.take()
        self.assertIn("error",json.loads(self.receipt.read_text()))
        self.assertEqual(self.d["phase"],"SUBMITTED")

    def test_uncertain_never_auto_claimed(self):
        with self.assertRaises(native.wr.RelayError):
            self.state.claim_submit_only_retry("draft")

    def simulate(self, result):
        self.request("send")
        aid, receipt = self.take()
        self.assertIsNone(self.take())
        response=SimpleNamespace(returncode=0,stdout=result)
        with patch.object(native,"outbox_result",return_value=("file","marker")), \
             patch.object(native.shutil,"which",return_value="powershell"), \
             patch.object(native.subprocess,"run",return_value=response) as run:
            job=native.launch_delivery_job(self.state,"recovery",aid,manual_receipt=receipt)
            job.join(3)
            self.assertFalse(job.is_alive())
            run.assert_called_once()
            self.assertIn("-SubmitExistingOnly",run.call_args.args[0])
        self.assertTrue(receipt.exists())
        self.assertEqual(self.d["attempt_count"],1)

    def test_manual_existing_draft(self):
        self.simulate("SENDER_STAGE=CONFIRMED_IN_CONVERSATION\nRESULT=HEARTBEAT_SUBMITTED")
        self.assertEqual(self.d["phase"],"SUBMITTED")

    def test_missing_draft_cannot_reinsert(self):
        self.simulate("SENDER_STAGE=SUBMIT_ONLY_RESTORE_READY\nRESULT=CHAT_DRAFT_RESTORE_READY")
        self.assertEqual(self.d["phase"],"SUBMIT_UNCERTAIN")

    def test_unrelated_draft(self):
        self.simulate("SENDER_STAGE=SUBMIT_ONLY_NO_OWN_DRAFT\nRESULT=FOREGROUND_NO_TARGET")
        self.assertEqual(self.d["phase"],"SUBMIT_UNCERTAIN")
