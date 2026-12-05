import pytest
import click
from click.testing import CliRunner


def test_mutual_exclusion_rejects_conflicting_cli_options():
    @click.command()
    @click.option("--json", "as_json", is_flag=True, mutually_exclusive_with=["as_yaml"])
    @click.option("--yaml", "as_yaml", is_flag=True)
    def export(as_json, as_yaml):
        click.echo(f"{as_json}:{as_yaml}")

    runner = CliRunner()
    ok = runner.invoke(export, ["--json"])
    assert ok.exit_code == 0
    assert ok.output.strip() == "True:False"

    bad = runner.invoke(export, ["--json", "--yaml"])
    assert bad.exit_code == 2
    assert "cannot be used together" in bad.output
    assert "--json" in bad.output
    assert "--yaml" in bad.output


def test_mutual_exclusion_ignores_unset_bool_defaults():
    @click.command()
    @click.option("--fast", is_flag=True, default=False, mutually_exclusive_with=["thorough"])
    @click.option("--thorough", is_flag=True, default=False, mutually_exclusive_with=["fast"])
    def run(fast, thorough):
        click.echo("ok")

    res = CliRunner().invoke(run, [])
    assert res.exit_code == 0
    assert res.output.strip() == "ok"


def test_mutual_exclusion_detects_envvar_conflict_with_cli():
    @click.command()
    @click.option("--token", envvar="API_TOKEN", mutually_exclusive_with=["keyfile"])
    @click.option("--keyfile")
    def auth(token, keyfile):
        click.echo("authed")

    runner = CliRunner()
    res = runner.invoke(auth, ["--keyfile", "id.pem"], env={"API_TOKEN": "secret"})
    assert res.exit_code == 2
    assert "cannot be used together" in res.output


def test_mutual_exclusion_detects_default_map_conflict():
    @click.command()
    @click.option("--local", is_flag=True, mutually_exclusive_with=["remote"])
    @click.option("--remote")
    def deploy(local, remote):
        click.echo("deployed")

    runner = CliRunner()
    res = runner.invoke(
        deploy,
        ["--local"],
        default_map={"remote": "prod.example.com"},
    )
    assert res.exit_code == 2
    assert "cannot be used together" in res.output


def test_requires_constraint_enforces_companion_param():
    @click.command()
    @click.option("--ssl-cert", requires=["ssl_key"])
    @click.option("--ssl-key")
    def serve(ssl_cert, ssl_key):
        click.echo(f"{ssl_cert}:{ssl_key}")

    runner = CliRunner()
    # Neither provided -> valid
    assert runner.invoke(serve, []).exit_code == 0

    # Cert without key -> fails
    bad = runner.invoke(serve, ["--ssl-cert", "cert.pem"])
    assert bad.exit_code == 2
    assert "requires" in bad.output
    assert "--ssl-key" in bad.output

    # Both provided -> valid
    good = runner.invoke(serve, ["--ssl-cert", "cert.pem", "--ssl-key", "key.pem"])
    assert good.exit_code == 0
    assert good.output.strip() == "cert.pem:key.pem"


def test_self_or_contradictory_or_unknown_constraints_raise_value_error():
    with pytest.raises(ValueError):
        click.Option(["--a"], mutually_exclusive_with=["a"])

    with pytest.raises(ValueError):
        click.Option(["--a"], requires=["a"])

    with pytest.raises(ValueError):
        click.Option(["--a"], mutually_exclusive_with=["b"], requires=["b"])

    @click.command()
    @click.option("--a", mutually_exclusive_with=["nonexistent"])
    def bad_cmd(a):
        pass

    with pytest.raises(ValueError):
        bad_cmd.make_context("bad", ["--a", "1"])


def test_help_and_resilient_parsing_skip_constraints():
    @click.command()
    @click.option("--cert", requires=["key"])
    @click.option("--key")
    def cmd(cert, key):
        pass

    res = CliRunner().invoke(cmd, ["--help"])
    assert res.exit_code == 0

    ctx = cmd.make_context("cmd", ["--cert", "c.pem"], resilient_parsing=True)
    assert ctx.params["cert"] == "c.pem"


def test_constraints_to_info_dict_only_when_non_empty():
    plain = click.Option(["--plain"])
    assert "mutually_exclusive_with" not in plain.to_info_dict()
    assert "requires" not in plain.to_info_dict()

    constrained = click.Option(
        ["--a"], mutually_exclusive_with=["b"], requires=["c"]
    )
    info = constrained.to_info_dict()
    assert info["mutually_exclusive_with"] == ["b"]
    assert info["requires"] == ["c"]
