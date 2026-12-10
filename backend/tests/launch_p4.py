import os as _os, tempfile as _tf
TMP = _os.environ.get("AB_TEST_TMP") or _tf.mkdtemp(prefix="ab-tests-")
import os
import shutil
import sys

SP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SP)
os.environ.update(DATA_DIR=TMP + "/data_p4", ANTHROPIC_API_KEY="sk-dummy", DEFAULT_PROVIDER="anthropic", CORS_ORIGINS="http://localhost:3100")
shutil.rmtree(TMP + "/data_p4", ignore_errors=True)
sys.path.insert(0, os.path.dirname(SP))

import fakemodel  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402


def script(messages):
    h = fakemodel.last_human(messages).content
    turns = sum(1 for m in messages if m.type == "human")
    return AIMessage(f"ECHO[{turns}]: {h}")


fakemodel.patch(script)
import uvicorn  # noqa: E402

from app.main import app  # noqa: E402

uvicorn.run(app, port=int(os.environ.get("PORT", "8771")), log_level="warning")
