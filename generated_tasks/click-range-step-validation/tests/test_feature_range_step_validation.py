import pytest
import click
from click.testing import CliRunner


def test_int_range_step_validation_with_min_origin():
    r = click.IntRange(0, 10, step=2)
    assert r.convert("0", None, None) == 0
    assert r.convert("4", None, None) == 4
    assert r.convert("10", None, None) == 10

    with pytest.raises(click.BadParameter, match="step"):
        r.convert("3", None, None)


def test_int_range_step_with_custom_origin_and_unbounded():
    r = click.IntRange(step=5, step_origin=2)
    assert r.convert("2", None, None) == 2
    assert r.convert("7", None, None) == 7
    assert r.convert("-3", None, None) == -3

    with pytest.raises(click.BadParameter):
        r.convert("5", None, None)


def test_float_range_step_handles_ieee754_precision():
    r = click.FloatRange(0.0, 1.0, step=0.1)
    assert r.convert("0.0", None, None) == pytest.approx(0.0)
    assert r.convert("0.3", None, None) == pytest.approx(0.3)
    assert r.convert("0.7", None, None) == pytest.approx(0.7)

    with pytest.raises(click.BadParameter):
        r.convert("0.35", None, None)


def test_step_clamping_snaps_to_valid_stepped_bound():
    r_int = click.IntRange(0, 10, step=3, clamp=True)
    assert r_int.convert("-5", None, None) == 0
    assert r_int.convert("15", None, None) == 9

    r_open = click.IntRange(0, 10, min_open=True, max_open=True, step=3, clamp=True)
    assert r_open.convert("0", None, None) == 3
    assert r_open.convert("10", None, None) == 9

    r_float = click.FloatRange(0.0, 1.0, step=0.3, clamp=True)
    assert r_float.convert("2.0", None, None) == pytest.approx(0.9)

    r_impossible = click.IntRange(1, 2, min_open=True, max_open=True, step=5, clamp=True)
    with pytest.raises(click.BadParameter):
        r_impossible.convert("10", None, None)


def test_invalid_step_or_origin_raises_value_error():
    for bad in (0, -2, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            click.IntRange(0, 10, step=bad)

    for bad_origin in (float("nan"), float("inf"), False):
        with pytest.raises(ValueError):
            click.FloatRange(0.0, 1.0, step=0.5, step_origin=bad_origin)


def test_describe_range_and_to_info_dict_and_cli_integration():
    plain = click.IntRange(0, 10)
    assert plain._describe_range() == "0<=x<=10"
    assert "step" not in plain.to_info_dict()

    stepped = click.IntRange(2, 10, step=2)
    assert stepped._describe_range() == "2<=x<=10, step=2"
    info = stepped.to_info_dict()
    assert info["step"] == 2
    assert info["step_origin"] == 2

    unbounded = click.IntRange(step=4)
    assert unbounded._describe_range() == "x, step=4"

    @click.command()
    @click.option("--workers", type=click.IntRange(2, 16, step=2))
    def run(workers):
        click.echo(str(workers))

    runner = CliRunner()
    assert runner.invoke(run, ["--workers", "6"]).output.strip() == "6"
    bad = runner.invoke(run, ["--workers", "5"])
    assert bad.exit_code == 2
