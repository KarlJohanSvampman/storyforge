import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from storyforge_ai_worker.comfyui import (
    ComfyUIShotProvider, _reference_ids, _replace, _render_parameters, build_shot_prompt, validate_workflow_template,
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

    def test_workflow_preflight_requires_exactly_one_prompt_slot(self):
        valid = {"1": {"class_type": "CLIPTextEncode", "inputs": {
            "text": "{{storyforge.prompt_text}}", "clip": ["2", 0],
        }}}
        validate_workflow_template(valid)
        for invalid in (
            {"1": {"inputs": {"text": "static prompt"}}},
            {"1": {"inputs": {"text": "{{storyforge.prompt_text}} {{storyforge.prompt_text}}"}}},
            {"1": {"inputs": {"text": "{{storyforge.unknown_slot}}"}}},
            {"1": {"class_type": "CLIPTextEncode"}},
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    validate_workflow_template(invalid)

    def test_workflow_preflight_allows_negative_and_reference_slots(self):
        workflow = {"1": {"inputs": {
            "text": "{{storyforge.prompt_text}}",
            "negative": "{{storyforge.negative_prompt}}",
            "image": "{{storyforge.reference:portrait-123}}",
        }}}
        validate_workflow_template(workflow)

    def test_workflow_preflight_requires_reference_ids_in_the_shot_package(self):
        workflow = {"1": {"inputs": {
            "text": "{{storyforge.prompt_text}}",
            "image": "{{storyforge.reference:portrait-123}}",
        }}}
        validate_workflow_template(workflow, {"portrait-123"})
        with self.assertRaisesRegex(ValueError, "not present in the immutable shot package"):
            validate_workflow_template(workflow, {"different-reference"})

    def test_workflow_preflight_rejects_empty_reference_ids(self):
        workflow = {"1": {"inputs": {
            "text": "{{storyforge.prompt_text}}",
            "image": "{{storyforge.reference:}}",
        }}}
        with self.assertRaises(ValueError):
            validate_workflow_template(workflow, set())

    def test_workflow_preflight_allows_render_parameter_slots(self):
        workflow = {"1": {"inputs": {
            "text": "{{storyforge.prompt_text}}",
            "width": "{{storyforge.width}}", "height": "{{storyforge.height}}",
            "length": "{{storyforge.frames}}", "seed": "{{storyforge.seed}}", "fps": "{{storyforge.fps}}",
        }}}
        validate_workflow_template(workflow, set())

    def test_render_parameters_are_bounded_and_have_safe_defaults(self):
        from storyforge_ai_worker.comfyui import _render_parameters
        self.assertEqual(_render_parameters({}), {"width": 480, "height": 272, "frames": 33, "seed": 0, "fps": 24})
        request = {"shot": {"generation_constraints": {
            "width": 832, "height": 480, "frame_count": 49, "seed": 1234, "frame_rate": 24,
        }}}
        self.assertEqual(_render_parameters(request), {"width": 832, "height": 480, "frames": 49, "seed": 1234, "fps": 24})
        for constraints in ({"width": 481}, {"frame_count": 0}, {"seed": -1}, {"height": 3000}, {"frame_rate": 61}, {"width": 480.5}):
            with self.subTest(constraints=constraints), self.assertRaises(ValueError):
                _render_parameters({"shot": {"generation_constraints": constraints}})

    def test_selects_only_worker_configured_generation_profiles(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            workflow = root / "wan-api.json"
            workflow.write_text('{"1": {"inputs": {"text": "{{storyforge.prompt_text}}"}}}', encoding="utf-8")
            profiles = root / "profiles.json"
            profiles.write_text(json.dumps({
                "default_profile_id": "wan22-ti2v-5b-lowvram",
                "profiles": [{
                    "id": "wan22-ti2v-5b-lowvram", "name": "Wan 2.2 TI2V-5B · Low VRAM",
                    "model_name": "Wan 2.2 TI2V-5B", "workflow_path": str(workflow),
                    "default_parameters": {"width": 480, "height": 272, "frame_count": 33, "frame_rate": 24},
                }],
            }), encoding="utf-8")
            provider = ComfyUIShotProvider(base_url="http://localhost:8188", profiles_path=str(profiles))
            profile_id, profile = provider._select_profile({"shot": {"generation_constraints": {}}})
            self.assertEqual(profile_id, "wan22-ti2v-5b-lowvram")
            self.assertEqual(profile["model_name"], "Wan 2.2 TI2V-5B")
            self.assertEqual(_render_parameters({"shot": {"generation_constraints": {}}}, profile["default_parameters"]),
                             {"width": 480, "height": 272, "frames": 33, "seed": 0, "fps": 24})
            with self.assertRaisesRegex(ValueError, "Unknown AI generation profile"):
                provider._select_profile({"shot": {"generation_constraints": {"profile_id": "untrusted-path"}}})

    def test_profile_config_rejects_missing_workflows(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            config = root / "profiles.json"
            config.write_text(json.dumps({
                "default_profile_id": "wan22-ti2v-5b-lowvram",
                "profiles": [{"id": "wan22-ti2v-5b-lowvram", "workflow_path": str(root / "missing.json")}],
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "does not exist"):
                ComfyUIShotProvider(base_url="http://localhost:8188", profiles_path=str(config))

    def test_profile_catalog_exposes_only_safe_profile_metadata(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            workflow = root / "private-workflow.json"
            workflow.write_text('{"1": {"inputs": {"text": "{{storyforge.prompt_text}}"}}}', encoding="utf-8")
            profiles = root / "profiles.json"
            profiles.write_text(json.dumps({
                "default_profile_id": "wan22-ti2v-5b-lowvram",
                "profiles": [{
                    "id": "wan22-ti2v-5b-lowvram", "name": "Wan 2.2 Low VRAM",
                    "model_name": "Wan 2.2 TI2V-5B", "workflow_path": str(workflow),
                    "default_parameters": {"width": 480, "height": 272},
                }],
            }), encoding="utf-8")
            catalog = ComfyUIShotProvider(base_url="http://localhost:8188", profiles_path=str(profiles)).profile_catalog()
            assert catalog["default_profile_id"] == "wan22-ti2v-5b-lowvram"
            assert catalog["profiles"][0]["model_name"] == "Wan 2.2 TI2V-5B"
            assert "workflow_path" not in catalog["profiles"][0]
            assert "private-workflow" not in json.dumps(catalog)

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
