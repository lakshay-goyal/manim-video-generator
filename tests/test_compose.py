from tutor.compose import _captions


def test_captions_break_at_sentences():
    srt = _captions([(0.0, 6.0, "Red waves are long. Blue waves are short.")])
    cues = [block.split("\n", 2)[2].strip() for block in srt.strip().split("\n\n")]
    assert cues == ["Red waves are long.", "Blue waves are short."]
