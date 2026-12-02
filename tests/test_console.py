import unittest
from dataclasses import replace

from console import render_dashboard, render_frame, HOME, ERASE_TO_EOL, CLEAR_SCREEN, CLEAR_TO_END_OF_SCREEN
from herd import ServerStatus


SNAPSHOT = (
    ServerStatus(name="Bailey", port=12345, serving=True, started_at=100.0, clients=frozenset(("a", "b")),
                 messages=10, invalid=0, floods_sent=1, flood_failures=6, last_activity=106.0),
    ServerStatus(name="Campbell", port=23456, serving=False, started_at=None, clients=frozenset(),
                 messages=0, invalid=0, floods_sent=0, flood_failures=0, last_activity=None),
    ServerStatus(name="Clark", port=34567, serving=True, started_at=100.0, clients=frozenset(("b", "c")),
                 messages=20, invalid=5, floods_sent=10, flood_failures=2, last_activity=105.0),
)
NOW = 165.0


class RenderDashboardTest(unittest.TestCase):
    def setUp(self):
        self.output = render_dashboard(SNAPSHOT, NOW)

    def line_for(self, server_name):
        for line in self.output:
            if line.split()[0] == server_name:
                return line
        self.fail(f"Missing server: {repr(server_name)}")

    def column_value(self, line, name):
        header_line = self.output[1]
        start_idx = header_line.find(name)
        if start_idx == -1:
            self.fail(f"Missing name: {name}")

        space_idx = header_line.find("  ", start_idx)
        if space_idx != -1:
            remainder = header_line[space_idx:].lstrip()
            next_word_idx = len(header_line) - len(remainder)
        else:
            next_word_idx = len(line)
        return line[start_idx:next_word_idx].strip()

    def test_stopped_servers_show_stopped_with_dash(self):
        line = self.line_for("Campbell").split()
        self.assertEqual(line[2], "stopped")
        self.assertEqual(line[3], "-")

    def test_serving_shows_serving_with_uptime(self):
        bailey, clark = (self.line_for(name).split() for name in ("Bailey", "Clark"))
        self.assertEqual(bailey[2], "serving")
        self.assertEqual(bailey[3], "0:01:05")
        self.assertEqual(clark[2], "serving")
        self.assertEqual(clark[3], "0:01:05")

    def test_6_lines_for_3_servers(self):
        self.assertEqual(len(self.output), 6)

    def test_footer_contains_running_over_total_servers(self):
        footer = self.output[-1].split()
        self.assertEqual(footer[0], "2/3")
        self.assertEqual(footer[1], "serving")

    def test_footer_contains_unique_clients_only(self):
        footer = self.output[-1].split()[2]
        self.assertEqual(footer, "3")

    def test_footer_sums_each_stat_column(self):
        footer = self.output[-1]
        expected = {"MSGS": "30", "INVALID": "5", "FLOODS": "11", "FAILED": "8", "LAST SEEN": ""}
        shown = {name: self.column_value(footer, name) for name in expected}
        self.assertEqual(shown, expected)

    def test_clark_row_shows_expected_values(self):
        clark = self.line_for("Clark")
        expected = {"MSGS": "20", "INVALID": "5", "FLOODS": "10", "FAILED": "2", "LAST SEEN": "1m ago"}
        shown = {name: self.column_value(clark, name) for name in expected}
        self.assertEqual(shown, expected)

    def test_last_seen_shows_time_since_last_activity(self):
        now = 10_000.0
        cases = [
            (59, "59s ago"),
            (60, "1m ago"),
            (3599, "59m ago"),
            (3600, "1h ago"),
        ]
        for seconds_ago, expected in cases:
            with self.subTest(seconds_ago=seconds_ago):
                row = replace(SNAPSHOT[0], last_activity=now - seconds_ago)
                server_line = render_dashboard((row,), now)[2]
                self.assertEqual(self.column_value(server_line, "LAST SEEN"), expected)

    def test_last_seen_shows_dash_without_activity(self):
        campbell_line = self.line_for("Campbell")
        self.assertEqual(self.column_value(campbell_line, "LAST SEEN"), "-")

    def test_header_has_every_field(self):
        header = self.output[1]
        expected = ["SERVER", "PORT", "STATUS", "UPTIME", "CLIENTS", "MSGS", "INVALID", "FLOODS", "FAILED", "LAST SEEN"]
        for name in expected:
            with self.subTest(name=name):
                self.assertEqual(self.column_value(header, name), name)

    def test_header_length_is_91(self):
        header = self.output[1]
        self.assertEqual(len(header), 91)


class RenderFrameTest(unittest.TestCase):
    def test_input_cuts_to_width(self):
        expected_result = HOME + "01234" + ERASE_TO_EOL + CLEAR_TO_END_OF_SCREEN
        result = render_frame(["0123456789"], 5)
        self.assertEqual(result, expected_result)

    def test_input_not_cut(self):
        expected_result = HOME + "01234" + ERASE_TO_EOL + CLEAR_TO_END_OF_SCREEN
        result = render_frame(["01234"], 10)
        self.assertEqual(result, expected_result)

    def test_proper_multiline_formatting_witout_clear(self):
        lines = ["Hello, ", "World!"] ; width = 5
        expected_result = HOME + "Hello" + ERASE_TO_EOL + "\n" + "World" + ERASE_TO_EOL + CLEAR_TO_END_OF_SCREEN
        self.assertEqual(render_frame(lines, width), expected_result)


if __name__ == "__main__":
    unittest.main()
