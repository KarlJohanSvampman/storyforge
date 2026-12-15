import unittest

from storyforge_node.comfyui_adapter import ComfyUIAdapter, build_conditioning_prompt


class ComfyUIAdapterTests(unittest.TestCase):
    def test_builds_prompt_from_immutable_character_and_environment_snapshots(self):
        manifest = {"clips": [{
            "scene_title": "The Arrival",
            "environment_snapshot": {
                "name": "Old Harbour",
                "description": "A crowded northern port",
                "visual_notes": "Wet cobblestones, gas lamps and timber warehouses",
                "scene_conditions": {"time_of_day": "night", "weather": "rain"},
            },
            "character_identity": [{
                "character_name": "Mara",
                "appearance": {"hair": "dark", "eyes": "green"},
                "wardrobe": {"coat": "navy wool"},
                "performance": {"mood": "apprehensive"},
                "prompt_guidance": "Keep facial proportions consistent with references.",
            }],
        }]}
        prompt = build_conditioning_prompt(manifest)
        for expected in (
            "The Arrival", "Old Harbour", "Wet cobblestones",
            "time_of_day", "Mara", "navy wool", "apprehensive",
            "Keep facial proportions consistent",
        ):
            self.assertIn(expected, prompt)

    def test_requires_scene_clips(self):
        with self.assertRaisesRegex(ValueError, "no scene clips"):
            build_conditioning_prompt({"clips": []})

    def test_replaces_nested_workflow_placeholders(self):
        workflow = {"1": {"inputs": {
            "text": "{{storyforge.prompt}}",
            "negative": "{{storyforge.negative_prompt}}",
            "image": "{{storyforge.reference:asset-1}}",
        }}}
        replacements = {
            "{{storyforge.prompt}}": "cinematic scene",
            "{{storyforge.negative_prompt}}": "blur",
            "{{storyforge.reference:asset-1}}": "storyforge/portrait.png",
        }
        prepared = ComfyUIAdapter._replace_placeholders(workflow, replacements)
        self.assertEqual(prepared["1"]["inputs"]["text"], "cinematic scene")
        self.assertEqual(prepared["1"]["inputs"]["negative"], "blur")
        self.assertEqual(prepared["1"]["inputs"]["image"], "storyforge/portrait.png")

    def test_rejects_unresolved_reference_placeholder(self):
        with self.assertRaisesRegex(ValueError, "Unresolved StoryForge"):
            ComfyUIAdapter._replace_placeholders(
                {"image": "{{storyforge.reference:missing}}"}, {},
            )


if __name__ == "__main__":
    unittest.main()
