"""应用编排层（orchestrator）.

负责 CUDA 库路径引导、多模态感知子进程生命周期管理、
Redis 状态复位与 FastAPI Web 服务的运行期装配。
"""

from orchestrator.cuda_env import clear_ld_library_path, setup_nvidia_ld_library_path
from orchestrator.pipeline_manager import (
    PipelineOrchestrator,
    build_arg_parser,
    expected_sources,
    run_cli,
    run_web_process,
)

__all__ = [
    "PipelineOrchestrator",
    "build_arg_parser",
    "clear_ld_library_path",
    "expected_sources",
    "run_cli",
    "run_web_process",
    "setup_nvidia_ld_library_path",
]
