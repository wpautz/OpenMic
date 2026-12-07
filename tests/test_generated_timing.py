from copy import deepcopy

import pytest
from pydantic import ValidationError

from app.services.lyric_timing import generated_lyrics


def transcript():
    # Regression: real Whisper output had line 75.00–80.18 while its first
    # word started at 74.86. Use synthetic text rather than private lyrics.
    return {'duration': 100, 'language': 'en', 'segments': [
        {'id': 1, 'start': 75.0, 'end': 80.18, 'text': 'Hello world', 'words': [
            {'start': 74.86, 'end': 75.38, 'text': 'Hello', 'probability': .9},
            {'start': 79, 'end': 80.4, 'text': ' world', 'probability': .8}]}]}


def test_line_envelopes_words_without_retiming_or_mutating_raw():
    raw = transcript()
    before = deepcopy(raw)
    lyrics, warnings = generated_lyrics(raw, 100)
    line = lyrics.segments[0]
    assert (line.start, line.end) == (74.86, 80.4)
    assert [word.model_dump() for word in line.words] == raw['segments'][0]['words']
    assert raw == before
    assert len(warnings) == 1


def test_valid_transcript_is_unchanged():
    raw = transcript()
    raw['segments'][0].update(start=74, end=81)
    lyrics, warnings = generated_lyrics(raw, 100)
    assert lyrics.segments[0].model_dump() == raw['segments'][0]
    assert warnings == []


def test_only_audio_end_rounding_is_clipped():
    raw = transcript()
    raw['segments'][0]['end'] = 100.02
    raw['segments'][0]['words'][-1]['end'] = 100.03
    lyrics, warnings = generated_lyrics(raw, 100)
    assert lyrics.segments[0].end == 100
    assert lyrics.segments[0].words[-1].end == 100
    assert warnings
    assert raw['segments'][0]['words'][-1]['end'] == 100.03


@pytest.mark.parametrize('mutation', [
    lambda s: s['words'][1].update(start=74),  # reversed word starts
    lambda s: s['words'][1].update(end=75),  # negative word duration
    lambda s: s['words'][1].update(start=75.1, end=75.2),  # reversed ends
    lambda s: s['words'][0].update(start=-.1),
    lambda s: s['words'][0].update(start=float('nan')),
    lambda s: s['words'][1].update(end=101),  # real audio overrun
    lambda s: s.update(end=74),  # inverted line
    lambda s: s.update(text='Other text'),
])
def test_corrupt_timings_and_text_are_still_rejected(mutation):
    raw = transcript()
    mutation(raw['segments'][0])
    with pytest.raises((ValidationError, ValueError)):
        generated_lyrics(raw, 100)


def test_words_beyond_audio_cannot_be_collapsed_into_valid_output():
    raw = transcript()
    raw['segments'][0]['words'][-1].update(start=100.01, end=100.02)
    with pytest.raises(ValidationError):
        generated_lyrics(raw, 100)


def test_segments_without_words_and_empty_transcripts():
    raw = transcript()
    raw['segments'][0]['words'] = []
    lyrics, warnings = generated_lyrics(raw, 100)
    assert lyrics.segments[0].start == 75
    assert warnings == []
    raw['segments'] = []
    assert generated_lyrics(raw, 100)[0].segments == []
