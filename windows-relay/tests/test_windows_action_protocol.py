import unittest

import windows_relay as relay


class WindowsActionProtocolTests(unittest.TestCase):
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
