import json
import unittest

from storyforge_motion_conditioning.facial import (
    FACIAL_CHANNELS, StoryForgeFacialExpressionSequence, _interpolate_face_samples, render_facial_guide,
)


def envelope():
    return {
        "schema": "storyforge.motion-conditioning",
        "version": 1,
        "channel": "face",
        "composition_id": "test-composition",
        "offset_ms": 250,
        "duration_ms": 1000,
        "coordinate_space": "normalized_blendshape_intensity",
        "channel_schema": "arkit-52",
        "samples": [
            {"timestamp_ms": 0, "channels": {"jawOpen": 0.0, "mouthSmileLeft": 0.0,
                                                "mouthSmileRight": 0.0, "eyeBlinkLeft": 0.0}},
            {"timestamp_ms": 1000, "channels": {"jawOpen": 1.0, "mouthSmileLeft": 0.8,
                                                   "mouthSmileRight": 0.8, "eyeBlinkLeft": 1.0}},
        ],
    }


class FacialExpressionSequenceTests(unittest.TestCase):
    def test_channel_schema_contains_arkit_52_channels(self):
        self.assertEqual(len(FACIAL_CHANNELS), 52)
        self.assertIn("jawOpen", FACIAL_CHANNELS)
        self.assertIn("eyeBlinkLeft", FACIAL_CHANNELS)

    def test_interpolates_channel_values_between_source_timestamps(self):
        data = envelope()["samples"]
        channels = _interpolate_face_samples(data, 500)
        self.assertAlmostEqual(channels["jawOpen"], 0.5)
        self.assertAlmostEqual(channels["mouthSmileLeft"], 0.4)
        self.assertAlmostEqual(channels["eyeBlinkLeft"], 0.5)

    def test_missing_channels_are_neutral_during_interpolation(self):
        samples = [
            {"timestamp_ms": 0, "channels": {"jawOpen": 0.2}},
            {"timestamp_ms": 100, "channels": {"jawOpen": 0.6}},
        ]
        channels = _interpolate_face_samples(samples, 50)
        self.assertAlmostEqual(channels["jawOpen"], 0.4)
        self.assertEqual(channels["tongueOut"], 0.0)

    def test_render_returns_rgb_frame_bytes(self):
        frame = render_facial_guide({"jawOpen": 0.8, "mouthSmileLeft": 0.5}, 256, 256)
        self.assertEqual(len(frame), 256 * 256 * 3)
        self.assertGreater(sum(frame), 0)

    def test_expression_changes_rendered_guide(self):
        neutral = render_facial_guide({}, 256, 256)
        expressive = render_facial_guide({"jawOpen": 1.0, "mouthSmileLeft": 0.9,
                                          "mouthSmileRight": 0.9, "eyeBlinkLeft": 1.0}, 256, 256)
        self.assertNotEqual(neutral, expressive)

    def test_node_rejects_wrong_channel_or_schema(self):
        node = StoryForgeFacialExpressionSequence()
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            node.generate(json.dumps({"schema": "wrong", "version": 1}), 128, 128)
        data = envelope()
        data["channel"] = "body"
        with self.assertRaisesRegex(ValueError, "requires a face channel"):
            node.generate(json.dumps(data), 128, 128)

    def test_node_rejects_wrong_coordinate_space(self):
        data = envelope()
        data["coordinate_space"] = "actor-local-meters"
        with self.assertRaisesRegex(ValueError, "normalized blendshape"):
            StoryForgeFacialExpressionSequence().generate(json.dumps(data), 128, 128)

    def test_node_rejects_non_monotonic_samples_before_loading_torch(self):
        data = envelope()
        data["samples"][1]["timestamp_ms"] = 0
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            StoryForgeFacialExpressionSequence().generate(json.dumps(data), 128, 128)

    def test_node_rejects_missing_channel_maps(self):
        data = envelope()
        del data["samples"][0]["channels"]
        with self.assertRaisesRegex(ValueError, "channels object"):
            StoryForgeFacialExpressionSequence().generate(json.dumps(data), 128, 128)

    def test_node_enforces_batch_pixel_budget_before_loading_torch(self):
        data = envelope()
        data["duration_ms"] = 10000
        with self.assertRaisesRegex(ValueError, "pixel budget"):
            StoryForgeFacialExpressionSequence().generate(json.dumps(data), 1024, 1024, 60)

    def test_renderer_clamps_out_of_range_channel_values(self):
        frame = render_facial_guide({"jawOpen": 12, "mouthPucker": -3}, 128, 128)
        self.assertEqual(len(frame), 128 * 128 * 3)


if __name__ == "__main__":
    unittest.main()
