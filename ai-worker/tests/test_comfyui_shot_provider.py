import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from storyforge_ai_worker.comfyui import (
    ComfyUIShotProvider, _reference_ids, _replace, build_shot_prompt,
)


class ComfyUIShotProviderTests(unittest.TestCase):
    def test_builds_one_shot_prompt_from_storyforge_request(self):
        request = {
            "prompt_text": "Mara enters the rain-soaked station.",
            "shot": {
                "key": "station-arrival", "title": "Station arrival",
                "duration_ms": 5000, "intent": "Reveal her anxiety",
                "camera": {"lens_mm": 35, "movement": "slow push-in"},
            },
            "sections": {"script": "A late train arrives."},
            "environment": {"name": "Northern station", "weather": "rain"},
            "characters": [{"character_name": "Mara", "visual_identity": {"revision": 3}}],
            "continuity": {"continuity_policy": "Keep the same face and coat."},
            "instructions": ["No subtitles."],
        }
        prompt = build_shot_prompt(request)
        for expected in ("exactly one", "Station arrival", "5000", "slow push-in",
                         "Northern station", "revision", "same face and coat", "No subtitles"):
            self.assertIn(expected, prompt)

    def test_reference_discovery_only_includes_images_not_video_or_audio(self):
        manifest = {
            "characters": [{
                "visual_identity": {"references": [
                    {"id": "portrait", "media_type": "image", "content_type": "image/png", "sha256": "a"},
                    {"id": "previous-video", "media_type": "video", "content_type": "video/mp4", "sha256": "b"},
                ]},
            }],
            "audio": {"reference_assets": [
                {"id": "ambience", "media_type": "audio", "content_type": "audio/wav", "sha256": "c"},
            ]},
        }
        self.assertEqual(list(_reference_ids(manifest)), ["portrait"])

    def test_replaces_nested_workflow_placeholders_and_rejects_unknown_tokens(self):
        graph = {"1": {"inputs": {"text": "{{storyforge.prompt_text}}",
                                  "image": "{{storyforge.reference:portrait}}"}}}
        prepared = _replace(graph, {
            "{{storyforge.prompt_text}}": "one shot",
            "{{storyforge.reference:portrait}}": "portrait.png",
        })
        self.assertEqual(prepared["1"]["inputs"]["text"], "one shot")
        self.assertEqual(prepared["1"]["inputs"]["image"], "portrait.png")
        with self.assertRaisesRegex(ValueError, "Unresolved StoryForge"):
            _replace({"image": "{{storyforge.reference:missing}}"}, {})

    def test_requires_existing_workflow_and_comfyui_url(self):
        with TemporaryDirectory() as folder:
            workflow = Path(folder) / "workflow.json"
            workflow.write_text('{"1": {"inputs": {}}}', encoding="utf-8")
            provider = ComfyUIShotProvider(
                base_url="http://localhost:8188", workflow_path=str(workflow),
            )
            self.assertEqual(provider.name, "ComfyUI")


if __name__ == "__main__":
    unittest.main()
