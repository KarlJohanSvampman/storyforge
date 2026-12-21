import json
import unittest

from storyforge_motion_conditioning.facial_rig import (
    StoryForgeFacialMorphTargetSequence, build_morph_target_sequence,
)


def envelope():
    return {
        "schema": "storyforge.motion-conditioning", "version": 1, "channel": "face",
        "composition_id": "composition-1", "offset_ms": 175, "duration_ms": 100,
        "coordinate_space": "normalized_blendshape_intensity",
        "samples": [
            {"timestamp_ms": 0, "channels": {"jawOpen": 0.5, "mouthSmileLeft": 0.25}},
            {"timestamp_ms": 100, "channels": {"jawOpen": 1.0, "mouthSmileLeft": 0.75}},
        ],
        "facial_rig": {
            "asset_id": "character-asset", "asset_version": 2, "asset_sha256": "a" * 64,
            "rig_signature": "sha256:face-rig", "profile_revision": 3,
            "profile": {
                "schema": "storyforge.facial-rig-profile", "version": 1,
                "label": "Lead face",
                "mappings": {"jawOpen": "MouthOpen", "mouthSmileLeft": "Smile_L"},
                "scales": {"jawOpen": 0.8, "mouthSmileLeft": 2.0},
            },
        },
    }


class FacialMorphTargetSequenceTests(unittest.TestCase):
    def test_maps_recorded_channels_to_character_specific_target_names_and_scales(self):
        result = build_morph_target_sequence(envelope())
        self.assertEqual(result["coordinate_space"], "character-glb-morph-target-weights")
        self.assertEqual(result["character_asset"]["id"], "character-asset")
        self.assertEqual(result["character_asset"]["version"], 2)
        self.assertEqual(result["character_asset"]["facial_rig_profile_revision"], 3)
        self.assertEqual(result["samples"][0]["targets"], {"MouthOpen": 0.4, "Smile_L": 0.5})
        self.assertEqual(result["samples"][1]["targets"], {"MouthOpen": 0.8, "Smile_L": 1.0})

    def test_unmapped_channels_are_omitted_and_missing_mapped_channels_are_neutral(self):
        data = envelope()
        data["samples"][0]["channels"] = {"jawOpen": 0.25}
        result = build_morph_target_sequence(data)
        self.assertEqual(result["samples"][0]["targets"], {"MouthOpen": 0.2, "Smile_L": 0.0})

    def test_preserves_capture_timestamps_and_scene_offset(self):
        result = build_morph_target_sequence(envelope())
        self.assertEqual([sample["timestamp_ms"] for sample in result["samples"]], [0, 100])
        self.assertEqual(result["offset_ms"], 175)

    def test_rejects_missing_profile_and_invalid_asset_identity(self):
        data = envelope()
        del data["facial_rig"]
        with self.assertRaisesRegex(ValueError, "profile is required"):
            build_morph_target_sequence(data)
        data = envelope()
        data["facial_rig"]["asset_sha256"] = "bad"
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            build_morph_target_sequence(data)

    def test_rejects_duplicate_targets_and_unknown_channels(self):
        data = envelope()
        data["facial_rig"]["profile"]["mappings"]["mouthSmileLeft"] = "MouthOpen"
        with self.assertRaisesRegex(ValueError, "only be assigned"):
            build_morph_target_sequence(data)
        data = envelope()
        data["facial_rig"]["profile"]["mappings"]["notAChannel"] = "Target"
        with self.assertRaisesRegex(ValueError, "unknown canonical"):
            build_morph_target_sequence(data)

    def test_rejects_non_monotonic_timestamps_and_invalid_weights(self):
        data = envelope()
        data["samples"][1]["timestamp_ms"] = 0
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            build_morph_target_sequence(data)
        data = envelope()
        data["samples"][0]["channels"]["jawOpen"] = float("nan")
        with self.assertRaisesRegex(ValueError, "finite number"):
            build_morph_target_sequence(data)

    def test_comfyui_node_returns_serialized_sequence(self):
        node = StoryForgeFacialMorphTargetSequence()
        output = node.generate(json.dumps(envelope()))[0]
        self.assertEqual(json.loads(output)["schema"], "storyforge.facial-morph-conditioning")


if __name__ == "__main__":
    unittest.main()
