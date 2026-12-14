"""视觉流编码中间件: 把带标注的帧实时编码为 fragmented MP4 并推送到 Redis Stream.

每个视角(tracker=front / behavior=pop)持有一个持续 ffmpeg 子进程:
  - 视频轨:rawvideo 帧(BGR)经 stdin 喂入,PTS = 帧序号/fps,按推理节奏产出
  - 音频轨:front 从原视频文件复用(-i video_path -map 1:a);pop 无音频(-an)

输出 fMP4 字节流,按 MP4 box 边界切分为 init 段(ftyp+moov)与 media 段(moof+mdat),
xadd 到 inference:vis_stream:{view},供 VisStreamForwarder 消费.

注:标注已由各模块 draw_* 画进帧,本编码器只负责"帧→fMP4→Redis Stream",
不做任何可视化样式,不依赖 InferenceSyncMiddleware/global_sec 对齐(标注与帧物理一体).
"""

import logging
import struct
import subprocess
import threading

import numpy as np

logger = logging.getLogger("runtime.vis_encoder")

KEY_PREFIX = "inference:vis_stream:"

_MOOF = b"moof"
_MDAT = b"mdat"


def _read_box(stream) -> tuple | None:
    """从二进制流中读取一个完整 MP4 box.

    支持 64 位扩展 size 与 box 延伸到 EOF(size=0)两种特殊编码.

    Args:
        stream: 二进制流(如 subprocess stdout).

    Returns:
        (完整 box 字节, box 类型) 或 None(EOF / 截断).
    """
    header = stream.read(8)
    if len(header) < 8:
        return None
    size = struct.unpack(">I", header[:4])[0]
    box_type = header[4:8]
    if size == 1:
        ext = stream.read(8)
        if len(ext) < 8:
            return None
        size = struct.unpack(">Q", ext)[0]
        body_size = size - 16
        body = stream.read(body_size) if body_size > 0 else b""
        if body_size > 0 and len(body) < body_size:
            return None
        return header + ext + body, box_type
    if size == 0:
        body = stream.read()
        return header + body, box_type
    body_size = size - 8
    body = stream.read(body_size) if body_size > 0 else b""
    if body_size > 0 and len(body) < body_size:
        return None
    return header + body, box_type


class VisEncoderMiddleware:
    """单视角的 fMP4 编码推流中间件(持续 ffmpeg 进程 + box 切分)."""

    def __init__(
        self,
        view: str,
        video_path: str | None,
        fps: float,
        width: int = 0,
        height: int = 0,
        redis_host: str = "localhost",
        redis_port: int = 6379,
        redis_db: int = 0,
        with_audio: bool = True,
    ) -> None:
        """初始化编码器中间件.

        Args:
            view: 视角名, 用于拼接 Redis Stream key.
            video_path: 原视频路径; 非 None 且 with_audio 为真时复用其音频轨.
            fps: 输出帧率.
            width: 帧宽; 0 表示首帧时按实际 shape 确定.
            height: 帧高; 0 表示首帧时按实际 shape 确定.
            redis_host: Redis 主机地址.
            redis_port: Redis 端口.
            redis_db: 数据库编号.
            with_audio: 是否携带音频轨.
        """
        self.view = view
        self.video_path = video_path
        self.fps = fps
        self.width = int(width)
        self.height = int(height)
        self.with_audio = bool(with_audio and video_path)
        self._stream_key = KEY_PREFIX + view

        import redis

        self._redis = redis.Redis(
            host=redis_host,
            port=redis_port,
            db=redis_db,
            decode_responses=False,
        )
        self._proc: subprocess.Popen | None = None
        self._reader: threading.Thread | None = None
        self._stderr_drain: threading.Thread | None = None
        self._stopped = False
        self._init_sent = False
        self._frame_count = 0

    def _build_cmd(self) -> list:
        """拼装 ffmpeg 命令行.

        Returns:
            ffmpeg 命令行参数列表, stdin 为 rawvideo 输入, stdout 为 fMP4 输出.
        """
        cmd = [
            "ffmpeg",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-s",
            f"{self.width}x{self.height}",
            "-r",
            str(self.fps),
            "-i",
            "pipe:0",
        ]
        if self.with_audio and self.video_path is not None:
            cmd += ["-i", self.video_path, "-map", "0:v", "-map", "1:a"]
        else:
            cmd += ["-map", "0:v", "-an"]
        cmd += [
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-profile:v",
            "baseline",
            "-level",
            "3.1",
            "-pix_fmt",
            "yuv420p",
            "-g",
            str(max(1, int(self.fps))),
            "-f",
            "mp4",
            "-movflags",
            "+frag_keyframe+empty_moov+default_base_moof",
            "pipe:1",
        ]
        return cmd

    @staticmethod
    def _probe_has_audio(video_path: str | None) -> bool:
        """用 ffprobe 探测原视频是否带音频轨.

        Args:
            video_path: 原视频路径, 可为 None.

        Returns:
            存在音频流返回 True; 路径为空/探测失败返回 False.
        """
        if not video_path:
            return False
        try:
            proc_output = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "a",
                    "-show_entries",
                    "stream=codec_name",
                    "-of",
                    "csv=p=0",
                    str(video_path),
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )
            return bool(proc_output.stdout.strip())
        except Exception as error:
            logger.warning(f"ffprobe 探测音轨失败: {video_path}, {error}")
            return False

    def start(self) -> None:
        """启动 ffmpeg 子进程与读取/排空线程."""
        if not self.width or not self.height:
            raise RuntimeError("VisEncoderMiddleware 启动前需设置 width/height")
        if self.with_audio and not self._probe_has_audio(self.video_path):
            logger.warning(f"VisEncoderMiddleware[{self.view}] 原视频无音频轨, 改为无音频编码: {self.video_path}")
            self.with_audio = False
        cmd = self._build_cmd()
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()
        self._stderr_drain = threading.Thread(target=self._drain_stderr, daemon=True)
        self._stderr_drain.start()
        logger.info(
            f"VisEncoderMiddleware[{self.view}] 启动 ffmpeg: "
            f"{self.width}x{self.height}@{self.fps}fps audio={self.with_audio}"
        )

    def feed_frame(self, frame: np.ndarray) -> None:
        """喂入一帧(已带标注),惰性启动编码器(首帧时据 shape 确定分辨率).

        编码失败不应拖垮推理:写失败时置 _stopped,推理继续但该视角无流.

        Args:
            frame: BGR 帧, 形状 (H, W, 3).
        """
        if self._stopped:
            return
        if self._proc is None:
            frame_height, frame_width = frame.shape[:2]
            self.height, self.width = int(frame_height), int(frame_width)
            self.start()
        if self._proc is None or self._proc.stdin is None:
            return
        try:
            self._proc.stdin.write(np.ascontiguousarray(frame).tobytes())
            self._frame_count += 1
        except (BrokenPipeError, OSError) as err:
            logger.error(f"VisEncoderMiddleware[{self.view}] 写帧失败: {err}")
            self._stopped = True

    def _read_loop(self) -> None:
        """从 ffmpeg stdout 解析 MP4 box,切分 init/media 段写 Redis Stream."""
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        stream = proc.stdout
        init_buf = []
        pending_moof = None
        try:
            while not self._stopped:
                box = _read_box(stream)
                if box is None:
                    break
                box_bytes, box_type = box
                if box_type == _MOOF:
                    if init_buf and not self._init_sent:
                        self._xadd("init", b"".join(init_buf))
                        self._init_sent = True
                        init_buf = []
                    pending_moof = box_bytes
                elif box_type == _MDAT:
                    if pending_moof is not None:
                        self._xadd("media", pending_moof + box_bytes)
                        pending_moof = None
                else:
                    if not self._init_sent:
                        init_buf.append(box_bytes)
            if init_buf and not self._init_sent:
                self._xadd("init", b"".join(init_buf))
                self._init_sent = True
        except Exception as err:
            logger.error(f"VisEncoderMiddleware[{self.view}] 读取循环异常: {err}")
        finally:
            return_code = None
            for _ in range(15):
                try:
                    return_code = proc.wait(timeout=1)
                    break
                except Exception:
                    continue
            if return_code is not None:
                logger.info(
                    f"VisEncoderMiddleware[{self.view}] ffmpeg 退出 rc={return_code}, 共喂 {self._frame_count} 帧"
                )
            else:
                logger.warning(f"VisEncoderMiddleware[{self.view}] ffmpeg 15s 未退出, 强制收尾写 end")
            self._xadd("end", b"")

    def _xadd(self, segment_type: str, segment_bytes: bytes) -> None:
        """向视觉流 Redis Stream 写入一个段.

        Args:
            segment_type: 段类型, 取值 "init" / "media" / "end".
            segment_bytes: 段字节内容; "end" 段为空字节.
        """
        try:
            self._redis.xadd(
                self._stream_key,
                {"type": segment_type.encode(), "data": segment_bytes},
                maxlen=200000,
                approximate=True,
            )
        except Exception as err:
            logger.error(f"VisEncoderMiddleware[{self.view}] xadd {segment_type} 失败: {err}")

    def _drain_stderr(self) -> None:
        """排空 ffmpeg stderr(防管道满阻塞),记录非进度行用于诊断."""
        proc = self._proc
        if proc is None or proc.stderr is None:
            return
        try:
            for raw in iter(proc.stderr.readline, b""):
                if self._stopped:
                    break
                line = raw.decode("utf-8", "ignore").strip()
                if line and not any(
                    k in line
                    for k in (
                        "frame=",
                        "fps=",
                        "size=",
                        "bitrate=",
                        "speed=",
                        "cpb:",
                        "Side data",
                    )
                ):
                    logger.warning(f"ffmpeg[{self.view}]: {line}")
        except Exception:
            pass

    def finalize(self) -> None:
        """收尾: 先关 stdin 让 ffmpeg flush 剩余段, 由读取线程读到 EOF 自然收尾后再终止.

        严禁在关闭 stdin 前置 _stopped: reader 线程的 while 条件会立即退出,
        ffmpeg 尚未 flush 的最后几段 media 永远留在管道里无人转发(前端尾部断档).
        """
        try:
            if self._proc and self._proc.stdin:
                self._proc.stdin.close()
        except Exception:
            pass
        if self._reader:
            self._reader.join(timeout=15)
        if self._reader and self._reader.is_alive():
            logger.warning(f"VisEncoderMiddleware[{self.view}] 读取线程 15s 未结束, 强制终止 ffmpeg")
            if self._proc is not None:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._reader.join(timeout=5)
        self._stopped = True
        if self._proc:
            try:
                self._proc.wait(timeout=15)
            except Exception:
                pass
        logger.info(f"VisEncoderMiddleware[{self.view}] 结束,共喂 {self._frame_count} 帧")
