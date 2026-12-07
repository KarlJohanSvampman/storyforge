from app.phoneme_alignment_worker import _extract_phones


def test_extracts_mfa_json_phone_tier_and_ignores_word_tier():
    payload = {
        "start": 0,
        "end": 1.2,
        "tiers": {
            "words": {
                "type": "interval",
                "entries": [[0.0, 0.6, "maybe"], [0.6, 1.2, "now"]],
            },
            "phones": {
                "type": "interval",
                "entries": [
                    [0.0, 0.08, "sil"],
                    [0.08, 0.16, "M"],
                    [0.16, 0.34, "AE"],
                    [0.34, 0.42, "F"],
                ],
            },
        },
    }

    assert _extract_phones(payload) == [
        {"phoneme": "sil", "start_ms": 0, "end_ms": 80},
        {"phoneme": "M", "start_ms": 80, "end_ms": 160},
        {"phoneme": "AE", "start_ms": 160, "end_ms": 340},
        {"phoneme": "F", "start_ms": 340, "end_ms": 420},
    ]


def test_extracts_speaker_phone_tiers_and_sorts_intervals():
    payload = {
        "tiers": {
            "Actor 1 - phones": {
                "type": "interval",
                "entries": [[0.2, 0.3, "a"], [0.0, 0.1, "m"]],
            },
            "Actor 1 - words": {
                "type": "interval",
                "entries": [[0.0, 0.3, "hello"]],
            },
        }
    }

    assert _extract_phones(payload) == [
        {"phoneme": "m", "start_ms": 0, "end_ms": 100},
        {"phoneme": "a", "start_ms": 200, "end_ms": 300},
    ]


def test_extracts_generic_interval_objects_and_deduplicates():
    payload = {
        "intervals": [
            {"xmin": 0.1, "xmax": 0.2, "text": "AA"},
            {"begin": 0.1, "end": 0.2, "label": "AA"},
        ]
    }

    assert _extract_phones(payload) == [
        {"phoneme": "AA", "start_ms": 100, "end_ms": 200},
    ]


def test_empty_or_invalid_mfa_intervals_are_ignored():
    assert _extract_phones({"tiers": {"phones": {"entries": [["x", 1, "M"], [0.2, 0.2, "AA"], [0, 1, ""]]}}}) == []


from pathlib import Path
from app.phoneme_alignment_worker import _alignment_command, _model


def test_alignment_command_uses_supported_hf_options_and_single_worker():
    command = _alignment_command(
        "mfa", Path("/tmp/voice.wav"), Path("/tmp/dialogue.txt"),
        "MontrealCorpusTools/english_mfa", Path("/tmp/alignment.json"),
    )

    assert command[:6] == [
        "mfa", "align_one_hf", "/tmp/voice.wav", "/tmp/dialogue.txt",
        "MontrealCorpusTools/english_mfa", "/tmp/alignment.json",
    ]
    assert command[6:] == ["--output_format", "json", "--use_g2p", "--num_jobs", "1"]
    assert "--clean" not in command


def test_english_model_is_configurable(monkeypatch):
    monkeypatch.setenv("MFA_ENGLISH_MODEL", "example/english-model")
    assert _model("en") == "example/english-model"


def test_non_english_models_are_not_advertised():
    import pytest
    with pytest.raises(ValueError, match="Unsupported"):
        _model("sv")
