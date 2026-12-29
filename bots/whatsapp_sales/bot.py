"""Screens WhatsApp enquiries and agreed reminders for permission, prior response, opt-outs and time. Drafts in Telugu, Hindi or English. Verify each draft manually."""
import re
from datetime import timedelta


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
