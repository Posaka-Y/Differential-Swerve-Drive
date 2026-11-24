import base64
import json
import tempfile
import unittest
from pathlib import Path

from course_map_io import load_grid, read_metadata, write_map
from export_map_overlay import export_overlay
from merge_3m_map import merge_maps


class CourseMapTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def map(self, name, pixels, origin="[1.5, -2.0, 0.0]", resolution="0.025"):
        metadata = (
            f"image: course-map.pgm\nresolution: {resolution}\norigin: {origin}\n"
            "mode: trinary\nnegate: 0\noccupied_thresh: 0.65\nfree_thresh: 0.196\n"
        )
        directory = self.root / name
        write_map(directory, 2, 2, bytes(pixels), metadata)
        return directory / "course-map.yaml"

    def test_merge_only_fills_unknown_cells(self):
        baseline = self.map("base", [0, 205, 254, 205])
        extension = self.map("incoming", [254, 0, 0, 254])
        out = self.root / "combined"

        summary = merge_maps(baseline, extension, out)

        metadata = out / "course-map.yaml"
        _, settings, _, _ = read_metadata(metadata)
        self.assertEqual(load_grid(metadata, settings), (2, 2, bytes([0, 0, 254, 254])))
        self.assertEqual(summary["conflicts_kept_from_original"], 2)
        self.assertEqual(summary["added_free"], 1)
        self.assertEqual(summary["added_occupied"], 1)

    def test_merge_rejects_another_resolution_before_writing(self):
        baseline = self.map("base", [205] * 4)
        extension = self.map("incoming", [0] * 4, resolution="0.010")
        out = self.root / "combined"

        with self.assertRaisesRegex(
            ValueError, "share dimensions, origin and resolution"
        ):
            merge_maps(baseline, extension, out)
        self.assertFalse(out.exists())

    def test_overlay_uses_map_coordinates_and_escapes_embedded_label(self):
        metadata = self.map("base", [0, 205, 254, 205])
        source = self.root / "source.html"
        source.write_text(
            '<script type="application/json" id="example-data">{"example":[]}</script>'
        )
        output = self.root / "result.html"
        export_overlay(metadata, source, output, label="demo </script>")

        content = output.read_text()
        marker = '<script type="application/json" id="example-map">'
        data = json.loads(content.split(marker, 1)[1].split("</script>", 1)[0])
        self.assertEqual((data["x"], data["y"]), (1.5, -2.0))
        self.assertEqual((data["width"], data["height"]), (0.05, 0.05))
        self.assertEqual(data["label"], "demo </script>")
        self.assertTrue(
            base64.b64decode(data["image"].split(",", 1)[1]).startswith(b"\x89PNG")
        )
        self.assertIn('{"example": []}', content)


if __name__ == "__main__":
    unittest.main()
