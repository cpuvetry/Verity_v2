"""Which sprite to show. Every face is one whole picture: frames are swapped, never layered."""

# emotion -> (mouth closed, mouth open or None); values are file names without .webp
EMOTIONS = {
    "happy": ("Verity", "VerityOpen"),
    "neutral": ("VerityNeutral1", "VerityNeutral2"),
    "flat": ("VerityNeutral", None),
    "grin": ("VerityCreepyInitially", None),
    "creepy": ("VerityCreepy", "VerityCreepyOpen"),
    "creepier": ("VerityCreepier", "VerityCreepierOpen"),
    "sad": ("VeritySad1", "VeritySad2"),
    "displeased": ("VerityDispleased", "VerityDispleasedOpen"),
    "stare": ("VerityDispleasedEyes", "VerityDispleasedEyesOpen"),
    # Borrow the stare sprites until they get their own drawings.
    "surprised": ("VerityDispleasedEyes", "VerityDispleasedEyesOpen"),
    "anxious": ("VerityDispleasedEyes", "VerityDispleasedEyesOpen"),
    "hurt": ("VerityHurt", None),
    "sleepy": ("VerityInactive1", "VerityInactive2"),
    "void": ("Verity____", None),
}
BLINK = "VerityInactive1"
ALL_FRAMES = sorted({f for pair in EMOTIONS.values() for f in pair if f} | {BLINK})


def frame(emotion: str, mouth_open: bool = False, blinking: bool = False) -> str:
    # Only the calm smile blinks; on other faces the closed-eyes smile would flash a different mood.
    if blinking and emotion == "happy" and not mouth_open:
        return BLINK
    closed, opened = EMOTIONS[emotion]
    return opened if mouth_open and opened else closed
