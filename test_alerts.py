import json
import queue
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

import server_log_reader as reader
from alert_tracker import AlertTracker


class AlertsTest(unittest.TestCase):
    def test_server_name_and_raid_colors(self):
        title = 'Exordion V4.6 - Second Seller (Celesta)'
        self.assertEqual(reader.extract_server_name(title), 'Celesta')
        self.assertEqual(reader.extract_server_name('Exordion V4.6 - Test (Other Server)'), 'Other Server')
        self.assertEqual(reader.extract_server_name('Exordion V4.6 - Test'), '')
        text = '19:45 [Elite Raid] The waters north of Port Hope stir violently! Ferocious crocodiles have emerged, ready to strike!'
        payload = next(reader.discord_payloads(text, reader.extract_server_name(title)))
        embed = payload['embeds'][0]
        self.assertEqual(embed['title'], 'Celesta')
        self.assertEqual(embed['color'], 0x2ECC71)
        self.assertEqual(embed['description'], text.replace('[Elite Raid]', '**[Elite Raid]**'))
        self.assertNotIn('Second Seller', json.dumps(payload))
        self.assertNotIn('Exordion V4.6', json.dumps(payload))
        boss = next(reader.discord_payloads('19:46 [Boss Raid] Danger!', 'Aurora'))['embeds'][0]
        self.assertEqual(boss['color'], 0xE74C3C)
        self.assertEqual(boss['description'], '19:46 **[Boss Raid]** Danger!')
        self.assertEqual(boss['title'], 'Aurora')
        transfer = next(reader.discord_payloads('19:47 transferred 1 gold', 'Celesta'))['embeds'][0]
        self.assertNotIn('color', transfer)

    def test_long_embed_preserves_full_message_and_highlighted_label(self):
        text = 'x' * 4090 + '[Elite Raid] remaining text' + 'x' * 5000
        payloads = list(reader.discord_payloads(text, 'Celesta'))
        descriptions = [payload['embeds'][0]['description'] for payload in payloads]
        self.assertEqual(''.join(descriptions).replace('**', ''), text)
        self.assertTrue(all(len(part) <= 4096 for part in descriptions))
        self.assertTrue(any('**[Elite Raid]**' in part for part in descriptions))

    def test_game_window_filter(self):
        self.assertTrue(reader.is_game_window_title('Exordion V4.6 - Radagon (Celesta)'))
        for title in ('#alerta-de-boss | Boss Exordion - Discord',
                      'Leitor do Server Log — Exordion', 'Exordion - Google Chrome'):
            self.assertFalse(reader.is_game_window_title(title))

    def test_exact_reported_elite_raid(self):
        tracker = AlertTracker()
        tracker.update(['18:10 mensagem anterior'])
        text = '18:11 [Elite Raid] Unusual frequent scarab sightings at the gates of Ankrahmun.'
        self.assertEqual(tracker.update([text]), text)
        self.assertIsNone(tracker.update([text]))
        self.assertIsNotNone(reader.RAID_PATTERN.search('18:11 [EliteRaid] Unusual frequent scarab sightings'))

    def test_only_latest_alert_and_old_text_never_resends(self):
        tracker = AlertTracker()
        self.assertIsNone(tracker.update(['17:20 mensagem inicial']))
        newest = '17:33 Radagon Son transferred 1 gold coins to you.'
        old = '17:25 Radagon Son transferred 1 gold coins to you.'
        self.assertEqual(tracker.update([newest, old]), newest)
        self.assertIsNone(tracker.update([]))
        self.assertIsNone(tracker.update([old]))
        self.assertIsNone(tracker.update([newest]))
        self.assertIsNone(tracker.update(['17:26 Someone transferred 2 gold coins to you.']))

    def test_baseline_wrapping_and_midnight(self):
        tracker = AlertTracker()
        self.assertIsNone(tracker.update(['23:59 Boss Raid old']))
        self.assertEqual(tracker.update(['00:00 Elite Raid', 'dragon appeared nearby']),
                         '00:00 Elite Raid dragon appeared nearby')
        self.assertIsNone(tracker.update(['23:58 Boss Raid old']))
        self.assertEqual(tracker.update(['00:00 transferred 5 gold']), '00:00 transferred 5 gold')

    def test_raid_detection(self):
        for text in ('Boss Raid: dragon', 'ELITE RAID começou', '12:00 Boss   Raid',
                     '17:00 You transferred 100 gold to Test.', 'TRANSFERRED'):
            self.assertIsNotNone(reader.RAID_PATTERN.search(text))
        for text in ('boss normal', 'Elite Raiders', 'mensagem comum', 'untransferred'):
            self.assertIsNone(reader.RAID_PATTERN.search(text))

    def test_discord_payload_and_disabled_channel(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / 'discord.json'
            config.write_text(json.dumps({'webhook_url': 'https://discord.com/api/webhooks/123/secret'}))
            events = queue.Queue()
            with patch.object(reader, 'DISCORD_CONFIG', config), patch.object(reader.urllib.request, 'urlopen') as send:
                send.return_value = MagicMock()
                reader.send_discord_alert('Boss Raid @everyone', events)
                request = send.call_args.args[0]
                payload = json.loads(request.data)
                self.assertEqual(payload['embeds'][0]['description'], 'Boss Raid @everyone')
                self.assertEqual(payload['allowed_mentions'], {'parse': []})
                self.assertIn('wait=true', request.full_url)
                self.assertEqual(events.get_nowait()[0], 'discord')
                send.reset_mock()
                full_message = 'Exordion\n17:00 transferred ' + 'detalhes ' * 500
                reader.send_discord_alert(full_message, events)
                sent = [json.loads(call.args[0].data)['embeds'][0]['description'] for call in send.call_args_list]
                self.assertEqual(''.join(sent), full_message)
                self.assertTrue(all(len(part) <= 4096 for part in sent))
                config.write_text('{"enabled": false}')
                send.reset_mock()
                reader.send_discord_alert('teste', events)
                send.assert_not_called()

    def test_webhook_validation(self):
        for url in ('http://discord.com/api/webhooks/123/token',
                    'https://discord.com.evil.test/api/webhooks/123/token'):
            with self.assertRaises(ValueError):
                reader.validate_discord_webhook(url)

    def test_network_error_does_not_expose_token_or_stop_capture(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / 'discord.json'
            config.write_text(json.dumps({'webhook_url': 'https://discord.com/api/webhooks/123/secret'}))
            events = queue.Queue()
            with patch.object(reader, 'DISCORD_CONFIG', config), patch.object(reader.urllib.request, 'urlopen', side_effect=OSError('secret')):
                reader.send_discord_alert('teste', events)
            kind, message = events.get_nowait()
            self.assertEqual(kind, 'alert_error')
            self.assertNotIn('secret', message)


if __name__ == '__main__':
    unittest.main()
