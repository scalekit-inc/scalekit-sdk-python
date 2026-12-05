"""Response model of ``client.actions.mcp.get_config``."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from scalekit.actions.models.mcp_config import McpConfig
from scalekit.v1.mcp.mcp_pb2 import GetMcpConfigResponse as ProtoGetMcpConfigResponse


class GetMcpConfigResponse(BaseModel):
    """An MCP configuration fetched by ID."""

    model_config = ConfigDict(extra="allow", validate_assignment=True)

    config: McpConfig | None = Field(
        None,
        description="The MCP configuration",
    )

    @classmethod
    def from_proto(
        cls, proto_response: ProtoGetMcpConfigResponse
    ) -> GetMcpConfigResponse:
        """Create the model from the protobuf ``GetMcpConfigResponse``.

        Args:
            proto_response: The protobuf message returned by the API.

        Returns:
            The SDK model; ``config`` is ``None`` only when the message has none.
        """
        config = None
        if proto_response.HasField("config"):
            config = McpConfig.from_proto(proto_response.config)
        return cls(config=config)

    def to_dict(self) -> dict[str, Any]:
        """Serialise the response to a dictionary."""
        return {
            "config": self.config.model_dump() if self.config else None,
        }
