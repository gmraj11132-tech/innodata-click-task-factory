import pytest
import click
from click.testing import CliRunner


def test_group_resolves_aliases_to_canonical_command():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["co", "chk"])
    @click.argument("branch")
    @click.pass_context
    def checkout(ctx, branch):
        click.echo(f"{ctx.info_name}:{ctx.command_path}:{branch}")

    runner = CliRunner()
    for token in ("checkout", "co", "chk"):
        res = runner.invoke(cli, [token, "main"])
        assert res.exit_code == 0
        assert res.output.strip() == "checkout:cli checkout:main"


def test_group_add_command_merges_and_init_indexes_aliases():
    @click.command(aliases=["ls"])
    def list_items():
        click.echo("listed")

    grp = click.Group("app", commands=[list_items])
    assert CliRunner().invoke(grp, ["ls"]).output.strip() == "listed"

    @click.command()
    def deploy():
        click.echo("deployed")

    grp.add_command(deploy, name="deploy", aliases=["dep", "d"])
    assert CliRunner().invoke(grp, ["dep"]).output.strip() == "deployed"
    assert CliRunner().invoke(grp, ["d"]).output.strip() == "deployed"


def test_group_help_displays_aliases_and_preserves_plain_commands():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["st", "s"])
    def status():
        """Show working status."""

    @cli.command()
    def build():
        """Build project."""

    @cli.command(hidden=True, aliases=["sec"])
    def secret():
        """Hidden command."""

    res = CliRunner().invoke(cli, ["--help"])
    assert res.exit_code == 0
    assert "status (st, s)" in res.output
    assert "build" in res.output
    assert "build (" not in res.output
    assert "secret" not in res.output
    assert "sec" not in res.output


def test_alias_collision_and_invalid_alias_validation():
    with pytest.raises(ValueError):
        click.Command("run", aliases=[""])

    with pytest.raises(ValueError):
        click.Command("run", aliases=[" bad "])

    @click.group()
    def cli():
        pass

    @cli.command(aliases=["r"])
    def run():
        pass

    @cli.command()
    def build():
        pass

    with pytest.raises(ValueError):
        cli.add_command(click.Command("self"), aliases=["self"])

    with pytest.raises(ValueError):
        cli.add_command(click.Command("other"), aliases=["build"])

    with pytest.raises(ValueError):
        cli.add_command(click.Command("another"), aliases=["r"])

    with pytest.raises(ValueError):
        cli.add_command(click.Command("r"))


def test_alias_respects_token_normalize_func_and_default_map():
    @click.group(context_settings={"token_normalize_func": str.lower})
    def cli():
        pass

    @cli.command(aliases=["rm"])
    @click.option("--force", is_flag=True)
    def remove(force):
        click.echo(f"remove:{force}")

    res = CliRunner().invoke(
        cli,
        ["RM"],
        default_map={"remove": {"force": True}},
    )
    assert res.exit_code == 0
    assert res.output.strip() == "remove:True"


def test_command_aliases_to_info_dict():
    plain = click.Command("plain")
    assert "aliases" not in plain.to_info_dict(click.Context(plain))

    aliased = click.Command("deploy", aliases=["d", "dep"])
    assert aliased.to_info_dict(click.Context(aliased))["aliases"] == ["d", "dep"]
