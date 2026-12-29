"""Ranks businesses by distributor fit, source, team and credit sales. Optional discovery queries for the selected city."""
from ..shared.prospects import rank


def leads(s, db):
    return rank(s, db, partner=False,
                terms=('fmcg', 'distributor', 'agency', 'wholesal', 'beverage', 'stockist'),
                invite='How does your team check retailer balances at closing after a partial UPI payment?')
