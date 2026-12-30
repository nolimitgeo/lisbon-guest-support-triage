"""Minimal tool-calling chat model for OpenRouter simulations."""

import asyncio
from collections import deque
from dataclasses import dataclass, field
from decimal import Decimal
import json
import re
from time import monotonic

import httpx
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import Field

BASE_URL = "https://openrouter.ai/api/v1"
BYOK_MODEL = "openai/gpt-6-luna"
BYOK_PILOT_LIMIT = 20


class ProviderBlocked(RuntimeError):
    """The run cannot progress within the permitted provider constraints."""


class TicketBudgetExceeded(RuntimeError):
    """An individual ticket used its allowed model requests."""


class ToolCallRejected(TicketBudgetExceeded):
    def __init__(self, reason, message, category="tool_call"):
        super().__init__(message)
        self.reason = reason
        self.category = category


def parse_call(raw, allowed, attempted):
    """Record only approved tool names and non-personal, inventory-shaped arguments."""
    invalid = "The model returned an invalid tool call"
    if not isinstance(raw, dict) or not isinstance(function := raw.get("function"), dict):
        raise ToolCallRejected("invalid_call_shape", invalid)
    name = function.get("name")
    if not isinstance(name, str) or name not in allowed:
        attempted["tool"] = "[redacted]"
        raise ToolCallRejected("unavailable_tool", "The model requested a tool unavailable to this agent")
    attempted["tool"] = name
    try:
        args = json.loads(function.get("arguments"))
    except (TypeError, ValueError):
        raise ToolCallRejected("invalid_arguments_json", invalid) from None
    if not isinstance(args, dict):
        raise ToolCallRejected("arguments_not_object", invalid)
    safe_args = {}
    if name == "hold_booking" and "listing_id" in args:
        listing_id = args["listing_id"]
        safe_args["listing_id"] = (
            listing_id if isinstance(listing_id, str) and re.fullmatch(r"LST-100[0-9]{3}", listing_id)
            else "[blank]" if isinstance(listing_id, str) and not listing_id.strip()
            else "[redacted]"
        )
    attempted["arguments"] = safe_args
    attempted["redacted_argument_count"] = len(args) - len(safe_args)
    if not isinstance(call_id := raw.get("id"), str) or not call_id.strip():
        raise ToolCallRejected("invalid_call_id", invalid)
    return {"id": call_id, "name": name, "args": args}


def select_call(message, allowed, required, validate_call, event):
    if not isinstance(message, dict):
        raise ToolCallRejected("invalid_message_shape", "The model returned an invalid tool call")
    raw_calls = message.get("tool_calls")
    if raw_calls is not None and not isinstance(raw_calls, list):
        raise ToolCallRejected("invalid_calls_shape", "The model returned an invalid tool call")
    calls = []
    errors = []
    for raw in raw_calls or []:
        attempted = {}
        event["calls"].append(attempted)
        try:
            calls.append((parse_call(raw, allowed, attempted), attempted))
        except ToolCallRejected as error:
            attempted.update(status="rejected", reason=error.reason)
            errors.append(error)
    safety = next((item for item in calls if item[0]["name"] == "flag_safety"), None)
    if not safety and errors:
        # A valid case-scoped read can still run when its only siblings are
        # malformed copies of that same argument-free read.
        read_tool = calls[0][0]["name"] if calls else None
        duplicate_read = read_tool in {"lookup_reservation", "search_open_listings"} and all(
            attempt.get("tool") == read_tool and not attempt.get("arguments")
            and not attempt.get("redacted_argument_count")
            for attempt in event["calls"]
        )
        if not duplicate_read:
            raise errors[0]
    if not calls:
        if required:
            raise ToolCallRejected("missing_required_call", "Specialist returned text instead of a required tool call")
        return []
    selected, attempted = safety or calls[0]
    if selected["name"] == "flag_safety":
        # Preserve the safety signal even when the proposed rationale fields
        # have the wrong types. The specialist tool records missing evidence.
        selected["args"] = {
            key: value for key, value in selected["args"].items()
            if key in {"category", "evidence", "question"} and isinstance(value, str)
        }
    for _, other in calls:
        if other is not attempted:
            other.update(status="discarded", reason="single_call_per_turn")
    if validate_call:
        try:
            validate_call(selected["name"], selected["args"])
        except ToolCallRejected as error:
            attempted.update(status="rejected", reason=error.reason)
            raise
    attempted["status"] = "accepted"
    return [selected]


@dataclass
class FreeRequests:
    client: httpx.AsyncClient
    remaining: int = 0
    attempts: deque = field(default_factory=deque)
    total: int = 0
    completion_metadata: dict = field(default_factory=dict)
    byok: bool = False
    verified_calls: int = 0

    async def refresh(self):
        response = await self.client.get("key")
        if response.status_code != 200:
            raise ProviderBlocked(f"OpenRouter key preflight returned HTTP {response.status_code}")
        available = response.json().get("data", {}).get("free_model_daily_requests", {})
        remaining = available.get("remaining")
        if not isinstance(remaining, int):
            raise ProviderBlocked("OpenRouter daily free allowance could not be verified")
        self.remaining = remaining

    async def complete(self, payload, *, attempt_budget):
        self.completion_metadata = {}
        for retry in range(2):
            if self.remaining <= 0:
                if self.byok:
                    raise ProviderBlocked("OpenAI BYOK run request budget exhausted")
                raise ProviderBlocked("OpenRouter daily free request allowance exhausted")
            if attempt_budget[0] <= 0:
                raise TicketBudgetExceeded("Ticket model request budget exhausted")
            while self.attempts and monotonic() - self.attempts[0] >= 60:
                self.attempts.popleft()
            if len(self.attempts) >= 19:
                await asyncio.sleep(max(0, 60.1 - (monotonic() - self.attempts[0])))
                self.attempts.popleft()
            self.attempts.append(monotonic())
            self.total += 1
            self.remaining -= 1
            attempt_budget[0] -= 1
            response = await self.client.post("chat/completions", json=payload)
            if response.status_code == 429:
                if not self.byok:
                    await self.refresh()
                if self.remaining <= 0:
                    raise ProviderBlocked("OpenAI BYOK run request budget exhausted" if self.byok
                                          else "OpenRouter daily free request allowance exhausted")
                retry_after = response.headers.get("Retry-After", "")
                if retry == 0:
                    try:
                        delay = float(retry_after)
                    except ValueError:
                        if retry_after:
                            raise ProviderBlocked("OpenRouter requested a later retry") from None
                        delay = 2 ** retry
                    if not 0 <= delay <= 30:
                        raise ProviderBlocked("OpenRouter requested a later retry")
                    await asyncio.sleep(delay + 0.2)
                    continue
            if response.status_code != 200:
                raise ProviderBlocked(f"OpenRouter inference returned HTTP {response.status_code}")
            data = response.json()
            if data.get("error") or not data.get("choices"):
                raise ProviderBlocked("OpenRouter returned no usable completion")
            usage = data.get("usage") or {}
            if self.byok:
                if usage.get("is_byok") is not True:
                    raise ProviderBlocked("OpenRouter did not verify BYOK; response was not used")
                self.verified_calls += 1
                self.completion_metadata["is_byok"] = True
                for key in ("prompt_tokens", "completion_tokens"):
                    value = usage.get(key)
                    if type(value) is int and value >= 0:
                        self.completion_metadata[key] = value
                cost = (usage.get("cost_details") or {}).get("upstream_inference_cost")
                if type(cost) in (int, float) and 0 <= cost < float("inf"):
                    self.completion_metadata["upstream_inference_cost"] = cost
                fee = usage.get("cost")
                if type(fee) in (int, float) and 0 <= fee < float("inf"):
                    self.completion_metadata["openrouter_fee"] = fee
            choice = data["choices"][0]
            finish = choice.get("finish_reason")
            if finish in ("stop", "length", "tool_calls", "content_filter", "error"):
                self.completion_metadata["finish_reason"] = finish
            details = usage.get("completion_tokens_details") or {}
            reasoning_tokens = details.get("reasoning_tokens")
            if type(reasoning_tokens) is int and reasoning_tokens >= 0:
                self.completion_metadata["reasoning_tokens"] = reasoning_tokens
            return choice["message"]
        raise ProviderBlocked("OpenRouter retry limit reached")


async def select_model(client, requested=None):
    response = await client.get("models")
    if response.status_code != 200:
        raise ProviderBlocked(f"OpenRouter catalog returned HTTP {response.status_code}")
    candidates = []
    for item in response.json().get("data", []):
        model_id = item["id"]
        pricing = item.get("pricing", {})
        if (
            model_id.endswith(":free")
            and "tools" in (item.get("supported_parameters") or [])
            and all(Decimal(pricing.get(key, "-1")) == 0 for key in ("prompt", "completion"))
            and (requested is None or model_id == requested)
        ):
            candidates.append(model_id)
    if not candidates:
        raise ProviderBlocked("No matching zero-cost tool-capable model in the OpenRouter catalog")
    return min(candidates, key=lambda name: ("qwen" not in name, name))


def wire_message(message):
    if isinstance(message, ToolMessage):
        return {"role": "tool", "tool_call_id": message.tool_call_id, "content": message.content}
    if isinstance(message, AIMessage):
        result = {"role": "assistant", "content": message.content or None}
        if message.tool_calls:
            result["tool_calls"] = [
                {"id": call["id"], "type": "function", "function": {
                    "name": call["name"], "arguments": json.dumps(call["args"]),
                }}
                for call in message.tool_calls
            ]
        # Some reasoning models require the signed reasoning blocks on subsequent turns.
        if reasoning := message.additional_kwargs.get("reasoning_details"):
            result["reasoning_details"] = reasoning
        return result
    return {"role": "system" if message.type == "system" else "user", "content": message.content}


class FreeChatModel(BaseChatModel):
    model_id: str
    requests: FreeRequests = Field(exclude=True, repr=False)
    attempt_budget: list[int] = Field(default_factory=lambda: [10], exclude=True)

    @property
    def _llm_type(self):
        return "openrouter-byok" if self.requests.byok else "openrouter-free"

    def bind_tools(self, tools, **kwargs):
        return self.bind(tools=[convert_to_openai_tool(tool) for tool in tools], **kwargs)

    def request_payload(self, messages):
        payload = {
            "model": self.model_id,
            "messages": [wire_message(message) for message in messages],
            "provider": {
                "allow_fallbacks": False,
                "require_parameters": True,
                "max_price": {"prompt": 0, "completion": 0, "request": 0},
            },
            "plugins": [],
            "max_tokens": 1024,
        }
        if self.requests.byok:
            payload["provider"] = {"only": ["openai"], "allow_fallbacks": False, "require_parameters": True}
            payload["reasoning"] = {"effort": "none"}
            payload["usage"] = {"include": True}
        return payload

    async def choose_route(self, messages, *, choices, phase, diagnostic):
        payload = self.request_payload(messages)
        payload["max_tokens"] = 2048
        if self.requests.byok:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "route_decision",
                    "strict": True,
                    "schema": {
                        "type": "object", "additionalProperties": False, "required": ["decision"],
                        "properties": {"decision": {"type": "string", "enum": list(choices)}},
                    },
                },
            }
            payload["messages"][0]["content"] += (
                "\nPut the selected word in the decision field of the required JSON object."
            )
        for attempt in (1, 2):
            message = await self.requests.complete(payload, attempt_budget=self.attempt_budget)
            content = message.get("content") if isinstance(message, dict) else None
            has_calls = isinstance(message, dict) and (
                message.get("tool_calls") not in (None, []) or message.get("function_call") is not None
            )
            refusal = isinstance(message, dict) and bool(message.get("refusal"))
            event = {
                "phase": phase, "attempt": attempt, "tool_required": False, "text_present": bool(content),
                "calls": [], "unexpected_tool_calls": has_calls, "refusal_present": refusal,
            }
            event.update(self.requests.completion_metadata)
            try:
                if not isinstance(message, dict) or has_calls or refusal or (
                    content is not None and not isinstance(content, str)
                ):
                    raise ToolCallRejected("invalid_route_response", "Expected one plain-text routing decision", "routing")
                if event.get("finish_reason") in {"length", "content_filter", "error"}:
                    raise ToolCallRejected("incomplete_route_decision", "Routing response did not finish normally", "routing")
                decision = (content or "").strip()
                if not decision:
                    raise ToolCallRejected("missing_route_decision", "Routing decision was empty", "routing")
                if self.requests.byok:
                    try:
                        fields = json.loads(decision, object_pairs_hook=list)
                    except ValueError:
                        fields = None
                    if not isinstance(fields, list) or len(fields) != 1 or not (
                        isinstance(fields[0], tuple) and fields[0][0] == "decision"
                    ):
                        raise ToolCallRejected("invalid_route_response", "Expected one structured routing decision", "routing")
                    decision = fields[0][1]
                if decision not in choices:
                    raise ToolCallRejected("invalid_route_decision", "Routing decision did not match an allowed value", "routing")
                event.update(status="accepted", decision=decision)
                return decision
            except ToolCallRejected as error:
                event.update(status="rejected", reason=error.reason)
                truncated = event.get("finish_reason") == "length"
                retryable = error.reason == "missing_route_decision" or (
                    truncated and error.reason == "incomplete_route_decision"
                )
                if (not retryable or attempt == 2
                        or self.attempt_budget[0] <= 0 or self.requests.remaining <= 0):
                    raise
                if truncated:
                    payload["max_tokens"] = 4096
                correction = "Return the required JSON object." if self.requests.byok else "Reply with exactly one allowed word."
                payload["messages"][0]["content"] += f"\nThe response was incomplete. {correction}"
            finally:
                diagnostic(event)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        raise NotImplementedError("Use the asynchronous batch runner")

    async def _agenerate(
        self, messages, stop=None, run_manager=None, *, tools=None, tool_choice=None,
        validate_call=None, diagnostic=None, **kwargs,
    ):
        payload = self.request_payload(messages)
        if tools:
            payload["tools"] = tools
            if tool_choice is not None:
                payload["tool_choice"] = tool_choice
        allowed = {tool["function"]["name"] for tool in tools or []}
        for attempt in range(2):
            message = await self.requests.complete(payload, attempt_budget=self.attempt_budget)
            event = {
                "phase": "specialist",
                "attempt": attempt + 1,
                "tool_required": tool_choice == "required",
                "text_present": isinstance(message, dict) and bool(message.get("content")),
                "calls": [],
            }
            if self.requests.byok:
                event.update(self.requests.completion_metadata)
            try:
                calls = select_call(message, allowed, event["tool_required"], validate_call, event)
            except ToolCallRejected as error:
                event.update(status="rejected", reason=error.reason)
                for call in event["calls"]:
                    if "status" not in call:
                        call.update(status="rejected", reason=error.reason)
                if attempt or self.attempt_budget[0] <= 0 or self.requests.remaining <= 0:
                    raise
                correction = f"{error}. Submit exactly one valid tool call using the available tools."
                wire_messages = payload["messages"]
                if wire_messages and wire_messages[0]["role"] == "system":
                    wire_messages[0]["content"] += f"\n{correction}"
                else:
                    wire_messages.insert(0, {"role": "system", "content": correction})
            else:
                event["status"] = "accepted" if calls else "no_call"
                break
            finally:
                if diagnostic is not None:
                    diagnostic(event)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(
            content=message.get("content") or "", tool_calls=calls,
            additional_kwargs={
                "reasoning_details": message.get("reasoning_details"),
            },
        ))])
