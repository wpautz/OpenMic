"""Adapt generated line boundaries to word alignment without retiming words."""
from copy import deepcopy

from app.schemas import Lyrics, Segment


def generated_lyrics(raw, duration):
    # Keep the saved machine transcript intact. This adapter is intentionally
    # separate from validation of user-authored lyric edits.
    document = deepcopy(raw)
    warnings = []
    for index, original in enumerate(document['segments']):
        segment = Segment.model_validate(original)
        if segment.end < segment.start:
            raise ValueError('Invalid segment IDs, ordering or duration bounds')
        if any(word.end < word.start for word in segment.words):
            raise ValueError('Invalid word ordering or containment')
        if segment.words:
            start = min(segment.start, *(word.start for word in segment.words))
            end = max(segment.end, *(word.end for word in segment.words))
            if (start, end) != (segment.start, segment.end):
                warnings.append(f'Expanded line {segment.id} boundaries to include aligned words')
                segment.start, segment.end = start, end
        # Preserve the existing <=50ms audio-end rounding tolerance. Never clip
        # a word to its line boundary: word alignment may precede/follow it.
        if duration < segment.end <= duration + .05:
            segment.end = duration
            warnings.append('Clamped <=50ms end rounding to audio duration')
            for word in segment.words:
                if duration < word.end <= duration + .05 and word.start <= duration:
                    word.end = duration
                    warnings.append('Clamped <=50ms word end rounding to audio duration')
        document['segments'][index] = segment.model_dump()
    # Ordering, text agreement, containment and duration limits remain strict.
    return Lyrics.model_validate({'duration': duration, 'language': document['language'],
                                 'segments': document['segments'], 'revision': 1}), warnings
