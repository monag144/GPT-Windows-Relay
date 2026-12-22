import unittest
import base64
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import desktop_native_relay as native

import windows_relay as relay


class WindowsActionProtocolTests(unittest.TestCase):
    def test_native_command_detection(self):
        tools=Path(__file__).resolve().parents[1]/"tools"
        def pattern(name):
            source=(tools/name).read_text(encoding="utf-8")
            return re.search(r"\$pattern='([^']+)'",source)[1]
        ps=pattern("Watch-ChatGPT-ActionCandidates.ps1")
        self.assertEqual(ps,pattern("Send-Foreground-TextResult.ps1"))
        # Translate only .NET group syntax for this portable scanner fixture.
        scan=re.compile(ps.replace("(?<","(?P<").replace(r"\k<tag>","(?P=tag)"))
        for tag in ("Windows_Command","WINDOWS_COMMAND","GPT_WINDOWS_ACTION","WINDOWS_ACTION","Windows_Action"):
            packet=self.packet("["+tag+"]","[/"+tag+"]")
            found=scan.search("intro\n"+packet+"\nend")
            self.assertEqual(found[0],packet)
            encoded=base64.b64encode(packet.encode()).decode()
            output="CANDIDATE_ID=tag-test-001\nCANDIDATE_PACKET_B64="+encoded
            with patch.object(native.shutil,"which",return_value="powershell.exe"), \
                 patch.object(native.subprocess,"run",return_value=SimpleNamespace(stdout=output,returncode=0)):
                self.assertEqual(native.read_scan(),[("tag-test-001",packet)])
        for bad in ("[Windows_Command}", "[GPT_Windows_Command]", "[WINDOWS_ACTION]"):
            packet=self.packet(bad,"[/Windows_Command]")
            self.assertIsNone(scan.search(packet))
            with self.assertRaises(relay.PacketError):
                relay.extract(packet)

    def packet(self, opening, closing):
        return opening + '''
{"version":1,"platform":"windows","id":"tag-test-001","session":"katana.native","action":"EXEC","shell":"cmd","command":"echo ok"}
''' + closing

    def test_canonical_windows_action(self):
        action = relay.extract(self.packet('[WINDOWS_ACTION]', '[/WINDOWS_ACTION]'))
        self.assertEqual(action.id, 'tag-test-001')

    def test_requested_camel_case_spelling(self):
        action = relay.extract(self.packet('[Windows_Action]', '[/Windows_Action]'))
        self.assertEqual(action.shell, 'cmd')

    def test_legacy_tag_remains_readable_during_migration(self):
        action = relay.extract(self.packet('[GPT_WINDOWS_ACTION]', '[/GPT_WINDOWS_ACTION]'))
        self.assertEqual(action.command, 'echo ok')

    def test_mixed_tags_are_rejected(self):
        with self.assertRaises(relay.PacketError):
            relay.extract(self.packet('[WINDOWS_ACTION]', '[/GPT_WINDOWS_ACTION]'))

    def test_extra_text_is_rejected(self):
        with self.assertRaises(relay.PacketError):
            relay.extract('note\n' + self.packet('[WINDOWS_ACTION]', '[/WINDOWS_ACTION]'))

    def test_new_results_use_windows_result_and_read_legacy_results(self):
        payload='{"id":"result-test-001"}'
        current='[WINDOWS_RESULT]\n'+payload+'\n[/WINDOWS_RESULT]'
        legacy='[GPT_WINDOWS_RESULT]\n'+payload+'\n[/GPT_WINDOWS_RESULT]'
        self.assertEqual(relay.split_result_envelope(current)[2], payload)
        self.assertEqual(relay.split_result_envelope(legacy)[2], payload)
        with self.assertRaises(relay.RelayError):
            relay.split_result_envelope('[WINDOWS_RESULT}'+payload+'[/WINDOWS_RESULT]')
