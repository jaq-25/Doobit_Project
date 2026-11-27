from providers.afl import AFLProvider
from providers.nba import NBAProvider

PROVIDERS = {p.league: p for p in (AFLProvider(), NBAProvider())}


def get_provider(league):
    return PROVIDERS.get(league)
