"""Scripted chat model for tests: reports token usage and an Anthropic model name so pricing is exercised."""
import json, re
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult

class Fake(BaseChatModel):
    script: object = None  # callable(messages) -> AIMessage
    def bind_tools(self, tools, **kw):
        self.__dict__["_tools"] = [getattr(t, "name", None) or t.get("name") for t in tools]
        return self
    def with_structured_output(self, schema, **kw): return self
    @property
    def _llm_type(self): return "fake"
    def _get_ls_params(self, stop=None, **kw):
        return {"ls_provider": "anthropic", "ls_model_name": "claude-sonnet-5-5", "ls_model_type": "chat"}
    def _generate(self, messages, stop=None, run_manager=None, **kw):
        msg = self.script(messages) if self.script else default_script(messages)
        msg.usage_metadata = {"input_tokens": 1000, "output_tokens": 200, "total_tokens": 1200}
        return ChatResult(generations=[ChatGeneration(message=msg)])

def last_human(messages):
    return next((m for m in reversed(messages) if isinstance(m, HumanMessage)), None)

def default_script(messages):
    last = messages[-1]
    text = last.content if isinstance(last.content, str) else str(last.content)
    if "You are grading" in text:
        return AIMessage('{"pass": %s, "reason": "judged"}' % ("true" if "12 days" in text else "false"))
    if isinstance(last, ToolMessage):
        return AIMessage(f"The answer is {last.content}.")
    h = last_human(messages).content
    if "calc" in h:
        return AIMessage("", tool_calls=[{"id": "t1", "name": "calculator", "args": {"expression": "6*7"}}])
    if "sick" in h.lower():
        return AIMessage("Sick leave is 12 days per year.")
    return AIMessage("I don't know.")

def patch(script=None):
    import app.agents.builder as b, app.agents.llm as llm, app.routers.agents as ra
    make = lambda *a, **k: Fake(script=script)
    b.get_chat_model = make; llm.get_chat_model = make; ra.get_chat_model = lambda *a, **k: None
