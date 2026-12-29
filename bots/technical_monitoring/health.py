import os
import httpx
from ..shared.models import Service


def probe(client):
    url=os.environ['BOLCASH_HEALTH_URL']
    if not url.startswith('https://'):
        raise ValueError('Use an operator-configured HTTPS endpoint')
    try:
        r=client.get(url)
        status=r.status_code
        if status==200 and r.json().get('status')!='ok':
            status=503
    except (httpx.HTTPError,ValueError,AttributeError):
        status=0
    return Service(name='health-probe',status=status)
