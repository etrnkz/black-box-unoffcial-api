from typing import Any, Optional
from urllib.parse import quote

import httpx

from .models import (
    AgentConfig,
    AgentExecution,
    AgentInfo,
    AgentTaskConfig,
    MultiAgentTask,
)


def _safe_id(raw_id: str, label: str = "id") -> str:
    if not isinstance(raw_id, str):
        raise ValueError(f"{label} must be a string")
    cleaned = raw_id.strip()
    if not cleaned or cleaned in (".", ".."):
        raise ValueError(f"invalid {label}: {raw_id!r}")
    return quote(cleaned, safe="")


class Agents:
    BASE_URL = "https://enterprise.blackbox.ai/v1"
    CLOUD_URL = "https://cloud.blackbox.ai"

    def __init__(self, client: httpx.Client, api_key: Optional[str] = None):
        self._client = client
        self._api_key = api_key

    def _headers(self, json: bool = True) -> dict[str, str]:
        h: dict[str, str] = {}
        if json:
            h["content-type"] = "application/json"
        if self._api_key:
            h["authorization"] = f"Bearer {self._api_key}"
        return h

    def _parse_agent(self, data: Any) -> AgentInfo:
        d = data if isinstance(data, dict) else {}
        return AgentInfo(
            id=d.get("id", ""),
            name=d.get("name", ""),
            description=d.get("description"),
            model=d.get("model"),
            status=d.get("status"),
            raw=d,
        )

    def _parse_task(self, data: Any, default_prompt: str = "", repo_url: Optional[str] = None, selected_branch: Optional[str] = None) -> MultiAgentTask:
        d = data if isinstance(data, dict) else {}
        raw_task = d.get("task")
        task = raw_task if isinstance(raw_task, dict) else d
        prompt_val = default_prompt or (task.get("prompt", "") if isinstance(task.get("prompt"), str) else "")

        executions = None
        raw_execs = task.get("agentExecutions")
        if isinstance(raw_execs, list):
            executions = [
                AgentExecution(
                    id=e.get("executionId", ""),
                    agent_id=e.get("agent", ""),
                    status=e.get("status", "pending"),
                    input=prompt_val,
                    output=(
                        e.get("result", {}).get("summary")
                        if isinstance(e.get("result"), dict)
                        else None
                    ),
                    error=e.get("error"),
                    commits=e.get("commits"),
                    files_changed=e.get("filesChanged"),
                )
                for e in raw_execs
                if isinstance(e, dict)
            ]

        raw_sel = task.get("selectedAgents")
        selected = [
            AgentTaskConfig(agent=a.get("agent", ""), model=a.get("model", ""))
            for a in (raw_sel if isinstance(raw_sel, list) else [])
            if isinstance(a, dict)
        ]

        return MultiAgentTask(
            id=task.get("id", ""),
            prompt=prompt_val,
            repo_url=repo_url if repo_url is not None else task.get("repoUrl"),
            selected_branch=selected_branch if selected_branch is not None else task.get("selectedBranch"),
            status=task.get("status", "pending"),
            agent_executions=executions,
            selected_agents=selected,
            task_url=d.get("taskUrl"),
            raw=d,
        )

    # --- Single Agent API (enterprise.blackbox.ai/v1/agents/*) ---

    def create(self, config: AgentConfig) -> AgentInfo:
        body: dict[str, Any] = {"name": config.name}
        if config.description:
            body["description"] = config.description
        if config.model:
            body["model"] = config.model
        if config.system_prompt:
            body["system_prompt"] = config.system_prompt
        if config.tools:
            body["tools"] = config.tools

        resp = self._client.post(
            f"{self.BASE_URL}/agents",
            headers=self._headers(),
            json=body,
        )
        resp.raise_for_status()
        return self._parse_agent(resp.json())

    def list(self) -> list[AgentInfo]:
        resp = self._client.get(
            f"{self.BASE_URL}/agents",
            headers=self._headers(json=False) if self._api_key else {},
        )
        resp.raise_for_status()
        try:
            data = resp.json()
        except ValueError:
            return []
        if isinstance(data, list):
            agents = data
        elif isinstance(data, dict) and isinstance(data.get("data"), list):
            agents = data["data"]
        else:
            agents = []
        return [self._parse_agent(a) for a in agents if isinstance(a, dict)]

    def get(self, agent_id: str) -> AgentInfo:
        safe_id = _safe_id(agent_id, "agent_id")
        resp = self._client.get(
            f"{self.BASE_URL}/agents/{safe_id}",
            headers=self._headers(json=False) if self._api_key else {},
        )
        resp.raise_for_status()
        return self._parse_agent(resp.json())

    def delete(self, agent_id: str) -> dict[str, Any]:
        safe_id = _safe_id(agent_id, "agent_id")
        resp = self._client.delete(
            f"{self.BASE_URL}/agents/{safe_id}",
            headers=self._headers(json=False) if self._api_key else {},
        )
        resp.raise_for_status()
        if not resp.text:
            return {}
        try:
            raw = resp.json()
            return raw if isinstance(raw, dict) else {}
        except ValueError:
            return {}

    def execute(self, agent_id: str, prompt: str) -> AgentExecution:
        safe_id = _safe_id(agent_id, "agent_id")
        body = {"input": prompt}
        resp = self._client.post(
            f"{self.BASE_URL}/agents/{safe_id}/execute",
            headers=self._headers(),
            json=body,
        )
        resp.raise_for_status()
        raw = resp.json()
        data = raw if isinstance(raw, dict) else {}
        return AgentExecution(
            id=data.get("id", ""),
            agent_id=agent_id,
            status=data.get("status", "completed"),
            input=prompt,
            output=data.get("output"),
            error=data.get("error"),
        )

    def run(
        self,
        prompt: str,
        model: Optional[str] = None,
        system_prompt: Optional[str] = None,
    ) -> AgentExecution:
        body: dict[str, Any] = {"input": prompt}
        if model:
            body["model"] = model
        if system_prompt:
            body["system_prompt"] = system_prompt

        resp = self._client.post(
            f"{self.BASE_URL}/agents/run",
            headers=self._headers(),
            json=body,
        )
        resp.raise_for_status()
        raw = resp.json()
        data = raw if isinstance(raw, dict) else {}
        return AgentExecution(
            id=data.get("id", ""),
            agent_id=data.get("agent_id", ""),
            status=data.get("status", "completed"),
            input=prompt,
            output=data.get("output"),
            error=data.get("error"),
        )

    # --- Multi-Agent Task API (cloud.blackbox.ai/api/tasks) ---

    def create_task(
        self,
        prompt: str,
        agents: list[AgentTaskConfig],
        repo_url: Optional[str] = None,
        selected_branch: Optional[str] = None,
    ) -> MultiAgentTask:
        body: dict[str, Any] = {
            "prompt": prompt,
            "selectedAgents": [
                {"agent": a.agent, "model": a.model} for a in agents
            ],
        }
        if repo_url:
            body["repoUrl"] = repo_url
        if selected_branch:
            body["selectedBranch"] = selected_branch

        resp = self._client.post(
            f"{self.CLOUD_URL}/api/tasks",
            headers=self._headers(),
            json=body,
        )
        resp.raise_for_status()
        return self._parse_task(resp.json(), default_prompt=prompt, repo_url=repo_url, selected_branch=selected_branch)

    def get_task(self, task_id: str) -> MultiAgentTask:
        safe_id = _safe_id(task_id, "task_id")
        resp = self._client.get(
            f"{self.CLOUD_URL}/api/tasks/{safe_id}",
            headers=self._headers(json=False) if self._api_key else {},
        )
        resp.raise_for_status()
        return self._parse_task(resp.json())
