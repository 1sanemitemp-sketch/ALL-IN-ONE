"""Registers every module's handlers. To add a new feature: create a module with register(app) and add it here."""


def register_all(app) -> None:
    from bot.modules import caption_swap, channels, gate, panel, router, start

    gate.register(app)
    start.register(app)
    channels.register(app)
    caption_swap.register(app)
    panel.register(app)
    router.register(app)  # keep last: catches private messages for text input
