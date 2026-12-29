"""Scores reseller and advisor fit. Prepares introductions for review."""
from ..shared.prospects import rank


def partners(s, db):
    return rank(s, db, partner=True,
                terms=('tally', 'billing', 'accountant', 'pos', 'consultant', 'association'),
                invite='Could we host a ten-minute Telugu session for your distributor clients on matching route collections?')
