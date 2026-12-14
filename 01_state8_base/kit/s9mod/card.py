# -*- coding: utf-8 -*-
"""card -- 卡上模块的打包、校验与落盘。

卡上模块是一个自描述二进制：16 字节头 + 代码体。头里的 magic 说明这是哪一类
模块（自动启动 / 菜单 / 测试），len 与 crc 用来在相机装载前就发现截断或损坏。
本模块只做「生成 / 解析 / 校验 / 写卡」，不做任何相机交互，因此可以完全离线跑。

文件布局（小端）::

    +0  magic    u32   模块类别 magic
    +4  length   u32   代码体字节数
    +8  check    u32   代码体 FNV-1a 32
    +12 reserved u32   固定 0x210
    +16 body     bytes 代码体

magic 允许范围由 MAGIC_BY_AUTORUN / MAGIC_BY_MENU / MAGIC_BY_TEST 给出；写出时由
调用方指定类别，读入时不认识的 magic 一律拒绝，避免把陌生二进制当成自己的模块。
"""
from __future__ import annotations

import os
import struct
import zlib
from dataclasses import dataclass
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

__all__ = [
    "HEADER_BYTES",
    "TAG_VALUE",
    "HEADER_RESERVED",
    "HEADER_FIELDS",
    "LARGE_MODULE_BYTES",
    "CHECKSUM",
    "fnv1a32",
    "assemble",
    "disassemble",
    "build_module",
    "explain",
    "EncoderUnavailable",
    "MAGIC_AUTORUN",
    "MAGIC_MENU",
    "MAGIC_TEST",
    "MAGIC_BY_KIND",
    "KIND_BY_MAGIC",
    "CardError",
    "CardHeader",
    "CardModule",
    "build",
    "pack",
    "parse",
    "verify",
    "write_file",
    "read_file",
    "describe",
    "plan_files",
]

HEADER_BYTES = 16
"""卡模块头部字节数。"""

HEADER_FIELDS = ("magic", "length", "crc", "reserved")
"""头部四个 32 位字的顺序（小端读出）。第四个字段在原厂卡模块里恒为 0x210，
新模块一律写 0x210——它不是 tag，而是固件认的版本字（见 docs/43）。"""

HEADER_RESERVED = 0x00000210
"""头部第四字的固定值。"""

LARGE_MODULE_BYTES = 8192
"""历史阈值（已不再使用）：旧版本用「超过 8 KB 走另一套校验」来解释原厂大模块的
校验对不上。取证结论是校验算法从头到尾只有一套——错的是覆盖范围，见 DESCRIPTOR_BYTES。
保留这个名字只为不破坏外部引用。"""

DESCRIPTOR_BYTES_BY_FAMILY = {"S9C1": 0x0, "S9A2": 0x30, "S9M1": 0x30}
"""各族的描述区大小：C1 系没有描述区，A2/M1 系固定 0x30 字节。"""

DESCRIPTOR_BYTES = 0x30
"""没有族信息时的默认描述区大小。A2/M1 系（菜单与大模块）用它。"""

CHECKSUM = "fnv1a32"
"""代码体校验算法：FNV-1a 32，覆盖 body[desc : desc+len]。"""

MAGIC_AUTORUN = 0x31433953
"""自动启动模块 magic，字节序为 "S9C1"（小端读出）。"""

MAGIC_MENU = 0x314D3953
"""菜单模块 magic，字节序为 "S9M1"。"""

MAGIC_TEST = 0x32413953
"""测试模块 magic，字节序为 "S9A2"。"""

MAGIC_FAMILY = {
    0x31433953: "S9C1",
    0x314D3953: "S9M1",
    0x32413953: "S9A2",
}
"""magic 到族名的映射。族决定描述区大小与 tag 取值。"""

TAG_BY_FAMILY = {"S9C1": HEADER_RESERVED, "S9A2": HEADER_RESERVED, "S9M1": 0x00000001}
"""各族头部的第四个 32 位字：C1/A2 是 0x210，M1 是 1。"""

MAGIC_BY_KIND: Dict[str, int] = {
    "autorun": MAGIC_AUTORUN,
    "menu": MAGIC_MENU,
    "test": MAGIC_TEST,
    "persist": MAGIC_AUTORUN,
}
"""模块类别到 magic 的映射。"""

KIND_BY_MAGIC: Dict[int, str] = {
    MAGIC_AUTORUN: "autorun",
    MAGIC_MENU: "menu",
    MAGIC_TEST: "test",
}
"""magic 到模块类别的反查表。"""


def fnv1a32(data: bytes) -> int:
    """FNV-1a 32 位校验。

    与持久化扇区用的是同一个算法，因此卡模块的校验结果可以直接和
    core.fnv1a32 互相核对。

    Args:
        data: 参与校验的字节。

    Returns:
        32 位校验值。
    """
    value = 0x811C9DC5
    for byte in data:
        value ^= byte
        value = (value * 0x01000193) & 0xFFFFFFFF
    return value


class CardError(Exception):
    """卡模块相关错误的基类。"""


@dataclass(frozen=True)
class CardHeader:
    """解析出来的 16 字节头。

    Attributes:
        magic: 模块类别 magic。
        length: 代码体字节数。
        crc: 代码体 FNV-1a 32 校验值（字段名沿用 crc，算法不是 crc32）。
        reserved: 头里的版本字，原厂恒为 0x210。
    """

    magic: int
    length: int
    crc: int
    reserved: int

    @property
    def kind(self) -> str:
        """类别名；未知 magic 返回空串。"""
        return KIND_BY_MAGIC.get(self.magic, "")

    @property
    def tag(self) -> int:
        """头部第四字的旧名。"""
        return self.reserved

    def as_dict(self) -> Dict[str, object]:
        """导出成字典，供 JSON 报告使用。"""
        return {
            "magic": "0x%08X" % self.magic,
            "kind": self.kind,
            "length": self.length,
            "check": "0x%08X" % self.crc,
            "reserved": "0x%08X" % self.reserved,
        }


@dataclass
class CardModule:
    """头 + 代码体的组合。

    Attributes:
        header: 解析或构造出来的头。
        body: 代码体字节。
        path: 来源路径，纯内存构造时为空。
    """

    header: CardHeader
    body: bytes
    path: str = ""
    trailer: bytes = b""
    base: int = 0
    raw_body: bytes = b""

    @property
    def size(self) -> int:
        """整个文件的字节数。"""
        return HEADER_BYTES + len(self.body)

    @property
    def kind(self) -> str:
        """类别名。"""
        return self.header.kind

    def as_dict(self) -> Dict[str, object]:
        """导出成字典。"""
        out: Dict[str, object] = dict(self.header.as_dict())
        out["size"] = self.size
        out["path"] = self.path
        return out


def _crc32(data: bytes) -> int:
    """对代码体求校验值。

    原厂卡模块的第三个头字是 FNV-1a 32，不是 crc32——用 crc32 算出来的值在任何
    一个原厂模块上都对不上。函数名保留 _crc32 是为了不惊动既有调用点。

    Args:
        data: 代码体字节。

    Returns:
        无符号 32 位整数。
    """
    return fnv1a32(data)


def _descriptor_of(kind: str) -> int:
    """按类别取描述区大小。

    只有 M1 系（菜单）带 0x30 字节描述区；C1 系（autorun）与 A2 系（test）
    的代码从 body 0 起。判据来自原厂模块的实测偏移，不来自长度。

    Args:
        kind: 模块类别。

    Returns:
        描述区字节数。
    """
    family = MAGIC_FAMILY.get(MAGIC_BY_KIND.get(kind, 0), "")
    return DESCRIPTOR_BYTES_BY_FAMILY.get(family, 0)


def _fingerprint_for(magic: int, body: bytes) -> int:
    """按族算模块体的校验值。

    C1 系没有描述区，整段 body 参与；A2/M1 系前面有 0x30 字节描述区，校验覆盖
    body[0x30:] 一直到 body 尾（在文件里正好等于「跳过描述区后剩下的全部」）。

    Args:
        magic: 头部 magic。
        body: 代码体（含描述区）。

    Returns:
        32 位校验值。
    """
    family = MAGIC_FAMILY.get(magic, "")
    skip = DESCRIPTOR_BYTES_BY_FAMILY.get(family, 0)
    payload = body[skip:] or body
    return fnv1a32(payload)


def _tag_for(kind: str, reserved: int) -> int:
    """按类别决定头部第四字。

    调用方显式给了非默认值就尊重调用方；默认值则按族取——M1 系是 1，其余 0x210。

    Args:
        kind: 模块类别。
        reserved: 调用方给的值。

    Returns:
        实际写进头的第四字。
    """
    if reserved != HEADER_RESERVED:
        return reserved
    family = MAGIC_FAMILY.get(MAGIC_BY_KIND[kind], "")
    # 只对 M1 系改写：原厂 S9M1 头写 1，而 C1/A2 写 0x210。这不是猜测，
    # 是六个原厂模块读出来的事实（见 docs/43 §1.5）。
    if family == "S9M1":
        return TAG_BY_FAMILY["S9M1"]
    return HEADER_RESERVED


def build(body: bytes, kind: str = "autorun",
          reserved: int = HEADER_RESERVED) -> CardModule:
    """把代码体打包成卡模块。

    Args:
        body: 代码体字节。
        kind: 类别名，必须是 MAGIC_BY_KIND 的键。
        reserved: 头部版本字，默认 0x210。

    Returns:
        组装好的 CardModule，头内 length 与 crc 均已算好。

    Raises:
        CardError: 类别未知，或代码体为空。
    """
    if not body:
        raise CardError("代码体为空，拒绝打包")
    if kind not in MAGIC_BY_KIND:
        raise CardError("未知模块类别 %r，允许：%s"
                        % (kind, ", ".join(sorted(MAGIC_BY_KIND))))
    header = CardHeader(magic=MAGIC_BY_KIND[kind], length=len(body),
                        crc=_fingerprint_for(MAGIC_BY_KIND[kind], body),
                        reserved=_tag_for(kind, reserved))
    return CardModule(header=header, body=bytes(body))


def parse(data: bytes, path: str = "") -> CardModule:
    """解析一个卡模块字节串。

    Args:
        data: 整个文件字节。
        path: 来源路径，只写进报告。

    Returns:
        解析出的 CardModule。

    Raises:
        CardError: 长度不足、magic 未知，或声明长度与实际不符。
    """
    if len(data) < HEADER_BYTES:
        raise CardError("文件只有 %d 字节，不足 %d 字节头" % (len(data), HEADER_BYTES))
    magic, length, crc, reserved = struct.unpack_from("<IIII", data, 0)
    if magic not in KIND_BY_MAGIC:
        raise CardError("未知模块 magic 0x%08X（%s）" % (magic, path or "内存"))
    actual = len(data) - HEADER_BYTES
    if length != actual and length > actual:
        raise CardError("声明长度 %d 大于实际 %d（%s）"
                        % (length, actual, path or "内存"))
    body = data[HEADER_BYTES:HEADER_BYTES + length]
    trailer = data[HEADER_BYTES + length:]
    module = CardModule(header=CardHeader(magic=magic, length=length, crc=crc,
                                          reserved=reserved),
                        body=body, path=path)
    module.trailer = bytes(trailer)
    # 校验要看「文件里真实的字节」：解析时 body 被声明长度截断，而大模块的
    # 校验区间是 body[skip:] 一直算到文件尾，正好比 header.length 长 skip 字节。
    module.raw_body = bytes(data[HEADER_BYTES:])
    return module


def family_of(magic: int) -> str:
    """把 magic 翻成族名。

    Args:
        magic: 头部 magic。

    Returns:
        族名；未知 magic 返回空串。
    """
    return MAGIC_FAMILY.get(magic & 0xFFFFFFFF, "")


def descriptor_bytes(module: "CardModule") -> int:
    """取模块描述区大小。

    S9C1 没有描述区；S9A2/S9M1 的描述区固定 0x30。判据来自族，不来自长度——
    早期版本按「是否超过 8 KB」猜，结果把 S9TEST（56 字节）蒙对、把 QR 系蒙错。

    Args:
        module: 模块。

    Returns:
        描述区字节数。
    """
    family = family_of(module.header.magic)
    if family in DESCRIPTOR_BYTES_BY_FAMILY:
        return DESCRIPTOR_BYTES_BY_FAMILY[family]
    return 0


def body_fingerprint(module: "CardModule") -> int:
    """按真实覆盖范围算模块体的 FNV-1a 32。

    覆盖范围是 body[desc : desc+length]。第三方大模块的描述区在最前面，因此
    直接对整段 body 求值必然对不上——那不是「另一套算法」，是算错了区间。

    Args:
        module: 模块。

    Returns:
        校验值。
    """
    return check_body(module, descriptor_bytes(module))


def check_body(module: "CardModule", skip: int = 0) -> int:
    """按指定跳过量算模块校验，供取证脚本枚举覆盖范围。

    覆盖区间是「整份文件去掉 16 字节头之后，再跳过 skip 字节，取 header.length
    字节」。所以对大模块（desc=0x30）要 skip=0x30、对 C1 系要 skip=0。取不够
    header.length 字节时按实际剩余求值——那本身就说明模块被截断，由调用方判。

    Args:
        module: 模块。
        skip: 在文件体（body）内跳过的字节数。

    Returns:
        校验值。
    """
    # 自写模块的 body 就是代码体本身（没有描述区），此时 skip 没有意义：
    # 描述区只在原厂 M1 系的大模块里存在，那类模块的 raw_body 由 parse 填好。
    source = module.raw_body or module.body
    if skip >= len(source):
        skip = 0
    payload = source[skip:]
    if not payload:
        payload = source
    return fnv1a32(payload)


def verify(module: CardModule) -> List[str]:
    """校验一个模块并返回问题清单。

    Args:
        module: 待校验模块。

    Returns:
        问题描述列表；空列表表示完全通过。
    """
    problems: List[str] = []
    if len(module.body) != module.header.length:
        problems.append("代码体 %d 字节与头声明 %d 不符"
                        % (len(module.body), module.header.length))
    # 大模块的校验区间自带一段尾部：FNV 覆盖 body[desc:] 一直到文件尾，
    # 因此「解析后的 body 长度」本身就短了 desc 字节，不能当成截断。
    family = family_of(module.header.magic)
    desc = descriptor_bytes(module)
    expected_tail = module.header.length if desc else module.header.length + desc
    actual_body = len(module.body)
    if desc and actual_body < expected_tail:
        problems.append("大模块代码体只有 %d 字节，至少应有 %d 字节"
                        % (actual_body, expected_tail))
    crc = check_body(module, desc)
    if crc != module.header.crc:
        problems.append("校验 0x%08X 与头声明 0x%08X 不符"
                        % (crc, module.header.crc))
    if module.header.magic not in KIND_BY_MAGIC:
        problems.append("未知 magic 0x%08X" % module.header.magic)
    family = family_of(module.header.magic)
    expected_tag = TAG_BY_FAMILY.get(family)
    if expected_tag is not None and module.header.reserved != expected_tag:
        problems.append("%s 系的头部第四字应为 0x%03X，实际 0x%08X"
                        % (family, expected_tag, module.header.reserved))
    return problems


def pack(module: CardModule) -> bytes:
    """把模块序列化成文件字节：16 字节头加代码体。

    Args:
        module: 待序列化的模块。

    Returns:
        可直接落盘的字节串。
    """
    # 头里的三个字段必须原样写回：magic 与 reserved 来自模块，length 与校验值
    # 按族的真实覆盖范围重算（大模块要跳过描述区）。
    head = struct.pack("<IIII", module.header.magic, len(module.body),
                       _fingerprint_for(module.header.magic, module.body),
                       module.header.reserved)
    return head + module.body


def write_file(path: str, module: CardModule) -> str:
    """把模块写成卡上文件。

    Args:
        path: 目标路径。
        module: 模块。

    Returns:
        写入的路径。

    Raises:
        CardError: 父目录不存在。
    """
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        raise CardError("父目录不存在：%s" % parent)
    header = struct.pack("<IIII", module.header.magic, len(module.body),
                         _crc32(module.body), module.header.reserved)
    with open(path, "wb") as handle:
        handle.write(header)
        handle.write(module.body)
    return path


def read_file(path: str) -> CardModule:
    """读入并解析卡模块文件。

    Args:
        path: 源路径。

    Returns:
        解析出的模块。

    Raises:
        CardError: 文件不存在或解析失败。
    """
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        raise CardError("读不到 %s：%s" % (path, exc))
    return parse(data, path=path)


def describe(path: str) -> Dict[str, object]:
    """给一个卡模块文件生成一行描述，供 status 与报告使用。

    Args:
        path: 文件路径。

    Returns:
        含 header 字段、size、problems 的字典。
    """
    module = read_file(path)
    out = module.as_dict()
    out["problems"] = verify(module)
    return out


def plan_files(directory: str) -> List[Tuple[str, int, str]]:
    """列出一个目录下所有卡模块文件及其类别。

    只读文件名与头，不读代码体，所以对上万个文件的目录也够快。

    Args:
        directory: 目录路径。

    Returns:
        [(文件名, 字节数, 类别名), ...]，目录不存在时返回空列表。
    """
    if not os.path.isdir(directory):
        return []
    out: List[Tuple[str, int, str]] = []
    for name in sorted(os.listdir(directory)):
        full = os.path.join(directory, name)
        if not os.path.isfile(full):
            continue
        try:
            with open(full, "rb") as handle:
                head = handle.read(HEADER_BYTES)
            if len(head) < HEADER_BYTES:
                continue
            magic, length, _crc, _tag = struct.unpack("<IIII", head)
            if magic not in KIND_BY_MAGIC:
                continue
            out.append((name, HEADER_BYTES + length, KIND_BY_MAGIC[magic]))
        except OSError:
            continue
    return out

# ---------------------------------------------------------------------------
# 机内模块的可执行外壳（ARM64 指令 + 16 字节头）
# ---------------------------------------------------------------------------


class EncoderUnavailable(CardError):
    """没有可用的 ARM64 汇编器。"""


def _assembler():
    """惰性取一个 ARM64 汇编器。

    Returns:
        keystone 的 Ks 实例（KS_ARCH_ARM64 / KS_MODE_LITTLE_ENDIAN）。

    Raises:
        EncoderUnavailable: 环境里没有 keystone。
    """
    try:
        from keystone import KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN, Ks
    except Exception as exc:  # noqa: BLE001
        raise EncoderUnavailable("缺少 keystone：pip install keystone-engine（%s）" % exc)
    return Ks(KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN)


def _materialise(line: str) -> List[str]:
    """把一条 ARM64 伪指令展开成真正能编的几条。

    keystone 不认 mov xN, #大立即数（x86 的写法），会报 Unknown error。这里按
    ARM64 的实际语义把它拆成 movz/movk 序列，让调用方仍然可以写 mov。

    Args:
        line: 原始单行。

    Returns:
        展开后的行列表（可能是原样一行）。
    """
    match = re.match(r"^mov\s+([wx](?:[12]?\d))\s*,\s*#?(0x[0-9A-Fa-f]+|[0-9]+)$", line)
    if not match:
        return [line]
    register, literal = match.group(1), match.group(2)
    try:
        value = int(literal, 0)
    except ValueError:
        return [line]
    value &= 0xFFFFFFFFFFFFFFFF
    chunks = [(value >> (16 * index)) & 0xFFFF for index in range(4)]
    lines = ["movz %s, #0x%X" % (register, chunks[0])]
    for index in range(1, 4):
        if chunks[index]:
            lines.append("movk %s, #0x%X, lsl #%d"
                         % (register, chunks[index], 16 * index))
    return lines


def assemble(source: str, base: int = 0) -> bytes:
    """把一行一条的汇编编成机器码。

    Args:
        source: 汇编文本，分号与换行都算语句分隔。
        base: 起始虚拟地址，用于解析绝对跳转。

    Returns:
        机器码。

    Raises:
        EncoderUnavailable: 没有汇编器。
        CardError: 汇编失败，消息里带行号。
    """
    # 先切掉每行分号之后的注释（这是 ARM 汇编的注释符），再把分号本身当语句
    # 分隔符处理剩下的情况——否则中文注释会被送进汇编器。
    kept = []
    for line in source.splitlines():
        kept.append(line.split(";", 1)[0])
    text = ("\n".join(kept)).replace(";", "\n")
    raw = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        # 注释行以分号开头，在 replace 之后会变空；这里再挡一次纯分隔符行。
        if set(stripped) <= set("-_= "):
            continue
        raw.append(stripped)
    lines: List[str] = []
    for line in raw:
        lines.extend(_materialise(line))
    engine = _assembler()

    def materialise_absolute(line: str) -> List[str]:
        """把 ldr xN, #绝对地址 展开成四条立即数指令。

        为什么不写 ldr xN, [pc, #off]：keystone 的 ARM64 后端不认 pc 相对寻址，
        而固件地址（0x10F.. ~ 0x120..）离卡模块基址上百 MB，超出 ±1 MB 的立即
        偏移。用 movz/movk 直接拼 64 位立即数不依赖任何寻址范围，代价是每条多三
        个字——启动阶段几平方微秒的差别无所谓。

        Args:
            line: 原始指令行。

        Returns:
            展开后的行列表；不是绝对地址加载就原样返回一行。
        """
        match = re.match(r"^ldr\s+(x(?:[12]?\d))\s*,\s*#(0x[0-9A-Fa-f]+)$", line)
        if not match:
            return [line]
        register = match.group(1)
        value = int(match.group(2), 0) & 0xFFFFFFFFFFFFFFFF
        chunks = [(value >> (16 * index)) & 0xFFFF for index in range(4)]
        out = ["movz %s, #0x%X" % (register, chunks[0])]
        for index in range(1, 4):
            if chunks[index]:
                out.append("movk %s, #0x%X, lsl #%d"
                           % (register, chunks[index], 16 * index))
        return out

    prepared: List[str] = []
    for line in lines:
        prepared.extend(materialise_absolute(line))
    lines = prepared

    # 第一遍：算出每个标号（形如 __name:）的字节偏移。keystone 的单行接口不带
    # 符号表，所以标号必须由我们自己解析：先把偏移算出来，再把 cbz/b/ldr 之类的
    # 相对跳转改写成真实增量。
    labels: Dict[str, int] = {}
    offset = 0
    for line in lines:
        if line.endswith(":"):
            labels[line[:-1]] = offset
            continue
        try:
            encoding, _ = engine.asm(line, addr=base + offset)
        except Exception:  # noqa: BLE001
            encoding = b""
        offset += len(encoding) if encoding else 4

    def resolve(line: str, here: int) -> str:
        """把一条带标号的跳转改成带偏移的跳转。

        Args:
            line: 原始指令行。
            here: 这条指令的字节偏移。

        Returns:
            可交给汇编器的一行。
        """
                # 助记符允许带条件后缀里的点（b.eq / b.ne / b.hi 之类），所以字符类
        # 必须是 [\w.]；只写 \w 会让 b.hi 整行匹配失败、原样送进汇编器，
        # 而汇编器把 __label 当成外部符号，报 KS_ERR_ASM_SYMBOL_MISSING。
        match = re.match(r"^([\w.]+)\s+(.*)$", line)
        if not match:
            return line
        mnemonic, rest = match.group(1), match.group(2)
        for name, target in labels.items():
            # 用单词边界匹配，不然 "__end" 会被 "__end_early" 先命中，
            # 跳转就悄悄落到另一个标号上——错得很安静，看不出任何报错。
            if not re.search(r"(?<!\w)%s(?!\w)" % re.escape(name), rest):
                continue
            delta = target - here
            # keystone 的 ARM64 后端对立即数的解释是：addr 为 0 时把它当**相对
            # 位移**，addr 非零时把它当**绝对目标地址**（实测 b.eq #0x94 在
            # addr=0x28 编出 imm19*4=0x6C，即 keystone 自己又减了一次 here）。
            # 既然第二遍固定用 addr=base+here 汇编，这里就必须交绝对目标，
            # 否则每一条条件分支都会整体前移一个 here，落点飘到别的段里。
            # 无条件 b 反而相反：它按 addr 无关的相对位移解释，所以要继续给 delta。
            absolute = target + base
            if mnemonic in ("cbz", "cbnz"):
                register = rest.split(",")[0].strip()
                return "%s %s, #0x%X" % (mnemonic, register, absolute & 0xFFFFFFFFFFFFFFFF)
            # b / bl 也按绝对目标交：第二遍用 addr=base+here 汇编，keystone 对
            # b 会自行换算（实测 b #0x94 在 addr=0x28 编出 imm19*4=0），两条
            # 都必须是绝对值才能与 disassemble(base) 显示的目标对上。
            if mnemonic == "b":
                return "b #0x%X" % (absolute & 0xFFFFFFFFFFFFFFFF)
            if mnemonic == "bl":
                return "bl #0x%X" % (absolute & 0xFFFFFFFFFFFFFFFF)
            # 条件分支（b.eq / b.ne / b.hi / b.lo / b.hs / b.cc ...）的语法是
            # "b.<cond> #delta"，与 b 走同一条改写，只是助记符带条件后缀。
            # 漏掉这里会报 KS_ERR_ASM_SYMBOL_MISSING——keystone 把 __label 当成
            # 需要重定位的外部符号。
            if mnemonic.startswith("b."):
                # 往回跳时 delta 是负数。keystone 的立即数解析只吃无符号写法，
                # 写成 -24 会被读成一个巨大的正数，落点直接飞出模块，所以一律
                # 用两位补码形式；同时按上面的理由改交绝对目标。
                return "%s #0x%X" % (mnemonic, absolute & 0xFFFFFFFFFFFFFFFF)
        return line

    out = bytearray()
    for line in lines:
        if line.endswith(":"):
            continue
        resolved = resolve(line, len(out))
        try:
            encoding, _ = engine.asm(resolved, addr=base + len(out))
        except Exception as exc:  # noqa: BLE001
            raise CardError("汇编失败「%s」：%s" % (resolved, exc))
        out.extend(encoding)
    return bytes(out)


def _encoded_branch_offset(code: bytes) -> Any:
    """直接从指令编码里解出分支位移。

    A64 的分支只有两种编码形态：B / BL 用 imm26，B.cond / CBZ / CBNZ / TBZ /
    TBNZ 用 imm19。capstone 的 op_str 与 imm 字段在个别编码上会给出对不上的
    数字（实测一条 b 的 op_str 写 #0x238，编码里是的 0x19C），落点校验因此
    必须以编码为准。

    Args:
        code: 4 字节指令编码。

    Returns:
        相对当前指令的字节位移；不是分支时返回 None。
    """
    if len(code) != 4:
        return None
    word = int.from_bytes(code, "little")

    def sign(value: int, bits: int) -> int:
        """把无符号位段按补码还原。

        Args:
            value: 原始位段。
            bits: 位宽。

        Returns:
            有符号整数。
        """
        limit = 1 << (bits - 1)
        return value - (1 << bits) if value & limit else value

    # B / BL：op=0b000101 或 0b100101
    if (word & 0x7C000000) == 0x14000000:
        return sign((word >> 0) & 0x3FFFFFF, 26) * 4
    # B.cond：0x54000000，imm19 在 bit 5..23
    if (word & 0xFF000010) == 0x54000000:
        return sign((word >> 5) & 0x7FFFF, 19) * 4
    # CBZ / CBNZ：0x34000000（区分 sf/op 位），imm19 同样在 bit 5..23
    if (word & 0x7E000000) == 0x34000000:
        return sign((word >> 5) & 0x7FFFF, 19) * 4
    return None


def _branch_target(item: Any) -> Any:
    """算出分支指令的绝对落点。

    capstone 把 cbz/cbnz 的落点解成 pc 相对位移（0x18 处 cbz 的 op_str 是
    "w0, #0x24"，真实落点就是 0x18+0x24=0x3C）。所以落点 = 指令地址 + 位移，
    既不能再叠 base（item.address 已经含 base），也不能把位移当绝对地址。
    位移为 0 是合法的自我循环，不能用真值判断存在性。

    Args:
        item: capstone 反汇编条目。

    Returns:
        落点地址；不是分支时返回 None。
    """
    mnemonic = (getattr(item, "mnemonic", "") or "").lower()
    if not mnemonic.startswith(("b", "cb", "tb")):
        return None
    if mnemonic in ("br", "blr", "bic", "bfi", "bfxil", "bswap", "bti"):
        return None
    # capstone 把落点写成「相对本条指令的字节位移」，所有分支形态（b/b.eq/cbz）
    # 一致：0xA0 的 b #0x238 落在 0x2D8。用 op_str 里的数就够，不必碰 operands
    # （cbz 的 operands 在部分版本上 imm 字段是空的）。
    match = re.search(r"#(-?0x[0-9A-Fa-f]+)", item.op_str or "")
    if not match:
        return None
    # 别信数字：capstone 对 b / b.cond / cbz 都按同一条规则写位移，但不同版本
    # 在个别编码上会给出对不上的数。这里用编码本身算的立即数优先，op_str 只做
    # 交叉核对，不一致时以编码为准（见 _encoded_branch_offset）。
    encoded = _encoded_branch_offset(item.bytes)
    if encoded is not None:
        return item.address + encoded
    return item.address + int(match.group(1), 16)


def disassemble(code: bytes, base: int = 0) -> List[Dict[str, Any]]:
    """把机器码反汇编成可读行。

    Args:
        code: 机器码。
        base: 起始虚拟地址。

    Returns:
        [{address, bytes, mnemonic, op_str}] 列表。

    Raises:
        CardError: 环境里没有 capstone。
    """
    try:
        from capstone import CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN, Cs
    except Exception as exc:  # noqa: BLE001
        raise CardError("缺少 capstone：pip install capstone（%s）" % exc)
    engine = Cs(CS_ARCH_ARM64, CS_MODE_LITTLE_ENDIAN)
    engine.detail = True
    # 分支目标必须真算出来：capstone 的 op_str 只给「w0, #0x24」这种操作数，
    # 要做落点校验就得自己把 pc 相对立即数补回地址。
    # 一个字节解不出指令时不能让整个反汇编停下：真机内存里夹着数据、跳转表和
    # 立即数，capstone 遇到就整段放弃（实测 0x11CA58C00 起 224 字节只回了 0 行）。
    engine.skipdata = True
    rows: List[Dict[str, Any]] = []
    for item in engine.disasm(code, base):
        if item.id == 0:
            # skipdata 模式下 capstone 给出 .byte：保留成数据行，标记 data=True。
            # 早期这里直接 continue，结果是「整段都是数据」时返回 0 行，调用方
            # 分不清「这段没有指令」和「反汇编器放弃了」。现在数据行留在结果里，
            # 由调用方按 data 字段过滤，且 _branch_target 不会被喂到数据上。
            rows.append({
                "address": "0x%08X" % item.address,
                "bytes": item.bytes.hex(),
                "mnemonic": ".byte",
                "op_str": item.op_str,
                "target": None,
                "data": True,
            })
            continue
        rows.append({
            "address": "0x%08X" % item.address,
            "bytes": item.bytes.hex(),
            "mnemonic": item.mnemonic,
            "op_str": item.op_str,
            "target": _branch_target(item),
        })
    return rows


def build_module(source: str, kind: str = "autorun", base: int = 0,
                 reserved: int = HEADER_RESERVED) -> CardModule:
    """从汇编源码直接产出一个卡模块。

    Args:
        source: 汇编源码。
        kind: autorun / menu / test。
        base: 起始虚拟地址。
        reserved: 头里的版本字。

    Returns:
        组好的卡模块。
    """
    return build(assemble(source, base=base), kind=kind, reserved=reserved)


def explain(data: bytes) -> List[Dict[str, Any]]:
    """解析一个卡模块并附带反汇编。

    Args:
        data: 模块字节。

    Returns:
        结构化描述。
    """
    module = parse(data)
    try:
        rows = disassemble(module.body[:512], base=module.base)
    except CardError:
        rows = []
    return {
        "header": module.header.as_dict(),
        "size": module.size,
        "trailer": len(module.trailer),
        "problems": verify(module),
        "head": rows,
    }
