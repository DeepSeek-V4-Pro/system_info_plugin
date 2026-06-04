"""运行信息查询插件

通过 /sys 指令查询系统运行信息（操作系统、Python、CPU、内存、磁盘、进程）
和平台配置，返回转发消息格式。支持白名单控制。
"""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import sys
import time
from typing import Any, Optional

from maibot_sdk import Command, Field, MaiBotPlugin, PluginConfigBase

try:
    import psutil

    _HAS_PSUTIL = True
except ImportError:
    psutil = None  # type: ignore[assignment]
    _HAS_PSUTIL = False


def _format_bytes(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    for unit in ("KB", "MB", "GB", "TB"):
        size_bytes /= 1024.0
        if size_bytes < 1024.0:
            return f"{size_bytes:.1f} {unit}"
    return f"{size_bytes:.1f} PB"


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_uint32),
        ("dwMemoryLoad", ctypes.c_uint32),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _get_windows_memory() -> Optional[tuple[int, int, int]]:
    try:
        kernel32 = ctypes.windll.kernel32
        mem = _MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if not kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            return None
        total = int(mem.ullTotalPhys)
        avail = int(mem.ullAvailPhys)
        used = total - avail
        return total, used, avail
    except Exception:
        return None


def _get_linux_memory() -> Optional[tuple[int, int, int]]:
    try:
        with open("/proc/meminfo", "r") as f:
            lines = f.read()
    except Exception:
        return None
    info: dict[str, int] = {}
    for line in lines.splitlines():
        parts = line.split(":")
        if len(parts) >= 2:
            key = parts[0].strip()
            val = parts[1].strip().split()[0]
            try:
                info[key] = int(val) * 1024
            except (ValueError, IndexError):
                continue
    total = info.get("MemTotal", 0)
    avail = info.get("MemAvailable", 0) or info.get("MemFree", 0)
    if total <= 0:
        return None
    used = total - avail
    return total, used, avail


def _get_memory_info() -> Optional[tuple[int, int, int]]:
    if _HAS_PSUTIL:
        mem = psutil.virtual_memory()
        return mem.total, mem.used, mem.available

    system = platform.system()
    if system == "Windows":
        return _get_windows_memory()
    if system == "Linux":
        return _get_linux_memory()
    return None


def _format_uptime(seconds: float) -> str:
    days = int(seconds // 86400)
    hours = int((seconds % 86400) // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    parts = []
    if days:
        parts.append(f"{days}天")
    if hours:
        parts.append(f"{hours}小时")
    if minutes:
        parts.append(f"{minutes}分")
    if secs or not parts:
        parts.append(f"{secs}秒")
    return "".join(parts)


class PluginSectionConfig(PluginConfigBase):
    __ui_label__ = "插件"
    __ui_icon__ = "package"
    __ui_order__ = 0

    enabled: bool = Field(default=False, description="是否启用插件")
    config_version: str = Field(default="1.0.0", description="配置版本")


class WhitelistConfig(PluginConfigBase):
    __ui_label__ = "白名单"
    __ui_icon__ = "users"
    __ui_order__ = 1

    enabled: bool = Field(default=False, description="启用白名单（仅白名单用户可使用指令，其他用户无视）")
    allowed_user: str = Field(
        default="",
        description="允许使用插件的用户 ID。留空且 enabled=true 则拒绝所有用户",
    )


class SystemInfoPluginConfig(PluginConfigBase):
    plugin: PluginSectionConfig = Field(default_factory=PluginSectionConfig)
    whitelist: WhitelistConfig = Field(default_factory=WhitelistConfig)


class SystemInfoPlugin(MaiBotPlugin):
    config_model = SystemInfoPluginConfig

    async def on_load(self) -> None:
        self._start_time = time.time()

    async def on_unload(self) -> None:
        pass

    async def on_config_update(self, scope: str, config_data: dict[str, object], version: str) -> None:
        del scope, config_data, version

    def _check_whitelist(self, kwargs: dict[str, Any]) -> Optional[tuple[bool, str, bool]]:
        wl = self.config.whitelist
        if not wl.enabled:
            return None

        user_id = (
            str(kwargs.get("sender_id") or kwargs.get("user_id") or "")
        ).strip()

        allowed_user = wl.allowed_user.strip()

        if allowed_user and user_id and user_id == allowed_user:
            return None

        return False, "", False

    # ── /sys 命令 ──────────────────────────────────────────────

    @Command("sys_info", description="查询系统运行信息", pattern=r"^/sys$")
    async def handle_sys(self, stream_id: str = "", **kwargs):
        if denied := self._check_whitelist(kwargs):
            return denied

        lines: list[str] = []

        # 操作系统
        os_lines = [
            f"系统: {platform.system()} {platform.release()}",
            f"版本: {platform.version()}",
            f"架构: {platform.machine()}",
            f"主机名: {platform.node()}",
        ]
        if platform.system() == "Windows":
            try:
                import subprocess
                result = subprocess.run(
                    ["cmd", "/c", "ver"], capture_output=True, text=True, timeout=5
                )
                if result.stdout.strip():
                    os_lines.append(f"详细: {result.stdout.strip()}")
            except Exception:
                pass
        lines.append("===== 操作系统 =====")
        lines.extend(os_lines)
        lines.append("")

        # Python
        lines.append("===== Python =====")
        lines.append(f"版本: {sys.version.split()[0]}")
        lines.append(f"实现: {platform.python_implementation()}")
        lines.append("")

        # CPU
        cpu_count = os.cpu_count()
        cpu_lines = [f"逻辑核心: {cpu_count}" if cpu_count else "逻辑核心: 未知"]
        if _HAS_PSUTIL:
            try:
                cpu_lines.append(f"物理核心: {psutil.cpu_count(logical=False)}")
                cpu_percent = psutil.cpu_percent(interval=0.5)
                cpu_lines.append(f"当前使用率: {cpu_percent}%")
            except Exception:
                pass
        cpu_lines.append(f"处理器: {platform.processor() or '未知'}")
        lines.append("===== CPU =====")
        lines.extend(cpu_lines)
        lines.append("")

        # 内存
        mem_info = _get_memory_info()
        if mem_info:
            total, used, avail = mem_info
            lines.append("===== 内存 =====")
            lines.append(f"总内存: {_format_bytes(total)}")
            lines.append(f"已用: {_format_bytes(used)} ({(used / total * 100) if total else 0:.1f}%)")
            lines.append(f"可用: {_format_bytes(avail)}")
            lines.append("")

        # 磁盘
        try:
            disk = shutil.disk_usage(os.getcwd())
            lines.append("===== 磁盘 =====")
            lines.append(f"总容量: {_format_bytes(disk.total)}")
            lines.append(f"已用: {_format_bytes(disk.used)} ({(disk.used / disk.total * 100):.1f}%)")
            lines.append(f"可用: {_format_bytes(disk.free)}")
            lines.append("")
        except Exception:
            pass

        # 进程
        lines.append("===== 进程 =====")
        lines.append(f"PID: {os.getpid()}")
        if _HAS_PSUTIL:
            try:
                proc = psutil.Process()
                mem = proc.memory_info()
                lines.append(f"内存: {_format_bytes(mem.rss)}")
            except Exception:
                pass
        lines.append("")

        # 运行时间
        uptime = time.time() - self._start_time
        lines.append(f"Bot 已运行: {_format_uptime(uptime)}")

        # MaiBot 版本
        try:
            version_result = await self.ctx.config.get("inner.version")
            if version_result:
                lines.append(f"MaiBot 版本: {version_result}")
        except Exception:
            pass

        # 平台配置
        try:
            platform_val = await self.ctx.config.get("bot.platform")
            qq_account = await self.ctx.config.get("bot.qq_account")
            nickname = await self.ctx.config.get("bot.nickname")

            lines.append("")
            lines.append("===== 平台配置 =====")
            if platform_val:
                lines.append(f"平台: {platform_val}")
            if qq_account:
                lines.append(f"QQ 账号: {qq_account}")
            if nickname:
                lines.append(f"昵称: {nickname}")
        except Exception:
            pass

        # 聊天流统计
        try:
            all_streams = await self.ctx.chat.get_all_streams()
            group_streams = await self.ctx.chat.get_group_streams()
            stream_lines = []
            if isinstance(all_streams, list):
                stream_lines.append(f"总聊天流数: {len(all_streams)}")
            if isinstance(group_streams, list):
                stream_lines.append(f"群聊流数: {len(group_streams)}")
            if stream_lines:
                lines.append("===== 聊天流 =====")
                lines.extend(stream_lines)
        except Exception:
            pass

        msg = {"user_id": "0", "nickname": "运行信息", "segments": [{"type": "text", "content": "\n".join(lines)}]}
        await self.ctx.send.forward([msg], stream_id)
        return True, "已发送运行信息", True


def create_plugin() -> SystemInfoPlugin:
    return SystemInfoPlugin()
