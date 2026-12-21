import json
import unittest

from storyforge_motion_conditioning.nodes import StoryForgeBodyPoseSequence, render_pose_frame


def envelope():
    return {
        "schema": "storyforge.motion-conditioning", "version": 1, "channel": "body",
        "composition_id": "test-composition", "offset_ms": 100, "duration_ms": 1000,
        "coordinate_space": "actor-local-meters",
        "samples": [
            {"timestamp_ms": 0, "skeleton": {"joints": {
                "head": {"x": 0, "y": 1.8, "z": 0}, "chest": {"x": 0, "y": 1.3, "z": 0},
                "pelvis": {"x": 0, "y": 0.9, "z": 0},
                "left_shoulder": {"x": -0.2, "y": 1.4, "z": 0},
                "left_elbow": {"x": -0.4, "y": 1.2, "z": 0},
                "left_wrist": {"x": -0.5, "y": 1.0, "z": 0},
            }}},
            {"timestamp_ms": 1000, "skeleton": {"joints": {
                "head": {"x": 0.2, "y": 1.8, "z": 0}, "chest": {"x": 0.2, "y": 1.3, "z": 0},
                "pelvis": {"x": 0.2, "y": 0.9, "z": 0},
                "left_shoulder": {"x": 0, "y": 1.4, "z": 0},
                "left_elbow": {"x": -0.2, "y": 1.2, "z": 0},
                "left_wrist": {"x": -0.3, "y": 1.0, "z": 0},
            }}},
        ],
    }


class PoseRenderingTests(unittest.TestCase):
    def test_render_returns_rgb_frame_bytes(self):
        frame = render_pose_frame({"head": (0.0, 1.8, 0.0)}, 128, 128)
        self.assertEqual(len(frame), 128 * 128 * 3)
        self.assertGreater(sum(frame), 0)

    def test_node_rejects_non_body_or_wrong_schema(self):
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            StoryForgeBodyPoseSequence().generate(json.dumps({"schema": "wrong", "version": 1}), 128, 128)

    def test_node_rejects_non_monotonic_samples_before_loading_torch(self):
        data = envelope()
        data["samples"][1]["timestamp_ms"] = 0
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            StoryForgeBodyPoseSequence().generate(json.dumps(data), 128, 128)

    def test_node_enforces_batch_pixel_budget_before_loading_torch(self):
        data = envelope()
        data["duration_ms"] = 10000
        with self.assertRaisesRegex(ValueError, "pixel budget"):
            StoryForgeBodyPoseSequence().generate(json.dumps(data), 1024, 1024, 60)


if __name__ == "__main__":
    unittest.main()
