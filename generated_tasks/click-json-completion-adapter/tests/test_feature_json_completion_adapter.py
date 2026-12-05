import json
import click
import click.shell_completion as sc
from click.shell_completion import CompletionItem, get_completion_class, shell_complete


def _sample_cli():
    @click.group()
    @click.option("--verbose", is_flag=True, help="Verbose logging.")
    def app(verbose):
        pass

    @app.command()
    @click.option(
        "--format",
        type=click.Choice(["json", "yaml"]),
        help="Output format.",
    )
    def export(format):
        """Export dataset."""

    @app.command(hidden=True)
    def hidden_cmd():
        pass

    return app


def test_json_complete_registered_and_metadata():
    JSONComplete = getattr(sc, "JSONComplete")
    cls = get_completion_class("json")
    assert cls is JSONComplete
    assert cls.name == "json"


def test_json_complete_subcommands_payload(monkeypatch):
    JSONComplete = getattr(sc, "JSONComplete")
    cli = _sample_cli()
    monkeypatch.setenv("COMP_WORDS", "app ")
    monkeypatch.setenv("COMP_CWORD", "1")
    comp = JSONComplete(cli, {}, "app", "_APP_COMPLETE")
    payload = json.loads(comp.complete())

    assert payload["prog_name"] == "app"
    assert payload["incomplete"] == ""
    values = [c["value"] for c in payload["completions"]]
    assert values == ["export"]
    assert payload["completions"][0]["type"] == "plain"
    assert payload["completions"][0]["help"] == "Export dataset."


def test_json_complete_options_and_choice_values(monkeypatch):
    JSONComplete = getattr(sc, "JSONComplete")
    cli = _sample_cli()
    monkeypatch.setenv("COMP_WORDS", "app export --")
    monkeypatch.setenv("COMP_CWORD", "2")
    comp = JSONComplete(cli, {}, "app", "_APP_COMPLETE")
    payload = json.loads(comp.complete())
    values = [c["value"] for c in payload["completions"]]
    assert "--format" in values
    assert "--help" in values

    monkeypatch.setenv("COMP_WORDS", "app export --format ")
    monkeypatch.setenv("COMP_CWORD", "3")
    payload2 = json.loads(comp.complete())
    assert [c["value"] for c in payload2["completions"]] == ["json", "yaml"]


def test_json_format_completion_preserves_custom_meta():
    JSONComplete = getattr(sc, "JSONComplete")
    cli = _sample_cli()
    comp = JSONComplete(cli, {}, "app", "_APP_COMPLETE")

    plain = json.loads(comp.format_completion(CompletionItem("run", type="plain", help="Run task")))
    assert plain == {"value": "run", "type": "plain", "help": "Run task"}
    assert "meta" not in plain

    with_meta = json.loads(
        comp.format_completion(
            CompletionItem("cfg.yaml", type="file", help="Config", priority=10)
        )
    )
    assert with_meta == {
        "value": "cfg.yaml",
        "type": "file",
        "help": "Config",
        "meta": {"priority": 10},
    }


def test_shell_complete_entrypoint_json_complete_and_source(monkeypatch, capsys):
    cli = _sample_cli()
    monkeypatch.setenv("COMP_WORDS", "app ex")
    monkeypatch.setenv("COMP_CWORD", "1")
    rc = shell_complete(cli, {}, "app", "_APP_COMPLETE", "json_complete")
    assert rc == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["incomplete"] == "ex"
    assert [c["value"] for c in data["completions"]] == ["export"]

    rc_src = shell_complete(cli, {}, "app", "_APP_COMPLETE", "json_source")
    assert rc_src == 0
    src_out = capsys.readouterr().out
    assert "app" in src_out
    assert "_APP_COMPLETE" in src_out


def test_json_complete_handles_empty_comp_words(monkeypatch):
    JSONComplete = getattr(sc, "JSONComplete")
    cli = _sample_cli()
    monkeypatch.delenv("COMP_WORDS", raising=False)
    monkeypatch.delenv("COMP_CWORD", raising=False)
    comp = JSONComplete(cli, {}, "app", "_APP_COMPLETE")
    payload = json.loads(comp.complete())
    assert [c["value"] for c in payload["completions"]] == ["export"]
