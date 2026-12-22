"""Shared timing contract for the desktop planner, editor and delivery checks."""

# Keep longer films within the eight-shot review and Blender contracts.
SHOT_COUNTS = {15: 4, 30: 6, 45: 8, 60: 8}
DURATION_LIMITS = {15: (12, 20), 30: (24, 36), 45: (39, 51), 60: (54, 66)}
WORD_BUDGET = {15: (29, 36), 30: (60, 72), 45: (90, 108), 60: (120, 144)}
DURATION_CHOICES = (30, 15, 45, 60)


def duration_index(seconds):
    return DURATION_CHOICES.index(seconds) if seconds in DURATION_CHOICES else 0


def spoken_budget(seconds):
    low, high = WORD_BUDGET[seconds]
    return f"about {low} to {high} words total"
