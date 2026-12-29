"""Retrieves approved answers for the exact role, app version, language and question. Escalates unknowns."""
import re
from ..shared.content import PLAY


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
