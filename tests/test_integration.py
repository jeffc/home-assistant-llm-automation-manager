"""Unit tests for Automation & Script Manager custom integration."""

from unittest.mock import MagicMock, patch, PropertyMock
import pytest
import voluptuous as vol

from homeassistant.helpers import config_validation as cv
from custom_components.automation_script_manager import (
    _extract_actions,
    _extract_entity_ids,
    is_action_allowed_by_regex,
    async_get_common_icons,
)
from custom_components.automation_script_manager.intent import (
    CreateAutomationIntent,
    CreateScriptIntent,
)


def test_extraction_logic():
    """Test action and entity extraction from config dictionary structures."""
    config = {
        "alias": "Test Automation",
        "trigger": [{"platform": "state", "entity_id": "input_boolean.test"}],
        "action": [
            {"action": "notify.pixel_10", "data": {"message": "Hello"}},
            {
                "if": [{"condition": "state", "entity_id": "binary_sensor.motion", "state": "on"}],
                "then": [{"action": "light.turn_on", "target": {"entity_id": "light.living_room"}}],
            },
        ],
    }

    actions = _extract_actions(config)
    assert "notify.pixel_10" in actions
    assert "light.turn_on" in actions
    assert len(actions) == 2

    entity_ids = _extract_entity_ids(config)
    assert "input_boolean.test" in entity_ids
    assert "binary_sensor.motion" in entity_ids
    assert "light.living_room" in entity_ids
    assert len(entity_ids) == 3


def test_permission_regexes():
    """Test security policy regex checks for allowed/denied action lists."""
    # Scenario A: Permissive mode with system safety (default)
    allow_regex = ".*"
    disallow_regex = "homeassistant\\..*\nupdate\\..*\nhassio\\..*"

    assert not is_action_allowed_by_regex("homeassistant.restart", allow_regex, disallow_regex)
    assert not is_action_allowed_by_regex("update.install", allow_regex, disallow_regex)
    assert is_action_allowed_by_regex("light.turn_on", allow_regex, disallow_regex)

    # Scenario B: Minimalist strict allowlist
    allow_strict = "light\\..*\nmedia_player\\..*\nclimate\\..*"
    disallow_strict = ""

    assert is_action_allowed_by_regex("light.turn_on", allow_strict, disallow_strict)
    assert is_action_allowed_by_regex("media_player.media_play", allow_strict, disallow_strict)
    assert not is_action_allowed_by_regex("switch.turn_on", allow_strict, disallow_strict)

    # Scenario C: Lock & security protection
    allow_c = ".*"
    disallow_c = "lock\\.unlock\ncover\\.open\nalarm_control_panel\\.alarm_disarm"

    assert not is_action_allowed_by_regex("lock.unlock", allow_c, disallow_c)
    assert not is_action_allowed_by_regex("cover.open", allow_c, disallow_c)
    assert is_action_allowed_by_regex("lock.lock", allow_c, disallow_c)


def test_tag_schema_validation():
    """Test tag inputs in config flow reject invalid characters but accept valid ones."""
    schema = vol.Schema(vol.All(cv.string, vol.Match(r"^[a-zA-Z0-9_\-\s]*$")))

    # Valid tags
    schema("CREATED_WITH_AUTOMATION")
    schema("one-shot")
    schema("would-be-deleted")
    schema("tag 123")
    schema("")

    # Invalid tags (should raise vol.Invalid)
    with pytest.raises(vol.Invalid):
        schema("tag,with,comma")
    with pytest.raises(vol.Invalid):
        schema("tag/with/slash")
    with pytest.raises(vol.Invalid):
        schema("tag;with;semicolon")


def test_common_icons_mining():
    """Test mining, frequency counting, sorting, and capping of active server icons."""
    hass = MagicMock()

    # Create mock states with duplicate icons to test frequency counting
    state1 = MagicMock()
    state1.attributes = {"icon": "mdi:couch"}
    state2 = MagicMock()
    state2.attributes = {"icon": "mdi:couch"}
    state3 = MagicMock()
    state3.attributes = {"icon": "mdi:lightbulb"}
    state4 = MagicMock()
    state4.attributes = {"icon": "invalid_icon_no_prefix"}

    hass.states.async_all.return_value = [state1, state2, state3, state4]

    # Mock entity registry
    ent_reg = MagicMock()
    entry1 = MagicMock()
    entry1.icon = "mdi:couch"
    entry1.original_icon = None
    entry2 = MagicMock()
    entry2.icon = None
    entry2.original_icon = "mdi:fan"
    ent_reg.entities = {"e1": entry1, "e2": entry2}

    # Patch er.async_get
    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=ent_reg),
        patch("custom_components.automation_script_manager.COMMON_ICONS", []),
    ):
        result = async_get_common_icons(hass)
        icons_list = result.get("icons", [])

        # mdi:couch (count 3), mdi:fan (count 1), mdi:lightbulb (count 1)
        icons_only = [item["icon"] for item in icons_list]
        assert "mdi:couch" in icons_only
        assert "mdi:fan" in icons_only
        assert "mdi:lightbulb" in icons_only
        assert len(icons_only) == 3

        # couch should be first since it has highest frequency
        assert icons_only[0] == "mdi:couch"


def test_intent_dynamic_slots_and_guidelines():
    """Test that slot schemas remain robust and guidelines are conditional."""
    hass = MagicMock()

    # Mock config entry and options
    entry = MagicMock()
    entry.options = {
        "let_llm_assign_icon": False,
        "debug_mode": False,
        "categorize_mode": "leave_uncategorized",
    }
    hass.config_entries.async_entries.return_value = [entry]

    # Create intents
    auto_intent = CreateAutomationIntent(hass)
    script_intent = CreateScriptIntent(hass)

    # Slots should be permissive (always optional) to prevent InvalidSlotInfo errors
    assert "icon" in auto_intent.slot_schema
    assert "reasoning" in auto_intent.slot_schema
    assert "category_id" in auto_intent.slot_schema

    assert "icon" in script_intent.slot_schema
    assert "reasoning" in script_intent.slot_schema
    assert "category_id" in script_intent.slot_schema

    # Guidelines should omit icon assignment info if disabled
    assert "ICON ASSIGNMENT GUIDELINE" not in auto_intent.description
    assert "ICON ASSIGNMENT GUIDELINE" not in script_intent.description

    # Enable icon assignment
    entry.options["let_llm_assign_icon"] = True

    # Guidelines should now include icon assignment instructions
    assert "ICON ASSIGNMENT GUIDELINE" in auto_intent.description
    assert "ICON ASSIGNMENT GUIDELINE" in script_intent.description


@pytest.mark.asyncio
async def test_options_flow_manual_tag_validation():
    """Test tag validation in OptionsFlowHandler."""
    from custom_components.automation_script_manager.config_flow import OptionsFlowHandler

    mock_entry = MagicMock()
    mock_entry.options = {
        "tag": "initial-tag",
        "one_shot_tag": "initial-one-shot",
        "would_be_deleted_tag": "initial-would-be-deleted",
    }

    with patch.object(
        OptionsFlowHandler, "config_entry", new_callable=PropertyMock
    ) as mock_config_entry:
        mock_config_entry.return_value = mock_entry
        handler = OptionsFlowHandler()
        handler.hass = MagicMock()

        # Mock category registry to return no categories
        with patch("homeassistant.helpers.category_registry.async_get") as mock_cat_get:
            mock_cat_reg = MagicMock()
            mock_cat_reg.async_list_categories.return_value = []
            mock_cat_get.return_value = mock_cat_reg

            # Test valid input (passes validation, returns next step or transitions)
            valid_input = {
                "tag": "my_valid_tag 123",
                "one_shot_tag": "valid-one",
                "would_be_deleted_tag": "valid-would-be-deleted",
            }
            with patch.object(handler, "async_step_security") as mock_step_sec:
                await handler.async_step_init(valid_input)
                mock_step_sec.assert_called_once()

            # Test invalid input (fails validation, shows form with errors)
            invalid_input = {
                "tag": "invalid,tag",
                "one_shot_tag": "invalid;tag",
                "would_be_deleted_tag": "invalid/tag",
            }
            res = await handler.async_step_init(invalid_input)
            assert res["errors"] == {
                "tag": "invalid_tag_format",
                "one_shot_tag": "invalid_tag_format",
                "would_be_deleted_tag": "invalid_tag_format",
            }


@pytest.mark.asyncio
async def test_async_delete_delegation_to_background():
    """Test that delete services schedule reload/cleanup in a background task."""
    from custom_components.automation_script_manager import async_setup_entry
    from homeassistant.core import ServiceCall

    hass = MagicMock()

    async def mock_async_add_executor_job(func, *args, **kwargs):
        return func(*args, **kwargs)

    hass.async_add_executor_job = mock_async_add_executor_job

    mock_bg_task = MagicMock()

    def mock_create_background_task(target, name, eager_start=True):
        target.close()
        mock_bg_task(target, name, eager_start=eager_start)
        return MagicMock()

    hass.async_create_background_task = mock_create_background_task

    entry = MagicMock()
    entry.options = {"disable_instead_of_delete": False}
    hass.config_entries.async_entries.return_value = [entry]

    registered_services = {}

    def mock_register(domain, service, func, schema=None, supports_response=None):
        if domain == "automation_script_manager":
            registered_services[service] = func

    hass.services.async_register = mock_register

    # Run setup
    await async_setup_entry(hass, entry)

    # Verify both delete services are registered
    assert "delete_automation" in registered_services
    assert "delete_script" in registered_services

    mock_yaml = [{"id": "test_auto"}]
    ent_reg = MagicMock()
    ent_reg.async_get_entity_id.return_value = "automation.test_auto"

    with (
        patch("custom_components.automation_script_manager._read_yaml", return_value=mock_yaml),
        patch("custom_components.automation_script_manager._write_yaml") as mock_write,
        patch("homeassistant.helpers.entity_registry.async_get", return_value=ent_reg),
        patch("custom_components.automation_script_manager._verify_deletion_restriction"),
        patch("custom_components.automation_script_manager.AUTOMATION_CONFIG_PATH", "fake_path"),
    ):
        # Call delete_automation service
        call = ServiceCall(
            hass, "automation_script_manager", "delete_automation", {"id": "test_auto"}
        )
        res = await registered_services["delete_automation"](call)

        # Verify it writes to YAML immediately and returns success
        mock_write.assert_called_once()
        assert res == {"success": True, "id": "test_auto"}

        # Verify it schedules a background task on the event loop
        mock_bg_task.assert_called_once()


def test_async_get_tools():
    """Test that async_get_tools returns the expected LLM tools."""
    from custom_components.automation_script_manager.llm import async_get_tools
    from homeassistant.helpers.llm import LLM_API_ASSIST

    hass = MagicMock()
    llm_context = MagicMock()

    # Create mock intent handlers
    mock_handler_1 = MagicMock()
    mock_handler_1.intent_type = "CreateAutomation"

    mock_handler_2 = MagicMock()
    mock_handler_2.intent_type = "CreateScript"

    mock_handler_other = MagicMock()
    mock_handler_other.intent_type = "SomeOtherIntent"

    with patch(
        "homeassistant.helpers.intent.async_get",
        return_value=[mock_handler_1, mock_handler_2, mock_handler_other],
    ):
        # Test with incorrect API ID
        res_none = async_get_tools(hass, llm_context, "other_api")
        assert res_none is None

        # Test with correct API ID
        res = async_get_tools(hass, llm_context, LLM_API_ASSIST)
        assert res is not None
        assert len(res.tools) == 2
        tool_names = {t.name for t in res.tools}
        assert "CreateAutomation" in tool_names
        assert "CreateScript" in tool_names
        assert "SomeOtherIntent" not in tool_names


def _build_mock_mdi_catalog(entries):
    """Build a pre-indexed MDI catalog tuple matching _load_mdi_icons output."""
    from custom_components.automation_script_manager import _tokenize_icon_text

    indexed = []
    by_name = {}
    for entry in entries:
        name = entry["name"].lower()
        keywords = entry.get("keywords", [])
        name_tokens = _tokenize_icon_text(name)
        kw_tokens = set()
        for kw in keywords:
            kw_tokens.update(_tokenize_icon_text(kw))
        record = {
            "name": name,
            "icon": f"mdi:{name}",
            "keywords": keywords,
            "name_tokens": name_tokens,
            "name_token_set": set(name_tokens),
            "kw_tokens": kw_tokens,
        }
        indexed.append(record)
        by_name[name] = record
    return (indexed, by_name)


def test_common_icons_full_mdi_search():
    """Test searching the full MDI catalog, keywords, plurals, prefixes, and active icons."""
    hass = MagicMock()

    # Create 35 active server icons so a target icon falls beyond the old top-30 cap
    states = []
    for i in range(35):
        s = MagicMock()
        s.attributes = {"icon": f"mdi:dummy-{i}"}
        states.append(s)
        states.append(s)
    rare_state = MagicMock()
    rare_state.attributes = {"icon": "mdi:robot-vacuum"}
    states.append(rare_state)
    hass.states.async_all.return_value = states

    ent_reg = MagicMock()
    ent_reg.entities = {}

    catalog = _build_mock_mdi_catalog(
        [
            {"name": "washing-machine", "keywords": ["laundry", "washer"]},
            {"name": "delete", "keywords": ["trash", "garbage", "bin"]},
            {"name": "trash-can", "keywords": ["delete", "garbage"]},
            {"name": "cat", "keywords": ["animal", "pet"]},
            {"name": "medication", "keywords": ["pill", "medicine"]},
            {"name": "bell", "keywords": ["notification", "alert"]},
            {"name": "pine-tree", "keywords": ["holiday", "forest"]},
            {"name": "string-lights", "keywords": ["christmas", "holiday"]},
            {"name": "robot-vacuum", "keywords": ["cleaning", "vacuum"]},
        ]
    )

    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=ent_reg),
        patch("custom_components.automation_script_manager._load_mdi_icons", return_value=catalog),
    ):
        # Multi-word/hyphenated query
        res = async_get_common_icons(hass, search_term="washing machine")
        assert res["icons"][0]["icon"] == "mdi:washing-machine"

        # Keyword match
        trash_icons = [item["icon"] for item in async_get_common_icons(hass, "trash")["icons"]]
        assert "mdi:trash-can" in trash_icons
        assert "mdi:delete" in trash_icons

        # Plural query matches mdi:cat without false substring hit on mdi:medication
        cat_icons = [item["icon"] for item in async_get_common_icons(hass, "cats")["icons"]]
        assert cat_icons[0] == "mdi:cat"
        assert "mdi:medication" not in cat_icons

        # mdi:-prefixed search
        bell_icons = [item["icon"] for item in async_get_common_icons(hass, "mdi:bell")["icons"]]
        assert bell_icons[0] == "mdi:bell"

        # Partial multi-word fallback
        xmas_icons = [
            item["icon"] for item in async_get_common_icons(hass, "christmas tree")["icons"]
        ]
        assert "mdi:pine-tree" in xmas_icons
        assert "mdi:string-lights" in xmas_icons

        # Active server icon beyond rank 30 is still searchable and marked active
        vac_res = async_get_common_icons(hass, search_term="robot vacuum")["icons"]
        assert vac_res[0]["icon"] == "mdi:robot-vacuum"
        assert vac_res[0]["category"] == "active_server_icon"


def test_common_icons_validation_and_suggestions():
    """Test MDI validation, whitespace trimming, invalid suggestions, and catalog fallback."""
    hass = MagicMock()
    hass.states.async_all.return_value = []
    ent_reg = MagicMock()
    ent_reg.entities = {}

    catalog = _build_mock_mdi_catalog(
        [
            {"name": "washing-machine", "keywords": ["laundry", "washer"]},
            {"name": "pine-tree", "keywords": ["holiday", "forest"]},
            {"name": "tree", "keywords": ["nature", "plant"]},
        ]
    )

    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=ent_reg),
        patch("custom_components.automation_script_manager._load_mdi_icons", return_value=catalog),
    ):
        assert async_get_common_icons(hass, icon_to_validate="mdi:washing-machine")["valid"] is True
        assert (
            async_get_common_icons(hass, icon_to_validate=" mdi:washing-machine ")["valid"] is True
        )

        invalid_res = async_get_common_icons(hass, icon_to_validate="mdi:christmas-tree")
        assert invalid_res["valid"] is False
        assert invalid_res.get("suggestions")
        suggested_icons = [item["icon"] for item in invalid_res["suggestions"]]
        assert "mdi:tree" in suggested_icons or "mdi:pine-tree" in suggested_icons

    # Graceful fallback when MDI catalog is unavailable
    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=ent_reg),
        patch("custom_components.automation_script_manager._load_mdi_icons", return_value=None),
    ):
        assert async_get_common_icons(hass, icon_to_validate="mdi:anything")["valid"] is True
        assert async_get_common_icons(hass, icon_to_validate="no_prefix")["valid"] is False


@pytest.mark.asyncio
async def test_get_common_icons_intent_responses(monkeypatch):
    """Test GetCommonIconsIntent executor loading, fallback guidance, and suggestions."""
    import custom_components.automation_script_manager as asm
    from custom_components.automation_script_manager.intent import GetCommonIconsIntent
    from homeassistant.helpers import intent

    catalog = _build_mock_mdi_catalog(
        [
            {"name": "washing-machine", "keywords": ["laundry", "washer"]},
            {"name": "pine-tree", "keywords": ["holiday", "forest"]},
        ]
    )

    monkeypatch.setattr(asm, "_MDI_ICONS_CACHE", None)
    monkeypatch.setattr(asm, "_MDI_ICONS_LOADED", False)

    executor_calls = []

    async def fake_executor_job(func, *args, **kwargs):
        executor_calls.append(func)
        return func(*args, **kwargs)

    hass = MagicMock()
    hass.states.async_all.return_value = []
    hass.async_add_executor_job = fake_executor_job

    ent_reg = MagicMock()
    ent_reg.entities = {}

    def fake_load():
        asm._MDI_ICONS_CACHE = catalog
        asm._MDI_ICONS_LOADED = True
        return catalog

    handler = GetCommonIconsIntent(hass)

    with (
        patch("homeassistant.helpers.entity_registry.async_get", return_value=ent_reg),
        patch.object(asm, "_load_mdi_icons", side_effect=fake_load),
    ):
        # 1. Successful catalog search loads via executor when cache is cold
        intent_search = intent.Intent(
            hass=hass,
            platform="test",
            intent_type="GetCommonIcons",
            slots={"search_term": {"value": "washing machine"}},
            text_input="",
            context=MagicMock(),
            language="en",
        )
        resp_search = await handler.async_handle(intent_search)
        assert executor_calls == [asm._load_mdi_icons]
        assert "mdi:washing-machine" in resp_search.speech["plain"]["speech"]

        # 2. Unmatched search term provides fallback guidance
        intent_miss = intent.Intent(
            hass=hass,
            platform="test",
            intent_type="GetCommonIcons",
            slots={"search_term": {"value": "xyzzy_nonexistent"}},
            text_input="",
            context=MagicMock(),
            language="en",
        )
        resp_miss = await handler.async_handle(intent_miss)
        miss_speech = resp_miss.speech["plain"]["speech"]
        assert "Do not keep retrying" in miss_speech
        assert "omit" in miss_speech

        # 3. Invalid icon_to_validate includes similar suggestions
        intent_invalid = intent.Intent(
            hass=hass,
            platform="test",
            intent_type="GetCommonIcons",
            slots={"icon_to_validate": {"value": "mdi:christmas-tree"}},
            text_input="",
            context=MagicMock(),
            language="en",
        )
        resp_invalid = await handler.async_handle(intent_invalid)
        invalid_speech = resp_invalid.speech["plain"]["speech"]
        assert "Similar valid icons:" in invalid_speech
        assert "mdi:pine-tree" in invalid_speech

        # 4. Valid icon without mdi: prefix tells caller to use mdi: prefix
        intent_valid_noprefix = intent.Intent(
            hass=hass,
            platform="test",
            intent_type="GetCommonIcons",
            slots={"icon_to_validate": {"value": "pine-tree"}},
            text_input="",
            context=MagicMock(),
            language="en",
        )
        resp_valid = await handler.async_handle(intent_valid_noprefix)
        assert "use 'mdi:pine-tree'" in resp_valid.speech["plain"]["speech"]


def test_common_icons_real_hass_frontend_catalog(monkeypatch):
    """Test real hass_frontend iconList.json search and validation when available."""
    import os
    import custom_components.automation_script_manager as asm

    try:
        import hass_frontend
    except ImportError:
        pytest.skip("hass_frontend is not installed")

    json_path = os.path.join(hass_frontend.__path__[0], "static", "mdi", "iconList.json")
    if not os.path.exists(json_path):
        pytest.skip("hass_frontend iconList.json is not present")

    monkeypatch.setattr(asm, "_MDI_ICONS_CACHE", None)
    monkeypatch.setattr(asm, "_MDI_ICONS_LOADED", False)

    hass = MagicMock()
    hass.states.async_all.return_value = []
    ent_reg = MagicMock()
    ent_reg.entities = {}

    with patch("homeassistant.helpers.entity_registry.async_get", return_value=ent_reg):
        for query, expected_icon in (
            ("washing machine", "mdi:washing-machine"),
            ("dryer", "mdi:tumble-dryer"),
            ("dog", "mdi:dog"),
            ("trash", "mdi:trash-can"),
            ("christmas tree", "mdi:pine-tree"),
            ("low battery", "mdi:battery-low"),
        ):
            icons = [item["icon"] for item in async_get_common_icons(hass, query)["icons"]]
            assert expected_icon in icons, f"Expected {expected_icon} for query {query!r}: {icons}"

        assert async_get_common_icons(hass, icon_to_validate="mdi:pine-tree")["valid"] is True
        invalid_res = async_get_common_icons(hass, icon_to_validate="mdi:christmas-tree")
        assert invalid_res["valid"] is False
        assert invalid_res.get("suggestions")


def test_llm_tools_includes_error_handling_prompt():
    """Test that async_get_tools exposes error-handling guidance in prompt."""
    from custom_components.automation_script_manager.llm import async_get_tools
    from homeassistant.helpers.llm import LLM_API_ASSIST

    hass = MagicMock()
    llm_context = MagicMock()
    mock_handler = MagicMock()
    mock_handler.intent_type = "CreateAutomation"

    with patch("homeassistant.helpers.intent.async_get", return_value=[mock_handler]):
        res = async_get_tools(hass, llm_context, LLM_API_ASSIST)
        assert res is not None
        assert res.prompt is not None
        assert "STOP retrying" in res.prompt
        assert "explain the specific error" in res.prompt


@pytest.mark.asyncio
async def test_intent_unrecoverable_and_unexpected_errors():
    """Test intent handlers report unrecoverable and unexpected errors clearly."""
    from unittest.mock import AsyncMock
    from homeassistant.helpers import intent
    from custom_components.automation_script_manager.intent import (
        CreateAutomationIntent,
        CreateScriptIntent,
        DeleteAutomationIntent,
        GetActionDetailsIntent,
        GetEntityTracesIntent,
        GetExposedNotifyEntitiesIntent,
        RenderTemplateIntent,
    )

    def _make_intent(hass, intent_type, slots):
        return intent.Intent(
            hass=hass,
            platform="test",
            intent_type=intent_type,
            slots={k: {"value": v} for k, v in slots.items()},
            text_input="",
            context=MagicMock(),
            language="en",
        )

    entry = MagicMock()
    entry.options = {
        "debug_mode": False,
        "allow_regexes": ".*",
        "disallow_regexes": "homeassistant\\..*",
    }

    # 1. CreateAutomationIntent with security policy block
    hass = MagicMock()
    hass.config_entries.async_entries.return_value = [entry]
    hass.services.async_call = AsyncMock(
        return_value={
            "success": False,
            "error": (
                "Action 'homeassistant.restart' is blocked by security policy "
                "(Blocked by regex denylist (matched 'homeassistant\\..*'))"
            ),
        }
    )
    resp = await CreateAutomationIntent(hass).async_handle(
        _make_intent(
            hass,
            "CreateAutomation",
            {
                "trigger": [{"platform": "time", "at": "10:00:00"}],
                "action": [{"action": "homeassistant.restart"}],
            },
        )
    )
    assert resp.response_type is intent.IntentResponseType.ERROR
    assert resp.error_code is intent.IntentResponseErrorCode.FAILED_TO_HANDLE
    speech = resp.speech["plain"]["speech"]
    assert "Blocked by regex denylist" in speech
    assert "unrecoverable" in speech.lower()
    assert "explain this specific error" in speech.lower()

    # 2. CreateAutomationIntent catches unexpected exceptions cleanly
    hass.services.async_call = AsyncMock(side_effect=RuntimeError("disk full"))
    resp = await CreateAutomationIntent(hass).async_handle(
        _make_intent(
            hass,
            "CreateAutomation",
            {
                "trigger": [{"platform": "time", "at": "10:00:00"}],
                "action": [{"action": "light.turn_on"}],
            },
        )
    )
    assert resp.response_type is intent.IntentResponseType.ERROR
    assert resp.error_code is intent.IntentResponseErrorCode.FAILED_TO_HANDLE
    speech = resp.speech["plain"]["speech"]
    assert "disk full" in speech
    assert "unrecoverable" in speech.lower()

    # 3. DeleteAutomationIntent with deletion restriction
    hass.services.async_call = AsyncMock(
        return_value={
            "success": False,
            "error": "Deletion restricted: Automation 'abc' does not have the required tag 'AI'",
        }
    )
    resp = await DeleteAutomationIntent(hass).async_handle(
        _make_intent(hass, "DeleteAutomation", {"id": "abc"})
    )
    assert resp.response_type is intent.IntentResponseType.ERROR
    assert resp.error_code is intent.IntentResponseErrorCode.FAILED_TO_HANDLE
    assert "unrecoverable" in resp.speech["plain"]["speech"].lower()

    # 4. CreateScriptIntent with entity-not-found and unexpected exception
    hass.services.async_call = AsyncMock(
        return_value={
            "success": False,
            "error": "Entity ID 'light.missing' does not exist in Home Assistant",
        }
    )
    resp = await CreateScriptIntent(hass).async_handle(
        _make_intent(
            hass,
            "CreateScript",
            {"id": "s1", "sequence": [{"action": "light.turn_on"}]},
        )
    )
    assert resp.response_type is intent.IntentResponseType.ERROR
    assert resp.error_code is intent.IntentResponseErrorCode.FAILED_TO_HANDLE
    speech = resp.speech["plain"]["speech"]
    assert "light.missing" in speech
    assert "at most once or twice" in speech.lower()
    assert "explain this exact error" in speech.lower()

    hass.services.async_call = AsyncMock(side_effect=OSError("read-only filesystem"))
    resp = await CreateScriptIntent(hass).async_handle(
        _make_intent(
            hass,
            "CreateScript",
            {"id": "s1", "sequence": [{"action": "light.turn_on"}]},
        )
    )
    assert resp.response_type is intent.IntentResponseType.ERROR
    assert resp.error_code is intent.IntentResponseErrorCode.FAILED_TO_HANDLE
    speech = resp.speech["plain"]["speech"]
    assert "read-only filesystem" in speech
    assert "unrecoverable" in speech.lower()

    # 5. GetEntityTracesIntent on unexposed entity
    with patch(
        "homeassistant.components.homeassistant.exposed_entities.async_should_expose",
        return_value=False,
    ):
        resp = await GetEntityTracesIntent(hass).async_handle(
            _make_intent(hass, "GetEntityTraces", {"entity_id": "automation.secret"})
        )
    assert resp.response_type is intent.IntentResponseType.ERROR
    assert resp.error_code is intent.IntentResponseErrorCode.FAILED_TO_HANDLE
    assert "unrecoverable" in resp.speech["plain"]["speech"].lower()

    # 6. GetActionDetailsIntent on policy-blocked and missing actions
    descriptions = {"homeassistant": {"restart": {"description": "Restart HA"}}}
    with patch(
        "homeassistant.helpers.service.async_get_all_descriptions",
        new=AsyncMock(return_value=descriptions),
    ):
        resp = await GetActionDetailsIntent(hass).async_handle(
            _make_intent(hass, "GetActionDetails", {"action_name": "homeassistant.restart"})
        )
        assert resp.response_type is intent.IntentResponseType.ERROR
        assert resp.error_code is intent.IntentResponseErrorCode.FAILED_TO_HANDLE
        speech = resp.speech["plain"]["speech"]
        assert "regex denylist" in speech
        assert "unrecoverable" in speech.lower()

        resp_missing = await GetActionDetailsIntent(hass).async_handle(
            _make_intent(hass, "GetActionDetails", {"action_name": "fake.action"})
        )
        assert resp_missing.response_type is intent.IntentResponseType.ERROR
        assert resp_missing.error_code is intent.IntentResponseErrorCode.FAILED_TO_HANDLE
        assert "fake.action" in resp_missing.speech["plain"]["speech"]

    # 7. RenderTemplateIntent on failing template
    with patch(
        "custom_components.automation_script_manager.async_evaluate_template",
        new=AsyncMock(side_effect=ValueError("bad template syntax")),
    ):
        resp = await RenderTemplateIntent(hass).async_handle(
            _make_intent(hass, "RenderTemplate", {"template": "{{ bad"})
        )
    assert resp.response_type is intent.IntentResponseType.ERROR
    assert resp.error_code is intent.IntentResponseErrorCode.FAILED_TO_HANDLE
    speech = resp.speech["plain"]["speech"]
    assert "bad template syntax" in speech
    assert "explain this exact error" in speech.lower()

    # 8. GetExposedNotifyEntitiesIntent when no notify entities are exposed
    hass.states.async_all.return_value = []
    with patch(
        "homeassistant.components.homeassistant.exposed_entities.async_should_expose",
        return_value=False,
    ):
        resp = await GetExposedNotifyEntitiesIntent(hass).async_handle(
            _make_intent(hass, "GetExposedNotifyEntities", {})
        )
    speech = resp.speech["plain"]["speech"]
    assert "Do not guess unexposed notify.*" in speech
    assert "explain clearly to the user" in speech.lower()


@pytest.mark.asyncio
async def test_security_policy_block_includes_reason():
    """Test create_automation and create_script include the regex policy reason on block."""
    from custom_components.automation_script_manager import async_setup_entry
    from homeassistant.core import ServiceCall

    hass = MagicMock()
    hass.states.get.return_value = MagicMock()
    hass.services.async_services.return_value = {"homeassistant": {"restart": {}}}

    entry = MagicMock()
    entry.options = {
        "allow_regexes": ".*",
        "disallow_regexes": "homeassistant\\..*",
        "expose_llm_tools": False,
    }
    hass.config_entries.async_entries.return_value = [entry]

    registered_services = {}

    def mock_register(domain, service, func, schema=None, supports_response=None):
        if domain == "automation_script_manager":
            registered_services[service] = func

    hass.services.async_register = mock_register
    await async_setup_entry(hass, entry)

    ent_reg = MagicMock()
    ent_reg.async_get.return_value = MagicMock()

    with patch("homeassistant.helpers.entity_registry.async_get", return_value=ent_reg):
        auto_call = ServiceCall(
            hass,
            "automation_script_manager",
            "create_automation",
            {
                "id": "blocked_auto",
                "trigger": [{"platform": "time", "at": "10:00:00"}],
                "action": [{"action": "homeassistant.restart"}],
                "validate_only": True,
            },
        )
        auto_res = await registered_services["create_automation"](auto_call)
        assert auto_res["success"] is False
        assert "blocked by security policy" in auto_res["error"]
        assert "regex denylist" in auto_res["error"]

        script_call = ServiceCall(
            hass,
            "automation_script_manager",
            "create_script",
            {
                "id": "blocked_script",
                "sequence": [{"action": "homeassistant.restart"}],
                "validate_only": True,
            },
        )
        script_res = await registered_services["create_script"](script_call)
        assert script_res["success"] is False
        assert "blocked by security policy" in script_res["error"]
        assert "regex denylist" in script_res["error"]
