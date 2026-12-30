"""Command line: `luck-or-skill report NVDA` and `luck-or-skill scan`."""

from __future__ import annotations

import subprocess
import sys
from typing import Annotated

import typer

from luck_or_skill.config import ConfigError, Settings, load_settings, normalise_symbol
from luck_or_skill.data.cache import Database
from luck_or_skill.data.market import MarketData
from luck_or_skill.economy.store import EconomyData
from luck_or_skill.models import Missing
from luck_or_skill.pipeline import Analyst
from luck_or_skill.render.markdown import economy_text, report, report_card_text, scan_table
from luck_or_skill.report_card.backfill import BackfillStore, backfill
from luck_or_skill.report_card.card import build, histories
from luck_or_skill.storage.watchlist import Watchlist

app = typer.Typer(
    help="Personal stock research. Analysis only: it never places orders.",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_show_locals=False,  # locals could include an API key
)


@app.command("report")
def report_command(
    symbol: Annotated[str, typer.Argument(help="Ticker, such as NVDA or D05.SI")],
) -> None:
    """Print the full overview and score for one ticker as markdown."""
    ticker = normalise_symbol(symbol)
    settings = load_settings()
    economy = EconomyData(settings).economy()
    typer.echo(report(Analyst(settings).analyse(ticker), settings, economy))


@app.command("economy")
def economy_command() -> None:
    """Print the latest official figures: inflation, growth, jobs and interest rates."""
    settings = load_settings()
    typer.echo(economy_text(EconomyData(settings).economy(), settings.zone))


@app.command("scan")
def scan_command() -> None:
    """Score the whole watchlist, best first."""
    settings = load_settings()
    analyst = Analyst(settings)
    rows = []
    for symbol in _watchlist(settings).symbols():
        typer.echo(f"Loading {symbol}...", err=True)
        rows.append(analyst.analyse(symbol))
    typer.echo(scan_table(rows))


@app.command("add")
def add_command(symbol: Annotated[str, typer.Argument(help="Ticker to add")]) -> None:
    """Add a ticker to the watchlist."""
    settings = load_settings()
    ticker = normalise_symbol(symbol)
    history = MarketData(settings).history(ticker)
    if isinstance(history, Missing):
        raise ConfigError(f"{ticker} wasn't added: {history.reason}")
    _watchlist(settings).add(ticker)
    typer.echo(f"{ticker} ({history.name or 'no name'}) is on the watchlist.")


@app.command("remove")
def remove_command(symbol: Annotated[str, typer.Argument(help="Ticker to remove")]) -> None:
    """Take a ticker off the watchlist. Its saved scores are kept."""
    _watchlist(load_settings()).remove(symbol)
    typer.echo(f"{normalise_symbol(symbol)} is off the watchlist.")


@app.command("backfill")
def backfill_command() -> None:
    """Score past days on Technical and Volume only, then print the report card.

    The first run takes several minutes. You can stop it and continue later.
    """
    settings = load_settings()
    database = Database(settings.database)
    market = MarketData(settings, database)
    typer.echo("Loading price history...", err=True)
    symbols = _watchlist(settings).symbols()
    bars, missing = histories(symbols, market)
    for gap in missing:
        typer.echo(f"{gap.symbol} is skipped: {gap.reason}", err=True)
    frames = {s: bars[s].df(completed_only=True) for s in symbols if s in bars}
    added = backfill(
        frames,
        BackfillStore(database),
        settings.config.report_card.backfill_years,
        lambda done, total: typer.echo(f"\r{done:,} of {total:,} days scored", nl=False, err=True),
    )
    typer.echo(f"\r{added:,} days added.{' ' * 20}", err=True)
    typer.echo(report_card_text(build(settings, database, market)))


@app.command("dashboard")
def dashboard_command() -> None:
    """Open the dashboard in your browser. Press Ctrl+C to stop it."""
    root = load_settings().root
    command = [sys.executable, "-m", "streamlit", "run", str(root / "app" / "main.py")]
    # Run from the project folder, where the settings keep the dashboard on this computer only.
    raise typer.Exit(subprocess.run(command, cwd=root, check=False).returncode)


def _watchlist(settings: Settings) -> Watchlist:
    return Watchlist(Database(settings.database), settings.config.watchlist)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # Windows consoles default to a legacy code page
    try:
        app()
    except (ConfigError, ValueError) as error:
        typer.echo(f"Error: {error}", err=True)
        sys.exit(2)
