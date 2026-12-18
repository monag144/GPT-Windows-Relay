import json
import tempfile
import time
import unittest
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import desktop_native_relay as n


class WatchdogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        config = patch.multiple(n, HOME=home, OUTBOX=home/"outbox", STATUS=home/"runtime.json")
        config.start()
        self.addCleanup(config.stop)
        n.OUTBOX.mkdir()
        self.state = n.wr.State(home/"state.json")
        self.watch = n.DeliveryWatchdog()
        self.marker = "NATIVE-RECEIPT-"+"a"*32
        self.add("first")

    def add(self, aid):
        (n.OUTBOX/(aid+".txt")).write_text(n.wr.RO+json.dumps({
            "id":aid,"native_delivery_receipt":self.marker})+n.wr.RC)
        self.state.data["outbound_deliveries"][aid] = dict(
            phase="SUBMIT_UNCERTAIN",saved_result_path="local",attempt_count=1,
            created_at="2026-01-01T00:00:00+00:00",payload_hash="abc",
            last_sender_stage="CLICK_COMPLETED",last_sender_error="SENDER_NO_RECEIPT")

    def observe(self, editors, before_finish=None):
        response=SimpleNamespace(stdout=json.dumps(dict(action="first",composers=editors)))
        with patch.object(n.subprocess,"run",return_value=response) as run:
            self.watch.poll(self.state)
            self.watch.job.join(2)
            if before_finish:
                before_finish()
            self.watch.poll(self.state)
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0][-1],"-InspectPendingDraft")
        return self.state.outbound_lookup("first")

    def test_posted_exact(self):
        record=self.observe([dict(posted_frame=True,reads=[dict(receipt=False)])])
        self.assertEqual(record["phase"],"SUBMITTED")
        self.assertEqual(record["attempt_count"],1)
        self.assertEqual(record["reconciliation_evidence"],"UIA_INDEPENDENT_COMPLETE_FRAME")
        self.assertFalse(self.state.data["processed"])

    def test_no_editor(self):
        self.assertEqual(self.observe([])["phase"],"SUBMIT_UNCERTAIN")

    def test_ambiguous_draft(self):
        self.assertEqual(self.observe([dict(posted_frame=True,reads=[dict(receipt=True)])])["phase"],
                         "SUBMIT_UNCERTAIN")

    def test_missing_read(self):
        self.assertEqual(self.observe([dict(posted_frame=True,reads=[])])["phase"],"SUBMIT_UNCERTAIN")

    def test_discard_stale_observation(self):
        d=self.observe([dict(posted_frame=True,reads=[dict(receipt=False)])],
                       lambda:self.state.force_clear_unresolved_deliveries("a"*32))
        self.assertEqual(d["phase"],"ABORTED")

    def test_outbox_changed(self):
        with self.assertRaises(RuntimeError):
            self.observe([dict(posted_frame=True,reads=[dict(receipt=False)])],
                         lambda:(n.OUTBOX/"first.txt").write_text("invalid"))
        self.assertEqual(self.state.outbound_lookup("first")["phase"],"SUBMIT_UNCERTAIN")

    def test_restart_and_eviction(self):
        self.state.data["outbound_deliveries"]["first"]["phase"]="SUBMITTING"
        self.state.save()
        state=n.wr.State(self.state.path)
        self.assertEqual(state.outbound_lookup("first")["phase"],"SUBMIT_UNCERTAIN")
        with self.assertRaisesRegex(n.wr.RelayError,"ACTION_ALREADY_CLAIMED"):
            state.reserve(SimpleNamespace(id="first",hash="abc"))

    def test_five_stalled_fair_rotation(self):
        for i in range(4):
            self.add("other"+str(i))
        with patch.object(n,"inspect_receipt",side_effect=TimeoutError) as probe:
            for tick in range(5):
                self.watch.next_tick=0
                self.watch.poll(self.state)
                self.watch.job.join(2)
            self.watch.poll(self.state)
            self.assertEqual(len(set(c.args[0] for c in probe.call_args_list)),5)
            self.assertEqual(len(n.queue_snapshot(self.state.data)),5)
            logs=next((n.HOME/"delivery-incidents").glob("*.jsonl")).read_text()
            self.assertEqual(logs.count("FIVE_MINUTE_SNAPSHOT"),5)
            self.assertNotIn(self.marker,logs)

    def test_no_idle_process(self):
        self.state.data["outbound_deliveries"].clear()
        self.watch.poll(self.state)
        self.assertIsNone(self.watch.job)

    def test_zero_click_draft_gets_one_send_only_attempt(self):
        d=self.state.data["outbound_deliveries"]["first"]
        d.update(phase="SEND_PENDING",has_attachments=False)
        self.state.data.update(armed=True,outbound_owner="windows")
        response=SimpleNamespace(returncode=0, stdout="SENDER_STAGE=CONFIRMED_IN_CONVERSATION\nRESULT=HEARTBEAT_SUBMITTED")
        with patch.object(n,"stop_requested",return_value=False), \
             patch.object(n,"outbox_result",return_value=("file",self.marker)), \
             patch.object(n.shutil,"which",return_value="powershell"), \
             patch.object(n.subprocess,"run",return_value=response) as run:
            for _ in range(2):
                for aid in self.state.list_claimable_submit_retries():
                    n.recover_submit_only(self.state,aid)
            run.assert_called_once()
            self.assertIn("-SubmitExistingOnly",run.call_args.args[0])
        self.assertEqual(d["phase"],"SUBMITTED")
        self.assertEqual(d["attempt_count"],1)
