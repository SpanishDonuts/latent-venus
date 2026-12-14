# -*- coding: utf-8 -*-
"""flash 代理 -- 把块/扇区读转成相机内的一次调用。

实测结论（见 docs/51）：串口控制台的 dq 读不到 eMMC 窗口，读 0x2CC0000 或
0x3AA0000 会让 USB CDC 端口直接掉线，而读 RAM 高位区一切正常。主机侧不存在
「直接把一块 flash dump 出来」的通路，要读块只能在相机里跑代码。

这个代理就是那条通路的宿主侧一半：它把宿主要读的范围写成一条请求，交给相机
里的 S9PERS 执行，再把数据搬回。它刻意只实现读——写路径必须走
persist.PersistExecutor 的完整校验，不从代理开一个后门。

诚实说明：在 S9PERS 的读分支真正落地之前（见 docs/52 的待办），本代理能发出
请求、能等到回来的结果、但拿不到数据，于是它会明确报错而不是回一段零字节。
这个「读不了就说读不了」的行为本身就是对的：比静默返回全 FF 强得多。
"""
from __future__ import annotations

import re
from typing import Any, List, Optional

from . import core, inmcu, ram

InMcuError = inmcu.InMcuError

__all__ = ["FlashProxy"]


def stat_var() -> str:
    """STAT 变量名（相机 shell 的写法）。"""
    return chr(36) + "{_STAT}"


class FlashProxy(object):
    """把扇区/块读转成机内调用的后端。

    只提供读。写必须经 PersistExecutor（它自己会回读比对），这样「谁写了 flash」
    永远只有一条路径，不会因为多开一个便捷入口而绕过校验。
    """

    def __init__(self, link: Any) -> None:
        """构造代理。

        Args:
            link: 已打开的串口链路。
        """
        self.link = link
        self.runner = inmcu.InMcuRunner(link)
        self.calls = 0

    # ---- 读

    def read_sector(self, address: int, length: int = 512) -> bytes:
        """读一个扇区。

        Args:
            address: 扇区地址，必须在七个持久化扇区内。
            length: 字节数，默认一整扇区。

        Returns:
            读到的字节。

        Raises:
            core.RangeError: 地址不在白名单内。
            inmcu.InMcuError: 相机没有回数据。
        """
        sector = core.assert_sector_allowed(address)
        span = min(int(length), core.FLASH_SECTOR_BYTES)
        return self._read(sector.address, span)

    def read_block(self, address: int, length: Optional[int] = None) -> bytes:
        """读一整块持久化。

        走的是机内通路：主机的 dq 根本进不了 flash 窗口（实测读 flash 地址会让串口
        掉线并报 PermissionError(13)），字节只能由相机里的 S9PERS 模块搬到 RAM
        暂存区再 dq 出来，所以没有机内模块时这里必然失败。整块 128 KiB 要很多轮
        往返，调用方可以只读前 length 字节；不传就按块大小读。

        Args:
            address: 块基址。
            length: 字节数；省略即整块。

        Returns:
            读到的字节。

        Raises:
            core.RangeError: 基址不是三块之一。
            inmcu.InMcuError: 相机没有回数据。
        """
        if address not in core.PERSISTENT_BLOCKS:
            raise core.RangeError("地址 0x%08X 不是持久化块基址" % address)
        # 串口一次只回 16 字节（dq 是定长应答），拼接粒度就必须是 16：
        # 调用方要的是整块 128 KiB，也只能按 16 字节堆起来。把「慢」实现成
        # 「报错」等于这台相机永远查不出状态，所以绝不在这里拒绝大长度。
        span = (core.PERSIST_BLOCK_BYTES if length is None else int(length))
        if span <= 0 or span > core.PERSIST_BLOCK_BYTES or span % core.FLASH_SECTOR_BYTES:
            raise core.RangeError("块内长度 %d 必须是不超过 %d 的扇区整数倍"
                                  % (span, core.PERSIST_BLOCK_BYTES))
        step = core.FLASH_READ_CHUNK
        out = bytearray()
        for offset in range(0, span, step):
            out.extend(self._read(address + offset, step))
        return bytes(out)

    def read_state(self) -> List[int]:
        """读 16 字状态记录（STATE 区头 64 字节）。

        记录是 RAM 里的东西，走普通 dq 就行，不需要机内模块。

        Returns:
            16 个 32 位字。

        Raises:
            inmcu.InMcuError: 读不到足够字节。
        """
        raw = self.link.dq_bytes(core.RECORD_STATE_BASE, core.RECORD_WORDS * 4)
        if len(raw) < core.RECORD_WORDS * 4:
            raise inmcu.InMcuError("状态记录只读到 %d 字节" % len(raw))
        return [int.from_bytes(raw[i * 4:i * 4 + 4], "little")
                for i in range(core.RECORD_WORDS)]

    def set_state(self, words: Any) -> None:
        """写 16 字状态记录。

        Args:
            words: 长度 >= 16 的字序列。
        """
        values = [int(word) & 0xFFFFFFFF for word in list(words)[:core.RECORD_WORDS]]
        while len(values) < core.RECORD_WORDS:
            values.append(0)
        payload = b"".join(value.to_bytes(4, "little") for value in values)
        self.link.eq_bytes(core.RECORD_STATE_BASE, payload)

    def dq_bytes(self, address: int, length: int = 16, timeout: float = 4.0) -> bytes:
        """直读 RAM（dq 定长 16 字节）。

        这是最基础的读：dq 一次只回 16 字节，要更多得自己拼。代理里转给别人用，
        是为了让上层不必同时握着 link 和 proxy 两个对象。

        Args:
            address: 起始地址，8 字节对齐。
            length: 需要的字节数，最多 16。
            timeout: 命令预算。

        Returns:
            读到的字节。
        """
        return self.link.dq_bytes(address, min(int(length), 16), timeout=timeout)

    def eq_bytes(self, address: int, data: bytes, timeout: float = 4.0) -> int:
        """按 qword 写 RAM。

        Args:
            address: 起始地址，8 字节对齐。
            data: 载荷，长度是 8 的倍数。
            timeout: 每条命令的预算。

        Returns:
            写进去的 qword 数。
        """
        return self.link.eq_bytes(address, data, timeout=timeout)

    def command(self, text: str, timeout: float = 4.0, expect_echo: bool = True) -> str:
        """透传一条控制台命令。

        Args:
            text: 命令文本。
            timeout: 读预算。
            expect_echo: 是否核 echo。

        Returns:
            应答文本。
        """
        return self.link.command(text, timeout=timeout, expect_echo=expect_echo)

    # ---- 原生动词
    def read_ow(self, address: int = 0x9340) -> int:
        """读 selector 半字。

        代理解析应答的方式和 console.read_ow 不同：console 那一版要求整个应答只有
        一行十六进制，遇到残留字节就报错；这里取应答里最后一段 4 位十六进制，够用
        且更耐脏。

        Args:
            address: 半字偏移，默认 0x9340。

        Returns:
            16 位值。
        """
        text = self.link.command("read_ow %x" % (int(address) & 0xFFFF), timeout=3.0)
        hits = re.findall(r"(?m)^\s*([0-9A-Fa-f]{1,4})\s*$", text)
        if not hits:
            hits = re.findall(r"([0-9A-Fa-f]{4})", text)
        if not hits:
            raise InMcuError("read_ow %04x 没有回十六进制" % address)
        return int(hits[-1], 16)

    def write_ow(self, value: int, address: int = 0x9340) -> None:
        """写 selector 半字。

        Args:
            value: 16 位值。
            address: 半字偏移。
        """
        self.link.command("write_ow %x %04x" % (int(address) & 0xFFFF,
                                                int(value) & 0xFFFF), timeout=3.0)

    def native(self, number=None, timeout: float = 20.0):
        """发一次原生调用，返回 STAT 的整数值（没有整数则 None）。

        真机实测三条：
          1. avio_lut_read_test 的应答只有回显和提示符，值不在应答里；
          2. 值在 STAT，要再发一条 echo 去取；
          3. STAT 是一次的——取过一次就是 0。

        所以这里严格「一条调用 + 一条 echo」，绝不重试、绝不缓存。解析用 group(1)
        而不是 group(0)：正则带了捕获组时 group(0) 是整个匹配串，会永远解析成 0。

        Args:
            number: 可选参数，拼在命令后。
            timeout: 读预算，秒。

        Returns:
            解析出的整数，或 None。
        """
        command = "avio_lut_read_test" if number is None else "avio_lut_read_test %d" % number
        self.link.command(command, timeout=timeout)
        stat = self.link.command("echo " + stat_var(), timeout=6.0)
        return parse_stat(stat)


def parse_stat(text: str):
    """从 echo 的应答里取出 STAT 值。

    Args:
        text: 应答原文，形如 "echo ${_STAT}\r\n1\r\n\x1b[0m>"。

    Returns:
        整数，或 None。
    """
    hit = re.search(r"S9_NATIVE_RESULT_(-?[0-9]+)", text)
    if hit:
        return int(hit.group(1))
    for line in text.splitlines():
        token = line.strip()
        if not token or token.startswith("echo") or token == ">":
            continue
        token = token.replace("\x1b[0m", "").strip()
        token = token.lstrip(">").strip()
        if re.fullmatch(r"-?[0-9]+", token):
            return int(token)
    return None
    # ---- 内部

    def _read(self, address: int, length: int) -> bytes:
        """发一条读请求，再从暂存区把数据搬回来。

        数据流向是反的：请求块写在 STATE 区（相机读它），回来的数据落在暂存槽
        （主机读它）。所以清见证、发布请求、等相机执行、搬数据，四步一步不能省。

        Args:
            address: 起始地址。
            length: 字节数。

        Returns:
            读到的字节。

        Raises:
            inmcu.InMcuError: 相机没有回数据。
        """
        if length <= 0 or length > core.FLASH_SECTOR_BYTES:
            raise core.RangeError("一次最多读 %d 字节，要了 %d"
                                  % (core.FLASH_SECTOR_BYTES, length))
        request = inmcu.Request(
            step=core.FLASH_STEPS[0],
            stage=self.runner.stage_for(0),
            sector=address,
            length=length,
            action="read",
        )
        self.runner.publish(request)
        self.calls += 1
        try:
            self.runner.trigger(request)
        except inmcu.InMcuError:
            raise
        data = self.link.dq_bytes(request.stage, length)
        if not data:
            raise inmcu.InMcuError("机内读 0x%08X 没有回数据" % address)
        return bytes(data[:length])

    def __repr__(self) -> str:
        """紧凑标识。

        Returns:
            单行文本。
        """
        return "FlashProxy(calls=%d)" % (self.calls,)
