"""核电站监护制合规检测系统 CLI 启动入口.

分层架构:
  main.py        -> 极简 CLI 启动入口
  orchestrator/  -> 应用编排层（进程生命周期、GPU 分配、CLI 参数）
  interfaces/    -> 接口层（FastAPI HTTP / WebSocket / 视觉流转发）
  rules/         -> 合规规程领域层（五大规程状态机）
  evaluation/    -> 流程评估层（证据链抽取 + Qwen3-8B 合规评估）
  perception/    -> 多模态感知层（voice / tracker / gaze / identity / behavior）
  runtime/       -> 运行时中间件层（事件总线 / 流写入 / 对齐 / fMP4 编码）
  infra/         -> 基础设施层（配置 / 路径 / 场景 / Redis / 原子存储 / 日志 / 几何）
"""

import multiprocessing
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
os.chdir(BASE_DIR)

from orchestrator.cuda_env import setup_nvidia_ld_library_path

setup_nvidia_ld_library_path()


def main() -> None:
    """委托应用编排层启动系统服务."""
    from orchestrator.pipeline_manager import run_cli

    run_cli(base_dir=BASE_DIR)


if __name__ == "__main__":
    multiprocessing.set_start_method("spawn", force=True)
    main()
