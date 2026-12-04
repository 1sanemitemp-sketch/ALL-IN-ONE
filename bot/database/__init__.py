"""Database facade. Uses MongoDB when MONGO_URI is set, otherwise memory."""
import logging

from bot import config
from bot.database.memory import MemoryDB

log = logging.getLogger(__name__)


class _Database:
    def __init__(self):
        self._impl = MemoryDB()

    @property
    def backend(self) -> str:
        return self._impl.name

    def __getattr__(self, item):
        return getattr(self._impl, item)

    async def init(self):
        if config.MONGO_URI:
            try:
                from bot.database.mongo import MongoDB

                impl = MongoDB(config.MONGO_URI, config.DB_NAME)
                await impl.setup()
                self._impl = impl
                log.info("Database: MongoDB connected.")
                return
            except Exception as exc:  # never crash because of the database
                log.error("MongoDB connection failed (%s). Falling back to memory storage.", exc)
        else:
            log.info("Database: MONGO_URI not set, using memory storage (data is lost on restart).")
        await self._impl.setup()


db = _Database()
