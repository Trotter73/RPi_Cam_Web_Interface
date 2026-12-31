import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "bin" / "rpicam_pantilt.py"
SPEC = importlib.util.spec_from_file_location("rpicam_pantilt", MODULE_PATH)
pantilt = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pantilt)


class PanTiltTests(unittest.TestCase):
    def test_page_range_maps_to_limits(self):
        pan = pantilt.build(pantilt.load_settings("/nonexistent")).axes[0]
        for value, angle in ((50, -90), (150, 0), (250, 90), (999, 90), (-5, -90)):
            pan.aim(value)
            self.assertAlmostEqual(pan.target, angle)

    def test_inverted_axis(self):
        axis = pantilt.Axis(1, (50, 250), -90, 90, True)
        axis.aim(250)
        self.assertAlmostEqual(axis.target, -90)

    def test_movement_is_stepped_and_ends_at_the_target(self):
        axis = pantilt.Axis(1, (50, 250), -90, 90, False)
        axis.current = 0
        axis.aim(160)
        self.assertEqual(axis.next_angle(2), 2)
        axis.current = 8
        self.assertAlmostEqual(axis.next_angle(2), 9)

    def test_newest_of_several_merged_messages_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            pipe = pantilt.open_pipe(os.path.join(tmp, "FIFO_pipan"))
            try:
                os.write(pipe, b"servo 60 100 servo 70 110 servo 80")
                position, rest = pantilt.read_position(pipe, "")
                self.assertEqual(position, (70, 110))
                os.write(pipe, b" 120 ")
                position, rest = pantilt.read_position(pipe, rest)
                self.assertEqual(position, (80, 120))
            finally:
                os.close(pipe)

    def test_an_ordinary_file_is_replaced_by_a_pipe(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "FIFO_pipan"
            path.write_text("servo 60 100 ")
            os.close(pantilt.open_pipe(str(path)))
            self.assertTrue(path.is_fifo())


if __name__ == "__main__":
    unittest.main()
