def music_failures():
    orb = make_orb(); orb.sound_enabled = True
    orb.music.failed.emit("тест"); pump(10)
    orb.sound_enabled = False
    if "вимкнено" not in orb.play_music("x"):
        raise AssertionError("play_music при вимкненому звуці має відмовити")
    orb.stop_music()
    orb.stop_music()
