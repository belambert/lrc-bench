from lyrics_dataset.lrc import Line, parse


def test_parse_ends_at_next_stamp_and_gap():
    lrc = "[ar:Someone]\n[00:01.00] one\n[00:02.50] two\n[00:04.00]\n[00:06.00] three\n"
    assert parse(lrc, 10.0) == [
        Line(1.0, 2.5, "one"),
        Line(2.5, 4.0, "two"),
        Line(6.0, 10.0, "three"),
    ]


def test_parse_repeated_stamps_and_word_tags():
    lrc = "[00:05.00][00:01.00]<00:01.00> hey <00:01.50>you\n[00:03.00] mid"
    assert [(l.start, l.text) for l in parse(lrc, 8.0)] == [
        (1.0, "hey you"),
        (3.0, "mid"),
        (5.0, "hey you"),
    ]
