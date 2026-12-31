import importlib.util
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "bin" / "rpicam_timelapse.py"
SPEC = importlib.util.spec_from_file_location("rpicam_timelapse", MODULE_PATH)
rpicam_timelapse = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rpicam_timelapse)

SENSORS = [(2592, 1944), (3280, 2464), (4056, 3040), (4608, 2592), (1456, 1088), (1944, 2592), (640, 480)]


class TimelapseTests(unittest.TestCase):
    def test_every_size_suits_the_encoder(self):
        for size in SENSORS:
            width, height = rpicam_timelapse.video_size(*size)
            with self.subTest(size=size):
                self.assertLessEqual(width, 1920)
                self.assertLessEqual(height, 1080)
                self.assertEqual((width % 64, height % 16), (0, 0))
                self.assertAlmostEqual(width / height, size[0] / size[1], delta=0.05)

    def test_photos_are_read_smaller_when_that_loses_little(self):
        self.assertEqual(rpicam_timelapse.reduction(640, 640), 0)
        self.assertEqual(rpicam_timelapse.reduction(4608, 1920), 1)
        self.assertEqual(rpicam_timelapse.reduction(8000, 1408), 2)


if __name__ == "__main__":
    unittest.main()
