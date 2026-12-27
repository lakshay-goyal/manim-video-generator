from tutor.compose import _captions


def test_captions_break_at_sentences():
    srt = _captions([(0.0, 6.0, "Red waves are long. Blue waves are short.")])
    cues = [block.split("\n", 2)[2].strip() for block in srt.strip().split("\n\n")]
    assert cues == ["Red waves are long.", "Blue waves are short."]


def test_long_sentence_leaves_no_single_word_behind():
    text = "Your fridge feels freezing inside, yet the coils on its back feel warm to the touch."
    srt = _captions([(0.0, 5.0, text)])
    cues = [block.split("\n", 2)[2].split() for block in srt.strip().split("\n\n")]
    assert len(cues) == 2 and min(map(len, cues)) > 5
    assert " ".join(w for c in cues for w in c) == text
