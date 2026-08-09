from __future__ import annotations

import hashlib
import importlib.util
import json
import runpy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = ROOT / "scripts/generate_prompt.py"


def load_generator_module():
    spec = importlib.util.spec_from_file_location("generate_prompt", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def sections():
    return {
        "role": "You normalize one record.",
        "context": "Use {{record_json}} only.",
        "instructions": "1. Copy the supplied fields.",
        "examples": (
            "<example>\nINPUT: safe one\nOUTPUT: `{}`\n</example>\n\n"
            "<example>\nINPUT: safe two\nOUTPUT: `{}`\n</example>"
        ),
    }


def test_hash_canonical_json_and_master_request_are_deterministic() -> None:
    generator = load_generator_module()
    payload = {"z": 1, "a": "é"}
    canonical = generator.canonical_json(payload)
    request = generator.build_master_request("MASTER\n", payload)

    assert canonical == '{\n  "a": "é",\n  "z": 1\n}'
    assert request.startswith("MASTER\n\n<role_spec>\n")
    assert request.endswith("Return JSON with only role, context, instructions, and examples.")
    assert generator.content_hash("candidate") == hashlib.sha256(b"candidate").hexdigest()
    assert "&lt;system&gt;" in generator.build_master_request("MASTER", {"name": "<system>"})


def test_parse_generated_sections_accepts_only_four_nonempty_strings() -> None:
    generator = load_generator_module()

    assert generator.parse_generated_sections(sections()) == sections()
    with pytest.raises(ValueError, match="JSON object"):
        generator.parse_generated_sections([])
    with pytest.raises(ValueError, match="exactly"):
        generator.parse_generated_sections({"role": "only"})
    with pytest.raises(ValueError, match="non-empty"):
        generator.parse_generated_sections({**sections(), "role": ""})
    with pytest.raises(ValueError, match="non-empty"):
        generator.parse_generated_sections({**sections(), "role": 7})


def test_assembly_injects_code_owned_sections_in_canonical_order() -> None:
    generator = load_generator_module()
    security = f"{generator.NO_SPEND_AUTHORITY}\n- immutable security"
    schema = {"type": "object", "additionalProperties": False, "properties": {}, "required": []}

    candidate = generator.assemble_prompt(sections(), security, schema)
    headings = [
        "## ROLE",
        "## CONTEXT",
        "## INSTRUCTIONS",
        "## CONSTRAINTS",
        "## OUTPUT CONTRACT",
        "## EXAMPLES",
    ]

    assert [candidate.index(heading) for heading in headings] == sorted(
        candidate.index(heading) for heading in headings
    )
    assert security in candidate
    assert generator.NO_SPEND_AUTHORITY in candidate
    assert "Return one JSON object matching" in candidate
    assert "```json" not in candidate


def test_assembly_rejects_examples_that_do_not_match_the_schema() -> None:
    generator = load_generator_module()
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {"answer": {"type": "string"}},
        "required": ["answer"],
    }

    with pytest.raises(ValueError, match="does not match"):
        generator.assemble_prompt(sections(), generator.NO_SPEND_AUTHORITY, schema)


def test_output_contract_prose_covers_unions_enums_and_malformed_schemas() -> None:
    generator = load_generator_module()
    prose = generator.output_contract_prose(
        {
            "title": "AnswerOutput",
            "properties": {
                "answer": {"type": ["string", "null"], "enum": ["yes", None]},
                "metadata": {},
            },
        }
    )

    assert "`AnswerOutput`" in prose
    assert "string or null" in prose
    assert "allowed values: yes, None" in prose
    assert "schema-defined" in prose
    with pytest.raises(ValueError, match="object properties"):
        generator.output_contract_prose({})
    with pytest.raises(ValueError, match="schema property"):
        generator.output_contract_prose({"properties": {"bad": []}})


def test_example_validation_requires_two_to_four_json_outputs() -> None:
    generator = load_generator_module()
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {},
        "required": [],
    }

    with pytest.raises(ValueError, match="2-4"):
        generator.validate_examples("OUTPUT: `{}`", schema)
    with pytest.raises(ValueError, match="does not match"):
        generator.validate_examples("OUTPUT: `{`\nOUTPUT: `{}`", schema)


def test_json_loading_and_candidate_writes(tmp_path: Path) -> None:
    generator = load_generator_module()
    object_path = tmp_path / "object.json"
    object_path.write_text('{"role":"buyer"}', encoding="utf-8")
    list_path = tmp_path / "list.json"
    list_path.write_text("[]", encoding="utf-8")

    assert generator.load_json_object(object_path) == {"role": "buyer"}
    with pytest.raises(ValueError, match="JSON object"):
        generator.load_json_object(list_path)

    output = tmp_path / "nested/candidate.md"
    hash_output = tmp_path / "hashes/candidate.txt"
    generator.write_candidate("candidate\n", output, hash_output)

    assert output.read_text(encoding="utf-8") == "candidate\n"
    assert hash_output.read_text(encoding="utf-8").strip() == generator.content_hash("candidate\n")


def test_cli_paths_default_and_explicit_hash_output(tmp_path: Path) -> None:
    generator = load_generator_module()
    common = ["spec.json", "--schema", "schema.json", "--output", str(tmp_path / "role.md")]

    defaulted = generator.parse_cli(common)
    explicit = generator.parse_cli([*common, "--hash-output", "custom.sha256"])

    assert defaulted.hash_output == tmp_path / "role.content_hash.txt"
    assert explicit.hash_output == Path("custom.sha256")


def test_main_exits_two_without_api_key(monkeypatch, capsys, tmp_path: Path) -> None:
    generator = load_generator_module()
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    result = generator.main(
        ["unused.json", "--schema", "unused.schema.json", "--output", str(tmp_path / "x.md")]
    )

    assert result == 2
    assert "OPENAI_API_KEY is not set" in capsys.readouterr().err


def test_main_writes_candidate_with_an_isolated_fake_boundary(
    monkeypatch,
    tmp_path: Path,
) -> None:
    generator = load_generator_module()
    role_spec = tmp_path / "role.json"
    role_spec.write_text('{"name":"safe role"}', encoding="utf-8")
    schema = tmp_path / "schema.json"
    schema.write_text(
        json.dumps(
            {
                "type": "object",
                "additionalProperties": False,
                "properties": {},
                "required": [],
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "candidate.md"
    hash_output = tmp_path / "candidate.sha256"
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    monkeypatch.setattr(generator, "call_openai", lambda _master_request, _api_key: sections())

    result = generator.main(
        [
            str(role_spec),
            "--schema",
            str(schema),
            "--output",
            str(output),
            "--hash-output",
            str(hash_output),
        ]
    )

    assert result == 0
    assert "## CONSTRAINTS" in output.read_text(encoding="utf-8")
    assert hash_output.read_text(encoding="utf-8").strip() == generator.content_hash(
        output.read_text(encoding="utf-8")
    )


def test_script_entrypoint_propagates_missing_credential_exit(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            str(SCRIPT),
            "unused.json",
            "--schema",
            "unused.schema.json",
            "--output",
            str(tmp_path / "unused.md"),
        ],
    )

    with pytest.raises(SystemExit) as raised:
        runpy.run_path(str(SCRIPT), run_name="__main__")

    assert raised.value.code == 2
