# MCP host message simulation contract

`message_host` takes two required strings, `host_id` and `message`. The ID must exactly match a nonblank `host_id` in either loaded export. Custom exports without that column still work with the existing tools and contribute no host IDs. The message must contain at least one non-whitespace character.

A successful call logs the host ID and supplied message at INFO level and returns `{"host_id": "<source host ID>", "status": "logged"}`. The confirmation omits the body. The stdio launcher configures logging to stderr so logs stay separate from MCP traffic. Newlines in messages are escaped in the log entry.

Blank, missing, wrong-type, or unknown inputs produce an MCP error and no host-message entry. The simulator does not contact the host, connect to a messaging service, or maintain a message history. Log retention depends on the environment that captures stderr. Message bodies appear in local logs, so use fictional or non-sensitive text.
