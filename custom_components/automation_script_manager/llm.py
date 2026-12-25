"""LLM tools platform for the Automation & Script Manager integration."""

from homeassistant.components.llm import LLMTools
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import intent
from homeassistant.helpers.llm import LLM_API_ASSIST, IntentTool, LLMContext, Tool

# List of intent types provided by this custom integration.
# Exposing these allows the conversational agent to execute the actions.
INTENT_TYPES = {
    "CreateAutomation",
    "DeleteAutomation",
    "CreateScript",
    "DeleteScript",
    "GetExposedNotifyEntities",
    "EnumerateActions",
    "GetActionDetails",
    "GetEntityTraces",
    "GetTemplateHelperDocs",
    "RenderTemplate",
    "GetCommonIcons",
}

ERROR_HANDLING_PROMPT = (
    "When using Automation & Script Manager tools, if you encounter an unrecoverable error "
    "(such as an action blocked by security policy, a deletion restriction, an entity that "
    "does not exist or is not exposed, no exposed notify entities, or an error that persists "
    "after at most one or two correction attempts), STOP retrying immediately so you do not "
    "hit the tool-call limit. Instead, clearly explain the specific error to the user in "
    "plain language (including the exact entity, action, policy, or failure reason) rather "
    "than replying with a generic failure message."
)


@callback
def async_get_tools(hass: HomeAssistant, llm_context: LLMContext, api_id: str) -> LLMTools | None:
    """Return the LLM tools for the Automation & Script Manager.

    This platform hook is discovered by the Home Assistant llm component
    to retrieve tools provided by this custom integration.
    """
    if api_id != LLM_API_ASSIST:
        return None

    # Retrieve all active registered intent handlers.
    # We then filter out only the intent handlers that belong to our
    # integration by checking if their intent_type matches our list.
    handlers = [
        handler for handler in intent.async_get(hass) if handler.intent_type in INTENT_TYPES
    ]

    if not handlers:
        return None

    # Wrap the intent handlers into IntentTool objects, which makes
    # them available to the LLM agent.
    tools: list[Tool] = [IntentTool(handler.intent_type, handler) for handler in handlers]

    try:
        return LLMTools(tools=tools, prompt=ERROR_HANDLING_PROMPT)
    except TypeError:
        return LLMTools(tools=tools)
