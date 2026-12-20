"""Estado partilhado entre coletores e servidor."""
import threading

state = {"updated": None, "quakes": [], "news": [], "markets": [], "cyber": [],
         "alerts": [], "events": [], "errors": [], "history": []}
lock = threading.Lock()

cache_ready = threading.Event()
