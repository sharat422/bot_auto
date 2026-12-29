"""Ranks query/page opportunities by click declines and unused impressions. Prepares an article for review."""
from ..shared.content import DEMO, HOOKS


def seo(s,db,pick):
    ranked=sorted(s.search,key=lambda x:(x.previous-x.clicks,x.impressions-x.clicks),reverse=True)
    ideas=[dict(query=k.query,page=str(k.page),click_change=k.clicks-k.previous,
                ctr=round(k.clicks/k.impressions,4) if k.impressions else None) for k in ranked[:5]]
    keyword=ranked[0].query if ranked else 'Distributor route collections'
    lesson=db.recall('seo',keyword)
    hook,_,ex=HOOKS[pick]
    article=f'# {keyword}\n\n{hook}\n\n## Try a sample route\n\n{ex}\n\n## Verify the result\n\nHave the owner repeat the check independently. Investigate any discrepancy before continuing.\n\n[Request a walkthrough]({DEMO})'
    return dict(opportunities=ideas,draft=lesson['body'] if lesson else article,
                status='Review against actual search intent and current build')
