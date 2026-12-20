import unittest
from unittest.mock import Mock, patch

import numpy as np

from tab_restore import TabRestorer, TabState, identify_tabs
from screen_capture import click_server_tab


class TabDetectionTests(unittest.TestCase):
    def frame(self, selected):
        image = np.zeros((300, 500, 4), dtype=np.uint8)
        image[210:230, 120:170, :3] = 255 if selected == 'default' else 127
        image[210:230, 180:260, :3] = 255 if selected == 'server' else 127
        boxes = [((120, 210), (169, 210), (169, 229), (120, 229)),
                 ((180, 210), (259, 210), (259, 229), (180, 229))]
        return image, boxes

    def test_default_white_server_gray(self):
        image, boxes = self.frame('default')
        state = identify_tabs(image, ['Default', 'Server Log'], boxes)
        self.assertEqual(state.selected, 'default')
        self.assertEqual(state.point, (220, 220))

    def test_server_already_selected(self):
        image, boxes = self.frame('server')
        self.assertEqual(identify_tabs(image, ['Default', 'Server Log'], boxes).selected, 'server')

    def test_ambiguous_or_unrelated_text_never_chooses_click(self):
        image, boxes = self.frame('default')
        image[210:230, 180:260, :3] = 255
        self.assertEqual(identify_tabs(image, ['Default', 'Server Log'], boxes).selected, 'unknown')
        self.assertEqual(identify_tabs(image, ['18:00 Default:', 'Server Log says hello'], boxes).selected, 'unknown')
        self.assertEqual(identify_tabs(image, ['Default', 'Server Log'], boxes, [.99, .5]).selected, 'unknown')

    def test_merged_ocr_labels(self):
        image = np.zeros((300, 500, 4), dtype=np.uint8)
        text = 'Default Server Log Loot'
        image[210:230, 120:190, :3] = 255
        image[210:230, 200:300, :3] = 127
        box = ((120, 210), (340, 210), (340, 229), (120, 229))
        self.assertEqual(identify_tabs(image, [text], [box]).selected, 'default')


class TabRestorationTests(unittest.TestCase):
    def test_reconnect_one_click_and_confirmation_before_reading(self):
        image = np.zeros((300, 500, 4), dtype=np.uint8)
        click = Mock(return_value=True)
        monitor = TabRestorer(Mock(), click)
        default = TabState('default', (220, 220))
        with patch('tab_restore.inspect_tabs', side_effect=[default, default, default, TabState('server'), default, default, default]):
            self.assertFalse(monitor.update(image, (0, 80, 100, 100), 0)[0])
            self.assertFalse(monitor.update(image, (0, 80, 100, 100), 3)[0])
            click.assert_called_once_with((220, 220), (500, 300))
            self.assertFalse(monitor.update(image, (0, 80, 100, 100), 6)[0])
            self.assertEqual(click.call_count, 1)
            self.assertTrue(monitor.update(image, (0, 80, 100, 100), 9)[0])
            monitor.update(image, (0, 80, 100, 100), 12)
            monitor.update(image, (0, 80, 100, 100), 15)
            self.assertEqual(click.call_count, 1)
            monitor.update(image, (0, 80, 100, 100), 18)
            self.assertEqual(click.call_count, 2)

    def test_transient_highlight_does_not_click(self):
        image = np.zeros((300, 500, 4), dtype=np.uint8)
        click = Mock()
        monitor = TabRestorer(Mock(), click)
        with patch('tab_restore.inspect_tabs', side_effect=[TabState('default', (220, 220)), TabState('server')]):
            monitor.update(image, (0, 80, 100, 100), 0)
            self.assertTrue(monitor.update(image, (0, 80, 100, 100), 3)[0])
            click.assert_not_called()


class ClickSafetyTests(unittest.TestCase):
    def user32(self):
        api = Mock()
        api.FindWindowW.return_value = 123
        api.IsIconic.return_value = False

        def rect(_hwnd, pointer):
            pointer._obj.right, pointer._obj.bottom = 500, 300
            return 1

        def origin(_hwnd, pointer):
            pointer._obj.x, pointer._obj.y = 100, 50
            return 1

        api.GetClientRect.side_effect = rect
        api.ClientToScreen.side_effect = origin
        api.WindowFromPoint.return_value = 123
        api.GetAncestor.return_value = 123
        return api

    def test_covered_or_resized_window_does_not_receive_click(self):
        api = self.user32()
        with patch('screen_capture.ctypes.WinDLL', return_value=api):
            api.GetAncestor.return_value = 456
            self.assertFalse(click_server_tab('Game', (220, 220), (500, 300)))
            api.GetAncestor.return_value = 123
            self.assertFalse(click_server_tab('Game', (220, 220), (800, 600)))
            api.PostMessageW.assert_not_called()

    def test_click_is_sent_to_selected_window_only(self):
        api = self.user32()
        with patch('screen_capture.ctypes.WinDLL', return_value=api):
            self.assertTrue(click_server_tab('Game', (220, 220), (500, 300)))
            self.assertEqual(api.PostMessageW.call_count, 3)
            self.assertTrue(all(call.args[0] == 123 for call in api.PostMessageW.call_args_list))
            api.SetCursorPos.assert_not_called()
            api.SetForegroundWindow.assert_not_called()


if __name__ == '__main__':
    unittest.main()
