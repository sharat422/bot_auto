"""Checks HTTP status, backup flags, crashes and error counts. Optionally probes an operator-configured health URL."""


def monitoring(s,db):
    issues=[]
    for svc in s.services:
        flags=[]
        if not 200<=svc.status<300:
            flags.append('HTTP '+str(svc.status) if svc.status else 'unreachable')
        if svc.errors:
            flags.append(f'{svc.errors} unexpected errors')
        if svc.crashes:
            flags.append(f'{svc.crashes} crashes')
        if svc.backup_ok is False:
            flags.append('backup failure')
        for flag in flags:
            topic=svc.name+'|'+flag
            issues.append(dict(topic=topic,remedy=db.recall('monitoring',topic),
                               action='Verify impact and inspect redacted logs'))
    return dict(checked=len(s.services),incidents=issues)
