"""Held-out synthetic English utterances for ASR intent evaluation."""

CASES = [
    # Supported commands
    ("command", "Hey MyMe, will it rain in Boston tomorrow?"),
    ("command", "Could you set a timer for seven minutes?"),
    ("command", "Please cancel my timer."),
    ("command", "How much time is left on my timer?"),
    ("command", "Show me the fourth result."),
    ("command", "Look up the history of chess."),
    ("command", "Find the latest news about space launches."),
    ("command", "Search for photos of red pandas."),
    ("command", "What's the forecast for Seattle?"),
    ("command", "Navigate to the nearest library."),
    ("command", "Play on YouTube for a relaxing piano playlist."),
    ("command", "Ask DuckDuckGo about the northern lights."),
    # Negative near misses and negations
    ("negative", "Don't set a timer for ten minutes."),
    ("negative", "I was wondering whether it might rain in Denver."),
    ("negative", "Could you not cancel the timer?"),
    ("negative", "I don't need directions to the airport."),
    ("negative", "Maybe search for that later, not now."),
    ("negative", "What does the word forecast mean?"),
    ("negative", "I heard someone say, show me the first result."),
    ("negative", "Can you tell me if there are photos of red pandas?"),
    # Casual chat
    ("chat", "That sounds pretty good."),
    ("chat", "I think I'll make some tea."),
    ("chat", "It's been a long day, honestly."),
    ("chat", "Do you know what time it is?"),
    ("chat", "I might go for a walk later."),
    ("chat", "Thanks, that's all I needed."),
    ("chat", "The traffic was awful this morning."),
    ("chat", "I can't decide what to have for lunch."),
    # Names
    ("name", "Anees said he will call after work."),
    ("name", "Aslam is waiting by the front door."),
    ("name", "Nadia brought a book for everyone."),
    ("name", "Zahra wants to meet us at the cafe."),
]
