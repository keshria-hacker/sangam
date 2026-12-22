"""backend/agent_access.py — light custom-agent ownership helper.

Q3-PERF: ``_get_owned`` lived in ``api_routes/agents_routes.py``,
which the eager agent-MCP routes imported at startup — pinning the
whole agents route module into cold start. The helper only needs
the CustomAgent model, so it lives here; ``agents_routes``
re-exports it and registers lazily.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .models import CustomAgent


async def _get_owned(agent_id: str, user_id: str,
                     db: AsyncSession) -> CustomAgent:
    agent = await db.get(CustomAgent, agent_id)
    if not agent or agent.user_id != user_id:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent
