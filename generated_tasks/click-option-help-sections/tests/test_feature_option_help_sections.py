import pytest
import click
from click.testing import CliRunner


def test_help_section_groups_options_after_default_section():
    @click.command()
    @click.option("--verbose", is_flag=True, help="Enable verbose output.")
    @click.option("--token", help="API token.", help_section="Authentication")
    @click.option("--user", help="Username.", help_section="Authentication")
    @click.option("--format", default="json", help="Output format.", help_section="Output")
    def cli(verbose, token, user, format):
        pass

    res = CliRunner().invoke(cli, ["--help"])
    assert res.exit_code == 0
    out = res.output
    assert "Options:" in out
    assert "Authentication:" in out
    assert "Output:" in out
    assert out.index("Options:") < out.index("Authentication:") < out.index("Output:")
    assert out.index("--token") < out.index("--user")


def test_help_section_only_custom_sections_omits_empty_options():
    @click.command(add_help_option=False)
    @click.option("--endpoint", help="Endpoint URL.", help_section="Connection")
    def cli(endpoint):
        pass

    out = cli.get_help(click.Context(cli))
    assert "Options:" not in out
    assert "Connection:" in out
    assert "--endpoint" in out


def test_help_section_strips_whitespace_and_rejects_blank():
    opt = click.Option(["--key"], help_section="  Security  ")
    assert opt.help_section == "Security"

    with pytest.raises(ValueError):
        click.Option(["--bad"], help_section="")

    with pytest.raises(ValueError):
        click.Option(["--bad2"], help_section="   \t  ")


def test_help_section_hidden_options_do_not_emit_empty_section():
    @click.command()
    @click.option("--secret", hidden=True, help_section="Internal", help="Secret flag.")
    @click.option("--normal", help="Normal flag.")
    def cli(secret, normal):
        pass

    res = CliRunner().invoke(cli, ["--help"])
    assert res.exit_code == 0
    assert "Internal:" not in res.output
    assert "--secret" not in res.output
    assert "Options:" in res.output


def test_help_section_to_info_dict_backward_compat_and_present():
    plain = click.Option(["--plain"])
    assert "help_section" not in plain.to_info_dict()

    sectioned = click.Option(["--token"], help_section="Auth")
    assert sectioned.to_info_dict()["help_section"] == "Auth"


def test_help_section_on_group_renders_before_commands():
    @click.group()
    @click.option("--profile", help="Auth profile.", help_section="Auth")
    def grp(profile):
        pass

    @grp.command()
    def status():
        pass

    res = CliRunner().invoke(grp, ["--help"])
    assert res.exit_code == 0
    assert "Options:" in res.output
    assert "Auth:" in res.output
    assert "Commands:" in res.output
    assert res.output.index("Options:") < res.output.index("Auth:") < res.output.index("Commands:")


def test_help_section_interleaved_declaration_order_preserved():
    @click.command()
    @click.option("--a1", help="First A", help_section="Alpha")
    @click.option("--b1", help="First B", help_section="Beta")
    @click.option("--a2", help="Second A", help_section="Alpha")
    def cli(a1, b1, a2):
        pass

    res = CliRunner().invoke(cli, ["--help"])
    assert res.exit_code == 0
    out = res.output
    assert out.index("Alpha:") < out.index("Beta:")
    assert out.index("--a1") < out.index("--a2") < out.index("Beta:")
