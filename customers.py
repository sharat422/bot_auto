import re
from datetime import timedelta
from collections import Counter

DEMO='https://www.bolcash.com/#waitlist'
PLAY='https://play.google.com/store/apps/details?id=com.syntaro.aismartcashbook'


def prospects(s,db,partner=False):
    ranked=[]
    for b in s.businesses:
        if b.partner!=partner or b.stage!='research' or db.blocked(b.id):
            continue
        terms=('tally','billing','accountant','pos','consultant','association') if partner else (
            'fmcg','distributor','agency','wholesal','beverage','stockist')
        fit=any(t in b.kind.lower() for t in terms)
        score=4*fit + 2*bool(b.source) + int(b.reps>0) + int(b.credit)
        invite=('Could we host a ten-minute Telugu session for your distributor clients on matching route collections?'
                if partner else 'How does your team check retailer balances at closing after a partial UPI payment?')
        ranked.append(dict(alias=b.id,city=b.city,kind=b.kind,score=score,source=str(b.source or ''),
                           task='Check permitted introduction' if b.source and fit else 'Verify source and business fit',
                           draft=invite if fit and b.source else None))
    return sorted(ranked,key=lambda x:(-x['score'],x['alias']))


def detect_stops(s,db):
    for b in s.businesses:
        if b.permission=='withdrawn' or re.search(
            r'\b(stop|unsubscribe|cancel|opt out|do not contact|do not message|no more messages)\b|ఆపండి|వద్దు|बंद|मत भेज',
            b.message,re.I):
            db.suppress(b.id)


def language(b):
    if re.search('[\u0c00-\u0c7f]',b.message):
        return 'te'
    if re.search('[\u0900-\u097f]',b.message):
        return 'hi'
    return b.language


def sales(s,db,pick):
    queue=[]
    for b in s.businesses:
        if db.blocked(b.id) or b.stage not in ('demo','booked') or b.partner or b.blocker:
            continue
        if b.followup and b.followup>s.day:
            continue
        if b.replied and (not b.followup or b.reminder_done):
            continue
        lang=language(b)
        item=dict(alias=b.id,language=lang)
        if b.permission!='demo':
            item['action']='Verify demo permission. Hold.'
        elif not b.inbound or s.as_of-b.inbound>=timedelta(hours=24):
            item['action']='Requires an approved template. Hold.'
        elif re.search(r'price|refund|otp|dispute|wrong|human|ధర|कीमत',b.message,re.I):
            item['action']='Human review required'
        elif b.stage=='booked':
            item['action']='Verify the calendar entry and prepare the demo'
        else:
            options={
              'en':['How do you match route cash and UPI at closing?',
                    'A shop pays ₹6,000 of ₹8,500. How do you check the ₹2,500 due?','Would you like a 10-minute Bolcash demo?'],
              'te':['రోజు చివర్లో నగదు, యూపీఐ లెక్కలు ఎలా సరిచూస్తారు?',
                    '₹8,500 బిల్లులో ₹6,000 చెల్లిస్తే మిగిలిన ₹2,500 బాకీని ఎలా చూస్తారు?', 'పది నిమిషాల బోల్‌క్యాష్ డెమో కావాలా?'],
              'hi':['दिन के अंत में नकद और UPI का हिसाब कैसे मिलाते हैं?',
                    '₹8,500 में से ₹6,000 मिले तो बाकी ₹2,500 कैसे जाँचते हैं?', 'क्या आप दस मिनट का Bolcash डेमो देखना चाहेंगे?']
            }
            base=options[lang]
            variant=b.variant or pick
            draft=base[2] if b.replied else base[int(variant=='B')]+' '+base[2]
            lesson=db.recall('sales',lang+'|'+variant.lower())
            item.update(action='Review agreed reminder' if b.replied else 'Review inbound response',
                        draft=lesson['body'] if lesson and not b.replied else draft,
                        expires=(b.inbound+timedelta(hours=24)).isoformat(),variant=variant)
        queue.append(item)
    return queue


def pilots(s,db):
    starts=eligible=repeat=0
    queue=[]
    by_source=Counter()
    for b in s.businesses:
        if not b.start:
            continue
        starts+=1
        age=(s.day-b.start).days+1
        ok=bool(b.repeat and (b.repeat-b.start).days>=6)
        eligible+=age>=7
        repeat+=ok
        if ok:
            by_source[b.campaign or 'unattributed']+=1
        if b.stage=='closed' or db.blocked(b.id):
            continue
        if b.blocker:
            task='Escalate onboarding blocker. Pause sales.'
        elif b.followup and b.followup>s.day:
            continue
        elif ok:
            task='Review continuation decision'
        elif age>=7:
            task='Verify independent repeat check'
        elif not b.first:
            task='Check setup friction' if age>=2 else 'Guide one sample retailer balance'
        elif age>=4:
            task='Ask owner to locate outstanding balance independently'
        else:
            task='Review first-use feedback'
        queue.append(dict(alias=b.id,day=age,task=task,permission=b.permission=='pilot',
                          urgent=bool(b.blocker)))
    return dict(starts=starts,eligible=eligible,repeats=repeat,rate=repeat/eligible if eligible else None,
                by_campaign=dict(by_source),tasks=sorted(queue,key=lambda x:not x['urgent']))


def support(s,db):
    answers=[]
    for q in s.questions:
        topic=f'{q.role}|{q.version}|{q.language}|{q.question}'.casefold()
        lesson=db.recall('support',topic)
        if re.search('otp|pin|bank|refund|dispute|incorrect balance|lost data',q.question,re.I):
            response={'action':'Escalate privately. Never request credentials or payment records.'}
        elif lesson:
            response={'action':'Review verified answer','lesson':lesson}
        elif q.question.casefold() in ['how to install bolcash?','install bolcash','download bolcash']:
            response={'action':'Verify Play eligibility', 'link':PLAY}
        else:
            response={'action':'Escalate for a version-specific answer'}
        answers.append(dict(ticket=q.id,topic=topic,**response))
    return answers
