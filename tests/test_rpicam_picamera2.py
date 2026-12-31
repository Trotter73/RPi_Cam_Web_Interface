import importlib.util
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "bin" / "rpicam_picamera2.py"
SPEC = importlib.util.spec_from_file_location("rpicam_picamera2", MODULE_PATH)
rpicam_picamera2 = importlib.util.module_from_spec(SPEC)
sys.modules["rpicam_picamera2"] = rpicam_picamera2
SPEC.loader.exec_module(rpicam_picamera2)


class FakeCamera(rpicam_picamera2.CameraAdapter):
    def start(self):
        self.started = True

    def stop(self):
        self.started = False

    def set_preview(self, path, width, quality, divider):
        self.preview = (width, quality, divider)

    def capture_still(self, path, width, height, quality):
        self.still = (width, height, quality)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"jpg")

    def describe(self):
        return {"model": "fake", "width": 2592, "height": 1944, "video_width": 1920, "video_height": 1080}

    def noir_tuning(self):
        return "fake_noir.json"

    def start_recording(self, path, width, height, fps, playback_fps, bitrate):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"h264")

    def stop_recording(self):
        pass

    def set_controls(self, controls):
        self.controls = controls

    def motion_frame(self):
        return None

    def set_overlay(self, mode, text, size, position):
        self.overlay = (mode, text, size, position)

    def set_orientation(self, rotation, hflip, vflip):
        self.orientation = (rotation, hflip, vflip)


class Picamera2BackendTests(unittest.TestCase):
    def test_read_config_ignores_comments_and_blank_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_file = Path(tmp) / "raspimjpeg"
            config_file.write_text("# comment\n\nwidth 640\nmotion_detection false\nflag_only\n")

            parsed = rpicam_picamera2.read_config_file(config_file)

        self.assertEqual(parsed["width"], "640")
        self.assertEqual(parsed["motion_detection"], "false")
        self.assertEqual(parsed["flag_only"], "")

    def test_expand_path_applies_date_and_index_tokens(self):
        value = rpicam_picamera2.expand_path(
            "/var/www/media/vi_%v_%Y%M%D_%h%m%s.mp4",
            "0007",
            now=datetime(2026, 7, 7, 8, 9, 10),
        )

        self.assertEqual(str(value), "/var/www/media/vi_0007_20260707_080910.mp4")

    def test_next_index_uses_existing_thumbnail_indexes(self):
        with tempfile.TemporaryDirectory() as tmp:
            media = Path(tmp)
            (media / "im_0001.jpg.i0001.th.jpg").write_text("")
            (media / "im_0002.jpg.i0002.th.jpg").write_text("")

            index = rpicam_picamera2.next_index(media, "i")

        self.assertEqual(index, "0003")

    def test_status_strings_match_existing_web_ui_contract(self):
        state = rpicam_picamera2.BackendState(
            config=dict(rpicam_picamera2.DEFAULT_CONFIG),
            camera=FakeCamera(),
        )

        self.assertEqual(state.status(), "halted")
        state.running = True
        self.assertEqual(state.status(), "ready")
        state.motion = True
        self.assertEqual(state.status(), "md_ready")
        state.timelapse = True
        self.assertEqual(state.status(), "tl_md_ready")
        state.video = True
        self.assertEqual(state.status(), "tl_md_video")
        state.image = True
        self.assertEqual(state.status(), "image")

    def test_ffmpeg_remux_command_matches_trixie_plan(self):
        cmd = rpicam_picamera2.ffmpeg_remux_command(
            25,
            Path("/var/www/media/test.h264"),
            Path("/var/www/media/test.mp4"),
        )

        self.assertEqual(
            cmd,
            [
                "ffmpeg",
                "-y",
                "-framerate",
                "25",
                "-i",
                "/var/www/media/test.h264",
                "-c",
                "copy",
                "/var/www/media/test.mp4",
            ],
        )

    def make_state(self, tmp, **config):
        base = dict(rpicam_picamera2.DEFAULT_CONFIG)
        base["user_config"] = str(Path(tmp) / "uconfig")
        base["status_file"] = str(Path(tmp) / "status")
        return rpicam_picamera2.BackendState(
            config={**base, **config}, camera=FakeCamera(), base_config=base
        )

    def test_rotation_and_flip_reach_the_camera(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = self.make_state(tmp)
            state.handle_command("ro 180")
            self.assertEqual(state.camera.orientation, (180, False, False))
            state.handle_command("fl 1")
            self.assertEqual(state.camera.orientation, (180, True, False))

    def test_white_balance_reaches_the_camera(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = self.make_state(tmp)
            state.handle_command("wb sun")
            self.assertEqual(state.camera.controls["AwbMode"], 5)
            self.assertTrue(state.camera.controls["AwbEnable"])
            state.handle_command("wb off")
            state.handle_command("ag 200 120")
            self.assertFalse(state.camera.controls["AwbEnable"])
            self.assertEqual(state.camera.controls["ColourGains"], (2.0, 1.2))

    def test_motion_events(self):
        import numpy as np

        noise = np.random.default_rng(1)

        def picture(spot=None, light=0):
            frame = noise.normal(100 + light, 6, (128, 170))
            if spot is not None:
                frame[50:75, spot : spot + 20] += 60
            return frame.clip(0, 255).astype(np.uint8)

        detector = rpicam_picamera2.MotionDetector()
        now = 0.0
        events = []

        def run(seconds, make, scene=1):
            nonlocal now
            for step in range(int(seconds * 5)):
                event = detector.update(make(step), scene, 50, 5, now)
                if event is not None:
                    events.append((event, round(now, 1)))
                now += 0.2

        run(10, lambda n: picture())
        run(10, lambda n: picture(light=n))
        run(5, lambda n: picture(light=90))
        run(5, lambda n: picture(), scene=2)
        self.assertEqual(events, [], "noise, changing light and new settings are not motion")
        run(4, lambda n: picture(spot=n * 6))
        self.assertEqual([event for event, _ in events], [True])
        run(10, lambda n: picture())
        self.assertEqual([event for event, _ in events], [True, False])

    def test_live_view_orientation_matches_a_turned_photo(self):
        import io

        from PIL import Image, ImageOps

        corners = Image.new("RGB", (64, 32))
        for colour, x, y in (("red", 0, 0), ("lime", 32, 0), ("blue", 0, 16), ("white", 32, 16)):
            corners.paste(colour, (x, y, x + 32, y + 16))
        jpeg = io.BytesIO()
        corners.save(jpeg, "JPEG", quality=95)

        def look(image):
            w, h = image.size
            points = [(w // 4, h // 4), (3 * w // 4, h // 4), (w // 4, 3 * h // 4), (3 * w // 4, 3 * h // 4)]
            return image.size, [tuple(c > 128 for c in image.convert("RGB").getpixel(p)) for p in points]

        with tempfile.TemporaryDirectory() as tmp:
            live, photo = Path(tmp) / "cam.jpg", Path(tmp) / "photo.jpg"
            preview = rpicam_picamera2.PreviewFile(live)
            for rotation in (0, 90, 270):
                for hflip in (False, True):
                    for vflip in (False, True):
                        preview.set_orientation(rpicam_picamera2.exif_orientation(rotation, hflip, vflip))
                        preview.write(jpeg.getvalue())
                        photo.write_bytes(jpeg.getvalue())
                        rpicam_picamera2.turn_jpeg(photo, rotation, hflip, vflip)
                        with Image.open(live) as a, Image.open(photo) as b:
                            self.assertEqual(look(ImageOps.exif_transpose(a)), look(b), (rotation, hflip, vflip))

    def test_noir_tuning_is_kept_by_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = self.make_state(tmp)
            restarts = []
            original = rpicam_picamera2.restart_program
            rpicam_picamera2.restart_program = lambda: restarts.append(1)
            try:
                state.handle_command("ni 1")
                state.handle_command("ni 1")
            finally:
                rpicam_picamera2.restart_program = original
            self.assertEqual(len(restarts), 1)
            state.handle_command("br 70")
            state.handle_command("rs 1")
            saved = rpicam_picamera2.read_config_file(state.user_config_file)
            self.assertEqual(saved, {**saved, "noir_tuning": "fake_noir.json"})
            self.assertNotIn("brightness", saved)

    def test_overlay_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = self.make_state(tmp)
            state.handle_command("an Martin's \"shed\" & 50% %D")
            state.handle_command("ov all")
            state.handle_command("os huge")
            state.handle_command("op top")
            self.assertEqual(state.camera.overlay, ("all", "Martin's \"shed\" & 50% %D", "medium", "top"))
            saved = rpicam_picamera2.read_config_file(state.user_config_file)
            self.assertEqual(saved["annotation"], "Martin's \"shed\" & 50% %D")
            state.handle_command("rs 1")
            self.assertEqual(state.camera.overlay[0], "off")

    def test_overlay_reads_the_same_whichever_way_the_picture_is_turned(self):
        import numpy as np

        overlay = rpicam_picamera2.Overlay("Garden", "large", "bottom")
        for rotation in (0, 90, 270):
            width, height = (320, 256) if rotation == 0 else (256, 320)
            seen = []
            for hflip in (False, True):
                for vflip in (False, True):
                    turn = (rotation, hflip, vflip)
                    rgb = np.full((height, width + 16, 4), 100, np.uint8)
                    yuv = np.full((height * 3 // 2, width + 64), 100, np.uint8)
                    overlay.draw(rgb, {"size": (width, height), "format": "XBGR8888"}, turn)
                    overlay.draw(yuv, {"size": (width, height), "format": "YUV420"}, turn)
                    seen.append(overlay._as_seen(rgb[:, :width, 0], turn))
                    seen.append(overlay._as_seen(yuv[:height, :width], turn))
                    # Nothing is written into the padding.
                    self.assertTrue((rgb[:, width:] == 100).all() and (yuv[:height, width:] == 100).all())
            for picture in seen[1:]:
                self.assertTrue((picture == seen[0]).all())
            self.assertEqual(seen[0].shape, (256, 320))
            self.assertTrue((seen[0][:200] == 100).all())
            self.assertEqual(seen[0][-1, 0], overlay.BACKGROUND)

    def test_sizes_fit_the_camera(self):
        fit = rpicam_picamera2.fit_size
        self.assertEqual(fit(0, 0, (4608, 2592)), (4608, 2592))
        self.assertEqual(fit(2592, 1944, (3280, 2464)), (2592, 1944))
        self.assertEqual(fit(4056, 3040, (2592, 1944)), (2592, 1942))
        self.assertEqual(fit(1920, 1080, (1456, 1088)), (1456, 818))

    def test_saved_settings_are_applied_at_start_and_cleared_by_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = self.make_state(tmp, rotation="90", white_balance="cloudy")
            state.start_camera()
            self.assertEqual(state.camera.orientation, (90, False, False))
            self.assertEqual(state.camera.controls["AwbMode"], 6)
            state.handle_command("rs 1")
            self.assertEqual(state.camera.orientation, (0, False, False))
            self.assertEqual(state.camera.controls["AwbMode"], 0)


class VersionTests(unittest.TestCase):
    def test_the_readme_has_the_same_version(self):
        root = MODULE_PATH.parents[1]
        version = rpicam_picamera2.installed_version(root / "www")
        self.assertRegex(version, r"^\d+\.\d+\.\d+(-beta)?$")
        self.assertIn(f"\nVersion {version}\n", (root / "README.md").read_text())

    def test_a_missing_version_is_not_a_problem(self):
        self.assertEqual(rpicam_picamera2.installed_version(Path("/nonexistent")), "unknown")


if __name__ == "__main__":
    unittest.main()
