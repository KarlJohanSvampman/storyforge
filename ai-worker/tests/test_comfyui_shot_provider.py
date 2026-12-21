import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from storyforge_ai_worker.comfyui import (
    ComfyUIShotProvider, _reference_ids, _video_reference_ids, _extract_video_keyframes, _replace, _render_parameters, _build_performance_conditioning, _performance_slots, build_shot_prompt, validate_workflow_template,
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


    def test_performance_conditioning_decodes_body_and_face_chunks_with_offsets(self):
        import gzip
        with TemporaryDirectory() as folder:
            root = Path(folder)
            body_id, face_id, composition_id = "body-chunk", "face-chunk", "composition-1"
            body_samples = [{"timestamp_ms": 0, "skeleton": {
                "format": "storyforge.humanoid", "version": 1,
                "coordinate_space": "actor-local-meters",
                "joints": {"pelvis": {"x": 0.0, "y": 1.0, "z": 0.0}},
                "tracked": ["pelvis"], "inferred": [],
            }}]
            face_samples = [{"timestamp_ms": 0, "channels": {"jawOpen": 0.4}}]
            body_path, face_path = root / "body.gz", root / "face.gz"
            body_path.write_bytes(gzip.compress(json.dumps(body_samples).encode()))
            face_path.write_bytes(gzip.compress(json.dumps(face_samples).encode()))
            request = {"performances": [{
                "composition_id": composition_id, "body_offset_ms": 125, "facial_offset_ms": 250,
                "body": {"duration_ms": 1000, "capture_chunks": [{"id": body_id, "index": 0}]},
                "facial": {"duration_ms": 900, "metadata": {"coordinate_space": "normalized_blendshape_intensity"},
                           "capture_chunks": [{"id": face_id, "index": 0}]},
            }]}
            replacements = _build_performance_conditioning(request, {body_id: body_path, face_id: face_path})
            body = json.loads(replacements[f"{{{{storyforge.performance:{composition_id}:body}}}}"])
            face = json.loads(replacements[f"{{{{storyforge.performance:{composition_id}:face}}}}"])
            self.assertEqual(body["offset_ms"], 125)
            self.assertEqual(body["samples"], body_samples)
            self.assertEqual(body["coordinate_space"], "actor-local-meters")
            self.assertEqual(face["offset_ms"], 250)
            self.assertEqual(face["samples"], face_samples)

    def test_rig_aware_facial_conditioning_pins_character_profile_and_morph_targets(self):
        import gzip
        with TemporaryDirectory() as folder:
            root = Path(folder)
            face_id, composition_id, cast_id = "face-chunk", "composition-rig", "cast-rig"
            samples = [
                {"timestamp_ms": 0, "channels": {"jawOpen": 0.25, "mouthSmileLeft": 0.5}},
                {"timestamp_ms": 100, "channels": {"jawOpen": 0.75, "mouthSmileLeft": 1.0}},
            ]
            face_path = root / "face.gz"
            face_path.write_bytes(gzip.compress(json.dumps(samples).encode()))
            profile = {
                "schema": "storyforge.facial-rig-profile", "version": 1,
                "label": "Mara face", "mappings": {
                    "jawOpen": "MouthOpen", "mouthSmileLeft": "Smile_L",
                }, "scales": {"jawOpen": 0.8, "mouthSmileLeft": 1.0},
            }
            request = {
                "characters": [{
                    "cast_member_instance": {"id": cast_id},
                    "production_asset": {
                        "id": "character-glb", "version": 3, "sha256": "a" * 64,
                        "facial_rig_profile": {
                            "revision": 4, "rig_signature": "sha256:face-rig",
                            "profile": profile,
                        },
                    },
                }],
                "performances": [{
                    "composition_id": composition_id, "cast_member_instance_id": cast_id,
                    "facial_offset_ms": 175,
                    "facial": {"duration_ms": 100, "metadata": {
                        "coordinate_space": "normalized_blendshape_intensity",
                    }, "capture_chunks": [{"id": face_id, "index": 0}]},
                }],
            }
            replacements = _build_performance_conditioning(request, {face_id: face_path})
            token = f"{{{{storyforge.performance:{composition_id}:face_morphs}}}}"
            envelope = json.loads(replacements[token])
            self.assertEqual(envelope["offset_ms"], 175)
            self.assertEqual(envelope["facial_rig"]["asset_id"], "character-glb")
            self.assertEqual(envelope["facial_rig"]["asset_version"], 3)
            self.assertEqual(envelope["facial_rig"]["asset_sha256"], "a" * 64)
            self.assertEqual(envelope["facial_rig"]["profile_revision"], 4)
            self.assertEqual(envelope["facial_rig"]["profile"], profile)
            slots = _performance_slots(request)
            self.assertEqual(slots[composition_id], {"face", "face_morphs"})

    def test_face_morph_slot_requires_character_facial_rig_profile(self):
        request = {
            "characters": [{
                "cast_member_instance": {"id": "cast-no-rig"},
                "production_asset": {"id": "character-glb", "facial_rig_profile": None},
            }],
            "performances": [{
                "composition_id": "composition-no-rig",
                "cast_member_instance_id": "cast-no-rig",
                "facial": {"capture_chunks": [{"id": "face"}]},
            }],
        }
        self.assertEqual(_performance_slots(request)["composition-no-rig"], {"face"})

    def test_video_reference_discovery_only_includes_video_assets(self):
        manifest = {
            "references": [
                {"id": "clip-1", "media_type": "video", "content_type": "video/mp4"},
                {"id": "portrait", "media_type": "image", "content_type": "image/png"},
                {"id": "voice", "media_type": "audio", "content_type": "audio/wav"},
            ],
        }
        self.assertEqual(list(_video_reference_ids(manifest)), ["clip-1"])

    def test_workflow_preflight_validates_video_frame_slots_against_pinned_video_assets(self):
        workflow = {"1": {"inputs": {
            "text": "{{storyforge.prompt_text}}",
            "start": "{{storyforge.video_frame:clip-1:0}}",
            "middle": "{{storyforge.video_frame:clip-1:1}}",
            "end": "{{storyforge.video_frame:clip-1:2}}",
        }}}
        validate_workflow_template(workflow, set(), {"clip-1"})
        with self.assertRaisesRegex(ValueError, "video references are not present"):
            validate_workflow_template(workflow, set(), {"different-clip"})
        malformed = {"1": {"inputs": {
            "text": "{{storyforge.prompt_text}}",
            "frame": "{{storyforge.video_frame:clip-1:3}}",
        }}}
        with self.assertRaisesRegex(ValueError, "Unsupported or malformed"):
            validate_workflow_template(malformed, set(), {"clip-1"})

    def test_video_keyframe_extraction_uses_three_representative_timestamps(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "reference.mp4"
            source.write_bytes(b"fixture")
            calls = []

            def fake_run(command, **kwargs):
                calls.append(command)
                if command[0] == "ffprobe":
                    return SimpleNamespace(returncode=0, stdout="10.0", stderr="")
                Path(command[-1]).write_bytes(b"png-frame")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            with patch("storyforge_ai_worker.comfyui.subprocess.run", side_effect=fake_run):
                frames = _extract_video_keyframes(source, root / "frames")
            self.assertEqual(len(frames), 3)
            self.assertEqual([frame.read_bytes() for frame in frames], [b"png-frame"] * 3)
            timestamps = [calls[index][calls[index].index("-ss") + 1] for index in (1, 2, 3)]
            self.assertEqual(timestamps, ["1.000", "5.000", "9.000"])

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

    def test_workflow_preflight_accepts_character_specific_face_morph_slot(self):
        workflow = {"1": {"inputs": {
            "text": "{{storyforge.prompt_text}}",
            "facial_morphs": "{{storyforge.performance:composition-1:face_morphs}}",
        }}}
        validate_workflow_template(workflow, set(), set())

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
