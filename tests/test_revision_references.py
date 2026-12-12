"""Exercise linked scene revisions with fixed inputs and no model calls."""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from production_runner import revision_changes
from cuetocut.engine import production
from cuetocut.engine.media import digest


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is required for reference frame comparisons")
class LinkedSceneTests(unittest.TestCase):
    def test_rebuilds_only_scenes_whose_reference_frame_changed(self):
        for reference in ("changed_pixels", "same_file", "same_pixels"):
            with self.subTest(reference=reference), tempfile.TemporaryDirectory() as folder:
                same_frame = reference != "changed_pixels"
                image_header = b"P6\n2 2\n255\n"
                root = Path(folder).resolve()
                original = root / "versions" / "base"
                original.mkdir(parents=True)
                paths = [original / f"scene-{number}.ppm" for number in range(1, 4)]
                for number, path in enumerate(paths, 1):
                    path.write_bytes(image_header + bytes([number, 80, 120]) * 4)
                new_first = root / "new-first.ppm"
                new_second = root / "new-second.ppm"
                first = paths[0].read_bytes() if same_frame else image_header + bytes([250, 80, 120]) * 4
                if reference == "same_pixels":
                    first = first.replace(b"P6\n", b"P6\n# Updated image metadata\n", 1)
                new_first.write_bytes(first)
                new_second.write_bytes(image_header + bytes([100, 130, 90]) * 4)
                shots = [{"visual": f"scene {number}", "motion": "", "kind": "illustration", "motion_value": 0}
                         for number in range(1, 4)]
                shots[1].update(reference_shot=1, reference_moment="end")
                story = {"style": "pastel", "shots": shots}
                scenes = [{"number": number, "source_file": path.name, "source_sha256": digest(path),
                           "animated": False, "start": number - 1, "end": number}
                          for number, path in enumerate(paths, 1)]
                previous = {"story": story, "scenes": scenes}
                revised_story = {**story, "shots": [{**shots[0], "visual": "different opening"}, *shots[1:]]}
                project = {"current_version": "base", "genre": "factual", "motion": 0}
                job = {"id": "revision", "kind": "revise", "provider": "ollama"}
                with patch.object(production, "Graphics") as graphics:
                    draw = graphics.return_value.draw
                    draw.side_effect = lambda number, *_: {1: new_first, 2: new_second}[number]
                    media, _ = production.make_media(job, project, revised_story, root, root, [], previous,
                                                      notify=lambda *_: None)
                self.assertEqual([source["path"] for source in media],
                                 [new_first, paths[1] if same_frame else new_second, paths[2]])
                self.assertEqual([call.args[0] for call in draw.call_args_list], [1] if same_frame else [1, 2])
                self.assertEqual(media[1].get("reference_scene"), None if same_frame else 1)
                if not same_frame:
                    self.assertEqual(draw.call_args.args[2], new_first)
                revised = {**previous, "story": revised_story, "scenes": [
                    {**scene, "source_sha256": digest(source["path"]), "reference_scene": source.get("reference_scene")}
                    for scene, source in zip(scenes, media, strict=True)
                ]}
                expected = [{"number": 1, "aspects": ["visual"], "requested": True}]
                if not same_frame:
                    expected.append({"number": 2, "aspects": ["visual"], "requested": False, "reference_scene": 1})
                self.assertEqual(revision_changes(revised, previous, [{"scenes": [1]}]), expected)
