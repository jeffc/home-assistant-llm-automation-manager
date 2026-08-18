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

    return LLMTools(tools=tools)
