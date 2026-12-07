"""Translate private diagnostics into fixed, user-safe explanations."""


def explain_failure(diagnostic, stage=None):
    text = diagnostic.lower()
    if 'invalid word ordering or containment' in text:
        return ('LYRIC_TIMING_INVALID',
                'Transcription finished, but some word timestamps overlap, run backwards, or fall outside their lyric line. '
                'OpenMic could not safely publish the lyrics. Retry the song; if it happens again, try a WAV trimmed to the song itself. Your original upload is preserved.')
    if 'invalid segment ids, ordering or duration bounds' in text:
        return ('LYRIC_TIMING_INVALID',
                'Transcription finished, but the generated lyric lines have inconsistent timing. '
                'Retry the song; if it happens again, try a WAV trimmed to the song itself. Your original upload is preserved.')
    if 'out of memory' in text:
        return ('GPU_OUT_OF_MEMORY',
                'Processing ran out of memory. Wait for other GPU work to finish, then retry. '
                'A shorter audio clip may also help. Your original upload is preserved.')
    if 'no space left on device' in text:
        return ('STORAGE_FULL',
                'Processing ran out of disk space. Free space on the drive containing the song library, then retry.')
    if 'modulenotfounderror' in text or 'importerror' in text:
        return ('INFERENCE_DEPENDENCY_MISSING',
                'An audio processing dependency is missing or could not load. Repair the OpenMic installation, restart OpenMic, then retry the song.')
    if 'stem duration mismatch' in text:
        return ('AUDIO_DURATION_MISMATCH',
                'The separated audio length did not match the upload. Try exporting the source as a new WAV and uploading it again.')
    label = {'separating': 'Audio separation', 'transcribing': 'Transcription',
             'finalizing': 'Final validation'}.get(stage, 'Processing')
    return ('PIPELINE_FAILED',
            f'{label} stopped unexpectedly. Retry the song once. If it fails again, share the error code with the person maintaining OpenMic. Your original upload is preserved.')


def attempt_diagnostic(directory):
    # Read a bounded tail; raw logs and local paths never become response text.
    try:
        path = directory / 'private.log'
        if path.is_symlink():
            return ''
        with path.open('rb') as log:
            log.seek(0, 2)
            log.seek(max(0, log.tell() - 32768))
            return log.read().decode('utf-8', errors='replace')
    except OSError:
        return ''
