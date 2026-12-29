"""Creates a Telugu voice script and timed shots. FFmpeg makes a silent subtitled portrait clip from a trusted recording."""
from ..shared.content import HOOKS


def video(s,pick):
    hook,te,example=HOOKS[pick]
    return {'opening':hook,'telugu':te,'footage':'cash' if pick=='A' else 'dues',
            'shots':[[0,5,hook],[5,15,example],[15,20,'Bolcash | Request a Telugu demo via the profile link.']],
            'voiceover':te+' ఒక ఉదాహరణతో లెక్క చూద్దాం. తెలుగు డెమో కోసం ప్రొఫైల్‌లోని లింక్ తెరవండి.'}
