import subprocess
from pathlib import Path
from uuid import uuid4

import pytest
from mistralai.vibe.harness.runtime.sandbox.drivers import (
    LocalDockerCreateRequest,
    LocalDockerDeleteRequest,
    LocalDockerExecuteRequest,
    create_local_docker,
    delete_local_docker,
    run_local_docker_command,
)

from senior_coder_agent.agent import create_local_sandbox


def docker_error() -> str | None:
    result = subprocess.run(
        ["docker", "info"],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    if result.returncode == 0:
        return None
    return result.stderr.strip() or result.stdout.strip()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_production_image_runs_coding_tools(tmp_path: Path) -> None:
    error = docker_error()
    if error is not None:
        pytest.skip(f"Docker daemon unavailable: {error}")

    sandbox = create_local_sandbox()
    image = sandbox.image or "python:3.12-bookworm"
    container_name = f"senior-coder-agent-test-{uuid4().hex[:12]}"
    await create_local_docker(
        LocalDockerCreateRequest(
            sandbox_id=container_name,
            host_workspace=str(tmp_path),
            container_name=container_name,
            image=image,
            workspace="/workspace",
            shell="bash",
            network="none",
        )
    )
    try:
        for command in ("python --version", "git --version", "gh --version"):
            result = await run_local_docker_command(
                LocalDockerExecuteRequest(
                    container_name=container_name,
                    command=command,
                    cwd="/workspace",
                    shell="bash",
                    timeout_seconds=60,
                )
            )
            assert result.exit_code == 0, result.stderr
    finally:
        await delete_local_docker(
            LocalDockerDeleteRequest(
                container_name=container_name,
                host_workspace=str(tmp_path),
            )
        )
